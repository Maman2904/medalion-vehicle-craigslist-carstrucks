-- Execute as airflow in medallion_vehicles after the first successful DAG.
BEGIN;
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'metabase_reader') THEN
    CREATE ROLE metabase_reader LOGIN;
  END IF;
END $$;
GRANT CONNECT ON DATABASE medallion_vehicles TO metabase_reader;
GRANT USAGE ON SCHEMA mart TO metabase_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA mart TO metabase_reader;
ALTER DEFAULT PRIVILEGES FOR ROLE airflow IN SCHEMA mart GRANT SELECT ON TABLES TO metabase_reader;
SET LOCAL ROLE metabase_reader;
SELECT total_listings, clean_listing_pct FROM mart.vw_vehicle_kpi;
COMMIT;
