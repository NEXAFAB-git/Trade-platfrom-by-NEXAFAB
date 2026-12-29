$ErrorActionPreference = "Stop"
$platformDir = Join-Path $PSScriptRoot ".local\saleor-platform"
if (-not (Test-Path (Join-Path $platformDir "docker-compose.yml"))) {
    Write-Host "Saleor POC stack has not been cloned here."
    exit 0
}
Push-Location $platformDir
try {
    docker compose -f docker-compose.yml -f impex-poc.override.yml down
    if ($LASTEXITCODE -ne 0) { throw "Could not stop Saleor POC services." }
}
finally {
    Pop-Location
}
