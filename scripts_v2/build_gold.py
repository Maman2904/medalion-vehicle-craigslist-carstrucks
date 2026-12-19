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


def build_gold() -> dict:
    """
    Membangun Star Schema di schema `gold` dari `silver.vehicles_clean`
    hanya menggunakan baris yang lolos validasi kualitas & bukan duplikat VIN.
    """
    engine = create_postgres_engine()
    started_at = datetime.now(ZoneInfo("Asia/Jakarta"))

    ddl_sql = """
    CREATE SCHEMA IF NOT EXISTS gold;

    CREATE TABLE IF NOT EXISTS gold.dim_vehicle (
        vehicle_key BIGSERIAL PRIMARY KEY,
        manufacturer TEXT NOT NULL,
        model TEXT NOT NULL,
        fuel TEXT NOT NULL,
        transmission TEXT NOT NULL,
        drive TEXT NOT NULL,
        vehicle_type TEXT NOT NULL,
        paint_color TEXT NOT NULL,
        cylinders TEXT NOT NULL,
        UNIQUE (manufacturer, model, fuel, transmission, drive, vehicle_type, paint_color, cylinders)
    );

    CREATE TABLE IF NOT EXISTS gold.dim_location (
        location_key BIGSERIAL PRIMARY KEY,
        state TEXT NOT NULL,
        region TEXT NOT NULL,
        latitude NUMERIC(10, 6),
        longitude NUMERIC(10, 6),
        UNIQUE (state, region)
    );

    CREATE TABLE IF NOT EXISTS gold.dim_date (
        date_key INTEGER PRIMARY KEY,
        full_date DATE NOT NULL UNIQUE,
        year INTEGER NOT NULL,
        month INTEGER NOT NULL,
        day INTEGER NOT NULL,
        day_name TEXT NOT NULL,
        is_weekend BOOLEAN NOT NULL
    );

    CREATE TABLE IF NOT EXISTS gold.fact_listing (
        listing_id BIGINT PRIMARY KEY,
        vehicle_key BIGINT NOT NULL REFERENCES gold.dim_vehicle(vehicle_key),
        location_key BIGINT NOT NULL REFERENCES gold.dim_location(location_key),
        date_key INTEGER NOT NULL REFERENCES gold.dim_date(date_key),
        vin TEXT,
        model_year INTEGER NOT NULL,
        price NUMERIC(14, 2) NOT NULL,
        odometer NUMERIC(14, 2) NOT NULL,
        condition TEXT,
        title_status TEXT,
        posting_date TIMESTAMPTZ NOT NULL,
        loaded_at TIMESTAMPTZ NOT NULL
    );
    """

    # Full refresh dalam 1 transaksi atomik
    populate_sql = """
    TRUNCATE TABLE
        gold.fact_listing,
        gold.dim_vehicle,
        gold.dim_location,
        gold.dim_date
    RESTART IDENTITY;

    -- 1. Populate dim_vehicle
    INSERT INTO gold.dim_vehicle (
        manufacturer, model, fuel, transmission, drive, vehicle_type, paint_color, cylinders
    )
    SELECT DISTINCT
        COALESCE(manufacturer, 'unknown'),
        COALESCE(model, 'unknown'),
        COALESCE(fuel, 'unknown'),
        COALESCE(transmission, 'unknown'),
        COALESCE(drive, 'unknown'),
        COALESCE(vehicle_type, 'unknown'),
        COALESCE(paint_color, 'unknown'),
        COALESCE(cylinders, 'unknown')
    FROM silver.vehicles_clean
    WHERE is_valid_price = TRUE
      AND is_valid_year = TRUE
      AND is_valid_odometer = TRUE
      AND is_duplicate_vin = FALSE;

    -- 2. Populate dim_location
    INSERT INTO gold.dim_location (state, region, latitude, longitude)
    SELECT
        COALESCE(state, 'UNKNOWN'),
        COALESCE(region, 'unknown'),
        AVG(latitude)::NUMERIC(10, 6),
        AVG(longitude)::NUMERIC(10, 6)
    FROM silver.vehicles_clean
    WHERE is_valid_price = TRUE
      AND is_valid_year = TRUE
      AND is_valid_odometer = TRUE
      AND is_duplicate_vin = FALSE
    GROUP BY COALESCE(state, 'UNKNOWN'), COALESCE(region, 'unknown');

    -- 3. Populate dim_date
    INSERT INTO gold.dim_date (
        date_key, full_date, year, month, day, day_name, is_weekend
    )
    SELECT DISTINCT
        TO_CHAR(posting_date::DATE, 'YYYYMMDD')::INTEGER AS date_key,
        posting_date::DATE AS full_date,
        EXTRACT(YEAR FROM posting_date)::INTEGER AS year,
        EXTRACT(MONTH FROM posting_date)::INTEGER AS month,
        EXTRACT(DAY FROM posting_date)::INTEGER AS day,
        TRIM(TO_CHAR(posting_date, 'Day')) AS day_name,
        EXTRACT(ISODOW FROM posting_date) IN (6, 7) AS is_weekend
    FROM silver.vehicles_clean
    WHERE is_valid_price = TRUE
      AND is_valid_year = TRUE
      AND is_valid_odometer = TRUE
      AND is_duplicate_vin = FALSE;

    -- 4. Populate fact_listing
    INSERT INTO gold.fact_listing (
        listing_id, vehicle_key, location_key, date_key,
        vin, model_year, price, odometer, condition, title_status,
        posting_date, loaded_at
    )
    SELECT
        s.id,
        dv.vehicle_key,
        dl.location_key,
        TO_CHAR(s.posting_date::DATE, 'YYYYMMDD')::INTEGER AS date_key,
        s.vin,
        s.year AS model_year,
        s.price,
        s.odometer,
        COALESCE(s.condition, 'unknown'),
        COALESCE(s.title_status, 'unknown'),
        s.posting_date,
        :loaded_at
    FROM silver.vehicles_clean s
    JOIN gold.dim_vehicle dv
      ON dv.manufacturer = COALESCE(s.manufacturer, 'unknown')
     AND dv.model = COALESCE(s.model, 'unknown')
     AND dv.fuel = COALESCE(s.fuel, 'unknown')
     AND dv.transmission = COALESCE(s.transmission, 'unknown')
     AND dv.drive = COALESCE(s.drive, 'unknown')
     AND dv.vehicle_type = COALESCE(s.vehicle_type, 'unknown')
     AND dv.paint_color = COALESCE(s.paint_color, 'unknown')
     AND dv.cylinders = COALESCE(s.cylinders, 'unknown')
    JOIN gold.dim_location dl
      ON dl.state = COALESCE(s.state, 'UNKNOWN')
     AND dl.region = COALESCE(s.region, 'unknown')
    WHERE s.is_valid_price = TRUE
      AND s.is_valid_year = TRUE
      AND s.is_valid_odometer = TRUE
      AND s.is_duplicate_vin = FALSE;
    """

    stats_sql = """
    SELECT
        (SELECT COUNT(*) FROM gold.dim_vehicle) AS dim_vehicle_rows,
        (SELECT COUNT(*) FROM gold.dim_location) AS dim_location_rows,
        (SELECT COUNT(*) FROM gold.dim_date) AS dim_date_rows,
        (SELECT COUNT(*) FROM gold.fact_listing) AS fact_listing_rows;
    """

    try:
        logger.info("Memulai build Gold Layer (Star Schema)...")
        with engine.begin() as conn:
            conn.execute(text(ddl_sql))
            conn.execute(text(populate_sql), {"loaded_at": started_at})
            stats = conn.execute(text(stats_sql)).mappings().one()

        result = {
            "status": "success",
            "dim_vehicle_rows": int(stats["dim_vehicle_rows"]),
            "dim_location_rows": int(stats["dim_location_rows"]),
            "dim_date_rows": int(stats["dim_date_rows"]),
            "fact_listing_rows": int(stats["fact_listing_rows"]),
            "executed_at": started_at.isoformat(),
        }
        logger.info("Build Gold Layer selesai: %s", result)
        return result

    except Exception:
        logger.exception("Build Gold Layer gagal.")
        raise
    finally:
        engine.dispose()


def main() -> None:
    result = build_gold()
    print("\nGold Layer result")
    for key, value in result.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()