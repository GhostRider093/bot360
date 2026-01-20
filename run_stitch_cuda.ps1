# Immo360 - Pipeline Stitch Optimise CUDA
# Pretraitement CUDA + Hugin Stitch + Cubemap + Viewer Export
# Optimise pour RTX 4070 SUPER

param(
    [Parameter(Mandatory=$true)]
    [string]$InputDir,
    
    [string]$OutputName = "pano_output",
    
    [ValidateSet("smartphone_1x", "smartphone_ultrawide", "smartphone_generic", "none")]
    [string]$Profile = "smartphone_1x",
    
    [switch]$SkipPreprocess,
    
    [int]$CubeSize = 2048,
    
    [switch]$NoCuda
)

# === CONFIGURATION ===
$ROOT = "C:\Users\icc34\Projet\Immo360"
$PYTHON = "$ROOT\.venv\Scripts\python.exe"
$SCRIPTS = "$ROOT\backend\scripts"
$STORAGE = "$ROOT\storage\processed"
$VIEWER_EXPORT = "$ROOT\viewer_export"

# Creer les dossiers de travail
$WORK_DIR = "$STORAGE\$OutputName"
$PREPROCESS_DIR = "$WORK_DIR\preprocessed"
$STITCH_DIR = "$WORK_DIR\stitch"
$CUBEMAP_DIR = "$VIEWER_EXPORT\cubemap"

New-Item -ItemType Directory -Force -Path $PREPROCESS_DIR | Out-Null
New-Item -ItemType Directory -Force -Path $STITCH_DIR | Out-Null
New-Item -ItemType Directory -Force -Path $CUBEMAP_DIR | Out-Null

Write-Host ""
Write-Host "========================================"
Write-Host "  IMMO360 - Pipeline Stitch CUDA"
Write-Host "========================================"
Write-Host ""

Write-Host "[CONFIG]"
Write-Host "  Input:   $InputDir"
Write-Host "  Output:  $OutputName"
Write-Host "  Profile: $Profile"
Write-Host "  CUDA:    $(-not $NoCuda)"
Write-Host ""

