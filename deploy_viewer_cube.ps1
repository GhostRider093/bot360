param(
    [Parameter(Mandatory=$true)]
    [string]$ServerHost,
    
    [Parameter(Mandatory=$true)]
    [string]$ServerUser,
    
    [string]$ServerPath = "/var/www/html/viewer360",
    
    [string]$ServerPort = "22"
)

$ErrorActionPreference = "Stop"

Write-Host "=== Déploiement Viewer Cubique 360° ===" -ForegroundColor Cyan
Write-Host "Serveur: $ServerUser@$ServerHost:$ServerPort" -ForegroundColor Gray
Write-Host "Destination: $ServerPath" -ForegroundColor Gray
Write-Host ""

# Préparation du package
$tempDir = ".\tmp\deploy_$(Get-Date -Format 'yyyyMMdd_HHmmss')"
New-Item -ItemType Directory -Path $tempDir -Force | Out-Null

Write-Host "[1/5] Copie des fichiers du viewer..." -ForegroundColor Yellow
Copy-Item "viewer-web-cube-v2\index.html" "$tempDir\"
Copy-Item "viewer-web-cube-v2\viewer-v2.js" "$tempDir\"
Copy-Item "viewer-web-cube-v2\fleche.svg" "$tempDir\" -ErrorAction SilentlyContinue

Write-Host "[2/5] Copie du cubemap couloir4_8k..." -ForegroundColor Yellow
New-Item -ItemType Directory -Path "$tempDir\couloir4_8k_cube" -Force | Out-Null
Copy-Item "viewer-web-cube-v2\couloir4_8k_cube\*.jpg" "$tempDir\couloir4_8k_cube\"

Write-Host "[3/5] Création de l'archive..." -ForegroundColor Yellow
$zipPath = ".\tmp\viewer360_deploy.zip"
Compress-Archive -Path "$tempDir\*" -DestinationPath $zipPath -Force

Write-Host "[4/5] Transfert SSH vers $ServerHost..." -ForegroundColor Yellow
Write-Host "Commandes à exécuter:" -ForegroundColor Cyan
Write-Host ""
Write-Host "# 1. Transférer l'archive:" -ForegroundColor Green
Write-Host "scp -P $ServerPort '$zipPath' ${ServerUser}@${ServerHost}:/tmp/viewer360_deploy.zip" -ForegroundColor White
Write-Host ""
Write-Host "# 2. Sur le serveur, extraire et configurer:" -ForegroundColor Green
Write-Host "ssh -p $ServerPort ${ServerUser}@${ServerHost}" -ForegroundColor White
Write-Host "sudo mkdir -p $ServerPath" -ForegroundColor White
Write-Host "sudo unzip -o /tmp/viewer360_deploy.zip -d $ServerPath" -ForegroundColor White
Write-Host "sudo chown -R www-data:www-data $ServerPath" -ForegroundColor White
Write-Host "sudo chmod -R 755 $ServerPath" -ForegroundColor White
Write-Host ""
Write-Host "# 3. Accéder au viewer:" -ForegroundColor Green
Write-Host "http://$ServerHost/viewer360/index.html?cubemap=couloir4_8k_cube" -ForegroundColor White
Write-Host ""

Write-Host "[5/5] Package prêt: $zipPath" -ForegroundColor Green
Write-Host ""
Write-Host "Veux-tu que je lance le transfert automatiquement ? (O/N)" -ForegroundColor Cyan
