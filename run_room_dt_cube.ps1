param(
	[string]$ProjectId = "smoke",
	[string]$RoomId = "room2",
	[string]$ImagesDir = "",
	[int]$Max = 0,
	[switch]$Enhanced,

	# Darktable/FFmpeg pipeline
	[string]$Style = "pano_pre_cubemap",
	[string]$DtConfigDir = "",
	[string]$WorkDir = "",
	[int]$Face = 2048,
	[switch]$Ensure2to1,
	[ValidateSet('edge','blur')][string]$PadMode = 'edge',
	[string]$Ffmpeg = $null,
	[string]$DarktableCli = $null,

	# Viewer
	[int]$Port = 8081
)

$ErrorActionPreference = "Stop"

$viewerJob = $null

function Wait-Health([string]$BaseUrl, [int]$MaxRetries = 25) {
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
$base = "http://127.0.0.1:8000"

if (-not $ImagesDir) {
	$ImagesDir = "storage/projects/$ProjectId/rooms/$RoomId"
}
if (-not $WorkDir) {
	$WorkDir = "storage/projects/$ProjectId/rooms/$RoomId/pano/work/dt_pipeline"
}

if ($DtConfigDir) {
	# Crée un configdir DT reproductible (à remplir via import de style dans Darktable)
	if (-not (Test-Path $DtConfigDir)) {
		New-Item -ItemType Directory -Path $DtConfigDir | Out-Null
		Write-Host "DT configdir créé: $DtConfigDir" -ForegroundColor Yellow
		Write-Host "IMPORTANT: importe ton style '$Style' dans ce configdir (Darktable UI -> Styles -> Export/Import)." -ForegroundColor Yellow
	}
}

Write-Host "ImagesDir: $ImagesDir" -ForegroundColor Cyan

Write-Host "Démarrage backend…" -ForegroundColor Yellow
$backendJob = Start-Job -ScriptBlock {
	Set-Location $using:root
	& "C:/Users/icc34/Projet/Immo360/.venv/Scripts/uvicorn.exe" backend.app.main:app --host 0.0.0.0 --port 8000
}
Start-Sleep -Seconds 2
Wait-Health -BaseUrl $base
Write-Host "Backend OK" -ForegroundColor Green

try {
	$py = "C:/Users/icc34/Projet/Immo360/.venv/Scripts/python.exe"

	# 1) Upload + stitch (nouvelle room)
	Write-Host "\n=== STITCH $ProjectId/$RoomId ===" -ForegroundColor Cyan
	$args = @(
		"backend/scripts/smoke_test_backend.py",
		$base,
		"--project", $ProjectId,
		"--room", $RoomId,
		"--dir", $ImagesDir
	)
	if ($Max -gt 0) { $args += @("--max", "$Max") }
	if ($Enhanced) { $args += "--enhanced" }

	& $py @args

	$pano = Join-Path $root "storage/projects/$ProjectId/rooms/$RoomId/pano/pano_8192.jpg"
	if (-not (Test-Path $pano)) {
		throw "Pano 8192 introuvable: $pano"
	}

	# 2) Cubemap RAW (direct depuis pano_8192)
	Write-Host "\n=== CUBEMAP RAW (Python) ===" -ForegroundColor Cyan
	$outRaw = Join-Path $root "viewer-web-cube-v2/cubemap_raw"
	& $py backend/scripts/equirect_to_cubemap.py $pano --out $outRaw --size $Face --quality 92

	# Prépare un cubemap actif pour le viewer V2 (cubemap/)
	function Activate-CubemapFolder([string]$SourceDir) {
		$active = Join-Path $root "viewer-web-cube-v2/cubemap"
		$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
		$backup = Join-Path $root "viewer-web-cube-v2/cubemap_prev_$stamp"
		if (Test-Path $active) {
			Move-Item $active $backup -Force
		}
		New-Item -ItemType Directory -Path $active -Force | Out-Null
		foreach ($f in @("px","nx","py","ny","pz","nz")) {
			Copy-Item (Join-Path $SourceDir "$f.jpg") (Join-Path $active "$f.jpg") -Force
		}
		return $backup
	}

	# 3) Darktable -> FFmpeg -> cubemap
	Write-Host "\n=== CUBEMAP DT (Darktable + FFmpeg) ===" -ForegroundColor Cyan
	$dtOk = $true
	try {
		if ($DarktableCli) {
			$null = Get-Item $DarktableCli -ErrorAction Stop
		} else {
			$null = Get-Command "darktable-cli" -ErrorAction Stop
		}
	} catch { $dtOk = $false }
	try {
		if ($Ffmpeg) {
			$null = Get-Item $Ffmpeg -ErrorAction Stop
		} else {
			$null = Get-Command "ffmpeg" -ErrorAction Stop
		}
	} catch { $dtOk = $false }

	if (-not $dtOk) {
		Write-Host "Darktable-cli et/ou ffmpeg introuvable(s) dans PATH. Skip étape DT." -ForegroundColor Yellow
		$backup = Activate-CubemapFolder -SourceDir $outRaw
		Write-Host "OK: cubemap actif = RAW (backup: $(Split-Path -Leaf $backup))" -ForegroundColor Green
	} else {
		$invoke = @{
			Input   = $pano
			Style   = $Style
			WorkDir = $WorkDir
			Face    = $Face
			PadMode = $PadMode
		}
		if ($DtConfigDir) { $invoke.DtConfigDir = $DtConfigDir }
		if ($Ensure2to1) { $invoke.Ensure2to1 = $true }
		if ($Ffmpeg) { $invoke.Ffmpeg = $Ffmpeg }
		if ($DarktableCli) { $invoke.DarktableCli = $DarktableCli }

		try {
			& "$root/scripts/pano_dt_ffmpeg_pipeline.ps1" @invoke

			# Copie la sortie dt cubemap vers viewer
			$stem = [System.IO.Path]::GetFileNameWithoutExtension($pano)
			$dtCubemap = Join-Path $root "$WorkDir/${stem}_cubemap_${Face}"
			if (-not (Test-Path $dtCubemap)) {
				throw "Cubemap DT introuvable: $dtCubemap"
			}

			$outDt = Join-Path $root "viewer-web-cube-v2/cubemap_dt"
			New-Item -ItemType Directory -Path $outDt -Force | Out-Null

			foreach ($f in @("px","nx","py","ny","pz","nz")) {
				Copy-Item (Join-Path $dtCubemap "$f.jpg") (Join-Path $outDt "$f.jpg") -Force
			}

			$backup = Activate-CubemapFolder -SourceDir $outDt
			Write-Host "\nOK: cubemap actif = DT (backup: $(Split-Path -Leaf $backup))" -ForegroundColor Green
		} catch {
			Write-Host "WARN: étape DT a échoué, on reste sur RAW. Détail: $($_.Exception.Message)" -ForegroundColor Yellow
			$backup = Activate-CubemapFolder -SourceDir $outRaw
			Write-Host "OK: cubemap actif = RAW (backup: $(Split-Path -Leaf $backup))" -ForegroundColor Green
		}
	}

	# 4) Serveur + ouverture viewer
	Write-Host "\nDémarrage serveur viewer sur http://localhost:$Port …" -ForegroundColor Yellow
	$viewerJob = Start-Job -ScriptBlock {
		Set-Location $using:root
		python -m http.server $using:Port
	}
	Start-Sleep -Seconds 1
	Start-Process "http://localhost:$Port/viewer-web-cube-v2/index.html"

	Write-Host "\nTerminé." -ForegroundColor Green
	Write-Host "- RAW cubemap: viewer-web-cube-v2/cubemap_raw" -ForegroundColor Green
	Write-Host "- DT cubemap:  viewer-web-cube-v2/cubemap_dt" -ForegroundColor Green
}
finally {
	Write-Host "\nArrêt backend…" -ForegroundColor Yellow
	Stop-Job $backendJob -ErrorAction SilentlyContinue | Out-Null
	Remove-Job $backendJob -ErrorAction SilentlyContinue | Out-Null

	if ($viewerJob) {
		Write-Host "Arrêt serveur viewer…" -ForegroundColor Yellow
		Stop-Job $viewerJob -ErrorAction SilentlyContinue | Out-Null
		Remove-Job $viewerJob -ErrorAction SilentlyContinue | Out-Null
	}
}