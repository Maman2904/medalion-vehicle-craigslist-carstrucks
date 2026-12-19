"""Validate V4 before refreshing BI definitions, using one consistent SQL statement."""
CHECK = """
WITH batches AS (
 SELECT batch_id, COUNT(*) AS n FROM bronze.craigslist_vehicles GROUP BY batch_id
), summary AS (
 SELECT COUNT(*) AS gold_rows,
 COUNT(*) FILTER (WHERE s.id IS NULL OR f.source_batch_id IS NULL
   OR f.source_batch_id IS DISTINCT FROM s.source_batch_id
   OR m.batch_id IS NULL) AS bad_lineage,
 COUNT(*) FILTER (WHERE f.vehicle_key IS NULL OR f.location_key IS NULL) AS missing_keys,
 COUNT(*) FILTER (WHERE f.is_clean_listing) AS clean_rows,
 COUNT(*) FILTER (WHERE f.is_clean_listing IS DISTINCT FROM
   (f.is_valid_price AND f.is_valid_year AND f.is_valid_odometer)
   OR (f.is_clean_listing AND (f.price IS NULL OR f.price <= 0 OR f.price >= 1000000
    OR f.odometer IS NULL OR f.odometer < 0 OR f.odometer >= 1000000
    OR v.model_year IS NULL OR v.model_year < 1886
    OR v.model_year > CAST(substr(CAST(CURRENT_DATE AS text),1,4) AS integer)+1))) AS bad_quality
 FROM gold.fact_vehicle_listings f
 LEFT JOIN silver.vehicles_clean s ON s.id=f.listing_id
 LEFT JOIN gold.dim_vehicle v ON v.vehicle_key=f.vehicle_key
 LEFT JOIN bronze.ingestion_manifest m ON m.batch_id=f.source_batch_id
)
SELECT (SELECT COALESCE(SUM(n),0) FROM batches) AS bronze_rows,
 (SELECT COUNT(*) FROM silver.vehicles_clean) AS silver_rows,
 (SELECT COUNT(*) FROM batches b FULL OUTER JOIN bronze.ingestion_manifest m
 ON m.batch_id=b.batch_id WHERE b.n IS DISTINCT FROM m.row_count) AS bad_batches,
 summary.* FROM summary
"""
def validate(cur):
    cur.execute(CHECK)
    result = {col[0]: int(value) for col, value in zip(cur.description, cur.fetchone())}
    if not (result['bronze_rows'] >= result['silver_rows'] == result['gold_rows']
            >= result['clean_rows'] > 0) or any(result[k] for k in
            ('bad_batches','bad_lineage','missing_keys','bad_quality')):
        raise ValueError(f'Quality checks failed: {result}')
    return result
