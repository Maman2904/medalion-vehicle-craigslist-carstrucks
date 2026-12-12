"""
Load the raw Craigslist Vehicles CSV into PostgreSQL Bronze.

- Reads the CSV in chunks to limit memory usage.
- Keeps source values as TEXT/string; business cleaning belongs in Silver.
- Adds batch_id, source_file, and ingested_at metadata.
- Loads into a staging table, then atomically publishes the batch to Bronze.
- Reusing the same batch UUID replaces that batch, making retries repeatable.

Required environment variables:
    PGHOST, PGDATABASE, PGUSER, PGPASSWORD
Optional:
    PGPORT=5432
    VEHICLES_CSV_PATH=data/vehicles.csv
    VEHICLES_CHUNK_SIZE=25000

Required DDL:
    sql/01_create_schemas.sql
    sql/02_create_bronze.sql

Usage:
    python scripts/ingest_bronze.py --file data/vehicles.csv
    python scripts/ingest_bronze.py --file data/vehicles.csv --batch-id <UUID>

The staging table is shared. Run only one Bronze ingestion task at a time.
"""

from __future__ import annotations

import argparse
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

# Load .env when python-dotenv is installed; container/shell env vars take precedence.
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except ImportError:
    pass

DEFAULT_CSV_PATH = os.getenv("VEHICLES_CSV_PATH", "data/vehicles.csv")
DEFAULT_CHUNK_SIZE = int(os.getenv("VEHICLES_CHUNK_SIZE", "25000"))

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)


def create_postgres_engine():
    """Build a SQLAlchemy engine without exposing credentials in source code."""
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


def validate_input(path: Path) -> list[str]:
    """Check the file and required source headers before connecting to the DB."""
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
    """Create a fresh transient staging table matching the Bronze table structure."""
    with engine.begin() as conn:
        conn.execute(text(
            "DROP TABLE IF EXISTS bronze.craigslist_vehicles_staging"
        ))
        conn.execute(text("""
            CREATE TABLE bronze.craigslist_vehicles_staging
            (LIKE bronze.craigslist_vehicles INCLUDING DEFAULTS)
        """))


def ingest_bronze(
    csv_path: str | Path = DEFAULT_CSV_PATH,
    batch_id: str | None = None,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> dict:
    """Ingest one CSV batch into Bronze and return a load summary."""
    path = Path(csv_path).expanduser()

    if chunk_size < 1:
        raise ValueError("chunk_size harus lebih besar dari 0.")

    source_columns = validate_input(path)
    batch_uuid = UUID(batch_id) if batch_id else uuid4()
    batch_value = str(batch_uuid)
    ingested_at = datetime.now(timezone.utc)

    engine = create_postgres_engine()

    try:
        ensure_staging_table(engine)

        # This simple shared staging-table design requires one active load at a time.
        with engine.begin() as conn:
            conn.execute(text(
                "TRUNCATE TABLE bronze.craigslist_vehicles_staging"
            ))

        total_rows = 0

        for chunk_number, chunk in enumerate(
            pd.read_csv(
                path,
                dtype=str,
                chunksize=chunk_size,
                low_memory=False,
                on_bad_lines="error",
            ),
            start=1,
        ):
            # Metadata only: raw source values are not cleaned or transformed here.
            chunk["batch_id"] = batch_value
            chunk["source_file"] = path.name
            chunk["ingested_at"] = ingested_at

            chunk.to_sql(
                "craigslist_vehicles_staging",
                con=engine,
                schema="bronze",
                if_exists="append",
                index=False,
                method="multi",
                chunksize=1000,
            )

            total_rows += len(chunk)
            logger.info(
                "Chunk %d loaded: %d rows (total: %d)",
                chunk_number,
                len(chunk),
                total_rows,
            )

        if total_rows == 0:
            raise ValueError("CSV tidak memiliki baris data.")

        # Publish atomically. If this transaction fails, the previous target batch
        # remains unchanged.
        with engine.begin() as conn:
            conn.execute(
                text("""
                    DELETE FROM bronze.craigslist_vehicles
                    WHERE batch_id = :batch_id
                """),
                {"batch_id": batch_value},
            )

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
                    f"Row count mismatch: expected {total_rows}, "
                    f"published {published_rows}"
                )

        # Clear staging only after successful publish.
        with engine.begin() as conn:
            conn.execute(text(
                "TRUNCATE TABLE bronze.craigslist_vehicles_staging"
            ))

        result = {
            "status": "success",
            "batch_id": batch_value,
            "source_file": path.name,
            "source_column_count": len(source_columns),
            "inserted_rows": total_rows,
            "ingested_at": ingested_at.isoformat(),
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
        description="Ingest vehicles.csv into PostgreSQL Bronze."
    )
    parser.add_argument(
        "--file",
        default=DEFAULT_CSV_PATH,
        help=f"Input CSV path (default: {DEFAULT_CSV_PATH})",
    )
    parser.add_argument(
        "--batch-id",
        default=None,
        help="Optional UUID batch ID. Reuse it when retrying the same batch.",
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=DEFAULT_CHUNK_SIZE,
        help=f"Rows per chunk (default: {DEFAULT_CHUNK_SIZE})",
    )
    args = parser.parse_args()

    result = ingest_bronze(
        csv_path=args.file,
        batch_id=args.batch_id,
        chunk_size=args.chunk_size,
    )

    print("\nBronze ingestion result")
    for key, value in result.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
