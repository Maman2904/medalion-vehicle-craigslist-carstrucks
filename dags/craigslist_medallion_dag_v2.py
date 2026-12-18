from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

from airflow import DAG
from airflow.operators.python import PythonOperator

# Tambahkan folder scripts ke sys.path agar bisa di-import oleh Airflow worker
SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts_v2"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from ingest_bronze import ingest_bronze
from transform_silver import transform_silver
from build_gold import build_gold
from quality_check import run_quality_checks

default_args = {
    "owner": "Kelompok 4 DE",
    "depends_on_past": False,
    "retries": 3,
    "retry_delay": timedelta(minutes=2),
}

with DAG(
    dag_id="craigslist_medallion_pipeline",
    default_args=default_args,
    description="ETL Pipeline Pasar Mobil Bekas Craigslist (Bronze -> Silver -> Gold -> DQC)",
    start_date=datetime(2026, 12, 1),
    # schedule_interval=None,  # Ubah ke '@daily' atau '@weekly' jika mau terjadwal otomatis
    schedule="*/15 * * * *",
    catchup=False,
    max_active_runs=1,
    tags=["medallion", "craigslist", "final_project"],
) as dag:

    task_ingest_bronze = PythonOperator(
        task_id="ingest_bronze",
        python_callable=ingest_bronze,
    )

    task_transform_silver = PythonOperator(
        task_id="transform_silver",
        python_callable=transform_silver,
    )

    task_build_gold = PythonOperator(
        task_id="build_gold",
        python_callable=build_gold,
    )

    task_quality_check = PythonOperator(
        task_id="quality_check",
        python_callable=run_quality_checks,
    )

    task_ingest_bronze >> task_transform_silver >> task_build_gold >> task_quality_check