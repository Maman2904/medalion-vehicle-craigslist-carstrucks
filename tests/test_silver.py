"""Integration tests for the Bronze-to-Silver transformation.

Run lightweight/static tests:
    pytest -v tests/test_silver.py

Run PostgreSQL integration tests:
    TEST_DATABASE_URL="postgresql://user:password@localhost:5432/test_db" \
        pytest -v tests/test_silver.py

IMPORTANT:
    TEST_DATABASE_URL must point to a dedicated TEST database. The integration
    fixture drops and recreates the bronze and silver schemas.
"""

import os
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SQL_DIR = PROJECT_ROOT / "sql"
TRANSFORM_SQL = SQL_DIR / "04_transform_silver.sql"

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")


def test_silver_transform_sql_file_exists():
    """The Silver transformation SQL should be present in the project."""
    assert TRANSFORM_SQL.exists()
    assert TRANSFORM_SQL.stat().st_size > 0


def test_silver_transform_sql_contains_expected_rules():
    """Check that the SQL expresses the agreed Silver transformation contract."""
    sql = TRANSFORM_SQL.read_text(encoding="utf-8").lower()

    expected_fragments = [
        "insert into silver.vehicles_clean",
        "on conflict (id) do update",
        "row_number() over",
        "partition by id",
        "is_valid_price",
        "is_valid_year",
        "is_valid_odometer",
        "posting_date_text::timestamptz",
        "upper(vin)",
        "upper(state)",
    ]

    for fragment in expected_fragments:
        assert fragment in sql


@pytest.fixture()
def silver_test_db():
    """Create isolated Bronze/Silver schemas in a dedicated test database."""
    if not TEST_DATABASE_URL:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests.")

    psycopg2 = pytest.importorskip("psycopg2")
    connection = psycopg2.connect(TEST_DATABASE_URL)
    connection.autocommit = True

    try:
        with connection.cursor() as cursor:
            # Destructive cleanup: TEST_DATABASE_URL must be a dedicated DB.
            cursor.execute("DROP SCHEMA IF EXISTS silver CASCADE")
            cursor.execute("DROP SCHEMA IF EXISTS bronze CASCADE")
            cursor.execute("CREATE SCHEMA bronze")
            cursor.execute("CREATE SCHEMA silver")

            cursor.execute((SQL_DIR / "02_create_bronze.sql").read_text())
            cursor.execute((SQL_DIR / "03_create_silver.sql").read_text())

        yield connection
    finally:
        with connection.cursor() as cursor:
            cursor.execute("DROP SCHEMA IF EXISTS silver CASCADE")
            cursor.execute("DROP SCHEMA IF EXISTS bronze CASCADE")
        connection.close()


