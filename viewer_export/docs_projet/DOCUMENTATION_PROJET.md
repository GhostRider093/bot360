````markdown
# 📚 DOCUMENTATION COMPLÈTE DU PROJET VIEWER 360°

> **Date de création** : 20 janvier 2026  
> **Objectif** : Viewer 360° immobilier haute qualité, développé FROM SCRATCH (sans bibliothèque externe)

---

## 🏗️ ARCHITECTURE DU PROJET

```
viewer360/
├── index.html              # Page d'accueil
├── viewer.html             # Viewer équirectangulaire (version de base)
├── viewer_cubemap.html     # Viewer Cube Map (version pro - 1228 lignes)
├── css/
│   └── style.css           # Styles globaux
├── js/
│   ├── main.js             # Point d'entrée principal
│   ├── viewer360.js        # Classe principale Viewer360
│   ├── webgl-engine.js     # Moteur WebGL from scratch
│   ├── shader-sources.js   # Shaders GLSL (vertex + fragment)
│   ├── controls.js         # Gestion des contrôles (souris, touch, inertie)
│   └── math-utils.js       # Utilitaires mathématiques (matrices, conversions)
├── cubemap/                # Faces 2048x2048 - Pano 1
├── cubemap2/               # Faces 2048x2048 - Pano 2
├── cubemap3/               # Faces 2048x2048 - pano_8192_autocrop4_matchcouloir_pad2to1_blur.jpg
├── cubemap4/               # Faces 2048x2048 - pano_8192_autocrop_pad2to1.jpg
├── cubemap5/               # Faces 2048x2048 - pano_8192_autocrop_bands_pad2to1_blur.jpg
├── cubemap6/               # Faces 2048x2048 - pano_8192_crop._crop_pad2to1 (2).jpg
├── cubemap7/               # Faces 2048x2048 - pano_8192_pad2to1 (2).jpg
├── cubemap8/               # Faces 2048x2048 - pano_8192_pad2to1.jpg
├── cubemap9/               # Faces 2048x2048 - pano_8192_redfix_before_aspectfix.jpg
├── cubemap10/              # Faces 2048x2048 - pano_8192_redfix_crop_pad2to1.jpg
└── cubemap11/              # Faces 2048x2048 - pano_8192_width10240_stretch.jpg
```

---

## 🎯 SCRIPTS PYTHON DE CONVERSION

### `convert_batch.py` - Conversion batch équirectangulaire → Cube Map

**Fonctionnalités :**
- Conversion de 9 panoramas équirectangulaires en faces de cube
- **Résolution** : 2048×2048 par face
- **Qualité JPEG** : 98% avec `subsampling=0` (maximum)
- **Interpolation bilinéaire** pour qualité optimale

**Algorithme d'interpolation bilinéaire :**
```python
def bilinear_interpolate(img_array, x, y):
    # Calcul des 4 pixels voisins
    x0, x1 = floor(x), min(floor(x) + 1, w - 1)
    y0, y1 = floor(y), min(floor(y) + 1, h - 1)
    
    # Poids d'interpolation
    wx = x - x0
    wy = y - y0
    
    # Interpolation bilinéaire
    result = (1 - wy) * (1 - wx) * img[y0, x0] + \
             (1 - wy) * wx * img[y0, x1] + \
             wy * (1 - wx) * img[y1, x0] + \
             wy * wx * img[y1, x1]
```

**Orientations des 6 faces :**
```python
face_orientations = {
    'front':  {'forward': (0, 0, -1), 'right': (1, 0, 0),  'up': (0, 1, 0)},
    'back':   {'forward': (0, 0, 1),  'right': (-1, 0, 0), 'up': (0, 1, 0)},
    'right':  {'forward': (1, 0, 0),  'right': (0, 0, 1),  'up': (0, 1, 0)},
    'left':   {'forward': (-1, 0, 0), 'right': (0, 0, -1), 'up': (0, 1, 0)},
    'top':    {'forward': (0, 1, 0),  'right': (1, 0, 0),  'up': (0, 0, 1)},
    'bottom': {'forward': (0, -1, 0), 'right': (1, 0, 0),  'up': (0, 0, -1)},
}
```

### `convert_to_cubemap.py` - Conversion unitaire
Script individuel pour convertir un seul panorama.

