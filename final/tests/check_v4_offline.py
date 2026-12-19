import sqlite3
import unittest
from scripts.quality import validate

class Quality(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        self.cur = db.cursor()
        self.cur.executescript("""
        ATTACH ':memory:' AS bronze;
        ATTACH ':memory:' AS silver;
        ATTACH ':memory:' AS gold;
        CREATE TABLE bronze.craigslist_vehicles(batch_id);
        INSERT INTO bronze.craigslist_vehicles VALUES ('a'),('a');
        CREATE TABLE bronze.ingestion_manifest(batch_id,row_count);
        INSERT INTO bronze.ingestion_manifest VALUES ('a',2);
        CREATE TABLE silver.vehicles_clean(id,source_batch_id);
        INSERT INTO silver.vehicles_clean VALUES (1,'a'),(2,'a');
        CREATE TABLE gold.dim_vehicle(vehicle_key,model_year);
        INSERT INTO gold.dim_vehicle VALUES (1,2018);
        CREATE TABLE gold.fact_vehicle_listings(listing_id,source_batch_id,vehicle_key,
          location_key,is_valid_year,is_valid_price,is_valid_odometer,is_clean_listing,price,odometer);
        INSERT INTO gold.fact_vehicle_listings VALUES (1,'a',1,1,1,1,1,1,500,20),(2,'a',1,1,1,0,1,0,0,20);
        """)
    def reject(self,sql):
        self.cur.execute(sql)
        with self.assertRaises(ValueError):
            validate(self.cur)
    def test_auditable(self):
        self.assertEqual(validate(self.cur)['clean_rows'],1)
    def test_batch(self):
        self.reject('UPDATE bronze.ingestion_manifest SET row_count=1')
    def test_orphan(self):
        self.reject('DELETE FROM bronze.ingestion_manifest')
    def test_key(self):
        self.reject('UPDATE gold.fact_vehicle_listings SET location_key=NULL')
    def test_price(self):
        self.reject('UPDATE gold.fact_vehicle_listings SET price=1000000')
    def test_flag(self):
        self.reject('UPDATE gold.fact_vehicle_listings SET is_valid_year=0')
    def test_no_clean(self):
        self.reject('UPDATE gold.fact_vehicle_listings SET is_valid_year=0,is_clean_listing=0')
    def test_ids(self):
        self.reject('UPDATE silver.vehicles_clean SET id=3 WHERE id=2')
    def test_count(self):
        self.reject('DELETE FROM gold.fact_vehicle_listings WHERE listing_id=2')
