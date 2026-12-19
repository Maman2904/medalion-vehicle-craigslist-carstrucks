-- ============================================================
-- 06_build_gold.sql
-- Purpose: Populate the Gold dimensions and fact table from Silver.
--
-- Source:
--   silver.vehicles_clean
--
-- Targets:
--   gold.dim_vehicle
--   gold.dim_location
--   gold.fact_vehicle_listings
--
-- Grain:
--   - dim_vehicle: one row per unique set of vehicle attributes
--   - dim_location: one row per unique region/state/coordinate set
--   - fact_vehicle_listings: one row per listing id
--
-- Idempotency:
--   - Dimension natural keys are deterministic MD5 hashes of JSONB arrays.
--   - Dimension inserts use ON CONFLICT DO NOTHING.
--   - Fact rows use listing_id as the primary key and are upserted.
--   Re-running this script should not create duplicate dimension or fact rows.
--
-- Prerequisites:
--   Run 05_create_gold.sql and ensure Silver has been populated.
-- ============================================================

BEGIN;

-- ------------------------------------------------------------
-- 1. Populate vehicle dimension
-- ------------------------------------------------------------
INSERT INTO gold.dim_vehicle (
    manufacturer,
    make,
    model,
    model_year,
    condition,
    cylinders,
    fuel,
    transmission,
    drive,
    vehicle_size,
    vehicle_type,
    paint_color,
    vehicle_natural_key
)
SELECT DISTINCT
    s.manufacturer,
    s.make,
    s.model,
    s.year AS model_year,
    s.condition,
    s.cylinders,
    s.fuel,
    s.transmission,
    s.drive,
    s.vehicle_size,
    s.vehicle_type,
    s.paint_color,
    MD5(
        JSONB_BUILD_ARRAY(
            s.manufacturer,
            s.make,
            s.model,
            s.year,
            s.condition,
            s.cylinders,
            s.fuel,
            s.transmission,
            s.drive,
            s.vehicle_size,
            s.vehicle_type,
            s.paint_color
        )::TEXT
    ) AS vehicle_natural_key
FROM silver.vehicles_clean AS s
ON CONFLICT (vehicle_natural_key) DO NOTHING;


-- ------------------------------------------------------------
-- 2. Populate location dimension
-- ------------------------------------------------------------
INSERT INTO gold.dim_location (
    region,
    state,
    latitude,
    longitude,
    location_natural_key
)
SELECT DISTINCT
    s.region,
    s.state,
    s.latitude,
    s.longitude,
    MD5(
        JSONB_BUILD_ARRAY(
            s.region,
            s.state,
            s.latitude,
            s.longitude
        )::TEXT
    ) AS location_natural_key
FROM silver.vehicles_clean AS s
ON CONFLICT (location_natural_key) DO NOTHING;


-- ------------------------------------------------------------
-- 3. Populate / update fact table
-- ------------------------------------------------------------
INSERT INTO gold.fact_vehicle_listings (
    listing_id,
    vehicle_key,
    location_key,
    url,
    posting_date,
    removed_date,
    price,
    odometer,
    is_valid_price,
    is_valid_year,
    is_valid_odometer,
    is_clean_listing,
    source_batch_id,
    ingested_at,
    gold_loaded_at
)
SELECT
    s.id AS listing_id,
    v.vehicle_key,
    l.location_key,
    s.url,
    s.posting_date,
    s.removed_date,
    s.price,
    s.odometer,
    s.is_valid_price,
    s.is_valid_year,
    s.is_valid_odometer,
    (
        s.is_valid_price
        AND s.is_valid_year
        AND s.is_valid_odometer
    ) AS is_clean_listing,
    s.source_batch_id,
    s.ingested_at,
    CURRENT_TIMESTAMP AS gold_loaded_at
FROM silver.vehicles_clean AS s

-- Join vehicle attributes to the corresponding dimension row.
LEFT JOIN gold.dim_vehicle AS v
    ON v.vehicle_natural_key = MD5(
        JSONB_BUILD_ARRAY(
            s.manufacturer,
            s.make,
            s.model,
            s.year,
            s.condition,
            s.cylinders,
            s.fuel,
            s.transmission,
            s.drive,
            s.vehicle_size,
            s.vehicle_type,
            s.paint_color
        )::TEXT
    )

-- Join location attributes to the corresponding dimension row.
LEFT JOIN gold.dim_location AS l
    ON l.location_natural_key = MD5(
        JSONB_BUILD_ARRAY(
            s.region,
            s.state,
            s.latitude,
            s.longitude
        )::TEXT
    )

ON CONFLICT (listing_id) DO UPDATE SET
    vehicle_key = EXCLUDED.vehicle_key,
    location_key = EXCLUDED.location_key,
    url = EXCLUDED.url,
    posting_date = EXCLUDED.posting_date,
    removed_date = EXCLUDED.removed_date,
    price = EXCLUDED.price,
    odometer = EXCLUDED.odometer,
    is_valid_price = EXCLUDED.is_valid_price,
    is_valid_year = EXCLUDED.is_valid_year,
    is_valid_odometer = EXCLUDED.is_valid_odometer,
    is_clean_listing = EXCLUDED.is_clean_listing,
    source_batch_id = EXCLUDED.source_batch_id,
    ingested_at = EXCLUDED.ingested_at,
    gold_loaded_at = CURRENT_TIMESTAMP;

COMMIT;


-- ------------------------------------------------------------
-- 4. Quick validation queries (run separately when needed)
-- ------------------------------------------------------------
-- SELECT COUNT(*) AS vehicle_dimensions FROM gold.dim_vehicle;
-- SELECT COUNT(*) AS location_dimensions FROM gold.dim_location;
-- SELECT COUNT(*) AS fact_listings FROM gold.fact_vehicle_listings;
--
-- SELECT
--     COUNT(*) AS total_listings,
--     COUNT(*) FILTER (WHERE is_clean_listing) AS clean_listings
-- FROM gold.fact_vehicle_listings;
