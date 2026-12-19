$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
docker info --format '{{.OSType}}'
if ($LASTEXITCODE -ne 0) { throw 'Start Docker Desktop in Linux mode.' }
docker compose -p craigslist-vehicles-final --env-file .env.example config --quiet
if ($LASTEXITCODE -ne 0) { throw 'Invalid Compose configuration' }
$existing = docker ps -a --filter 'label=com.docker.compose.project=craigslist-vehicles-final' --format '{{.Names}}'
if ($LASTEXITCODE -ne 0 -or $existing) { throw 'Check existing FINAL containers before fresh setup.' }
$volumes = docker volume ls --filter 'name=craigslist-vehicles-final_' --quiet
if ($LASTEXITCODE -ne 0 -or $volumes) { throw 'Check existing FINAL volumes before fresh setup.' }
$busy = Get-NetTCPConnection -State Listen | Where-Object { $_.LocalPort -in 5435,8082,9020,9021,3001 }
if ($busy) { $busy | Format-Table LocalPort,OwningProcess; throw 'FINAL ports in use' }
Write-Host 'PASS FINAL preflight - no services started'
