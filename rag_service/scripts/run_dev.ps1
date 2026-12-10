# Start the SANAD Dual RAG stack for local development.
#   .\scripts\run_dev.ps1            # database + API
#   .\scripts\run_dev.ps1 -DbOnly    # database only (run scripts from the host)
param([switch]$DbOnly, [int]$ApiPort = 8000, [switch]$AllowPending)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

Write-Host "1/4 Starting PostgreSQL + pgvector..."
docker compose up -d db
if ($LASTEXITCODE -ne 0) { throw "docker compose failed - is Docker Desktop running?" }

Write-Host "2/4 Checking Ollama and models..."
try {
    $tags = (Invoke-RestMethod "http://localhost:11434/api/tags" -TimeoutSec 5).models.name
} catch { throw "Ollama is not reachable on http://localhost:11434 - start it first." }
foreach ($m in @("bge-m3", "qwen2.5:3b")) {
    if (-not ($tags | Where-Object { $_ -like "$m*" })) { throw "Missing Ollama model '$m'. Run: ollama pull $m" }
}

$count = docker exec sanad_rag_db psql -U sanad -d sanad -tAc "select count(*) from legal_chunks" 2>$null
if (-not $count -or [int]$count -eq 0) {
    Write-Warning "legal_chunks is empty. Build and index the corpora first (see README: 'Reproduce from scratch')."
}

if ($DbOnly) { Write-Host "Database is up. Done."; return }

Write-Host "3/4 Building and starting the API..."
$env:API_PORT = "$ApiPort"
if ($AllowPending) { $env:ALLOW_PENDING_SOURCES = "1" }
docker compose up -d --build api
if ($LASTEXITCODE -ne 0) { throw "API container failed to start" }

Write-Host "4/4 Waiting for /v1/health..."
for ($i = 0; $i -lt 30; $i++) {
    try {
        $h = Invoke-RestMethod "http://localhost:$ApiPort/v1/health" -TimeoutSec 3
        Write-Host ("API ready on port {0}: status={1}, sources={2}, auth={3}" -f $ApiPort, $h.status, $h.legal_sources, $h.auth)
        return
    } catch { Start-Sleep -Seconds 2 }
}
throw "API did not become healthy; see: docker logs sanad_rag_api"
