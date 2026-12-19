"""Run inside the V4 worker with an isolated database, never the warehouse."""
import io
import os
from pathlib import Path
import psycopg2
from airflow.providers.postgres.hooks.postgres import PostgresHook
from scripts.snapshot_v3 import publish

db = PostgresHook(postgres_conn_id='vehicles_postgres').get_conn()
db.set_session(autocommit=True)
db_name = 'v4_test_' + os.urandom(6).hex()
with db.cursor() as cur:
    cur.execute('CREATE DATABASE ' + db_name)
try:
    cfg = PostgresHook.get_connection('vehicles_postgres')
    test = psycopg2.connect(dbname=db_name,host=cfg.host,port=cfg.port,user=cfg.login,password=cfg.password)
    try:
        with test.cursor() as cur:
            cur.execute('SELECT current_database()')
            if cur.fetchone()[0] != db_name:
                raise RuntimeError('Wrong test database')
            for prefix in ('01','02','03','05','08'):
                cur.execute(next(Path('/opt/airflow/project/sql').glob(prefix+'_*.sql')).read_text())
        test.commit()
        data = b'id,url,posting_date,description\n1,x,2026-01-01,"a,b"\n2,y,2026-01-02,ok\n'
        def load(raw):
            return publish(test,io.BytesIO(raw),'test/vehicles')
        first = load(data)
        second = load(data)
        assert first['inserted_rows']==2 and second['inserted_rows']==0
        assert first['batch_id']==second['batch_id']
        assert load(data.replace(b'ok', b'new'))['inserted_rows']==2
        try:
            load(data+b'3,too,few\n')
        except psycopg2.Error:
            pass
        else:
            raise AssertionError('Malformed CSV accepted')
        with test.cursor() as cur:
            cur.execute('SELECT (SELECT count(*) FROM bronze.craigslist_vehicles), (SELECT count(*) FROM bronze.ingestion_manifest)')
            assert cur.fetchone()==(4,2)
        from scripts.quality import validate
        load(b'id,url,posting_date,price,year,odometer,state,manufacturer\n3,z,2025-12-31T23:00:00-05:00,9000,2020,5000,CA,Ford\n')
        with test.cursor() as cur:
            for prefix in ('04','06','07'):
                cur.execute(next(Path('/opt/airflow/project/sql').glob(prefix+'_*.sql')).read_text())
            status = validate(cur)
            assert status['gold_rows']==3 and status['clean_rows']==1, status
            cur.execute("SELECT month_utc::text,listings,median_usd FROM mart.vw_price_month")
            assert cur.fetchall()==[('2026-01-01',1,9000)]
            cur.execute("SELECT age_years,listings FROM mart.vw_price_age")
            assert cur.fetchall()==[(6,1)]
            cur.execute("SELECT state,brand,brand_rank FROM mart.vw_state_brand")
            assert cur.fetchall()==[('CA','ford',1)]
            cur.execute("SELECT clean_listings,missing_vin,selected_listings FROM mart.vw_vin_quality")
            assert cur.fetchone()==(1,1,1)
            cur.execute("SELECT count(*) FROM mart.vw_vin_comparison WHERE listings=1")
            assert cur.fetchone()==(3,)
        print('PASS: ingestion, rollback, quality and market/VIN views')
    finally:
        test.close()
finally:
    with db.cursor() as cur:
        cur.execute('DROP DATABASE '+db_name)
    db.close()
