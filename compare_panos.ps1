param(
  [string]$ProjectId = "smoke",
  [string]$RoomId = "room1",
  [int]$Port = 8080
)

$ErrorActionPreference = "Stop"

function Wait-Health([string]$BaseUrl, [int]$MaxRetries = 20) {
  for ($i = 0; $i -lt $MaxRetries; $i++) {
    try {
      $r = Invoke-WebRequest -UseBasicParsing -Uri "$BaseUrl/health" -TimeoutSec 2
      if ($r.StatusCode -eq 200) { return }
    } catch {
      Start-Sleep -Seconds 1
    }
  }
  throw "Backend ne répond pas sur $BaseUrl/health"
}

$root = (Get-Location).Path
$roomDir = Join-Path $root "storage/projects/$ProjectId/rooms/$RoomId"
$inputDir = Join-Path $roomDir "input"
$srcDir = Join-Path $roomDir "input_source"
$panoDir = Join-Path $roomDir "pano"

if (-not (Test-Path $inputDir)) {
  throw "Dossier introuvable: $inputDir"
}

# 0) Prépare une source stable (on n'uploade pas depuis le dossier que le backend écrase)
if (-not (Test-Path $srcDir)) {
  New-Item -ItemType Directory -Path $srcDir | Out-Null
}

$srcCount = (Get-ChildItem $srcDir -File -ErrorAction SilentlyContinue | Where-Object { $_.Extension -match '\.(jpg|jpeg|png|webp)$' }).Count
if ($srcCount -eq 0) {
  Write-Host "Copie des photos de input -> input_source (pour éviter toute perte)…" -ForegroundColor Yellow
  Copy-Item -Path (Join-Path $inputDir "*") -Destination $srcDir -Force
}

$finalSrcCount = (Get-ChildItem $srcDir -File -ErrorAction SilentlyContinue | Where-Object { $_.Extension -match '\.(jpg|jpeg|png|webp)$' }).Count
Write-Host "Source: $srcDir ($finalSrcCount images)" -ForegroundColor Cyan

# 1) Démarre backend
Write-Host "Démarrage backend…" -ForegroundColor Yellow
$backendJob = Start-Job -ScriptBlock {
  Set-Location $using:root
  & "C:/Users/icc34/Projet/Immo360/.venv/Scripts/uvicorn.exe" backend.app.main:app --host 0.0.0.0 --port 8000
}
Start-Sleep -Seconds 2
$base = "http://127.0.0.1:8000"
Wait-Health -BaseUrl $base
Write-Host "Backend OK" -ForegroundColor Green

# 2) Démarre serveur viewer depuis la racine
Write-Host "Démarrage serveur viewer sur http://localhost:$Port …" -ForegroundColor Yellow
$viewerJob = Start-Job -ScriptBlock {
  Set-Location $using:root
  python -m http.server $using:Port
}
Start-Sleep -Seconds 1

function Run-One([int]$Max, [string]$Tag) {
  $py = "C:/Users/icc34/Projet/Immo360/.venv/Scripts/python.exe"

  if ($Max -gt 0) {
    & $py backend/scripts/smoke_test_backend.py --dir $srcDir --max $Max
  } else {
    & $py backend/scripts/smoke_test_backend.py --dir $srcDir
  }

  if (-not (Test-Path $panoDir)) { throw "Pano dir introuvable: $panoDir" }
  $p4096 = Join-Path $panoDir "pano_4096.jpg"
  $p8192 = Join-Path $panoDir "pano_8192.jpg"
  if (-not (Test-Path $p4096)) { throw "Panorama introuvable: $p4096" }

  $out4096 = Join-Path $panoDir "pano_4096_$Tag.jpg"
  $out8192 = Join-Path $panoDir "pano_8192_$Tag.jpg"
  Copy-Item $p4096 $out4096 -Force
  if (Test-Path $p8192) { Copy-Item $p8192 $out8192 -Force }

  Write-Host "Affichage viewer + images ($Tag)…" -ForegroundColor Yellow
  Start-Process "http://localhost:$Port/viewer-web/"
  Start-Process $out4096
  if (Test-Path $out8192) { Start-Process $out8192 }
}

try {
  Write-Host "\n=== RUN 1: SAFE (14) ===" -ForegroundColor Cyan
  Run-One -Max 14 -Tag "14"

  Write-Host "\n=== RUN 2: ALL (26) ===" -ForegroundColor Cyan
  Run-One -Max 0 -Tag "26"

  Write-Host "\nTerminé. Fichiers comparatifs dans: $panoDir" -ForegroundColor Green
  Write-Host "- pano_4096_14.jpg / pano_8192_14.jpg" -ForegroundColor Green
  Write-Host "- pano_4096_26.jpg / pano_8192_26.jpg" -ForegroundColor Green
}
finally {
  Write-Host "\nArrêt backend…" -ForegroundColor Yellow
  Stop-Job $backendJob -ErrorAction SilentlyContinue | Out-Null
  Remove-Job $backendJob -ErrorAction SilentlyContinue | Out-Null

  Write-Host "Arrêt serveur viewer…" -ForegroundColor Yellow
  Stop-Job $viewerJob -ErrorAction SilentlyContinue | Out-Null
  Remove-Job $viewerJob -ErrorAction SilentlyContinue | Out-Null
}