def insert_bronze_row(
    connection,
    *,
    listing_id,
    url="https://example.com/listing",
    price="12000",
    year="2020",
    manufacturer=" TOYOTA ",
    make=" CAMRY ",
    odometer="50000",
    state="ca",
    vin="abc123",
    posting_date="2026-01-01 10:00:00+00",
    batch_id="11111111-1111-1111-1111-111111111111",
    ingested_at="2026-01-02 10:00:00+00",
):
    """Insert one raw record; omitted source fields remain NULL."""
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO bronze.craigslist_vehicles (
                id, url, price, year, manufacturer, make, odometer,
                state, "VIN", posting_date, batch_id, source_file, ingested_at
            )
            VALUES (
                %s, %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s::uuid, %s, %s::timestamptz
            )
            """,
            (
                listing_id,
                url,
                price,
                year,
                manufacturer,
                make,
                odometer,
                state,
                vin,
                posting_date,
                batch_id,
                "test_vehicles.csv",
                ingested_at,
            ),
        )


def run_silver_transform(connection):
    """Execute the actual project Silver SQL against the test database."""
    sql = TRANSFORM_SQL.read_text(encoding="utf-8")
    with connection.cursor() as cursor:
        cursor.execute(sql)


def fetch_one(connection, query, params=None):
    with connection.cursor() as cursor:
        cursor.execute(query, params)
        return cursor.fetchone()


def test_silver_loads_and_standardizes_valid_record(silver_test_db):
    insert_bronze_row(silver_test_db, listing_id="1001")
    run_silver_transform(silver_test_db)

    row = fetch_one(
        silver_test_db,
        """
        SELECT id, manufacturer, make, state, vin,
               price, year, odometer,
               is_valid_price, is_valid_year, is_valid_odometer
        FROM silver.vehicles_clean
        WHERE id = 1001
        """,
    )

    assert row is not None
    assert row[0] == 1001
    assert row[1] == "toyota"
    assert row[2] == "camry"
    assert row[3] == "CA"
    assert row[4] == "ABC123"
    assert float(row[5]) == 12000
    assert row[6] == 2020
    assert float(row[7]) == 50000
    assert row[8:11] == (True, True, True)


def test_silver_soft_flags_invalid_business_values(silver_test_db):
    insert_bronze_row(
        silver_test_db,
        listing_id="1002",
        price="0",
        year="1800",
        odometer="-10",
    )
    run_silver_transform(silver_test_db)

    row = fetch_one(
        silver_test_db,
        """
        SELECT price, year, odometer,
               is_valid_price, is_valid_year, is_valid_odometer
        FROM silver.vehicles_clean
        WHERE id = 1002
        """,
    )

    assert row is not None
    assert float(row[0]) == 0
    assert row[1] is None
    assert float(row[2]) == -10
    assert row[3:] == (False, False, False)


def test_silver_sets_unparseable_numeric_values_to_null(silver_test_db):
    insert_bronze_row(
        silver_test_db,
        listing_id="1003",
        price="not-a-price",
        year="unknown",
        odometer="unknown",
    )
    run_silver_transform(silver_test_db)

    row = fetch_one(
        silver_test_db,
        """
        SELECT price, year, odometer,
               is_valid_price, is_valid_year, is_valid_odometer
        FROM silver.vehicles_clean
        WHERE id = 1003
        """,
    )

    assert row is not None
    assert row[:3] == (None, None, None)
    assert row[3:] == (False, False, False)


def test_silver_hard_rejects_missing_id_url_and_posting_date(silver_test_db):
    insert_bronze_row(silver_test_db, listing_id=None)
    insert_bronze_row(silver_test_db, listing_id="1004", url="   ")
    insert_bronze_row(
        silver_test_db,
        listing_id="1005",
        posting_date="   ",
    )
    run_silver_transform(silver_test_db)

    count = fetch_one(
        silver_test_db,
        "SELECT COUNT(*) FROM silver.vehicles_clean",
    )[0]

    assert count == 0


def test_silver_deduplicates_by_listing_id_using_latest_posting_date(
    silver_test_db,
):
    insert_bronze_row(
        silver_test_db,
        listing_id="1006",
        price="10000",
        posting_date="2026-01-01 10:00:00+00",
        batch_id="11111111-1111-1111-1111-111111111111",
    )
    insert_bronze_row(
        silver_test_db,
        listing_id="1006",
        price="15000",
        posting_date="2026-02-01 10:00:00+00",
        batch_id="22222222-2222-2222-2222-222222222222",
    )
    run_silver_transform(silver_test_db)

    row = fetch_one(
        silver_test_db,
        "SELECT COUNT(*), MAX(price) FROM silver.vehicles_clean WHERE id = 1006",
    )

    assert row[0] == 1
    assert float(row[1]) == 15000


def test_silver_transform_is_idempotent_for_same_source(silver_test_db):
    insert_bronze_row(silver_test_db, listing_id="1007")
    run_silver_transform(silver_test_db)
    run_silver_transform(silver_test_db)

    count = fetch_one(
        silver_test_db,
        "SELECT COUNT(*) FROM silver.vehicles_clean WHERE id = 1007",
    )[0]

    assert count == 1
