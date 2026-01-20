# Fonctionnement réussi — pano_8192_crop._crop_pad2to1

## Fichier (copie)
- Image : `Fonctionnement réussi/pano_8192_crop._crop_pad2to1.jpg`

## Origine (source de vérité)
- Source : `storage/projects/couloir/rooms/couloir/pano/pano_8192_crop._crop_pad2to1.jpg`
- Taille : ~3,0 Mo
- Dernière modification (fichier source) : 2026-01-08 16:02:29

## Contexte projet
- Projet : `couloir`
- Room : `couloir`
- Dossier room : `storage/projects/couloir/rooms/couloir/`

## Capture & sélection des images (avant stitch)
### Upload
Fichier : `storage/projects/couloir/rooms/couloir/upload.json`
- `uploadedAt` : 2026-01-07T09:40:34Z
- `count` : 25 photos disponibles
- `enhanced` : false
- `preprocess` : false
- `normalize_srgb` : true

### Session (ordre + yaw + hfov)
Fichier : `storage/projects/couloir/rooms/couloir/session.json`
- Profil : `corridor`
- `n_selected` : 8 (1 rangée, pas ~45°)
- `offset` : 17 (sélection dans la séquence upload)
- `fov_h` : 70°
- `preprocess` : false
- `normalize_srgb` : false

Photos sélectionnées (avec yaw imposé) :
- IMG_20260107_100241.jpg — yaw 0°
- IMG_20260107_100256.jpg — yaw 45°
- IMG_20260107_100311.jpg — yaw 90°
- IMG_20260107_100107.jpg — yaw 135°
- IMG_20260107_100119.jpg — yaw 180°
- IMG_20260107_100135.jpg — yaw 225°
- IMG_20260107_100153.jpg — yaw 270°
- IMG_20260107_100214.jpg — yaw 315°

## Pré-traitement AVANT stitch (ce qui a été fait / pas fait)
Fichier : `storage/projects/couloir/rooms/couloir/logs/stitch.log`
- Preprocess (OpenCV) : **désactivé** (`Preprocess disabled`)
- Normalisation d’entrée pour Hugin : **désactivée** (`Input normalization disabled; using images as-is for Hugin.`)

### Note importante (normalisation sRGB)
- La requête d’upload enregistrée dans `upload.json` indique `normalize_srgb: true`.
- La `session.json` de cette room indique `normalize_srgb: false`.
- Le `stitch.log` du run qui a produit `pano_8192.jpg` indique explicitement : *"Input normalization disabled; using images as-is for Hugin."*

Conclusion : pour le run documenté par le log, **Hugin a stitché à partir des images “as-is”**, sans étape de normalisation en amont.
Si tu veux un pipeline 100% sans ambiguïté, le plus robuste est de relancer un stitch en fixant un seul endroit “source de vérité” (upload flags ou session) et de conserver le log associé.

## Stitch (Hugin CLI) — pipeline utilisé
Source : `storage/projects/couloir/rooms/couloir/logs/stitch.log`

Étapes :
1) `pto_gen` : génération du `.pto`
2) Application de `session.json` : yaw / hfov imposés (stitch plus déterministe)
3) `cpfind` : recherche de points de contrôle
4) `autooptimiser` : optimisation géométrique
5) `nona` : rendu des tuiles `.tif`
6) `enblend` : blending final

Artefacts notables dans le log (à connaître, mais sortie exploitable) :
- `enblend: warning: images do not overlap; they will be combined without blending`

Fichiers clés générés :
- `.pto` : `storage/projects/couloir/rooms/couloir/work/project*.pto`
- Rendu : `storage/projects/couloir/rooms/couloir/work/pano000*.tif`
- Blend : `storage/projects/couloir/rooms/couloir/work/blended.tif`
- Pano finale :
  - `storage/projects/couloir/rooms/couloir/pano/pano_8192.jpg` (sortie équirect 2:1)
  - `storage/projects/couloir/rooms/couloir/pano/pano_4096.jpg` (version web)

## Post-traitement APRÈS stitch (origine du fichier pad2to1)
Le nom du fichier indique une chaîne de post-traitement :

1) **Crop** (quad/preset)
- Fichier : `storage/projects/couloir/rooms/couloir/pano/pano_8192_crop.jpg`
- Preset : `storage/projects/couloir/rooms/couloir/pano/pano_8192_crop.jpg.quad.json`

2) **Crop supplémentaire** (intermédiaire)
- Fichier : `storage/projects/couloir/rooms/couloir/pano/pano_8192_crop._crop.jpg`

3) **Padding vers 2:1** (pour compat conversion cubemap)
- Fichier final : `storage/projects/couloir/rooms/couloir/pano/pano_8192_crop._crop_pad2to1.jpg`

Interprétation (basée sur le comportement du script `backend/scripts/equirect_to_cubemap.py`) :
- Si l’image n’est plus exactement 2:1 après crop, on applique `--pad-to-2to1` (par défaut `--pad-mode edge`) pour atteindre $H \approx W/2$.
- Le script génère alors automatiquement un fichier `*_pad2to1.jpg` à côté de la source.

### Pourquoi il y a `crop._crop` dans le nom ?
Le suffixe `._crop` suggère qu’un crop a été appliqué une seconde fois (ou via une étape automatique/outil différent) avant le padding 2:1.
Le dépôt contient un preset quad pour le premier crop (`pano_8192_crop.jpg.quad.json`), mais le “2ᵉ crop” n’a pas de commande historisée dans un fichier de log dédié : on le constate uniquement via la présence du fichier intermédiaire `pano_8192_crop._crop.jpg`.

## Visualisation (sites/viewers utilisés)
### V1 — Équirect (Marzipano)
- Viewer : `viewer-web/`
- Source chargée par `viewer-web/tour.json` via une URL fichier local `../storage/.../pano_8192_crop._crop_pad2to1.jpg`
- Accès (serveur statique) : http://127.0.0.1:8080/viewer-web/

### V2 — Cubemap (Three.js)
- Viewer : `viewer-web-cube-v2/`
- Cubemap : `viewer-web-cube-v2/cubemap/{px,nx,py,ny,pz,nz}.jpg`
- Accès (serveur statique) : http://127.0.0.1:8080/viewer-web-cube-v2/

## Résumé “méthode” (en une phrase)
Capture (25 photos) → sélection 8 photos + yaw imposés (corridor, 45°) → stitch Hugin sans preprocess ni normalisation d’entrée → pano 8192×4096 → crop (preset quad) → recrop → padding 2:1 → affichage V1 (Marzipano) et conversion V2 (cubemap 6 faces).

## Reproduction (commandes typiques)
> Objectif : régénérer la cubemap V2 à partir de l’image pad2to1.

```powershell
# Convertir l'équirect vers cubemap (faces 2048) dans viewer-web-cube-v2/cubemap
& "backend/.venv/Scripts/python.exe" "backend/scripts/equirect_to_cubemap.py" \
  "storage/projects/couloir/rooms/couloir/pano/pano_8192_crop._crop_pad2to1.jpg" \
  --out "viewer-web-cube-v2/cubemap" --size 2048 --quality 92

# Servir le repo (si besoin)
python -m http.server 8080

# Ouvrir le viewer V2
Start-Process "http://127.0.0.1:8080/viewer-web-cube-v2/"
```

---
Dernière mise à jour : 2026-01-09
