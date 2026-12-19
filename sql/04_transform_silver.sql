-- ============================================================
-- 04_transform_silver.sql
-- Purpose: Transform raw Bronze records into typed Silver records.
-- Source : bronze.craigslist_vehicles
-- Target : silver.vehicles_clean
--
-- Transformation rules:
--   HARD REJECT:
--     - id is null/blank or not an integer
--     - url is null/blank
--     - posting_date is null/blank or cannot be parsed
--
--   SOFT QUALITY FLAGS:
--     - price is missing, invalid, <= 0, or >= 1,000,000
--     - year is missing, invalid, before 1886, or after current year + 1
--     - odometer is missing, invalid, negative, or >= 1,000,000
--
--   DEDUPLICATION:
--     - one row per id
--     - prefer latest posting_date, then latest ingested_at
--
-- Notes:
--   - Uses TRY_CAST-style safe parsing via PostgreSQL CASE + regex.
--   - A malformed value should not abort the complete transformation.
--   - This script performs an UPSERT; existing Silver rows are updated.
--   - Run after sql/02_create_bronze.sql and sql/03_create_silver.sql.
-- ============================================================

BEGIN;

WITH
    bronze_source AS (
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
            source_file,
            ingested_at
        FROM bronze.craigslist_vehicles
    ),

-- Hard-reject records that cannot be identified or dated reliably.
eligible_rows AS (
    SELECT *
    FROM bronze_source
    WHERE
        id_text ~ '^[0-9]+$'
        AND url IS NOT NULL
        AND posting_date_text IS NOT NULL
),

-- Safe parsing: only cast text after validating its format.
parsed_values AS (
    SELECT
        id_text::BIGINT AS id,
        url,
        region,
        CASE
            WHEN price_text ~ '^[0-9]+([.][0-9]+)?$' THEN CASE
                WHEN ROUND(price_text::NUMERIC, 2) < 1000000000000 THEN price_text::NUMERIC(14, 2)
                ELSE NULL
            END
            ELSE NULL
        END AS price,
        CASE
            WHEN year_text ~ '^[0-9]{4}$' THEN year_text::INTEGER
            ELSE NULL
        END AS year,
        LOWER(manufacturer) AS manufacturer,
        LOWER(make) AS make,
        model,
        LOWER(condition) AS condition,
        cylinders,
        LOWER(fuel) AS fuel,
        CASE
            WHEN odometer_text ~ '^[0-9]+([.][0-9]+)?$' THEN CASE
                WHEN ROUND(odometer_text::NUMERIC, 2) < 1000000000000 THEN odometer_text::NUMERIC(14, 2)
                ELSE NULL
            END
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
            WHEN latitude_text ~ '^-?[0-9]+([.][0-9]+)?$' THEN CASE
                WHEN ABS(
                    ROUND(latitude_text::NUMERIC, 6)
                ) < 10000 THEN latitude_text::NUMERIC(10, 6)
                ELSE NULL
            END
            ELSE NULL
        END AS latitude,
        CASE
            WHEN longitude_text ~ '^-?[0-9]+([.][0-9]+)?$' THEN CASE
                WHEN ABS(
                    ROUND(longitude_text::NUMERIC, 6)
                ) < 10000 THEN longitude_text::NUMERIC(10, 6)
                ELSE NULL
            END
            ELSE NULL
        END AS longitude,
        posting_date_text::TIMESTAMPTZ AS posting_date,
        CASE
            WHEN removed_date_text IS NOT NULL
            AND removed_date_text <> '' THEN removed_date_text::TIMESTAMPTZ
            ELSE NULL
        END AS removed_date,
        batch_id AS source_batch_id,
        ingested_at
    FROM eligible_rows
),

-- Keep the most recent record for each listing ID.
deduplicated AS (
    SELECT *, ROW_NUMBER() OVER (
            PARTITION BY
                id
            ORDER BY
                posting_date DESC NULLS LAST, ingested_at DESC NULLS LAST, source_batch_id DESC
        ) AS row_num
    FROM parsed_values
)

INSERT INTO
    silver.vehicles_clean (
        id,
        url,
        region,
        price,
        year,
        manufacturer,
        make,
        model,
        condition,
        cylinders,
        fuel,
        odometer,
        title_status,
        transmission,
        vin,
        drive,
        vehicle_size,
        vehicle_type,
        paint_color,
        image_url,
        description,
        state,
        latitude,
        longitude,
        posting_date,
        removed_date,
        is_valid_price,
        is_valid_year,
        is_valid_odometer,
        source_batch_id,
        ingested_at,
        updated_at
    )
SELECT
    id,
    url,
    region,
    price,
    CASE
        WHEN year BETWEEN 1886 AND EXTRACT(
            YEAR
            FROM CURRENT_DATE
        )::INTEGER + 1 THEN year
        ELSE NULL
    END AS year,
    manufacturer,
    make,
    model,
    condition,
    cylinders,
    fuel,
    odometer,
    title_status,
    transmission,
    vin,
    drive,
    vehicle_size,
    vehicle_type,
    paint_color,
    image_url,
    description,
    state,
    latitude,
    longitude,
    posting_date,
    removed_date,

-- Soft quality flags retain questionable records for controlled analysis.
COALESCE(
    price > 0
    AND price < 1000000,
    FALSE
) AS is_valid_price,
COALESCE(
    year BETWEEN 1886 AND EXTRACT(
        YEAR
        FROM CURRENT_DATE
    )::INTEGER + 1,
    FALSE
) AS is_valid_year,
COALESCE(
    odometer >= 0
    AND odometer < 1000000,
    FALSE
) AS is_valid_odometer,
source_batch_id,
ingested_at,
CURRENT_TIMESTAMP AS updated_at
FROM deduplicated
WHERE
    row_num = 1
ON CONFLICT (id) DO
UPDATE
SET
    url = EXCLUDED.url,
    region = EXCLUDED.region,
    price = EXCLUDED.price,
    year = EXCLUDED.year,
    manufacturer = EXCLUDED.manufacturer,
    make = EXCLUDED.make,
    model = EXCLUDED.model,
    condition = EXCLUDED.condition,
    cylinders = EXCLUDED.cylinders,
    fuel = EXCLUDED.fuel,
    odometer = EXCLUDED.odometer,
    title_status = EXCLUDED.title_status,
    transmission = EXCLUDED.transmission,
    vin = EXCLUDED.vin,
    drive = EXCLUDED.drive,
    vehicle_size = EXCLUDED.vehicle_size,
    vehicle_type = EXCLUDED.vehicle_type,
    paint_color = EXCLUDED.paint_color,
    image_url = EXCLUDED.image_url,
    description = EXCLUDED.description,
    state = EXCLUDED.state,
    latitude = EXCLUDED.latitude,
    longitude = EXCLUDED.longitude,
    posting_date = EXCLUDED.posting_date,
    removed_date = EXCLUDED.removed_date,
    is_valid_price = EXCLUDED.is_valid_price,
    is_valid_year = EXCLUDED.is_valid_year,
    is_valid_odometer = EXCLUDED.is_valid_odometer,
    source_batch_id = EXCLUDED.source_batch_id,
    ingested_at = EXCLUDED.ingested_at,
    updated_at = CURRENT_TIMESTAMP;

COMMIT;