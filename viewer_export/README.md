# Viewer 360° Cubemap

Viewer WebGL pour panoramas 360° au format cubemap.

## Structure

```
viewer_export/
├── index.html          ← Page principale
├── css/
│   └── style.css       ← Styles
├── js/
│   ├── main.js         ← Point d'entrée
│   ├── viewer360.js    ← Classe principale
│   ├── webgl-engine.js ← Moteur de rendu WebGL
│   ├── shader-sources.js ← Shaders GLSL
│   ├── controls.js     ← Contrôles souris/tactile/gyroscope
│   └── math-utils.js   ← Utilitaires mathématiques
└── cubemap/
    ├── right.jpg       ← Face droite (+X)
    ├── left.jpg        ← Face gauche (-X)
    ├── top.jpg         ← Face haut (+Y)
    ├── bottom.jpg      ← Face bas (-Y)
    ├── front.jpg       ← Face avant (+Z)
    └── back.jpg        ← Face arrière (-Z)
```

## Utilisation

### Local (avec serveur HTTP)
```bash
python -m http.server 8080
# Ouvrir http://localhost:8080
```

### Sur un serveur web
Copier le dossier entier sur votre serveur.

## Personnalisation

### Changer le panorama
Remplacer les 6 images dans `cubemap/` par vos propres faces cubemap (2048×2048 recommandé).

### Contrôles
- **Souris** : Cliquer-glisser pour naviguer
- **Molette** : Zoom
- **Tactile** : Glisser pour naviguer, pincer pour zoomer
- **Gyroscope** : Actif sur mobile (bouton dans l'interface)

## Format cubemap

Les 6 faces doivent être nommées :
- `right.jpg` (droite)
- `left.jpg` (gauche)
- `top.jpg` (haut)
- `bottom.jpg` (bas)
- `front.jpg` (avant)
- `back.jpg` (arrière)

Taille recommandée : 2048×2048 pixels, JPEG qualité 95-98%.

## Compatibilité

- Chrome, Firefox, Edge, Safari
- iOS Safari, Android Chrome
- WebGL 1.0 requis
