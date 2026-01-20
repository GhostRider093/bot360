# Script de test complet backend Visio Immo 360
Write-Host "=== Test Backend Visio Immo 360 ===" -ForegroundColor Cyan

# 1. Verifier Hugin
Write-Host "`n[1/4] Verification Hugin..." -ForegroundColor Yellow
$huginTools = @('pto_gen', 'cpfind', 'autooptimiser', 'nona', 'enblend')
$huginOK = $true
foreach ($tool in $huginTools) {
    $cmd = Get-Command $tool -ErrorAction SilentlyContinue
    if ($cmd) {
        Write-Host "  OK $tool trouve" -ForegroundColor Green
    } else {
        Write-Host "  KO $tool manquant" -ForegroundColor Red
        $huginOK = $false
    }
}

if (-not $huginOK) {
    Write-Host "`nHugin incomplet. Redemarrez le PC ou ajoutez au PATH" -ForegroundColor Red
    exit 1
}

# 2. Lancer le backend
Write-Host "`n[2/4] Demarrage du backend..." -ForegroundColor Yellow
$backendJob = Start-Job -ScriptBlock {
    Set-Location $using:PWD
    & "C:/Users/icc34/Projet/Immo360/.venv/Scripts/uvicorn.exe" backend.app.main:app --host 0.0.0.0 --port 8000
}
Start-Sleep -Seconds 3

# Verifier que le backend repond
$maxRetries = 10
$retries = 0
$backendReady = $false
while ($retries -lt $maxRetries) {
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:8000/health" -TimeoutSec 2 -ErrorAction Stop
        if ($response.StatusCode -eq 200) {
            Write-Host "  OK Backend demarre" -ForegroundColor Green
            $backendReady = $true
            break
        }
    } catch {
        Start-Sleep -Seconds 1
        $retries++
    }
}

if (-not $backendReady) {
    Write-Host "  KO Backend ne repond pas" -ForegroundColor Red
    Stop-Job $backendJob
    Remove-Job $backendJob
    exit 1
}

# 3. Executer le smoke test
Write-Host "`n[3/4] Execution du smoke test..." -ForegroundColor Yellow
$realInputDir = Join-Path $PWD "storage/projects/smoke/rooms/room1/input"
$useReal = $false
if (Test-Path $realInputDir) {
    $count = (Get-ChildItem $realInputDir -File -ErrorAction SilentlyContinue | Where-Object { $_.Extension -match '\.(jpg|jpeg|png|webp)$' }).Count
    if ($count -ge 8) {
        $useReal = $true
        Write-Host "  Utilisation des vraies photos: $realInputDir ($count fichiers)" -ForegroundColor Green
    }
}

if ($useReal) {
    & "C:/Users/icc34/Projet/Immo360/.venv/Scripts/python.exe" backend/scripts/smoke_test_backend.py --dir $realInputDir
} else {
    & "C:/Users/icc34/Projet/Immo360/.venv/Scripts/python.exe" backend/scripts/smoke_test_backend.py
}

# 4. Nettoyer
Write-Host "`n[4/4] Nettoyage..." -ForegroundColor Yellow
Stop-Job $backendJob
Remove-Job $backendJob
Write-Host "  OK Backend arrete" -ForegroundColor Green

Write-Host "`n=== Test termine ===" -ForegroundColor Cyan
