param(
  [string]$ProjectId = "smoke",
  [string]$RoomId = "room1"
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
$srcDir = Join-Path $roomDir "input_source"
$panoDir = Join-Path $roomDir "pano"

if (-not (Test-Path $srcDir)) {
  throw "Dossier source introuvable: $srcDir (attendu: input_source)"
}

$cnt = (Get-ChildItem $srcDir -File -ErrorAction SilentlyContinue | Where-Object { $_.Extension -match '\.(jpg|jpeg|png|webp)$' }).Count
if ($cnt -lt 8) {
  throw "Pas assez d'images dans input_source: $cnt"
}

Write-Host "Source: $srcDir ($cnt images)" -ForegroundColor Cyan

Write-Host "Démarrage backend…" -ForegroundColor Yellow
$backendJob = Start-Job -ScriptBlock {
  Set-Location $using:root
  & "C:/Users/icc34/Projet/Immo360/.venv/Scripts/uvicorn.exe" backend.app.main:app --host 0.0.0.0 --port 8000
}
Start-Sleep -Seconds 2
$base = "http://127.0.0.1:8000"
Wait-Health -BaseUrl $base
Write-Host "Backend OK" -ForegroundColor Green

try {
  $py = "C:/Users/icc34/Projet/Immo360/.venv/Scripts/python.exe"

  Write-Host "\n=== RUN: 14 photos + ENHANCED ===" -ForegroundColor Cyan
  & $py backend/scripts/smoke_test_backend.py --dir $srcDir --max 14 --enhanced

  $p4096 = Join-Path $panoDir "pano_4096.jpg"
  $p8192 = Join-Path $panoDir "pano_8192.jpg"
  if (-not (Test-Path $p4096)) { throw "Panorama introuvable: $p4096" }

  $out4096 = Join-Path $panoDir "pano_4096_14_enh.jpg"
  $out8192 = Join-Path $panoDir "pano_8192_14_enh.jpg"

  Copy-Item $p4096 $out4096 -Force
  if (Test-Path $p8192) { Copy-Item $p8192 $out8192 -Force }

  Write-Host "\nOK: $out4096" -ForegroundColor Green
  Start-Process $out4096
  if (Test-Path $out8192) { Start-Process $out8192 }
}
finally {
  Write-Host "\nArrêt backend…" -ForegroundColor Yellow
  Stop-Job $backendJob -ErrorAction SilentlyContinue | Out-Null
  Remove-Job $backendJob -ErrorAction SilentlyContinue | Out-Null
}
