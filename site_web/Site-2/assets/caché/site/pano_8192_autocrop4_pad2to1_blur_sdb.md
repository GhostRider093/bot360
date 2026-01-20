# Partiellement réussi — SDB — pano_8192_autocrop4_pad2to1_blur

## Fichier (copie “cas réussi”)
- Image : `Fonctionnement réussi/pano_8192_autocrop4_pad2to1_blur_sdb.jpg`

## Origine (source projet)
- Projet : `storage/projects/sdb/rooms/sdb/`
- Pano stitchée (source) : `storage/projects/sdb/rooms/sdb/pano/pano_8192.jpg`

## Référence
On prend **le cas Couloir** comme référence : l’objectif est d’obtenir un rendu plus “propre” aux pôles (haut/bas) avec un **fond flouté** plutôt qu’un étirement de bord.

## Pipeline (identique dans l’esprit au couloir)
1. **Stitch** (Hugin) → `pano_8192.jpg`.
2. **Nettoyage + cadrage** : auto-crop des bords noirs (4 côtés) pour retirer les zones vides.
3. **Retour au format 2:1** : padding vertical **en mode blur** (fond flouté) pour retrouver exactement H = W/2.
4. **Viewer V2** : conversion équirect → cubemap (6 faces) dans `viewer-web-cube-v2/cubemap/`.

## Détails du post-traitement
- Auto-crop détecté : `top=62px`, `bottom=4px`, `left=0px`, `right=0px`
- Taille : `8192x4096` → `8192x4030` après crop
- Puis padding vertical vers `8192x4096` (2:1)
- Mode padding : `blur` (fond flouté + image nette centrée)

## Commande utilisée (reproductible)
```powershell
& "backend\.venv\Scripts\python.exe" "backend\scripts\equirect_to_cubemap.py" \
  "storage\projects\sdb\rooms\sdb\pano\pano_8192.jpg" \
  --auto-crop-black-borders \
  --pad-to-2to1 --pad-mode blur \
  --write-processed "storage\projects\sdb\rooms\sdb\pano\pano_8192_autocrop4_pad2to1_blur.jpg" \
  --out "viewer-web-cube-v2\cubemap" \
  --size 2048 --quality 92
```

## Commentaire (qualité)
- Cette version reprend l’idée “couloir”: **pôles plus agréables** grâce au flou.
- Limite: on observe des **déformations** (impression “arrondie/courbée”), surtout sur les lignes droites et selon la zone regardée (projection 360° + conversion cubemap).
