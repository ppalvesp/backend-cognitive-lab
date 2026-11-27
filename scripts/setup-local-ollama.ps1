# Setup script for 100% local Qwen3 8B + BGE-M3 embeddings on RTX 4070 (12 GB VRAM)
# Usage: powershell -ExecutionPolicy Bypass -File .\scripts\setup-local-ollama.ps1

$ErrorActionPreference = "Stop"

Write-Host "==> Verificando Ollama local..." -ForegroundColor Cyan
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
    Write-Host "Ollama não encontrado no PATH. Instalando via winget..." -ForegroundColor Yellow
    winget install --id Ollama.Ollama -e --accept-source-agreements --accept-package-agreements
    $ollamaPath = "$env:LOCALAPPDATA\Programs\Ollama"
    if (Test-Path $ollamaPath) {
        $env:Path = "$ollamaPath;$env:Path"
    }
}

Write-Host "==> Baixando modelo de embeddings multilíngue bge-m3 (~560 MB)..." -ForegroundColor Cyan
ollama pull bge-m3

Write-Host "==> Baixando modelo tutor Qwen3 8B (~5.2 GB — cabe com folga nos 12 GB da RTX 4070)..." -ForegroundColor Cyan
ollama pull qwen3:8b

Write-Host "==> Reindexando chunks oficiais no PostgreSQL pgvector com bge-m3..." -ForegroundColor Cyan
try {
    $res = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8001/api/v1/tutor/reindex"
    Write-Host ("Reindexação concluída: " + ($res | ConvertTo-Json -Compress)) -ForegroundColor Green
} catch {
    Write-Host "API local não estava rodando na porta 8001 no momento; ela reindexará quando subir." -ForegroundColor Yellow
}

Write-Host "`nPronto! O Tutor IA agora usa Qwen3 8B + BGE-M3 localmente via Ollama." -ForegroundColor Green
