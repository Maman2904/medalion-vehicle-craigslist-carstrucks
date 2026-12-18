-- ============================================================
-- 06_create_data_marts.sql
-- Data Mart siap pakai untuk Dashboard Analitik Pasar Mobil Bekas
-- Source: gold.fact_listing, dim_vehicle, dim_location, dim_date
-- ============================================================

-- 1. Tren Harga & Volume Listing per Bulan
-- Cocok untuk: Line Chart / Bar Chart (Tren harga rata-rata, median, & jumlah iklan)
CREATE OR REPLACE VIEW gold.mart_price_trend AS
SELECT
    d.year AS posting_year,
    d.month AS posting_month,
    TO_CHAR(d.full_date, 'YYYY-MM') AS year_month,
    v.manufacturer,
    v.vehicle_type,
    f.condition,
    COUNT(f.listing_id) AS total_listings,
    ROUND(AVG(f.price), 2) AS avg_price,
    PERCENTILE_CONT(0.5) WITHIN GROUP (
        ORDER BY f.price
    )::NUMERIC(14, 2) AS median_price,
    ROUND(AVG(f.odometer), 0) AS avg_odometer
FROM gold.fact_listing f
    JOIN gold.dim_date d ON f.date_key = d.date_key
    JOIN gold.dim_vehicle v ON f.vehicle_key = v.vehicle_key
GROUP BY
    d.year,
    d.month,
    TO_CHAR(d.full_date, 'YYYY-MM'),
    v.manufacturer,
    v.vehicle_type,
    f.condition;

-- 2. Kurva Depresiasi (Harga vs Umur Mobil & Odometer)
-- Cocok untuk: Line Chart / Scatter Plot (Penurunan harga per umur mobil & mileage)
CREATE OR REPLACE VIEW gold.mart_depreciation AS
SELECT
    v.manufacturer,
    v.model,
    f.model_year,
    GREATEST(d.year - f.model_year, 0) AS vehicle_age_years,
    CASE
        WHEN f.odometer < 25000 THEN '0 - 25k mi'
        WHEN f.odometer < 50000 THEN '25k - 50k mi'
        WHEN f.odometer < 100000 THEN '50k - 100k mi'
        WHEN f.odometer < 150000 THEN '100k - 150k mi'
        ELSE '150k+ mi'
    END AS odometer_bucket,
    f.condition,
    COUNT(f.listing_id) AS total_listings,
    ROUND(AVG(f.price), 2) AS avg_price,
    PERCENTILE_CONT(0.5) WITHIN GROUP (
        ORDER BY f.price
    )::NUMERIC(14, 2) AS median_price,
    ROUND(AVG(f.odometer), 0) AS avg_odometer
FROM gold.fact_listing f
    JOIN gold.dim_date d ON f.date_key = d.date_key
    JOIN gold.dim_vehicle v ON f.vehicle_key = v.vehicle_key
WHERE
    v.manufacturer <> 'unknown'
GROUP BY
    v.manufacturer,
    v.model,
    f.model_year,
    GREATEST(d.year - f.model_year, 0),
    CASE
        WHEN f.odometer < 25000 THEN '0 - 25k mi'
        WHEN f.odometer < 50000 THEN '25k - 50k mi'
        WHEN f.odometer < 100000 THEN '50k - 100k mi'
        WHEN f.odometer < 150000 THEN '100k - 150k mi'
        ELSE '150k+ mi'
    END,
    f.condition;

-- 3. Merek & Model Terpopuler per Wilayah (State & Region)
-- Cocok untuk: Map Chart (US States), Horizontal Bar Chart, & KPI Table
CREATE OR REPLACE VIEW gold.mart_popular_by_region AS
SELECT
    l.state,
    l.region,
    l.latitude,
    l.longitude,
    v.manufacturer,
    v.vehicle_type,
    v.fuel,
    v.transmission,
    COUNT(f.listing_id) AS total_listings,
    ROUND(AVG(f.price), 2) AS avg_price,
    ROUND(AVG(f.odometer), 0) AS avg_odometer
FROM gold.fact_listing f
    JOIN gold.dim_location l ON f.location_key = l.location_key
    JOIN gold.dim_vehicle v ON f.vehicle_key = v.vehicle_key
WHERE
    l.state <> 'UNKNOWN'
    AND v.manufacturer <> 'unknown'
GROUP BY
    l.state,
    l.region,
    l.latitude,
    l.longitude,
    v.manufacturer,
    v.vehicle_type,
    v.fuel,
    v.transmission;

-- 4. Ringkasan KPI Utama (Executive Summary Card)
-- Cocok untuk: Big Number / Scorecard di bagian atas Dashboard
CREATE OR REPLACE VIEW gold.mart_executive_kpi AS
SELECT
    COUNT(f.listing_id) AS total_valid_listings,
    ROUND(AVG(f.price), 2) AS overall_avg_price,
    PERCENTILE_CONT(0.5) WITHIN GROUP (
        ORDER BY f.price
    )::NUMERIC(14, 2) AS overall_median_price,
    ROUND(AVG(f.odometer), 0) AS overall_avg_odometer,
    COUNT(DISTINCT v.manufacturer) FILTER (
        WHERE
            v.manufacturer <> 'unknown'
    ) AS total_manufacturers,
    COUNT(DISTINCT l.state) FILTER (
        WHERE
            l.state <> 'UNKNOWN'
    ) AS total_states
FROM gold.fact_listing f
    JOIN gold.dim_vehicle v ON f.vehicle_key = v.vehicle_key
    JOIN gold.dim_location l ON f.location_key = l.location_key;