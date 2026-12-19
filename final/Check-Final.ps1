Set-Location $PSScriptRoot
@'
SELECT file_sha256, batch_id, row_count, loaded_at FROM bronze.ingestion_manifest ORDER BY loaded_at;
SELECT (SELECT count(*) FROM bronze.craigslist_vehicles) AS bronze,
       (SELECT count(*) FROM silver.vehicles_clean) AS silver,
       (SELECT count(*) FROM gold.fact_vehicle_listings) AS gold,
       (SELECT count(*) FROM bronze.ingestion_manifest) AS snapshots;
'@ | docker compose -p craigslist-vehicles-final exec -T postgres psql -U airflow -d medallion_vehicles -v ON_ERROR_STOP=1
if ($LASTEXITCODE -ne 0) { throw "Manifest check failed" }
docker compose -p craigslist-vehicles-final exec -T airflow-worker python -c "from airflow.providers.postgres.hooks.postgres import PostgresHook; from scripts.quality import validate; print(validate(PostgresHook(postgres_conn_id='vehicles_postgres').get_conn().cursor()))"
if ($LASTEXITCODE -ne 0) { throw "V4 quality failed" }
@'
SELECT count(*) AS repeated_vin_groups, coalesce(sum(n-1),0) AS extra_listings FROM (SELECT upper(trim(vin)), count(*) AS n FROM silver.vehicles_clean WHERE nullif(trim(vin),'') IS NOT NULL GROUP BY 1 HAVING count(*)>1) v;
SELECT * FROM mart.vw_vehicle_kpi;
SELECT * FROM mart.vw_price_month ORDER BY month_utc LIMIT 12;
SELECT * FROM mart.vw_price_age ORDER BY age_years LIMIT 10;
SELECT * FROM mart.vw_state_brand WHERE brand_rank=1 ORDER BY state LIMIT 10;
SELECT 1 / CASE WHEN (SELECT SUM(listings) FROM mart.vw_price_month) =
 (SELECT clean_listings FROM mart.vw_vehicle_kpi) THEN 1 ELSE 0 END AS monthly_reconciled;
'@ | docker compose -p craigslist-vehicles-final exec -T postgres psql -U airflow -d medallion_vehicles -v ON_ERROR_STOP=1
if ($LASTEXITCODE -ne 0) { throw "V4 mart check failed" }