### `check_sizes.py` - Vérification des tailles
Script pour vérifier que toutes les faces sont bien en 2048×2048.

---

## 🖥️ MOTEUR WEBGL (webgl-engine.js)

### Classe `WebGLEngine` - 350 lignes

**Initialisation :**
- Support WebGL 2.0 avec fallback WebGL 1.0
- Filtrage anisotropique (qualité texture maximale)
- Extensions : `EXT_texture_filter_anisotropic`, `OES_texture_float`

**Fonctionnalités clés :**
```javascript
// Création de la sphère (pour panorama équirectangulaire)
createSphereGeometry(radius = 1, segments = 64)
// → Génère vertices, texCoords, indices pour la sphère

// Chargement texture avec mipmaps
loadTexture(url) 
// → Support des dimensions non-puissance de 2
// → Filtrage anisotropique si disponible

// Rendu
render(projectionMatrix, viewMatrix, params)
// → params: { distortionK1, distortionK2, sharpness }
```

---

## 🎨 SHADERS GLSL (shader-sources.js)

### Vertex Shader
```glsl
attribute vec3 aPosition;
attribute vec2 aTexCoord;
uniform mat4 uProjectionMatrix;
uniform mat4 uViewMatrix;
varying vec2 vTexCoord;
varying vec3 vPosition;

void main() {
    vTexCoord = aTexCoord;
    vPosition = aPosition;
    gl_Position = uProjectionMatrix * uViewMatrix * vec4(aPosition, 1.0);
}
```

### Fragment Shader - Avec correction de distorsion
```glsl
// Conversion coordonnées 3D sphère → UV équirectangulaire
vec2 sphereToEquirectangular(vec3 pos) {
    vec3 n = normalize(pos);
    float longitude = atan(n.z, n.x);
    float latitude = asin(clamp(n.y, -1.0, 1.0));
    
    vec2 uv;
    uv.x = (longitude / PI + 1.0) * 0.5;
    uv.y = (latitude / (PI * 0.5) + 1.0) * 0.5;
    return uv;
}

// Correction de distorsion radiale (barrel/pincushion)
vec2 correctDistortion(vec2 uv, float k1, float k2) {
    vec2 center = vec2(0.5, 0.5);
    vec2 delta = uv - center;
    float r2 = dot(delta, delta);
    float r4 = r2 * r2;
    float factor = 1.0 + k1 * r2 + k2 * r4;
    return center + delta * factor;
}
```

---

## 🎮 CONTRÔLES (controls.js)

### Classe `ViewerControls` - 279 lignes

**Configuration par défaut :**
```javascript
{
    fov: 90,              // Field of View
    fovMin: 30,
    fovMax: 120,
    mouseSensitivity: 0.15,
    touchSensitivity: 0.25,
    zoomSensitivity: 0.5,
    inertia: 0.92,
    inertiaDamping: 0.95,
    pitchMin: -π/2 + 0.1,
    pitchMax: π/2 - 0.1
}
```

**Événements supportés :**
- 🖱️ **Souris** : drag pour rotation, molette pour zoom
- 📱 **Touch** : 1 doigt = rotation, 2 doigts = pinch zoom
- **Inertie** : mouvement fluide après relâchement

---

## 📐 UTILITAIRES MATHÉMATIQUES (math-utils.js)

```javascript
const MathUtils = {
    degToRad: (degrees) => degrees * Math.PI / 180,
    radToDeg: (radians) => radians * 180 / Math.PI,
    clamp: (value, min, max) => Math.max(min, Math.min(max, value)),
    lerp: (a, b, t) => a + (b - a) * t,
    smoothstep: (a, b, t) => ...,
    
    // Matrice de projection perspective 4x4
    createPerspectiveMatrix: (fov, aspect, near, far) => Float32Array[16],
    
    // Matrice de rotation (yaw + pitch) 4x4
    createRotationMatrix: (yaw, pitch) => Float32Array[16],
    
    multiplyMatrices: (a, b) => Float32Array[16],
    createIdentityMatrix: () => Float32Array[16]
}
```

---

## 🖼️ VIEWER CUBE MAP (viewer_cubemap.html)

### Interface complète - 1228 lignes

**Barre supérieure :**
- Boutons de taille : S (640×360), M (1280×720), L (1600×900), XL (1920×1080), Plein écran
- Navigation : ◀ Préc / Pano X / Y / Suiv ▶
- Rating : 👍 OK / 👎 Pas OK
- Export JSON

