// Viewer cubique V2 — Three.js (CubeTexture)
// Objectif: confort visuel (viewer immo), pas de photogrammétrie.

// ===============================
// SCÈNE & RENDERER
// ===============================
const scene = new THREE.Scene();

const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.setSize(window.innerWidth, window.innerHeight);
document.body.appendChild(renderer.domElement);

// ===============================
// CAMÉRA — RÉGLAGES IMPÉRATIFS
// ===============================
// Important: dans Three.js, camera.fov = FOV VERTICAL.
// Sur un écran très large, un même FOV vertical donne un HFOV énorme,
// ce qui crée l'effet "tout rond" / "écrasé horizontalement".
//
// Solution: piloter un HFOV (horizontal) cible, puis convertir en VFOV.
//
// MODE VISITE IMMOBILIÈRE (Nodalview-like)
// HFOV initial : 70° (grand angle archi, profondeur)
// HFOV range   : 45° (zoom in) à 90° (dézoom max)
//
// Relation: HFOV_effectif = HFOV_base / zoom
// Pour HFOV_initial = 70° avec zoom_initial = 1.0:
//   HFOV_base = 70°
const HFOV_BASE = 70;

// Limites STRICTES pour visite immobilière premium
const HFOV_MIN = 45;  // zoom in max (perception focalisée)
const HFOV_MAX = 90;  // dézoom max (grand angle)

// Clamp zoom correspondant aux limites HFOV
const ZOOM_MIN = HFOV_BASE / HFOV_MAX; // correspond à HFOV_MAX (dézoom max)
const ZOOM_MAX = HFOV_BASE / HFOV_MIN; // correspond à HFOV_MIN (zoom in max)

// Zoom initial = 1.0 => HFOV confortable de 55° (pas de distorsion)
let zoom = 1.0;

// Caméra perspective
const camera = new THREE.PerspectiveCamera(
  75, // remplacé par updateFov() juste après
  window.innerWidth / window.innerHeight,
  0.1,
  1000
);

// La cubemap est un fond: la caméra est à l'origine.
// Une petite valeur évite certains edge-cases WebGL au centre exact.
camera.position.set(0, 0, 0.01);

function updateFov() {
  // Convertit zoom -> HFOV effectif, clamp, puis convertit HFOV -> VFOV.
  const hfovEffectiveDeg = THREE.MathUtils.clamp(HFOV_BASE / zoom, HFOV_MIN, HFOV_MAX);
  const hfov = THREE.MathUtils.degToRad(hfovEffectiveDeg);
  const aspect = Math.max(0.001, camera.aspect || (window.innerWidth / Math.max(1, window.innerHeight)));
  const vfov = 2 * Math.atan(Math.tan(hfov / 2) / aspect);
  camera.fov = THREE.MathUtils.radToDeg(vfov);
  camera.updateProjectionMatrix();
}
updateFov();

// ===============================
// CUBEMAP LOADING (6 faces)
// ===============================
// Format attendu: px nx py ny pz nz
// Si l'orientation est inversée (gauche/droite, haut/bas), il faudra
// permuter les fichiers, mais on ne repasse pas en équirectangulaire.
const loader = new THREE.CubeTextureLoader();

function getQueryParam(name) {
  try {
    const url = new URL(window.location.href);
    return url.searchParams.get(name);
  } catch {
    return null;
  }
}

// Permet de servir plusieurs cubemaps (ex: /cubemap_5175/) sans copier le viewer.
const cubemapDir = (getQueryParam('cubemap') || 'couloir4_cube').replace(/^[./\\]+/, '').replace(/[\\]+/g, '/');
const cacheBuster = getQueryParam('t');

loader.setPath(cubemapDir.endsWith('/') ? cubemapDir : `${cubemapDir}/`);
scene.background = loader.load([
  `px.jpg${cacheBuster ? `?t=${encodeURIComponent(cacheBuster)}` : ''}`,
  `nx.jpg${cacheBuster ? `?t=${encodeURIComponent(cacheBuster)}` : ''}`,
  `py.jpg${cacheBuster ? `?t=${encodeURIComponent(cacheBuster)}` : ''}`,
  `ny.jpg${cacheBuster ? `?t=${encodeURIComponent(cacheBuster)}` : ''}`,
  `pz.jpg${cacheBuster ? `?t=${encodeURIComponent(cacheBuster)}` : ''}`,
  `nz.jpg${cacheBuster ? `?t=${encodeURIComponent(cacheBuster)}` : ''}`,
]);

// ===============================
// ORIENTATION DE VUE (yaw/pitch)
// ===============================
// On contrôle l'orientation via lon/lat (en degrés) puis lookAt.
// lat = pitch (vertical), lon = yaw (horizontal)
let lon = 0;
let lat = 0;

// Limites verticales strictes (mode immobilier)
// ±5° : évite les vues plafond/sol extrêmes
const LAT_MIN = -5.0;
const LAT_MAX = 5.0;

// Navigation fluide: on interpole vers une cible (stabilité / confort)
let targetLon = lon;
let targetLat = lat;
const SMOOTHING = 0.18; // 0..1 (plus grand = plus réactif)

// ===============================
// CONTROLES SOURIS
// ===============================
let isDragging = false;
let lastX = 0;
let lastY = 0;

renderer.domElement.addEventListener('mousedown', (e) => {
  isDragging = true;
  lastX = e.clientX;
  lastY = e.clientY;
});

window.addEventListener('mouseup', () => {
  isDragging = false;
});

window.addEventListener('mousemove', (e) => {
  if (!isDragging) return;

  const dx = e.clientX - lastX;
  const dy = e.clientY - lastY;

  // Sensibilité: valeurs simples, stables.
  targetLon -= dx * 0.10;
  targetLat += dy * 0.10;

  // Clamp vertical strict (confort + éviter poles)
  targetLat = THREE.MathUtils.clamp(targetLat, LAT_MIN, LAT_MAX);

  lastX = e.clientX;
  lastY = e.clientY;
});

// ===============================
// ZOOM (MOLETTE)
// ===============================
// On agit sur "zoom" (variable), puis on recalcule le FOV effectif.
// IMPORTANT: limiter le dézoom (zoom trop bas => FOV trop grand).
// Le clamp FOV_MAX protège déjà, mais on garde aussi un clamp zoom.
window.addEventListener('wheel', (e) => {
  // Empêche le scroll de page.
  e.preventDefault();

  // Ajustement linéaire simple (stable). Si besoin on ajustera le feeling.
  zoom += e.deltaY * 0.001;
  zoom = THREE.MathUtils.clamp(zoom, ZOOM_MIN, ZOOM_MAX);
  updateFov();
}, { passive: false });

// ===============================
// RENDER LOOP
// ===============================
const tmpTarget = new THREE.Vector3();

function animate() {
  requestAnimationFrame(animate);

  // Smoothing vers la cible (navigation "stable")
  lon = lon + (targetLon - lon) * SMOOTHING;
  lat = lat + (targetLat - lat) * SMOOTHING;

  // Convertit lon/lat -> direction
  const phi = THREE.MathUtils.degToRad(90 - lat);
  const theta = THREE.MathUtils.degToRad(lon);

  tmpTarget.set(
    Math.sin(phi) * Math.cos(theta),
    Math.cos(phi),
    Math.sin(phi) * Math.sin(theta)
  );

  camera.lookAt(tmpTarget);
  renderer.render(scene, camera);
}

animate();

// ===============================
// RESIZE
// ===============================
window.addEventListener('resize', () => {
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(window.innerWidth, window.innerHeight);
  updateFov();
});