# === ETAPE 1 : PRETRAITEMENT ===
if (-not $SkipPreprocess) {
    Write-Host ""
    Write-Host "[ETAPE 1/4] Pretraitement CUDA..."
    
    $inputPath = if ([System.IO.Path]::IsPathRooted($InputDir)) { $InputDir } else { "$ROOT\$InputDir" }
    $images = Get-ChildItem -Path $inputPath -Filter "*.jpg" | Select-Object -ExpandProperty FullName
    
    if ($images.Count -eq 0) {
        Write-Host "[ERREUR] Aucune image trouvee dans $inputPath"
        exit 1
    }
    
    Write-Host "  $($images.Count) images a traiter..."
    
    $cudaFlag = if ($NoCuda) { "--no-cuda" } else { "" }
    
    # Construire la liste d'images entre guillemets
    $imageList = ($images | ForEach-Object { "`"$_`"" }) -join " "
    
    # Executer le pretraitement
    $cmd = "& `"$PYTHON`" `"$SCRIPTS\preprocess_cuda.py`" $imageList -o `"$PREPROCESS_DIR`" -p $Profile $cudaFlag"
    
    Invoke-Expression $cmd
    
    if ($LASTEXITCODE -ne 0) {
        Write-Host "[ERREUR] Pretraitement echoue"
        exit 1
    }
} else {
    Write-Host ""
    Write-Host "[ETAPE 1/4] Pretraitement ignore (--SkipPreprocess)"
    $PREPROCESS_DIR = if ([System.IO.Path]::IsPathRooted($InputDir)) { $InputDir } else { "$ROOT\$InputDir" }
}

# === ETAPE 2 : STITCHING HUGIN ===
Write-Host ""
Write-Host "[ETAPE 2/4] Stitching Hugin..."

$preprocessedImages = Get-ChildItem -Path $PREPROCESS_DIR -Filter "*.jpg" | Select-Object -ExpandProperty FullName

if ($preprocessedImages.Count -eq 0) {
    Write-Host "[ERREUR] Aucune image pretraitee trouvee"
    exit 1
}

Write-Host "  $($preprocessedImages.Count) images a assembler..."

$PTO_FILE = "$STITCH_DIR\project.pto"
$PANO_PREFIX = "$STITCH_DIR\pano"
$PANO_OUTPUT = "$STITCH_DIR\pano_8192.jpg"

# 1. Generer le fichier PTO
Write-Host "  -> pto_gen..."
$ptoArgs = @("-o", $PTO_FILE) + $preprocessedImages
& pto_gen @ptoArgs 2>&1 | Out-Null

# 2. Trouver les points de controle
Write-Host "  -> cpfind (detection points de controle)..."
& cpfind -o $PTO_FILE $PTO_FILE 2>&1 | Out-Null

# 3. Nettoyer les mauvais points
Write-Host "  -> cpclean..."
& cpclean -o $PTO_FILE $PTO_FILE 2>&1 | Out-Null

# 4. Trouver les lignes verticales/horizontales
Write-Host "  -> linefind..."
& linefind -o $PTO_FILE $PTO_FILE 2>&1 | Out-Null

# 5. Optimiser le placement
Write-Host "  -> autooptimiser..."
& autooptimiser -a -m -l -s -o $PTO_FILE $PTO_FILE 2>&1 | Out-Null

# 6. Definir la sortie (equirectangulaire 8192x4096)
Write-Host "  -> Configuration sortie 8192x4096..."
& pano_modify --canvas=8192x4096 --crop=AUTO -o $PTO_FILE $PTO_FILE 2>&1 | Out-Null

# 7. Generer les images warped (nona)
Write-Host "  -> nona (warping)..."
& nona -o $PANO_PREFIX $PTO_FILE 2>&1 | Out-Null

# 8. Fusionner (enblend)
Write-Host "  -> enblend (fusion)..."
$warpedTiffs = Get-ChildItem -Path $STITCH_DIR -Filter "pano*.tif" | Select-Object -ExpandProperty FullName
$PANO_TIFF = "$STITCH_DIR\pano_final.tif"
& enblend -o $PANO_TIFF @warpedTiffs 2>&1 | Out-Null

# 9. Convertir en JPEG
Write-Host "  -> Conversion JPEG..."
$convertScript = "import cv2; img=cv2.imread(r'$PANO_TIFF'); cv2.imwrite(r'$PANO_OUTPUT', img, [cv2.IMWRITE_JPEG_QUALITY, 95]) if img is not None else print('Erreur lecture TIFF')"
& $PYTHON -c $convertScript

if (-not (Test-Path $PANO_OUTPUT)) {
    Write-Host "[ERREUR] Panorama non genere"
    exit 1
}

$panoSize = [math]::Round((Get-Item $PANO_OUTPUT).Length / 1MB, 2)
Write-Host "  OK Panorama genere: $PANO_OUTPUT ($panoSize MB)"

# === ETAPE 3 : CONVERSION CUBEMAP ===
Write-Host ""
Write-Host "[ETAPE 3/4] Conversion Cubemap..."

& $PYTHON "$SCRIPTS\equirect_to_cubemap.py" $PANO_OUTPUT --out $CUBEMAP_DIR --size $CubeSize --quality 92

if ($LASTEXITCODE -ne 0) {
    Write-Host "[AVERTISSEMENT] Conversion cubemap avec erreurs"
}

# Renommer les faces pour le viewer (px->right, nx->left, py->top, ny->bottom, pz->front, nz->back)
$faceMapping = @{
    "px" = "right"
    "nx" = "left"
    "py" = "top"
    "ny" = "bottom"
    "pz" = "front"
    "nz" = "back"
}

foreach ($old in $faceMapping.Keys) {
    $new = $faceMapping[$old]
    $oldPath = "$CUBEMAP_DIR\$old.jpg"
    $newPath = "$CUBEMAP_DIR\$new.jpg"
    if (Test-Path $oldPath) {
        Move-Item -Path $oldPath -Destination $newPath -Force
    }
}

# Verifier les 6 faces
$faces = @("right", "left", "top", "bottom", "front", "back")
$facesOK = 0
foreach ($face in $faces) {
    if (Test-Path "$CUBEMAP_DIR\$face.jpg") {
        $facesOK++
    }
}
Write-Host "  OK Cubemap: $facesOK/6 faces generees dans viewer_export\cubemap"

# === ETAPE 4 : RAPPORT ===
Write-Host ""
Write-Host "[ETAPE 4/4] Generation du rapport..."

$report = @{
    timestamp = (Get-Date -Format "yyyy-MM-dd HH:mm:ss")
    input_dir = $InputDir
    output_name = $OutputName
    profile = $Profile
    images_count = $preprocessedImages.Count
    pano_path = $PANO_OUTPUT
    cubemap_dir = $CUBEMAP_DIR
    cuda_enabled = (-not $NoCuda)
}

$reportJson = $report | ConvertTo-Json -Depth 3
$reportJson | Out-File -FilePath "$WORK_DIR\stitch_report.json" -Encoding UTF8

Write-Host ""
Write-Host "========================================"
Write-Host "  PIPELINE TERMINE !"
Write-Host "========================================"
Write-Host ""
Write-Host "Resultats:"
Write-Host "  Panorama equirect: $PANO_OUTPUT"
Write-Host "  Cubemap:           $CUBEMAP_DIR"
Write-Host "  Viewer:            $VIEWER_EXPORT\index.html"
Write-Host ""
Write-Host "Pour visualiser:"
Write-Host "  cd $VIEWER_EXPORT"
Write-Host "  python -m http.server 8080"
Write-Host "  -> http://localhost:8080"
Write-Host ""
