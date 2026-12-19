-- ============================================================
-- 03_create_silver.sql
-- Purpose: Create the cleaned and typed Silver vehicle table.
-- Schema: silver
-- Source: bronze.craigslist_vehicles
--
-- Silver responsibilities:
--   - Convert source strings into appropriate data types.
--   - Standardize selected text attributes.
--   - Deduplicate records using the source listing id.
--   - Hard-reject records with invalid/missing id, url, or posting_date.
--   - Preserve soft-quality issues using boolean quality flags.
--
-- Prerequisite:
--   Run sql/01_create_schemas.sql and sql/02_create_bronze.sql first.
--
-- Note:
--   This DDL creates the target table only. The actual data transformation
--   is implemented separately in sql/04_transform_silver.sql.
-- ============================================================

BEGIN;

CREATE TABLE IF NOT EXISTS silver.vehicles_clean (
    -- Listing identifier and source reference
    id                  BIGINT PRIMARY KEY,
    url                 TEXT NOT NULL,

    -- Vehicle and listing attributes
    region              TEXT,
    price               NUMERIC(14, 2),
    year                INTEGER,
    manufacturer        TEXT,
    make                TEXT,
    model               TEXT,
    condition           TEXT,
    cylinders           TEXT,
    fuel                TEXT,
    odometer            NUMERIC(14, 2),
    title_status        TEXT,
    transmission        TEXT,
    vin                 TEXT,
    drive               TEXT,
    vehicle_size        TEXT,
    vehicle_type        TEXT,
    paint_color         TEXT,
    image_url           TEXT,
    description         TEXT,

    -- Location attributes
    state               TEXT,
    latitude            NUMERIC(10, 6),
    longitude           NUMERIC(10, 6),

    -- Listing timestamps
    posting_date        TIMESTAMPTZ NOT NULL,
    removed_date        TIMESTAMPTZ,

    -- Soft quality flags: invalid values are retained but flagged.
    is_valid_price      BOOLEAN NOT NULL DEFAULT TRUE,
    is_valid_year       BOOLEAN NOT NULL DEFAULT TRUE,
    is_valid_odometer   BOOLEAN NOT NULL DEFAULT TRUE,

    -- Data lineage
    source_batch_id     UUID,
    ingested_at         TIMESTAMPTZ,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- Basic structural checks; business validity is represented by flags.
    CONSTRAINT chk_silver_url_not_blank
        CHECK (length(trim(url)) > 0)
);

-- Common access paths for analysis and downstream dimension/fact building.
CREATE INDEX IF NOT EXISTS idx_silver_vehicles_posting_date
    ON silver.vehicles_clean (posting_date);

CREATE INDEX IF NOT EXISTS idx_silver_vehicles_state
    ON silver.vehicles_clean (state);

CREATE INDEX IF NOT EXISTS idx_silver_vehicles_make_model
    ON silver.vehicles_clean (manufacturer, make, model);

CREATE INDEX IF NOT EXISTS idx_silver_vehicles_batch_id
    ON silver.vehicles_clean (source_batch_id);

COMMENT ON TABLE silver.vehicles_clean IS
    'Typed, standardized, and deduplicated Craigslist vehicle listings.';

COMMENT ON COLUMN silver.vehicles_clean.id IS
    'Source listing identifier; primary key after deduplication.';

COMMENT ON COLUMN silver.vehicles_clean.is_valid_price IS
    'False when price is missing, non-positive, or outside the accepted range.';

COMMENT ON COLUMN silver.vehicles_clean.is_valid_year IS
    'False when vehicle year is missing or outside the accepted range.';

COMMENT ON COLUMN silver.vehicles_clean.is_valid_odometer IS
    'False when odometer is missing, negative, or outside the accepted range.';

COMMENT ON COLUMN silver.vehicles_clean.source_batch_id IS
    'Bronze ingestion batch from which this Silver record was derived.';

COMMIT;
