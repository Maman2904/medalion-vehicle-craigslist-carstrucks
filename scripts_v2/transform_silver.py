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


def transform_silver() -> dict:
    """
    Full refresh transformasi Bronze -> Silver langsung di dalam PostgreSQL
    menggunakan TRUNCATE + INSERT atomik agar hemat RAM dan sinkron 1:1 dengan Bronze.
    """
    engine = create_postgres_engine()
    started_at = datetime.now(ZoneInfo("Asia/Jakarta"))

    # Pastikan kolom is_duplicate_vin tersedia (aman jika sudah ada)
    ddl_ensure_col = """
    ALTER TABLE silver.vehicles_clean
    ADD COLUMN IF NOT EXISTS is_duplicate_vin BOOLEAN DEFAULT FALSE;
    """

    transform_sql = """
    WITH bronze_source AS (
        SELECT
            NULLIF(BTRIM(id), '') AS id_text,
            NULLIF(BTRIM(url), '') AS url,
            NULLIF(BTRIM(region), '') AS region,
            NULLIF(BTRIM(price), '') AS price_text,
            NULLIF(BTRIM(year), '') AS year_text,
            NULLIF(BTRIM(manufacturer), '') AS manufacturer,
            NULLIF(BTRIM(make), '') AS make,
            NULLIF(BTRIM(model), '') AS model,
            NULLIF(BTRIM(condition), '') AS condition,
            NULLIF(BTRIM(cylinders), '') AS cylinders,
            NULLIF(BTRIM(fuel), '') AS fuel,
            NULLIF(BTRIM(odometer), '') AS odometer_text,
            NULLIF(BTRIM(title_status), '') AS title_status,
            NULLIF(BTRIM(transmission), '') AS transmission,
            NULLIF(BTRIM("VIN"), '') AS vin,
            NULLIF(BTRIM(drive), '') AS drive,
            NULLIF(BTRIM(size), '') AS vehicle_size,
            NULLIF(BTRIM(type), '') AS vehicle_type,
            NULLIF(BTRIM(paint_color), '') AS paint_color,
            NULLIF(BTRIM(image_url), '') AS image_url,
            NULLIF(BTRIM(description), '') AS description,
            NULLIF(BTRIM(state), '') AS state,
            NULLIF(BTRIM(lat), '') AS latitude_text,
            NULLIF(BTRIM("long"), '') AS longitude_text,
            NULLIF(BTRIM(posting_date), '') AS posting_date_text,
            NULLIF(BTRIM(removed_date), '') AS removed_date_text,
            batch_id,
            ingested_at
        FROM bronze.craigslist_vehicles
    ),
    eligible_rows AS (
        SELECT *
        FROM bronze_source
        WHERE id_text ~ '^[0-9]+$'
          AND url IS NOT NULL
          AND posting_date_text IS NOT NULL
          AND posting_date_text ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}([T ][0-9]{2}:[0-9]{2}(:[0-9]{2})?)?'
    ),
    parsed_values AS (
        SELECT
            id_text::BIGINT AS id,
            url,
            region,
            CASE
                WHEN price_text ~ '^[0-9]+([.][0-9]+)?$'
                     AND ROUND(price_text::NUMERIC, 2) < 1000000000000
                THEN price_text::NUMERIC(14, 2)
                ELSE NULL
            END AS price,
            CASE
                WHEN year_text ~ '^[0-9]{4}$'
                THEN year_text::INTEGER
                ELSE NULL
            END AS year,
            LOWER(manufacturer) AS manufacturer,
            LOWER(make) AS make,
            model,
            LOWER(condition) AS condition,
            cylinders,
            LOWER(fuel) AS fuel,
            CASE
                WHEN odometer_text ~ '^[0-9]+([.][0-9]+)?$'
                     AND ROUND(odometer_text::NUMERIC, 2) < 1000000000000
                THEN odometer_text::NUMERIC(14, 2)
                ELSE NULL
            END AS odometer,
            LOWER(title_status) AS title_status,
            LOWER(transmission) AS transmission,
            UPPER(vin) AS vin,
            LOWER(drive) AS drive,
            LOWER(vehicle_size) AS vehicle_size,
            LOWER(vehicle_type) AS vehicle_type,
            LOWER(paint_color) AS paint_color,
            image_url,
            description,
            UPPER(state) AS state,
            CASE
                WHEN latitude_text ~ '^-?[0-9]+([.][0-9]+)?$'
                     AND latitude_text::NUMERIC BETWEEN -90 AND 90
                THEN latitude_text::NUMERIC(10, 6)
                ELSE NULL
            END AS latitude,
            CASE
                WHEN longitude_text ~ '^-?[0-9]+([.][0-9]+)?$'
                     AND longitude_text::NUMERIC BETWEEN -180 AND 180
                THEN longitude_text::NUMERIC(10, 6)
                ELSE NULL
            END AS longitude,
            posting_date_text::TIMESTAMPTZ AS posting_date,
            CASE
                WHEN removed_date_text IS NOT NULL
                     AND removed_date_text ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}([T ][0-9]{2}:[0-9]{2}(:[0-9]{2})?)?'
                THEN removed_date_text::TIMESTAMPTZ
                ELSE NULL
            END AS removed_date,
            batch_id AS source_batch_id,
            ingested_at
        FROM eligible_rows
    ),
    deduplicated AS (
        SELECT
            *,
            ROW_NUMBER() OVER (
                PARTITION BY id
                ORDER BY
                    posting_date DESC NULLS LAST,
                    ingested_at DESC NULLS LAST,
                    source_batch_id DESC
            ) AS row_num
        FROM parsed_values
    ),
    vin_flagged AS (
        SELECT
            *,
            CASE
                WHEN vin IS NOT NULL
                     AND ROW_NUMBER() OVER (
                         PARTITION BY vin
                         ORDER BY
                             posting_date DESC NULLS LAST,
                             ingested_at DESC NULLS LAST,
                             id DESC
                     ) > 1
                THEN TRUE
                ELSE FALSE
            END AS is_duplicate_vin
        FROM deduplicated
        WHERE row_num = 1
    )
    INSERT INTO silver.vehicles_clean (
        id, url, region, price, year, manufacturer, make, model,
        condition, cylinders, fuel, odometer, title_status, transmission,
        vin, drive, vehicle_size, vehicle_type, paint_color, image_url,
        description, state, latitude, longitude, posting_date, removed_date,
        is_valid_price, is_valid_year, is_valid_odometer, is_duplicate_vin,
        source_batch_id, ingested_at, updated_at
    )
    SELECT
        id, url, region, price,
        CASE
            WHEN year BETWEEN 1886 AND EXTRACT(YEAR FROM CURRENT_DATE)::INTEGER + 1
            THEN year
            ELSE NULL
        END AS year,
        manufacturer, make, model, condition, cylinders, fuel, odometer,
        title_status, transmission, vin, drive, vehicle_size, vehicle_type,
        paint_color, image_url, description, state, latitude, longitude,
        posting_date, removed_date,
        COALESCE(price > 0 AND price < 1000000, FALSE) AS is_valid_price,
        COALESCE(year BETWEEN 1886 AND EXTRACT(YEAR FROM CURRENT_DATE)::INTEGER + 1, FALSE) AS is_valid_year,
        COALESCE(odometer >= 0 AND odometer < 1000000, FALSE) AS is_valid_odometer,
        is_duplicate_vin,
        source_batch_id,
        ingested_at,
        :updated_at AS updated_at
    FROM vin_flagged;
    """

    stats_sql = """
    SELECT
        (SELECT COUNT(*) FROM bronze.craigslist_vehicles) AS bronze_rows,
        COUNT(*) AS silver_rows,
        COUNT(*) FILTER (WHERE is_valid_price) AS valid_price_rows,
        COUNT(*) FILTER (WHERE is_valid_year) AS valid_year_rows,
        COUNT(*) FILTER (WHERE is_valid_odometer) AS valid_odometer_rows,
        COUNT(*) FILTER (WHERE is_duplicate_vin) AS duplicate_vin_rows
    FROM silver.vehicles_clean;
    """

    try:
        logger.info("Memulai full refresh transformasi Bronze -> Silver...")
        with engine.begin() as conn:
            conn.execute(text(ddl_ensure_col))
            conn.execute(text("TRUNCATE TABLE silver.vehicles_clean"))
            conn.execute(text(transform_sql), {"updated_at": started_at})
            stats = conn.execute(text(stats_sql)).mappings().one()

        result = {
            "status": "success",
            "bronze_rows": int(stats["bronze_rows"]),
            "silver_rows": int(stats["silver_rows"]),
            "valid_price_rows": int(stats["valid_price_rows"]),
            "valid_year_rows": int(stats["valid_year_rows"]),
            "valid_odometer_rows": int(stats["valid_odometer_rows"]),
            "duplicate_vin_rows": int(stats["duplicate_vin_rows"]),
            "executed_at": started_at.isoformat(),
        }
        logger.info("Transformasi Silver selesai: %s", result)
        return result

    except Exception:
        logger.exception("Transformasi Silver gagal.")
        raise
    finally:
        engine.dispose()


def main() -> None:
    result = transform_silver()
    print("\nSilver transformation result")
    for key, value in result.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()