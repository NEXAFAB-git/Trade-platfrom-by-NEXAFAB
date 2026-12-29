param([switch]$InitializeSampleData)
$ErrorActionPreference = "Stop"

$platformDir = Join-Path $PSScriptRoot ".local\saleor-platform"
if (-not (Test-Path (Join-Path $platformDir "docker-compose.yml"))) {
    if (Test-Path $platformDir) { Remove-Item -Recurse -Force $platformDir }
    git clone --depth 1 https://github.com/saleor/saleor-platform.git $platformDir
    if ($LASTEXITCODE -ne 0) { throw "Could not clone official Saleor Platform repository." }
}

$override = Join-Path $platformDir "impex-poc.override.yml"
@'
services:
  api:
    image: ghcr.io/saleor/saleor:3.23.56
  worker:
    image: ghcr.io/saleor/saleor:3.23.56
'@ | Set-Content -Encoding utf8 $override

Push-Location $platformDir
try {
    docker compose -f docker-compose.yml -f impex-poc.override.yml pull
    if ($LASTEXITCODE -ne 0) { throw "Saleor image pull failed." }

    docker compose -f docker-compose.yml -f impex-poc.override.yml run --rm api python3 manage.py migrate
    if ($LASTEXITCODE -ne 0) { throw "Saleor database migrations failed." }

    if ($InitializeSampleData) {
        docker compose -f docker-compose.yml -f impex-poc.override.yml run --rm api python3 manage.py populatedb --createsuperuser
        if ($LASTEXITCODE -ne 0) { throw "Saleor sample-data initialization failed." }
    }

    docker compose -f docker-compose.yml -f impex-poc.override.yml up -d
    if ($LASTEXITCODE -ne 0) { throw "Saleor services failed to start." }
    Write-Host "Saleor POC API: http://localhost:8000/graphql/"
    Write-Host "Saleor Dashboard: http://localhost:9000"
    Write-Host "Mailpit: http://localhost:8025"
    Write-Host "Local sample admin (only if initialized): admin@example.com / admin"
    Write-Warning "Disposable local development only. Never expose these credentials or this stack to the public internet."
}
finally {
    Pop-Location
}
