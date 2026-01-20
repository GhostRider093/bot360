param(
  [string]$InputPano = "storage/projects/smoke/rooms/room1/pano/pano_8192.jpg",
  [string]$QuadJson = "",
  [int]$FaceSize = 2048,
  [int]$Quality = 92,
  [string]$OutDir = "viewer-web-cube-v2/cubemap",
  [switch]$PublishSite,
  [switch]$WhiteBackground
)

$ErrorActionPreference = "Stop"

$repo = (Resolve-Path ".").Path
$pyBackend = Join-Path $repo "backend/.venv/Scripts/python.exe"
$pyRoot = Join-Path $repo ".venv/Scripts/python.exe"
# Env Python 3.12 (recommandé) si présent
$py312 = Join-Path $repo ".venv312/Scripts/python.exe"
# Prefer repo-root .venv (workspace-configured) then backend/.venv.
$py = $py312
if (-not (Test-Path $py)) { $py = $pyRoot }
if (-not (Test-Path $py)) { $py = $pyBackend }
if (-not (Test-Path $py)) { throw "Python venv introuvable: .venv ou backend/.venv" }
Write-Host "[make_cubemap_v2] Python: $py" -ForegroundColor DarkGray

$inPath = (Resolve-Path $InputPano).Path

# Si pas de quad fourni, on prend un preset à côté de la pano si présent.
if ([string]::IsNullOrWhiteSpace($QuadJson)) {
  $candidate = "$inPath.quad.json"
  if (Test-Path $candidate) { $QuadJson = $candidate }
}

$tmpCrop = [System.IO.Path]::ChangeExtension($inPath, $null) + "_crop.jpg"

if (-not [string]::IsNullOrWhiteSpace($QuadJson)) {
  $quadPath = (Resolve-Path $QuadJson).Path
  Write-Host "[make_cubemap_v2] Apply quad: $quadPath" -ForegroundColor Cyan
  & $py backend/scripts/quad_crop.py $inPath --apply-quad $quadPath --output $tmpCrop --quality 95
  $srcForCube = $tmpCrop
} else {
  Write-Host "[make_cubemap_v2] No quad json provided; using pano as-is." -ForegroundColor Yellow
  $srcForCube = $inPath
}

Write-Host "[make_cubemap_v2] Source: $srcForCube" -ForegroundColor Cyan
$padMode = "edge"
$extraArgs = @()
if ($WhiteBackground) {
  # Analyse + suppression visuelle des zones noires (pôles/bords) en fond blanc.
  $padMode = "white"
  $extraArgs += "--auto-crop-black-bands"
  $extraArgs += "--fill-black-with-white"
}

& $py backend/scripts/equirect_to_cubemap.py $srcForCube --pad-to-2to1 --pad-mode $padMode --out $OutDir --size $FaceSize --quality $Quality --open " " @extraArgs

if ($PublishSite) {
  Write-Host "[make_cubemap_v2] Publish to site/ ..." -ForegroundColor Cyan
  & (Join-Path $repo 'scripts/publish_site.ps1') -Project smoke -Room room1 -PanoSize 4096
}

Write-Host "[make_cubemap_v2] Done. Open viewer: http://127.0.0.1:5173/viewer-web-cube-v2/index.html" -ForegroundColor Green
