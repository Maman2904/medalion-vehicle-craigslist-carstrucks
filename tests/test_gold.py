"""Tests for the Silver-to-Gold dimensional model.

Run static tests:
    pytest -v tests/test_gold.py

Run PostgreSQL integration tests against a dedicated test database:
    TEST_DATABASE_URL="postgresql://user:password@localhost:5432/test_db" \
        pytest -v tests/test_gold.py

WARNING:
    The integration fixture drops and recreates the gold and silver schemas.
    TEST_DATABASE_URL must point to a disposable test database, never a
    production or project database containing data you want to keep.
"""

import os
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SQL_DIR = PROJECT_ROOT / "sql"

CREATE_SILVER_SQL = SQL_DIR / "03_create_silver.sql"
CREATE_GOLD_SQL = SQL_DIR / "05_create_gold.sql"
BUILD_GOLD_SQL = SQL_DIR / "06_build_gold.sql"

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")


# ---------------------------------------------------------------------
# Static tests: these do not need PostgreSQL.
# ---------------------------------------------------------------------
def test_gold_sql_files_exist_and_are_not_empty():
    for sql_file in (CREATE_GOLD_SQL, BUILD_GOLD_SQL):
        assert sql_file.exists(), f"Missing SQL file: {sql_file.name}"
        assert sql_file.stat().st_size > 0


def test_gold_ddl_creates_expected_tables():
    sql = CREATE_GOLD_SQL.read_text(encoding="utf-8").lower()

    assert "create table if not exists gold.dim_vehicle" in sql
    assert "create table if not exists gold.dim_location" in sql
    assert "create table if not exists gold.fact_vehicle_listings" in sql
    assert "vehicle_natural_key text not null unique" in sql
    assert "location_natural_key text not null unique" in sql
    assert "listing_id          bigint primary key" in sql


def test_gold_build_uses_silver_as_source():
    sql = BUILD_GOLD_SQL.read_text(encoding="utf-8").lower()

    assert "from silver.vehicles_clean as s" in sql
    assert "insert into gold.dim_vehicle" in sql
    assert "insert into gold.dim_location" in sql
    assert "insert into gold.fact_vehicle_listings" in sql


def test_gold_build_is_idempotent():
    sql = BUILD_GOLD_SQL.read_text(encoding="utf-8").lower()

    assert "on conflict (vehicle_natural_key) do nothing" in sql
    assert "on conflict (location_natural_key) do nothing" in sql
    assert "on conflict (listing_id) do update" in sql


def test_gold_build_derives_clean_listing_from_all_quality_flags():
    sql = BUILD_GOLD_SQL.read_text(encoding="utf-8").lower()

    assert "s.is_valid_price" in sql
    assert "s.is_valid_year" in sql
    assert "s.is_valid_odometer" in sql
    assert (
        "s.is_valid_price\n        and s.is_valid_year\n"
        "        and s.is_valid_odometer"
    ) in sql


# ---------------------------------------------------------------------
# PostgreSQL integration tests.
# ---------------------------------------------------------------------
@pytest.fixture()
def gold_test_db():
    if not TEST_DATABASE_URL:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests.")

    psycopg2 = pytest.importorskip("psycopg2")
    connection = psycopg2.connect(TEST_DATABASE_URL)
    connection.autocommit = True

    try:
        with connection.cursor() as cursor:
            # Destructive cleanup: only use a dedicated disposable test DB.
            cursor.execute("DROP SCHEMA IF EXISTS gold CASCADE")
            cursor.execute("DROP SCHEMA IF EXISTS silver CASCADE")
            cursor.execute("CREATE SCHEMA silver")
            cursor.execute("CREATE SCHEMA gold")

            cursor.execute(CREATE_SILVER_SQL.read_text(encoding="utf-8"))
            cursor.execute(CREATE_GOLD_SQL.read_text(encoding="utf-8"))

        yield connection
    finally:
        with connection.cursor() as cursor:
            cursor.execute("DROP SCHEMA IF EXISTS gold CASCADE")
            cursor.execute("DROP SCHEMA IF EXISTS silver CASCADE")
        connection.close()


