"""
Airflow DAG: Craigslist Vehicles Medallion Pipeline

Flow:
Kaggle CSV -> validate -> optional MinIO archive -> PostgreSQL Bronze
-> Silver transform -> Gold build -> Mart views.

Prerequisites:
- Airflow connection: vehicles_postgres (Postgres)
- Kaggle credentials available to the Airflow worker (KAGGLE_USERNAME/KAGGLE_KEY
  or a mounted ~/.kaggle/kaggle.json).
- SQL files available to the Airflow worker. Set VEHICLES_SQL_DIR if needed.
- The PostgreSQL schemas/tables must be created before the first run:
  sql/01_create_schemas.sql, sql/02_create_bronze.sql,
  sql/03_create_silver.sql, sql/05_create_gold.sql.

Optional MinIO:
- Set USE_MINIO=true and provide MINIO_ENDPOINT, MINIO_ACCESS_KEY,
  MINIO_SECRET_KEY, MINIO_BUCKET, and optionally MINIO_SECURE.
- MinIO is a raw-file archive, not a PostgreSQL backup.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid5, NAMESPACE_URL

from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.providers.postgres.hooks.postgres import PostgresHook


DAG_ID = "medallion_vehicles_pipeline"
DATASET = os.getenv(
    "KAGGLE_DATASET",
    "austinreese/craigslist-carstrucks-data",
)
CSV_PATH = Path(os.getenv("VEHICLES_CSV_PATH", "/opt/airflow/data/vehicles.csv"))
SQL_DIR = Path(os.getenv("VEHICLES_SQL_DIR", "/opt/airflow/project/sql"))
POSTGRES_CONN_ID = os.getenv("VEHICLES_POSTGRES_CONN_ID", "vehicles_postgres")
USE_MINIO = os.getenv("USE_MINIO", "false").lower() == "true"

REQUIRED_COLUMNS = {"id", "url", "posting_date"}


def _run_batch_id(context) -> str:
    """Stable UUID per DAG run so retries reuse the same batch identifier."""
    run_id = context["dag_run"].run_id
    return str(uuid5(NAMESPACE_URL, f"{DAG_ID}:{run_id}"))


def download_dataset(**context) -> str:
    """Download the dataset using KaggleHub and copy vehicles.csv to shared storage."""
    import kagglehub

    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    downloaded_dir = Path(kagglehub.dataset_download(DATASET))
    matches = list(downloaded_dir.rglob("vehicles.csv"))

    if not matches:
        raise FileNotFoundError(
            f"vehicles.csv tidak ditemukan pada dataset Kaggle: {DATASET}"
        )

    shutil.copyfile(matches[0], CSV_PATH)
    if not CSV_PATH.exists() or CSV_PATH.stat().st_size == 0:
        raise RuntimeError("File hasil download kosong atau tidak ditemukan.")

    return str(CSV_PATH)


def validate_source(**context) -> dict:
    """Check required headers and verify that the CSV contains records."""
    import pandas as pd

    if not CSV_PATH.exists():
        raise FileNotFoundError(f"CSV tidak ditemukan: {CSV_PATH}")

    columns = set(pd.read_csv(CSV_PATH, nrows=0).columns)
    missing = REQUIRED_COLUMNS - columns
    if missing:
        raise ValueError(f"Kolom wajib tidak ditemukan: {sorted(missing)}")

    sample = pd.read_csv(CSV_PATH, nrows=100, low_memory=False)
    if sample.empty:
        raise ValueError("Dataset tidak memiliki baris data.")

    return {
        "file": str(CSV_PATH),
        "file_size_bytes": CSV_PATH.stat().st_size,
        "column_count": len(columns),
        "sample_rows_checked": len(sample),
    }


def archive_to_minio(**context) -> str:
    """Upload the untouched source CSV to MinIO when enabled."""
    if not USE_MINIO:
        return "Skipped: USE_MINIO=false"

    from minio import Minio

    required = ["MINIO_ENDPOINT", "MINIO_ACCESS_KEY", "MINIO_SECRET_KEY"]
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        raise ValueError(f"Environment variable MinIO belum diisi: {missing}")

    batch_id = _run_batch_id(context)
    bucket = os.getenv("MINIO_BUCKET", "raw-archive")
    client = Minio(
        os.environ["MINIO_ENDPOINT"],
        access_key=os.environ["MINIO_ACCESS_KEY"],
        secret_key=os.environ["MINIO_SECRET_KEY"],
        secure=os.getenv("MINIO_SECURE", "false").lower() == "true",
    )

    if not client.bucket_exists(bucket):
        client.make_bucket(bucket)

    date_partition = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    object_name = (
        f"craigslist_vehicles/ingestion_date={date_partition}/"
        f"batch_id={batch_id}/vehicles.csv"
    )
    client.fput_object(bucket, object_name, str(CSV_PATH))
    return f"s3-compatible://{bucket}/{object_name}"


def ingest_bronze(**context) -> dict:
    """
    Load CSV chunks into Bronze.

    The batch ID is deterministic per DAG run. Before loading, rows for that
    batch are deleted so a retry does not duplicate a partially loaded batch.
    """
    import pandas as pd
    from sqlalchemy import text

    hook = PostgresHook(postgres_conn_id=POSTGRES_CONN_ID)
    engine = hook.get_sqlalchemy_engine()
    batch_id = _run_batch_id(context)
    ingested_at = datetime.now(timezone.utc)
    chunk_size = int(os.getenv("VEHICLES_CHUNK_SIZE", "25000"))

    # Delete only this DAG run's batch, making task retries repeatable.
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM bronze.craigslist_vehicles WHERE batch_id = :batch_id"),
            {"batch_id": batch_id},
        )

    inserted = 0
    try:
        for chunk in pd.read_csv(
            CSV_PATH, dtype=str, chunksize=chunk_size, low_memory=False
        ):
            chunk["batch_id"] = batch_id
            chunk["source_file"] = CSV_PATH.name
            chunk["ingested_at"] = ingested_at
            chunk.to_sql(
                "craigslist_vehicles",
                engine,
                schema="bronze",
                if_exists="append",
                index=False,
                method="multi",
                chunksize=1000,
            )
            inserted += len(chunk)
    except Exception:
        # Remove incomplete batch rows; a retry can safely start from scratch.
        with engine.begin() as conn:
            conn.execute(
                text("DELETE FROM bronze.craigslist_vehicles WHERE batch_id = :batch_id"),
                {"batch_id": batch_id},
            )
        raise

    if inserted == 0:
        raise ValueError("Tidak ada baris yang berhasil dimuat ke Bronze.")

    return {"batch_id": batch_id, "inserted_rows": inserted}


def execute_sql_file(filename: str, **context) -> str:
    """Execute one SQL file using the configured PostgreSQL Airflow connection."""
    from sqlalchemy import text

    sql_path = SQL_DIR / filename
    if not sql_path.exists():
        raise FileNotFoundError(
            f"SQL file tidak ditemukan: {sql_path}. "
            "Pastikan folder sql tersedia di worker Airflow."
        )

    sql = sql_path.read_text(encoding="utf-8").strip()
    if not sql:
        raise ValueError(f"SQL file kosong: {sql_path}")

    hook = PostgresHook(postgres_conn_id=POSTGRES_CONN_ID)
    engine = hook.get_sqlalchemy_engine()
    with engine.begin() as conn:
        conn.execute(text(sql))

    return f"Executed {filename}"


def check_layer_counts(**context) -> dict:
    """Basic post-load checks for Bronze, Silver, and Gold."""
    from sqlalchemy import text

    hook = PostgresHook(postgres_conn_id=POSTGRES_CONN_ID)
    conn = hook.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM bronze.craigslist_vehicles")
            bronze_count = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM silver.vehicles_clean")
            silver_count = cur.fetchone()[0]
            cur.execute("SELECT COUNT(*) FROM gold.fact_vehicle_listings")
            gold_count = cur.fetchone()[0]

        if bronze_count == 0:
            raise ValueError("Bronze kosong setelah ingestion.")
        if silver_count == 0:
            raise ValueError("Silver kosong setelah transformasi.")
        if gold_count == 0:
            raise ValueError("Gold fact kosong setelah proses build.")

        return {
            "bronze_rows": bronze_count,
            "silver_rows": silver_count,
            "gold_fact_rows": gold_count,
        }
    finally:
        conn.close()


def notify_on_failure(context) -> None:
    """Log failure details and optionally send a Slack/webhook alert."""
    ti = context.get("task_instance")
    dag_id = ti.dag_id if ti else DAG_ID
    task_id = ti.task_id if ti else "unknown"
    run_id = context.get("run_id", "unknown")
    exc = context.get("exception")
    message = (
        f"[Airflow Alert] DAG `{dag_id}` task `{task_id}` failed "
        f"(run_id={run_id}): {exc}"
    )
    logging.getLogger("airflow.task").error(message)

    webhook_url = os.getenv("ALERT_WEBHOOK_URL", "").strip()
    if not webhook_url:
        return

    payload = json.dumps({"text": message}).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10):
            pass
    except Exception as notify_exc:
        logging.getLogger("airflow.task").warning(
            "Failed to send failure webhook alert: %s", notify_exc
        )


_alert_email = os.getenv("AIRFLOW_ALERT_EMAIL", "").strip()
_dag_schedule = os.getenv("VEHICLES_DAG_SCHEDULE", "").strip() or None

default_args = {
    "owner": "data-engineering",
    "depends_on_past": False,
    "retries": 2,
    "retry_delay": timedelta(minutes=5),
    "on_failure_callback": notify_on_failure,
    "email": [_alert_email] if _alert_email else [],
    "email_on_failure": bool(_alert_email),
    "email_on_retry": False,
}

with DAG(
    dag_id=DAG_ID,
    description="Craigslist Vehicles: Kaggle to PostgreSQL Medallion layers",
    default_args=default_args,
    start_date=datetime(2026, 1, 1),
    schedule="*/10 * * * *",  # Set VEHICLES_DAG_SCHEDULE=@daily after validating the first manual run.
    catchup=False,
    max_active_runs=1,
    tags=["medallion", "craigslist", "postgresql"],
) as dag:

    task_download = PythonOperator(
        task_id="download_dataset",
        python_callable=download_dataset,
    )

    task_validate = PythonOperator(
        task_id="validate_source",
        python_callable=validate_source,
    )

    task_archive = PythonOperator(
        task_id="archive_raw_to_minio_optional",
        python_callable=archive_to_minio,
    )

    task_bronze = PythonOperator(
        task_id="ingest_bronze",
        python_callable=ingest_bronze,
    )

    task_silver = PythonOperator(
        task_id="transform_silver",
        python_callable=execute_sql_file,
        op_kwargs={"filename": "04_transform_silver.sql"},
    )

    task_gold = PythonOperator(
        task_id="build_gold",
        python_callable=execute_sql_file,
        op_kwargs={"filename": "06_build_gold.sql"},
    )

    task_mart = PythonOperator(
        task_id="create_or_refresh_mart_views",
        python_callable=execute_sql_file,
        op_kwargs={"filename": "07_create_mart.sql"},
    )

    task_quality = PythonOperator(
        task_id="check_layer_counts",
        python_callable=check_layer_counts,
    )

    (
        task_download
        >> task_validate
        >> task_archive
        >> task_bronze
        >> task_silver
        >> task_gold
        >> task_mart
        >> task_quality
    )
