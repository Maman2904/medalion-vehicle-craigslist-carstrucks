-- ============================================================
-- 01_create_schemas.sql
-- Purpose: Create the Medallion Architecture namespaces.
-- Database: medallion_vehicles
--
-- Run this script before creating Bronze, Silver, Gold, and Mart
-- tables. This script is safe to run repeatedly.
-- ============================================================

BEGIN;

CREATE SCHEMA IF NOT EXISTS bronze;
CREATE SCHEMA IF NOT EXISTS silver;
CREATE SCHEMA IF NOT EXISTS gold;
CREATE SCHEMA IF NOT EXISTS mart;

COMMENT ON SCHEMA bronze IS
    'Raw source data ingested with minimal changes and batch metadata.';

COMMENT ON SCHEMA silver IS
    'Cleaned, standardized, typed, and deduplicated vehicle records.';

COMMENT ON SCHEMA gold IS
    'Business-ready dimensional model: dimensions and fact tables.';

COMMENT ON SCHEMA mart IS
    'Analytics views and aggregated datasets for BI consumption.';

COMMIT;