def insert_silver_listing(
    connection,
    *,
    listing_id,
    manufacturer="toyota",
    make="camry",
    model="se",
    year=2020,
    region="central",
    state="CA",
    latitude=30.2672,
    longitude=-97.7431,
    price=15000,
    odometer=50000,
    is_valid_price=True,
    is_valid_year=True,
    is_valid_odometer=True,
):
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO silver.vehicles_clean (
                id, url, region, price, year, manufacturer, make, model,
                condition, cylinders, fuel, odometer, title_status,
                transmission, vin, drive, vehicle_size, vehicle_type,
                paint_color, state, latitude, longitude, posting_date,
                is_valid_price, is_valid_year, is_valid_odometer,
                source_batch_id, ingested_at
            )
            VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s,
                'good', '4 cylinders', 'gas', %s, 'clean',
                'automatic', 'TESTVIN123', 'fwd', 'mid-size', 'sedan',
                'white', %s, %s, %s, TIMESTAMPTZ '2026-01-01 10:00:00+00',
                %s, %s, %s,
                '11111111-1111-1111-1111-111111111111',
                TIMESTAMPTZ '2026-01-02 10:00:00+00'
            )
            """,
            (
                listing_id,
                f"https://example.com/listing/{listing_id}",
                region,
                price,
                year,
                manufacturer,
                make,
                model,
                odometer,
                state,
                latitude,
                longitude,
                is_valid_price,
                is_valid_year,
                is_valid_odometer,
            ),
        )


def run_gold_build(connection):
    with connection.cursor() as cursor:
        cursor.execute(BUILD_GOLD_SQL.read_text(encoding="utf-8"))


def fetch_one(connection, query, params=None):
    with connection.cursor() as cursor:
        cursor.execute(query, params)
        return cursor.fetchone()


def test_gold_builds_dimensions_and_fact(gold_test_db):
    insert_silver_listing(gold_test_db, listing_id=2001)
    run_gold_build(gold_test_db)

    vehicle_count = fetch_one(
        gold_test_db, "SELECT COUNT(*) FROM gold.dim_vehicle"
    )[0]
    location_count = fetch_one(
        gold_test_db, "SELECT COUNT(*) FROM gold.dim_location"
    )[0]
    fact = fetch_one(
        gold_test_db,
        """
        SELECT listing_id, vehicle_key, location_key, price,
               is_clean_listing
        FROM gold.fact_vehicle_listings
        WHERE listing_id = 2001
        """,
    )

    assert vehicle_count == 1
    assert location_count == 1
    assert fact is not None
    assert fact[0] == 2001
    assert fact[1] is not None
    assert fact[2] is not None
    assert float(fact[3]) == 15000
    assert fact[4] is True


def test_gold_reuses_dimension_rows_for_same_attributes(gold_test_db):
    insert_silver_listing(gold_test_db, listing_id=2002)
    insert_silver_listing(gold_test_db, listing_id=2003)
    run_gold_build(gold_test_db)

    counts = fetch_one(
        gold_test_db,
        """
        SELECT
            (SELECT COUNT(*) FROM gold.dim_vehicle),
            (SELECT COUNT(*) FROM gold.dim_location),
            (SELECT COUNT(*) FROM gold.fact_vehicle_listings)
        """,
    )

    assert counts == (1, 1, 2)


def test_gold_marks_listing_not_clean_if_any_quality_flag_is_false(
    gold_test_db,
):
    insert_silver_listing(
        gold_test_db,
        listing_id=2004,
        is_valid_price=True,
        is_valid_year=False,
        is_valid_odometer=True,
    )
    run_gold_build(gold_test_db)

    is_clean = fetch_one(
        gold_test_db,
        """
        SELECT is_clean_listing
        FROM gold.fact_vehicle_listings
        WHERE listing_id = 2004
        """,
    )[0]

    assert is_clean is False


def test_gold_build_is_idempotent(gold_test_db):
    insert_silver_listing(gold_test_db, listing_id=2005)
    run_gold_build(gold_test_db)
    run_gold_build(gold_test_db)

    counts = fetch_one(
        gold_test_db,
        """
        SELECT
            (SELECT COUNT(*) FROM gold.dim_vehicle),
            (SELECT COUNT(*) FROM gold.dim_location),
            (SELECT COUNT(*) FROM gold.fact_vehicle_listings)
        """,
    )

    assert counts == (1, 1, 1)


def test_gold_fact_updates_existing_listing(gold_test_db):
    insert_silver_listing(
        gold_test_db,
        listing_id=2006,
        price=12000,
    )
    run_gold_build(gold_test_db)

    with gold_test_db.cursor() as cursor:
        cursor.execute(
            """
            UPDATE silver.vehicles_clean
            SET price = 13500
            WHERE id = 2006
            """
        )

    run_gold_build(gold_test_db)

    price = fetch_one(
        gold_test_db,
        """
        SELECT price
        FROM gold.fact_vehicle_listings
        WHERE listing_id = 2006
        """,
    )[0]

    assert float(price) == 13500
