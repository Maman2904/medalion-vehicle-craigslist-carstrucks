"""Offline checks for the repository and recorded demo snapshot."""
import ast, json, re, subprocess, sys
from pathlib import Path
root = Path(__file__).resolve().parents[1]
def check(ok, label):
    if not ok:
        raise SystemExit('FAIL: '+label)
for path in root.rglob('*.py'):
    if not any(x in path.parts for x in ('.venv','private','logs')):
        ast.parse(path.read_text(encoding='utf8'),filename=str(path))
for args in [['-m','unittest','discover','-s','tests','-p','check_*offline.py'],
             ['tests/check_vin.py'],['dashboard/test.py']]:
    subprocess.run([sys.executable,'-B',*args],cwd=root,check=True)
views=re.findall(r'CREATE OR REPLACE VIEW mart\.(\w+)',(root/'sql/07_create_mart.sql').read_text(encoding='utf8'))
check(len(set(views))==11,'11 views')
sql=(root/'dashboard/install.py').read_text(encoding='utf8')
check(set(re.findall(r'mart\.(vw_\w+)',sql))<=set(views),'dashboard sources')
runs=json.loads((root/'evidence/runs.json').read_text())
a,b=[x for x in runs if len(x['successful_tasks'])==5]
for key in ['sha256','batch_id','snapshot_rows']:
    check(a['bronze'][key]==b['bronze'][key],key)
check(a['bronze']['inserted_rows']==295451 and b['bronze']['inserted_rows']==0 and b['bronze']['reused'],'replay')
check(a['validation']==b['validation'] and b['validation']['clean_rows']==281104,'quality')
vin=(root/'evidence/vin.txt').read_text().splitlines()
rows=[[v.strip() for v in x.split('|')] for x in vin if re.match(r'\s*[123]\. ',x)]
check([int(x[1]) for x in rows]==[281104,200029,200200],'methods')
check(all(int(x[1])==int(x[2])+int(x[3]) for x in rows),'VIN coverage')
print('PASS: Python syntax, 11 views, dashboard references, recorded runs and VIN reconciliation')
compose=(root/'docker-compose.yaml').read_text(encoding='utf8')
project='craigslist-vehicles-final'
check('name: '+project in compose,'project name')
for path in ('Preflight-Final.ps1','Start-Final.ps1','Check-Final.ps1','dashboard/Install.ps1'):
    check(project in (root/path).read_text(encoding='utf8'),path)
for volume in ('postgres-db-volume','metabase-data-volume','minio-data-volume'):
    check('name: '+project+'_'+volume in compose,volume)
check('medallion_vehicles_v4' in (root/'dags/medallion_vehicles_dag.py').read_text(encoding='utf8'),'DAG identity')
print('PASS: FINAL scripts, volumes and DAG identity')