**Barre inférieure :**
- Slider FOV (30° - 120°)
- Slider Distorsion (-100 à +100)
- Slider Limite inclinaison (0° - 90°)
- Bouton verrouillage pitch 🔒/🔓
- Slider Ratio (16:5 à 16:10)
- Zone de notes

**Shaders Cube Map :**
```glsl
// Vertex
uniform mat4 uProjection;
uniform mat4 uView;
varying vec3 vDirection;

void main() {
    vDirection = aPosition;
    gl_Position = uProjection * uView * vec4(aPosition, 1.0);
}

// Fragment avec correction distorsion
uniform samplerCube uCubemap;
uniform float uDistortion;

void main() {
    vec3 dir = normalize(vDirection);
    float r = length(dir.xy);
    float r2 = r * r;
    float r4 = r2 * r2;
    float factor = 1.0 + uDistortion * r2 + uDistortion * 0.5 * r4;
    vec3 correctedDir = normalize(vec3(dir.xy * factor, dir.z));
    gl_FragColor = textureCube(uCubemap, correctedDir);
}
```

**Système de sauvegarde :**
- LocalStorage pour persistance des notes/ratings
- Export JSON avec tous les paramètres par panorama :
  - FOV, distorsion, limite pitch, ratio
  - Notes textuelles
  - Rating (good/bad)
  - Timestamp

**Raccourcis clavier :**
- `Entrée` : Suivant + Export auto
- `→` : Suivant
- `←` : Précédent  
- `Échap` : Quitter plein écran

---

## 📁 PANORAMAS SOURCE (dossier pano/)

**52 fichiers** dont :
- `pano_8192*.jpg` - Résolution 8192px de large
- `pano_4096*.jpg` - Résolution 4096px de large
- Fichiers `.tif` pour traitement dans Darktable

**Correspondance cubemaps :**
| Cubemap | Source |
|---------|--------|
| cubemap3 | pano_8192_autocrop4_matchcouloir_pad2to1_blur.jpg |
| cubemap4 | pano_8192_autocrop_pad2to1.jpg |
| cubemap5 | pano_8192_autocrop_bands_pad2to1_blur.jpg |
| cubemap6 | pano_8192_crop._crop_pad2to1 (2).jpg |
| cubemap7 | pano_8192_pad2to1 (2).jpg |
| cubemap8 | pano_8192_pad2to1.jpg |
| cubemap9 | pano_8192_redfix_before_aspectfix.jpg |
| cubemap10 | pano_8192_redfix_crop_pad2to1.jpg |
| cubemap11 | pano_8192_width10240_stretch.jpg |

---

## ✅ ÉTAT ACTUEL (20 janvier 2026)

### Terminé :
- [x] Moteur WebGL from scratch (sans bibliothèque externe)
- [x] Viewer équirectangulaire avec projection sphérique
- [x] Viewer Cube Map avec 11 panoramas
- [x] Conversion batch avec interpolation bilinéaire
- [x] Faces 2048×2048 haute qualité (JPEG 98%)
- [x] Contrôles souris/touch avec inertie
- [x] Correction de distorsion optique (barrel/pincushion)
- [x] Système de notation et notes
- [x] Export JSON des évaluations
- [x] Interface complète avec sliders

### Technologies utilisées :
- **WebGL 1.0/2.0** (natif, pas de Three.js ni bibliothèque)
- **GLSL** shaders custom
- **Python 3** avec NumPy et Pillow
- **HTML/CSS/JS** vanilla

---

## 🚀 COMMANDES UTILES

```bash
# Vérifier les tailles des cubemaps
python check_sizes.py

# Convertir tous les panoramas en cubemaps
python convert_batch.py

# Lancer un serveur local pour tester
python -m http.server 8000
# Puis ouvrir http://localhost:8000/viewer360/viewer_cubemap.html
```

---

## 📝 NOTES

Ce projet a été développé **from scratch** sans utiliser :
- ❌ Marzipano
- ❌ Pannellum
- ❌ Three.js
- ❌ A-Frame
- ❌ Photo-Sphere-Viewer

L'objectif était de comprendre et maîtriser complètement le rendu 360° WebGL pour une application immobilière professionnelle.

````