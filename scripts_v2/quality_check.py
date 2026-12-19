from __future__ import annotations

import logging
import os
from datetime import datetime
from pathlib import Path
try:
    from zoneinfo import ZoneInfo
except ImportError:
    import pytz
    ZoneInfo = pytz.timezone

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except ImportError:
    pass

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


def run_quality_checks() -> dict:
    """
    Menjalankan validasi kualitas data di layer Gold (Star Schema).
    Akan me-raise RuntimeError jika ada check yang gagal.
    """
    engine = create_postgres_engine()
    checked_at = datetime.now(ZoneInfo("Asia/Jakarta"))

    checks = {
        "fact_listing_not_empty": """
            SELECT COUNT(*) FROM gold.fact_listing;
        """,
        "dim_vehicle_not_empty": """
            SELECT COUNT(*) FROM gold.dim_vehicle;
        """,
        "dim_location_not_empty": """
            SELECT COUNT(*) FROM gold.dim_location;
        """,
        "dim_date_not_empty": """
            SELECT COUNT(*) FROM gold.dim_date;
        """,
        "no_null_keys_in_fact": """
            SELECT COUNT(*) FROM gold.fact_listing
            WHERE listing_id IS NULL
               OR vehicle_key IS NULL
               OR location_key IS NULL
               OR date_key IS NULL
               OR price IS NULL
               OR model_year IS NULL;
        """,
        "no_invalid_price_in_fact": """
            SELECT COUNT(*) FROM gold.fact_listing
            WHERE price <= 0 OR price >= 1000000;
        """,
        "no_negative_odometer_in_fact": """
            SELECT COUNT(*) FROM gold.fact_listing
            WHERE odometer < 0 OR odometer >= 1000000;
        """,
        "no_duplicate_listing_id": """
            SELECT COUNT(*) FROM (
                SELECT listing_id
                FROM gold.fact_listing
                GROUP BY listing_id
                HAVING COUNT(*) > 1
            ) dup;
        """,
    }

    # Ekspektasi: tabel not_empty harus > 0, check lainnya harus == 0
    results = {}
    failed = []

    try:
        logger.info("Memulai Data Quality Check pada schema gold...")
        with engine.connect() as conn:
            for name, sql in checks.items():
                val = int(conn.execute(text(sql)).scalar_one())
                results[name] = val

                if name.endswith("_not_empty"):
                    if val <= 0:
                        failed.append(f"{name}: expected > 0, got {val}")
                else:
                    if val != 0:
                        failed.append(f"{name}: expected 0, got {val}")

        if failed:
            error_msg = "Data Quality Check GAGAL: " + " | ".join(failed)
            logger.error(error_msg)
            raise RuntimeError(error_msg)

        summary = {
            "status": "passed",
            "checks": results,
            "checked_at": checked_at.isoformat(),
        }
        logger.info("Semua Data Quality Check LULUS: %s", summary)
        return summary

    finally:
        engine.dispose()


def main() -> None:
    result = run_quality_checks()
    print("\nData Quality Check result")
    print(f"status: {result['status']}")
    print(f"checked_at: {result['checked_at']}")
    for k, v in result["checks"].items():
        print(f"  - {k}: {v}")


if __name__ == "__main__":
    main()