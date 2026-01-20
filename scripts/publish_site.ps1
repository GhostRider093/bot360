param(
  [string]$Project = "smoke",
  [string]$Room = "room1",
  [ValidateSet('4096','8192')][string]$PanoSize = "4096",
  [string]$RepoRoot = ""
)

$ErrorActionPreference = 'Stop'

if ([string]::IsNullOrWhiteSpace($RepoRoot)) {
  $RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
} else {
  $RepoRoot = (Resolve-Path $RepoRoot).Path
}

$srcPano = Join-Path $RepoRoot ("storage/projects/$Project/rooms/$Room/pano/pano_$PanoSize.jpg")
$dstPano = Join-Path $RepoRoot ("site/pano/assets/pano_$PanoSize.jpg")

$srcCube = Join-Path $RepoRoot 'viewer-web-cube-v2/cubemap'
$dstCube = Join-Path $RepoRoot 'site/cube-v2/cubemap'

$srcCubeViewer = Join-Path $RepoRoot 'viewer-web-cube-v2'
$dstCubeViewer = Join-Path $RepoRoot 'site/cube-v2/viewer'

$dstTourDir = Join-Path $RepoRoot 'site/tour'
$dstTourJson = Join-Path $dstTourDir 'tour.json'

Write-Host "[publish_site] RepoRoot: $RepoRoot" -ForegroundColor Cyan

if (-not (Test-Path $srcPano)) {
  throw "Pano source introuvable: $srcPano"
}
if (-not (Test-Path $srcCube)) {
  throw "Cubemap source introuvable: $srcCube"
}

New-Item -ItemType Directory -Force -Path (Split-Path $dstPano) | Out-Null
New-Item -ItemType Directory -Force -Path $dstCube | Out-Null
New-Item -ItemType Directory -Force -Path $dstCubeViewer | Out-Null
New-Item -ItemType Directory -Force -Path $dstTourDir | Out-Null

# 1) Pano
Copy-Item -Force $srcPano $dstPano

# 2) Cubemap faces
"px","nx","py","ny","pz","nz" | ForEach-Object {
  $src = Join-Path $srcCube ("$_.jpg")
  $dst = Join-Path $dstCube ("$_.jpg")
  if (-not (Test-Path $src)) { throw "Face manquante: $src" }
  Copy-Item -Force $src $dst
}

# 3) Viewer cubemap V2 (html+js+asset)
Copy-Item -Force (Join-Path $srcCubeViewer 'index.html') (Join-Path $dstCubeViewer 'index.html')
Copy-Item -Force (Join-Path $srcCubeViewer 'viewer-v2.js') (Join-Path $dstCubeViewer 'viewer-v2.js')
if (Test-Path (Join-Path $srcCubeViewer 'assets/logo.png')) {
  Copy-Item -Force (Join-Path $srcCubeViewer 'assets/logo.png') (Join-Path $dstCubeViewer 'logo.png')
}

# 4) Tour (Marzipano) — on ne recopie PAS viewer-web/index.html (il dépend du backend).
# On se contente de mettre à jour site/tour/tour.json pour pointer sur la pano publiée.

$tour = @{
  scenes = @(
    @{
      id = $Room
      title = "Panorama Facebook - $Room"
      panoramaUrl = "../pano/assets/pano_$PanoSize.jpg"
    }
  )
}

$tour | ConvertTo-Json -Depth 6 | Set-Content -Path $dstTourJson -Encoding UTF8

Write-Host "[publish_site] OK" -ForegroundColor Green
Write-Host "  Pano  -> $dstPano" -ForegroundColor DarkGray
Write-Host "  Cube  -> $dstCube" -ForegroundColor DarkGray
Write-Host "  Tour  -> $dstTourDir" -ForegroundColor DarkGray
Write-Host "  CubeV2-> $dstCubeViewer" -ForegroundColor DarkGray
