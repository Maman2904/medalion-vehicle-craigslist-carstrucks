$ErrorActionPreference = 'Stop'
$mb = 'craigslist-vehicles-final-metabase-1'
$running = docker inspect --format '{{.State.Running}}' $mb
if ($LASTEXITCODE -ne 0 -or $running -ne 'true') { throw 'Start Metabase FINAL first.' }
$folder = Join-Path $PSScriptRoot 'private'
New-Item -ItemType Directory -Force -Path $folder | Out-Null
$mode = "install"
docker run --rm -it --network "container:$mb" --cap-drop ALL --security-opt no-new-privileges --mount "type=bind,source=$PSScriptRoot,target=/app41,readonly" --mount "type=bind,source=$folder,target=/private" --entrypoint python apache/airflow:2.8.1 -B /app41/install.py $mode
if ($LASTEXITCODE -ne 0) { throw 'Installation incomplete. See the message above.' }
$idDemo = (Get-Content -Raw (Join-Path $folder 'dashboard.json') | ConvertFrom-Json).id
if ($idDemo -match '^[0-9]+$') { Start-Process "http://localhost:3001/dashboard/$idDemo" }
