-- ============================================================
-- 07_create_mart.sql
-- Purpose: Create reporting-ready views in the Mart layer.
--
-- Source:
--   gold.fact_vehicle_listings
--   gold.dim_vehicle
--   gold.dim_location
--
-- Views:
--   1. mart.vw_vehicle_listing_detail
--      Listing-level dataset for detailed analysis.
--   2. mart.vw_vehicle_kpi
--      Overall headline metrics.
--   3. mart.vw_vehicle_by_state
--      Listing and price metrics by state.
--   4. mart.vw_vehicle_by_make
--      Listing and price metrics by manufacturer/make.
--   5. mart.vw_vehicle_by_year
--      Listing and price metrics by model year.
--
-- Notes:
--   - Clean price/odometer metrics use only is_clean_listing rows.
--   - PostgreSQL views do not store a separate copy of the data.
--   - Run 05_create_gold.sql and 06_build_gold.sql first.
-- ============================================================

BEGIN;

-- ------------------------------------------------------------
-- 1. Listing-level detail view
-- ------------------------------------------------------------
CREATE OR REPLACE VIEW mart.vw_vehicle_listing_detail AS
SELECT
    f.listing_id,
    f.url,
    f.posting_date,
    f.removed_date,

    v.manufacturer,
    v.make,
    v.model,
    v.model_year,
    v.condition,
    v.cylinders,
    v.fuel,
    v.transmission,
    v.drive,
    v.vehicle_size,
    v.vehicle_type,
    v.paint_color,

    l.region,
    l.state,
    l.latitude,
    l.longitude,

    f.price,
    f.odometer,

    f.is_valid_price,
    f.is_valid_year,
    f.is_valid_odometer,
    f.is_clean_listing,

    f.source_batch_id,
    f.ingested_at,
    f.gold_loaded_at
FROM gold.fact_vehicle_listings AS f
LEFT JOIN gold.dim_vehicle AS v
    ON f.vehicle_key = v.vehicle_key
LEFT JOIN gold.dim_location AS l
    ON f.location_key = l.location_key;


-- ------------------------------------------------------------
-- 2. Overall KPI view
-- ------------------------------------------------------------
CREATE OR REPLACE VIEW mart.vw_vehicle_kpi AS
SELECT
    COUNT(*) AS total_listings,

    COUNT(*) FILTER (
        WHERE is_clean_listing
    ) AS clean_listings,

    COUNT(*) FILTER (
        WHERE NOT is_clean_listing
    ) AS non_clean_listings,

    ROUND(
        100.0 * COUNT(*) FILTER (WHERE is_clean_listing)
        / NULLIF(COUNT(*), 0),
        2
    ) AS clean_listing_pct,

    COUNT(DISTINCT vehicle_key) AS distinct_vehicle_combinations,
    COUNT(DISTINCT location_key) AS distinct_locations,

    ROUND(
        AVG(price) FILTER (WHERE is_clean_listing),
        2
    ) AS avg_clean_price,

    PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY price)
        FILTER (WHERE is_clean_listing) AS median_clean_price,

    ROUND(
        AVG(odometer) FILTER (WHERE is_clean_listing),
        2
    ) AS avg_clean_odometer,

    MIN(posting_date) AS first_posting_date,
    MAX(posting_date) AS latest_posting_date
FROM gold.fact_vehicle_listings;


-- ------------------------------------------------------------
-- 3. Listing and price metrics by state
-- ------------------------------------------------------------
CREATE OR REPLACE VIEW mart.vw_vehicle_by_state AS
SELECT
    COALESCE(l.state, 'unknown') AS state,

    COUNT(*) AS total_listings,

    COUNT(*) FILTER (
        WHERE f.is_clean_listing
    ) AS clean_listings,

    ROUND(
        100.0 * COUNT(*) FILTER (WHERE f.is_clean_listing)
        / NULLIF(COUNT(*), 0),
        2
    ) AS clean_listing_pct,

    ROUND(
        AVG(f.price) FILTER (WHERE f.is_clean_listing),
        2
    ) AS avg_clean_price,

    PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY f.price)
        FILTER (WHERE f.is_clean_listing) AS median_clean_price,

    ROUND(
        AVG(f.odometer) FILTER (WHERE f.is_clean_listing),
        2
    ) AS avg_clean_odometer

FROM gold.fact_vehicle_listings AS f
LEFT JOIN gold.dim_location AS l
    ON f.location_key = l.location_key
GROUP BY COALESCE(l.state, 'unknown');


-- ------------------------------------------------------------
-- 4. Listing and price metrics by manufacturer and make
-- ------------------------------------------------------------
CREATE OR REPLACE VIEW mart.vw_vehicle_by_make AS
SELECT
    COALESCE(v.manufacturer, 'unknown') AS manufacturer,
    COALESCE(v.make, 'unknown') AS make,

    COUNT(*) AS total_listings,

    COUNT(*) FILTER (
        WHERE f.is_clean_listing
    ) AS clean_listings,

    ROUND(
        100.0 * COUNT(*) FILTER (WHERE f.is_clean_listing)
        / NULLIF(COUNT(*), 0),
        2
    ) AS clean_listing_pct,

    ROUND(
        AVG(f.price) FILTER (WHERE f.is_clean_listing),
        2
    ) AS avg_clean_price,

    PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY f.price)
        FILTER (WHERE f.is_clean_listing) AS median_clean_price,

    ROUND(
        AVG(f.odometer) FILTER (WHERE f.is_clean_listing),
        2
    ) AS avg_clean_odometer

FROM gold.fact_vehicle_listings AS f
LEFT JOIN gold.dim_vehicle AS v
    ON f.vehicle_key = v.vehicle_key
GROUP BY
    COALESCE(v.manufacturer, 'unknown'),
    COALESCE(v.make, 'unknown');


-- ------------------------------------------------------------
-- 5. Listing and price metrics by model year
-- ------------------------------------------------------------
CREATE OR REPLACE VIEW mart.vw_vehicle_by_year AS
SELECT
    v.model_year,

    COUNT(*) AS total_listings,

    COUNT(*) FILTER (
        WHERE f.is_clean_listing
    ) AS clean_listings,

    ROUND(
        100.0 * COUNT(*) FILTER (WHERE f.is_clean_listing)
        / NULLIF(COUNT(*), 0),
        2
    ) AS clean_listing_pct,

    ROUND(
        AVG(f.price) FILTER (WHERE f.is_clean_listing),
        2
    ) AS avg_clean_price,

    PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY f.price)
        FILTER (WHERE f.is_clean_listing) AS median_clean_price,

    ROUND(
        AVG(f.odometer) FILTER (WHERE f.is_clean_listing),
        2
    ) AS avg_clean_odometer

FROM gold.fact_vehicle_listings AS f
LEFT JOIN gold.dim_vehicle AS v
    ON f.vehicle_key = v.vehicle_key
GROUP BY v.model_year;


COMMIT;


-- ------------------------------------------------------------
-- 6. Quick validation queries (run separately when needed)
-- ------------------------------------------------------------
-- SELECT * FROM mart.vw_vehicle_kpi;
-- SELECT * FROM mart.vw_vehicle_by_state ORDER BY total_listings DESC;
-- SELECT * FROM mart.vw_vehicle_by_make ORDER BY total_listings DESC LIMIT 20;
-- SELECT * FROM mart.vw_vehicle_by_year ORDER BY model_year;
-- SELECT * FROM mart.vw_vehicle_listing_detail LIMIT 20;
