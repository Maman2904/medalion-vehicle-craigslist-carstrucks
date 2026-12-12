-- ============================================================
-- 02_create_bronze.sql
-- Purpose: Create the raw Bronze table for Craigslist Vehicles.
-- Schema: bronze
-- Source: Kaggle - austinreese/craigslist-carstrucks-data
--
-- Design principles:
--   1. Preserve source values as TEXT (no business transformations).
--   2. Keep source column names recognizable.
--   3. Add ingestion metadata for lineage and batch traceability.
--   4. Bronze is append-oriented; retries should reuse a batch_id.
--
-- Prerequisite:
--   Run sql/01_create_schemas.sql first.
-- ============================================================

BEGIN;

CREATE TABLE IF NOT EXISTS bronze.craigslist_vehicles (
    -- Source columns
    id              TEXT,
    url             TEXT,
    region          TEXT,
    region_url      TEXT,
    price           TEXT,
    year            TEXT,
    manufacturer    TEXT,
    make            TEXT,
    model           TEXT,
    condition       TEXT,
    cylinders       TEXT,
    fuel            TEXT,
    odometer        TEXT,
    title_status    TEXT,
    transmission    TEXT,
    "VIN"           TEXT,
    drive           TEXT,
    size            TEXT,
    type            TEXT,
    paint_color     TEXT,
    image_url       TEXT,
    description     TEXT,
    county          TEXT,
    state           TEXT,
    lat             TEXT,
    "long"          TEXT,
    posting_date    TEXT,
    removed_date    TEXT,
    seller_type     TEXT,
    title           TEXT,
    updated_date    TEXT,
    address_street  TEXT,
    address_city    TEXT,
    address_state   TEXT,
    address_postal_code TEXT,
    address_country TEXT,
    image_count     TEXT,
    image_urls      TEXT,
    delivery_available TEXT,
    odometer_broken TEXT,
    odometer_rolled_over TEXT,
    monthly_payment TEXT,
    other_attributes TEXT,

    -- Pipeline metadata (not part of the original Kaggle source)
    batch_id        UUID NOT NULL,
    source_file     TEXT NOT NULL,
    ingested_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Helpful indexes for batch operations and later Silver processing.
CREATE INDEX IF NOT EXISTS idx_bronze_vehicles_batch_id
    ON bronze.craigslist_vehicles (batch_id);

CREATE INDEX IF NOT EXISTS idx_bronze_vehicles_id
    ON bronze.craigslist_vehicles (id);

CREATE INDEX IF NOT EXISTS idx_bronze_vehicles_ingested_at
    ON bronze.craigslist_vehicles (ingested_at);

COMMENT ON TABLE bronze.craigslist_vehicles IS
    'Raw Craigslist vehicle listings from Kaggle. Source values are preserved as TEXT.';

COMMENT ON COLUMN bronze.craigslist_vehicles.batch_id IS
    'Unique ingestion batch identifier used for lineage and retry handling.';

COMMENT ON COLUMN bronze.craigslist_vehicles.source_file IS
    'Original source filename used for this ingestion batch.';

COMMENT ON COLUMN bronze.craigslist_vehicles.ingested_at IS
    'Timestamp when the source record was loaded into Bronze.';

COMMIT;
