"""V4: run SQL 01, 02, 03, 05 and 08 before triggering manually."""
from __future__ import annotations

import json
import logging
import os
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from airflow import DAG
from airflow.operators.python import PythonOperator
from airflow.providers.postgres.hooks.postgres import PostgresHook


DAG_ID = "medallion_vehicles_v4"
DATASET = os.getenv(
    "KAGGLE_DATASET",
    "austinreese/craigslist-carstrucks-data",
)
SQL_DIR = Path(os.getenv("VEHICLES_SQL_DIR", "/opt/airflow/project/sql"))
POSTGRES_CONN_ID = os.getenv("VEHICLES_POSTGRES_CONN_ID", "vehicles_postgres")
USE_MINIO = os.getenv("USE_MINIO", "false").lower() == "true"

def ingest_bronze(**context):
    from scripts.snapshot_v3 import archive_snapshot, kaggle_stream, publish
    from contextlib import closing
    from functools import partial
    archive = None
    if USE_MINIO:
        from minio import Minio
        client = Minio(os.environ["MINIO_ENDPOINT"],
                       access_key=os.environ["MINIO_ACCESS_KEY"],
                       secret_key=os.environ["MINIO_SECRET_KEY"],
                       secure=os.getenv("MINIO_SECURE","false").lower()=="true")
        archive = partial(archive_snapshot, client, os.getenv("MINIO_BUCKET", "raw-archive"))
    hook = PostgresHook(postgres_conn_id=POSTGRES_CONN_ID)
    with kaggle_stream(DATASET) as stream, closing(hook.get_conn()) as db:
        result = publish(db, stream, DATASET, archive=archive)
    logging.info("Bronze result: %s", result)
    return result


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


def validate_quality(**context):
    from contextlib import closing
    from scripts.quality import validate
    hook = PostgresHook(postgres_conn_id=POSTGRES_CONN_ID)
    with closing(hook.get_conn()) as db, db.cursor() as cur:
        result = validate(cur)
        logging.info("V4 checks: %s", result)
        return result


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
    schedule=None,
    catchup=False,
    max_active_runs=1,
    tags=["medallion", "craigslist", "postgresql"],
) as dag:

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
        task_id="validate_quality",
        python_callable=validate_quality,
    )

    (
        task_bronze
        >> task_silver
        >> task_gold
        >> task_quality
        >> task_mart
    )
