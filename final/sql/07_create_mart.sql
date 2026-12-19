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

-- V4. Listing grain, asking prices, UTC calendar. Do not sum group medians.
CREATE OR REPLACE VIEW mart.vw_price_month AS
SELECT date_trunc('month',posting_date AT TIME ZONE 'UTC')::date AS month_utc,
 count(*) AS listings, percentile_cont(0.5) WITHIN GROUP (ORDER BY price) AS median_usd
FROM mart.vw_vehicle_listing_detail WHERE is_clean_listing GROUP BY 1;

CREATE OR REPLACE VIEW mart.vw_price_age AS
WITH priced AS (
 SELECT extract(year FROM posting_date AT TIME ZONE 'UTC')::int-model_year AS age_years, price
 FROM mart.vw_vehicle_listing_detail WHERE is_clean_listing
)
SELECT age_years, count(*) AS listings,
 percentile_cont(0.5) WITHIN GROUP (ORDER BY price) AS median_usd
FROM priced WHERE age_years >= 0 GROUP BY 1;

CREATE OR REPLACE VIEW mart.vw_state_brand AS
WITH groups_by_state AS (
 SELECT upper(trim(state)) AS state, lower(trim(manufacturer)) AS brand, count(*) AS listings
 FROM mart.vw_vehicle_listing_detail WHERE is_clean_listing
 AND nullif(trim(state),'') IS NOT NULL AND nullif(trim(manufacturer),'') IS NOT NULL
 GROUP BY 1,2
)
SELECT *, dense_rank() OVER (PARTITION BY state ORDER BY listings DESC) AS brand_rank
FROM groups_by_state;

-- Vehicles V4.1 VIN BEGIN
-- Same ordered partition for both policies. No raw VIN in mart.
CREATE OR REPLACE VIEW mart.vw_vin_listing_flags AS
WITH ranked AS (
 SELECT id, vin, price, posting_date,
        is_valid_price AND is_valid_year AND is_valid_odometer AS clean,
        row_number() OVER w AS rn,
        count(*) FILTER (WHERE is_valid_price AND is_valid_year AND is_valid_odometer)
          OVER w AS valid_position
 FROM silver.vehicles_clean
 WINDOW w AS (PARTITION BY vin ORDER BY posting_date DESC NULLS LAST,
              ingested_at DESC NULLS LAST, id DESC
              ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
)
SELECT id AS listing_id, price, posting_date, vin IS NULL AS missing_vin,
       vin IS NULL OR rn=1 AS latest_first,
       vin IS NULL OR valid_position=1 AS valid_first
FROM ranked WHERE clean;

CREATE OR REPLACE VIEW mart.vw_vin_comparison AS
SELECT p.method, count(*) AS listings,
       count(*) FILTER (WHERE f.missing_vin) AS missing_vin,
       count(*) FILTER (WHERE NOT f.missing_vin) AS with_vin,
       round(avg(f.price),2) AS avg_usd,
       round(CAST(percentile_cont(0.5) WITHIN GROUP (ORDER BY f.price) AS numeric),2) AS median_usd
FROM mart.vw_vin_listing_flags f
CROSS JOIN (VALUES ('1. All clean listings'),('2. Latest then validate'),('3. Latest valid')) AS p(method)
WHERE p.method='1. All clean listings'
   OR (p.method='2. Latest then validate' AND f.latest_first)
   OR (p.method='3. Latest valid' AND f.valid_first)
GROUP BY p.method;

CREATE OR REPLACE VIEW mart.vw_vin_quality AS
SELECT count(*) AS clean_listings,
       count(*) FILTER (WHERE missing_vin) AS missing_vin,
       round(100.0 * count(*) FILTER (WHERE missing_vin) / nullif(count(*),0),2) AS missing_pct,
       count(*) FILTER (WHERE NOT missing_vin AND valid_first) AS distinct_present_vin,
       count(*) FILTER (WHERE NOT valid_first) AS extra_clean_listings,
       count(*) FILTER (WHERE valid_first AND NOT latest_first) AS recovered_groups,
       count(*) FILTER (WHERE valid_first) AS selected_listings
FROM mart.vw_vin_listing_flags;
-- Vehicles V4.1 VIN END

COMMIT;


-- ------------------------------------------------------------
-- 6. Quick validation queries (run separately when needed)
-- ------------------------------------------------------------
-- SELECT * FROM mart.vw_vehicle_kpi;
-- SELECT * FROM mart.vw_vehicle_by_state ORDER BY total_listings DESC;
-- SELECT * FROM mart.vw_vehicle_by_make ORDER BY total_listings DESC LIMIT 20;
-- SELECT * FROM mart.vw_vehicle_by_year ORDER BY model_year;
-- SELECT * FROM mart.vw_vehicle_listing_detail LIMIT 20;
