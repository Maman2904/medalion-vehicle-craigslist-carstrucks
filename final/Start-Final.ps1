$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
function Invoke-VehicleCompose {
    & docker compose -p craigslist-vehicles-final @args
    if ($LASTEXITCODE -ne 0) { throw "Compose failed. Check logs before continuing." }
}
if (!(Test-Path .env)) { throw "Create .env from .env.example first" }
.\Preflight-Final.ps1
foreach ($key in '_AIRFLOW_WWW_USER_PASSWORD','MINIO_ACCESS_KEY','MINIO_SECRET_KEY') {
    if (!(Select-String -LiteralPath .env -Pattern "^$key=\S+" -Quiet)) {throw "Set $key in .env first"}
}
New-Item -ItemType Directory -Force -Path data,logs,plugins,notebooks | Out-Null
Invoke-VehicleCompose config --quiet
foreach ($volume in 'postgres-db-volume','minio-data-volume','metabase-data-volume') {
    docker volume create "craigslist-vehicles-final_$volume"
    if ($LASTEXITCODE -ne 0) { throw "Could not create $volume" }
}
Invoke-VehicleCompose up -d --wait --wait-timeout 180 postgres redis
$exists = Invoke-VehicleCompose exec -T postgres psql -U airflow -Atc "SELECT 1 FROM pg_database WHERE datname='medallion_vehicles'"
if ($exists -ne '1') {
    Invoke-VehicleCompose exec -T postgres createdb -U airflow medallion_vehicles
}
foreach ($file in '01_create_schemas','02_create_bronze','03_create_silver','05_create_gold','08_create_ingestion_manifest') {
    Get-Content -Raw -Encoding UTF8 "sql/$file.sql" | docker compose -p craigslist-vehicles-final exec -T postgres psql -U airflow -d medallion_vehicles -v ON_ERROR_STOP=1
    if ($LASTEXITCODE -ne 0) { throw "SQL failed: $file" }
}
Invoke-VehicleCompose up -d --wait --wait-timeout 600 airflow-webserver airflow-worker airflow-scheduler airflow-triggerer minio
Invoke-VehicleCompose exec -T airflow-scheduler airflow dags list-import-errors
Invoke-VehicleCompose exec -T airflow-worker python /opt/airflow/project/tests/check_v4_postgres.py
Write-Host "FINAL ready: http://localhost:8082 - trigger manually"
