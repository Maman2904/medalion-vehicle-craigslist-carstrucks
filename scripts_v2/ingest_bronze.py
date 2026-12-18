from __future__ import annotations

import argparse
import io
import logging
import os
import tempfile
import zipfile
from pathlib import Path
from uuid import UUID, uuid4

import pandas as pd
import requests
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from datetime import datetime
try:
    from zoneinfo import ZoneInfo
except ImportError:
    import pytz
    ZoneInfo = pytz.timezone
    
from archive_to_minio import archive_to_minio

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except ImportError:
    pass

DEFAULT_DATASET = os.getenv(
    "KAGGLE_DATASET",
    "austinreese/craigslist-carstrucks-data",
)
DEFAULT_FILE_NAME = os.getenv("KAGGLE_FILE_NAME", "vehicles.csv")
DEFAULT_CHUNK_SIZE = int(os.getenv("VEHICLES_CHUNK_SIZE", "25000"))

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)


def create_postgres_engine():
    required = ("PGHOST", "PGDATABASE", "PGUSER", "PGPASSWORD")
    missing = [key for key in required if not os.getenv(key)]
    if missing:
        raise EnvironmentError(
            f"PostgreSQL environment variables belum diatur: {missing}"
        )

    url = URL.create(
        "postgresql+psycopg2",
        username=os.environ["PGUSER"],
        password=os.environ["PGPASSWORD"],
        host=os.environ["PGHOST"],
        port=int(os.getenv("PGPORT", "5432")),
        database=os.environ["PGDATABASE"],
    )
    return create_engine(url, pool_pre_ping=True)


def get_kaggle_auth() -> tuple[str, str]:
    username = os.getenv("KAGGLE_USERNAME")
    key = os.getenv("KAGGLE_KEY")
    if not username or not key:
        raise EnvironmentError(
            "KAGGLE_USERNAME dan KAGGLE_KEY belum diatur di environment/.env"
        )
    return username, key


def stream_kaggle_csv_to_temp(
    dataset: str,
    file_name: str,
    temp_dir: Path,
) -> Path:
    """
    Download dataset file langsung via Kaggle REST API dengan streaming
    ke folder temporary agar RAM container Airflow tetap ringan.
    """
    owner, slug = dataset.split("/", 1)
    url = f"https://www.kaggle.com/api/v1/datasets/download/{owner}/{slug}"
    auth = get_kaggle_auth()

    zip_path = temp_dir / "dataset.zip"
    logger.info("Streaming dari Kaggle API: %s", url)

    with requests.get(url, auth=auth, stream=True, timeout=60) as resp:
        resp.raise_for_status()
        with open(zip_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=1024 * 1024):  # 1 MB per chunk
                if chunk:
                    f.write(chunk)

    logger.info(
        "Download selesai (%.2f MB), mengekstrak %s...",
        zip_path.stat().st_size / (1024 * 1024),
        file_name,
    )

    with zipfile.ZipFile(zip_path, "r") as zf:
        matches = [name for name in zf.namelist() if Path(name).name == file_name]
        if not matches:
            raise FileNotFoundError(
                f"File {file_name} tidak ditemukan di dalam zip. Isi: {zf.namelist()}"
            )
        extracted_path = Path(zf.extract(matches[0], path=temp_dir))

    # Hapus file zip segera setelah ekstrak supaya hemat disk di container
    zip_path.unlink(missing_ok=True)

    logger.info(
        "File terekstrak: %s (%.2f MB)",
        extracted_path,
        extracted_path.stat().st_size / (1024 * 1024),
    )
    return extracted_path


def validate_input(path: Path) -> list[str]:
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"CSV tidak ditemukan: {path}")
    if path.stat().st_size == 0:
        raise ValueError(f"CSV kosong: {path}")

    columns = list(pd.read_csv(path, nrows=0).columns)
    required = {"id", "url", "posting_date"}
    missing = required - set(columns)

    if missing:
        raise ValueError(f"Kolom wajib tidak ditemukan: {sorted(missing)}")
    if len(columns) != len(set(columns)):
        raise ValueError("CSV memiliki nama kolom duplikat.")

    return columns


