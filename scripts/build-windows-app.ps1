<#
.SYNOPSIS
    Pipeline completo de empacotamento do Aplicativo Nativo Windows (Backend Cognitive Lab).
    Gera o motor sidecar bcl-engine.exe (PyInstaller), exporta o bundle estático offline
    do frontend (Next.js) e compila o binário nativo Rust + Instalador Padronizado NSIS (.exe).
#>
$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$MingwPkg = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\MartinStorsjo.LLVM-MinGW.UCRT*" -Directory -ErrorAction SilentlyContinue | Select-Object -First 1
if ($MingwPkg) {
    $MingwBinDir = (Get-ChildItem $MingwPkg.FullName -Filter "clang.exe" -Recurse | Select-Object -First 1).DirectoryName
    foreach ($pair in @(
        @{ Src = "clang.exe"; Dst = "clang-cl.exe" },
        @{ Src = "llvm-ar.exe"; Dst = "llvm-lib.exe" },
        @{ Src = "ld.lld.exe"; Dst = "lld-link.exe" }
    )) {
        $dstPath = Join-Path $MingwBinDir $pair.Dst
        if (-not (Test-Path $dstPath)) {
            Copy-Item (Join-Path $MingwBinDir $pair.Src) $dstPath -Force
        }
    }
    $env:PATH = "$env:USERPROFILE\.cargo\bin;$MingwBinDir;$env:PATH"
} else {
    $env:PATH = "$env:USERPROFILE\.cargo\bin;$env:PATH"
}

Write-Host "=================================================================" -ForegroundColor Cyan
Write-Host " [1/4] Compilando Sidecar Nativo Python (bcl-engine.exe --onedir)" -ForegroundColor Cyan
Write-Host "=================================================================" -ForegroundColor Cyan
Push-Location (Join-Path $RepoRoot "apps\api")
& ".\.venv\Scripts\pyinstaller.exe" bcl-engine.spec --noconfirm --clean
if ($LASTEXITCODE -ne 0) { throw "Falha ao compilar bcl-engine.exe" }
Pop-Location

Write-Host "=================================================================" -ForegroundColor Cyan
Write-Host " [2/4] Exportando Bundle Estático Offline da UI (apps/web/out)" -ForegroundColor Cyan
Write-Host "=================================================================" -ForegroundColor Cyan
Push-Location (Join-Path $RepoRoot "apps\web")
npm.cmd run build
if ($LASTEXITCODE -ne 0) { throw "Falha ao exportar apps/web/out" }
Pop-Location

Write-Host "=================================================================" -ForegroundColor Cyan
Write-Host " [3/4] Gerando Ícones Multi-Resolução (.ico) e Arte NSIS (.bmp)" -ForegroundColor Cyan
Write-Host "=================================================================" -ForegroundColor Cyan
Push-Location $RepoRoot
& ".\apps\api\.venv\Scripts\python.exe" ".\scripts\generate_installer_assets.py"
npx.cmd tauri icon ".\apps\web\public\icons\icon-512.png" -o ".\src-tauri\icons"
if ($LASTEXITCODE -ne 0) { throw "Falha ao gerar ícones Tauri" }

Write-Host "=================================================================" -ForegroundColor Cyan
Write-Host " [4/4] Compilando Binário Rust Tauri v2 + Instalador NSIS (.exe)" -ForegroundColor Cyan
Write-Host "=================================================================" -ForegroundColor Cyan
$LocalKeyFile = Join-Path $env:USERPROFILE ".tauri\bcl-updater.key"
$LocalPassFile = Join-Path $env:USERPROFILE ".tauri\bcl-updater.pass"
if (-not $env:TAURI_SIGNING_PRIVATE_KEY -and (Test-Path $LocalKeyFile)) {
    $env:TAURI_SIGNING_PRIVATE_KEY = (Get-Content $LocalKeyFile -Raw).Trim()
    if (-not $env:TAURI_SIGNING_PRIVATE_KEY_PASSWORD -and (Test-Path $LocalPassFile)) {
        $env:TAURI_SIGNING_PRIVATE_KEY_PASSWORD = (Get-Content $LocalPassFile -Raw).Trim()
    }
}
npx.cmd tauri build --bundles nsis --ci
if ($LASTEXITCODE -ne 0) { throw "Falha ao compilar Tauri NSIS installer" }

$OutDir = Join-Path $RepoRoot "dist-installer"
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$NsisArtifacts = Get-ChildItem ".\src-tauri\target\release\bundle\nsis\*-setup.exe"
foreach ($Installer in $NsisArtifacts) {
    Copy-Item $Installer.FullName -Destination (Join-Path $OutDir $Installer.Name) -Force
    Write-Host "Instalador pronto em: $(Join-Path $OutDir $Installer.Name)" -ForegroundColor Green
}
Pop-Location
