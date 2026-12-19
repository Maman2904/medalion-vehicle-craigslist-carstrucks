"""Offline equivalence test of the production window logic on synthetic rows."""
from pathlib import Path
import sqlite3, random
db=sqlite3.connect(':memory:')
db.executescript("""ATTACH ':memory:' AS silver;
CREATE TABLE silver.vehicles_clean(id,vin,price,posting_date,ingested_at,is_valid_price,is_valid_year,is_valid_odometer);""")
sql=(Path(__file__).resolve().parents[1]/'sql/07_create_mart.sql').read_text(encoding='utf8').split('VIN BEGIN',1)[1].split(' AS\n',1)[1].split(';')[0]
rng=random.Random(41)
for case in range(100):
    rows=[(1,None,35,1,1,1,1,1),(2,None,25,1,1,1,1,1),(3,'A',20,1,1,1,1,1),(4,'A',0,2,1,0,1,1)]
    for i in range(5,105):
        rows.append((i,rng.choice([None,'B','C','D']),15,rng.randrange(5),rng.choice([None,1,2]),*[rng.randrange(2) for _ in range(3)]))
    db.execute('DELETE FROM silver.vehicles_clean')
    db.executemany('INSERT INTO silver.vehicles_clean VALUES (?,?,?,?,?,?,?,?)',rows)
    expected={}
    seen,valid=set(),set()
    for i,v,p,d,t,*flags in sorted(rows,key=lambda r:(r[3],r[4] or -1,r[0]),reverse=True):
        if all(flags):
            expected[i]=(v is None,v is None or v not in seen,v is None or v not in valid)
            valid.add(v)
        seen.add(v)
    assert expected=={r[0]:r[3:] for r in db.execute(sql)}
print('PASS 100 synthetic sets, SQLite ranking logic only')
