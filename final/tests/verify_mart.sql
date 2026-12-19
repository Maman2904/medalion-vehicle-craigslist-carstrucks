BEGIN;
CREATE TEMP TABLE results ON COMMIT DROP AS SELECT * FROM mart.vw_vin_comparison;
CREATE TEMP TABLE metrics ON COMMIT DROP AS SELECT * FROM mart.vw_vin_quality;
TABLE metrics;
SELECT * FROM results ORDER BY method;
DO $check$
DECLARE q record;
BEGIN
 SELECT * INTO STRICT q FROM metrics;
 IF q.clean_listings=0 OR q.clean_listings<>(SELECT clean_listings FROM mart.vw_vehicle_kpi)
 OR q.selected_listings<>q.missing_vin+q.distinct_present_vin
 OR q.selected_listings+q.extra_clean_listings<>q.clean_listings
 OR q.distinct_present_vin<>(SELECT count(DISTINCT vin) FROM silver.vehicles_clean
 WHERE is_valid_price AND is_valid_year AND is_valid_odometer)
 OR (SELECT count(*) FROM results)<>3
 OR EXISTS (SELECT FROM results WHERE missing_vin<>q.missing_vin OR listings<>
 CASE left(method,1) WHEN '1' THEN q.clean_listings WHEN '2' THEN q.selected_listings-q.recovered_groups ELSE q.selected_listings END)
 THEN RAISE EXCEPTION 'VIN reconciliation failed'; END IF;
 IF (SELECT count(*) FROM bronze.ingestion_manifest)=1 AND EXISTS
 (SELECT FROM bronze.ingestion_manifest WHERE file_sha256='ee23f0e77ba5315ab693d9f49de0885c4043a141a2c056059eb043fca33b2c38')
 THEN
 IF q.missing_vin<>115242 OR q.distinct_present_vin<>84958 OR q.recovered_groups<>171
 OR EXISTS (SELECT FROM results WHERE (left(method,1),listings,avg_usd,median_usd) NOT IN
 (('1',281104,18171.32,12995),('2',200029,15640.82,10990),('3',200200,15646.87,10990)))
 THEN RAISE EXCEPTION 'V4 baseline mismatch'; END IF;
 RAISE NOTICE 'V4 baseline matched';
 END IF;
END $check$;
SET LOCAL ROLE metabase_reader;
SELECT * FROM mart.vw_vin_quality LIMIT 0;
SELECT * FROM mart.vw_vin_comparison LIMIT 0;
SELECT * FROM mart.vw_vin_listing_flags LIMIT 0;
RESET ROLE;

COMMIT;