def ensure_staging_table(engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS bronze.craigslist_vehicles_staging"))
        conn.execute(text("""
            CREATE TABLE bronze.craigslist_vehicles_staging
            (LIKE bronze.craigslist_vehicles INCLUDING DEFAULTS)
        """))


def copy_chunk_to_staging(engine, chunk: pd.DataFrame) -> None:
    """Load satu chunk DataFrame ke staging table menggunakan PostgreSQL COPY."""
    buffer = io.StringIO()
    chunk.to_csv(buffer, index=False, header=False)
    buffer.seek(0)

    columns_sql = ", ".join(f'"{c}"' for c in chunk.columns)
    raw_conn = engine.raw_connection()
    try:
        with raw_conn.cursor() as cur:
            cur.copy_expert(
                f"COPY bronze.craigslist_vehicles_staging ({columns_sql}) FROM STDIN WITH CSV",
                buffer,
            )
        raw_conn.commit()
    except Exception:
        raw_conn.rollback()
        raise
    finally:
        raw_conn.close()


def ingest_bronze(
    dataset: str = DEFAULT_DATASET,
    file_name: str = DEFAULT_FILE_NAME,
    batch_id: str | None = None,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> dict:
    if chunk_size < 1:
        raise ValueError("chunk_size harus lebih besar dari 0.")

    batch_uuid = UUID(batch_id) if batch_id else uuid4()
    batch_value = str(batch_uuid)
    ingested_at = datetime.now(ZoneInfo("Asia/Jakarta"))
    source_label = f"kaggle://{dataset}/{file_name}"

    engine = create_postgres_engine()

    # TemporaryDirectory otomatis menghapus semua file di dalamnya saat blok selesai/error
    with tempfile.TemporaryDirectory(prefix="kaggle_ingest_") as tmp:
        temp_dir = Path(tmp)
        try:
            csv_path = stream_kaggle_csv_to_temp(dataset, file_name, temp_dir)
            source_columns = validate_input(csv_path)

            ensure_staging_table(engine)
            with engine.begin() as conn:
                conn.execute(text("TRUNCATE TABLE bronze.craigslist_vehicles_staging"))

            total_rows = 0
            for chunk_number, chunk in enumerate(
                pd.read_csv(
                    csv_path,
                    dtype=str,
                    chunksize=chunk_size,
                    low_memory=False,
                    encoding="utf-8",
                    encoding_errors="replace",
                    on_bad_lines="skip",
                ),
                start=1,
            ):
                if chunk.empty:
                    continue

                chunk["batch_id"] = batch_value
                chunk["source_file"] = source_label
                chunk["ingested_at"] = ingested_at.isoformat()

                copy_chunk_to_staging(engine, chunk)

                total_rows += len(chunk)
                logger.info(
                    "Chunk %d loaded: %d rows (total: %d)",
                    chunk_number,
                    len(chunk),
                    total_rows,
                )

            if total_rows == 0:
                raise ValueError("CSV tidak memiliki baris data.")

            with engine.begin() as conn:
                conn.execute(text("TRUNCATE TABLE bronze.craigslist_vehicles"))

                conn.execute(
                    text("""
                        INSERT INTO bronze.craigslist_vehicles
                        SELECT *
                        FROM bronze.craigslist_vehicles_staging
                        WHERE batch_id = :batch_id
                    """),
                    {"batch_id": batch_value},
                )
                published_rows = conn.execute(
                    text("""
                        SELECT COUNT(*)
                        FROM bronze.craigslist_vehicles
                        WHERE batch_id = :batch_id
                    """),
                    {"batch_id": batch_value},
                ).scalar_one()

                if published_rows != total_rows:
                    raise RuntimeError(
                        f"Row count mismatch: expected {total_rows}, published {published_rows}"
                    )

            with engine.begin() as conn:
                conn.execute(text("TRUNCATE TABLE bronze.craigslist_vehicles_staging"))

            archive_result = None
            if os.getenv("ENABLE_MINIO_ARCHIVE", "true").strip().lower() == "true":
                logger.info("Mengarsipkan file sumber ke MinIO untuk batch_id=%s...", batch_value)
                archive_result = archive_to_minio(
                    file_path=csv_path,
                    batch_id=batch_value,
                )

            result = {
                "status": "success",
                "batch_id": batch_value,
                "source_file": source_label,
                "source_column_count": len(source_columns),
                "inserted_rows": total_rows,
                "ingested_at": ingested_at.isoformat(),
                "minio_archive": archive_result,
            }
            logger.info("Bronze ingestion completed: %s", result)
            return result

        except Exception:
            logger.exception("Bronze ingestion failed.")
            raise
        finally:
            engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Stream Kaggle dataset via API token directly into PostgreSQL Bronze."
    )
    parser.add_argument("--dataset", default=DEFAULT_DATASET)
    parser.add_argument("--file-name", default=DEFAULT_FILE_NAME)
    parser.add_argument("--batch-id", default=None)
    parser.add_argument("--chunk-size", type=int, default=DEFAULT_CHUNK_SIZE)
    args = parser.parse_args()

    result = ingest_bronze(
        dataset=args.dataset,
        file_name=args.file_name,
        batch_id=args.batch_id,
        chunk_size=args.chunk_size,
    )

    print("\nBronze ingestion result")
    for key, value in result.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()