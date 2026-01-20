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
// Important: ici le FOV est un paramètre de NAVIGATION (zoom/dézoom),
// pas le FOV de capture.
//
// Relation imposée:
//   FOV_effectif = FOV_base / zoom
// Avec:
//   zoom_initial = 0.64
//   FOV_effectif_confort = 72°
// Donc:
//   FOV_base = 72 * 0.64 = 46.08°
const FOV_BASE = 72 * 0.64; // 46.08° (≈46)

// Garde-fous: limiter le dézoom (FOV trop large = inconfort / fish-eye)
// NOTE: ces limites sont sur le FOV effectif (après conversion zoom→FOV).
const FOV_MIN = 45;
const FOV_MAX = 90;

// Zoom (variable) — plus petit => FOV plus grand (dézoom)
let zoom = 0.64; // sera recalé via FOV initial ci-dessous

function readInitialFovDeg() {
  // Permet de tester rapidement (ex: ?fov=80)
  const sp = new URLSearchParams(window.location.search);
  const raw = sp.get('fov');
  const n = raw ? Number(raw) : NaN;
  if (!Number.isFinite(n)) return 80; // FOV initial par défaut (plus large)
  return THREE.MathUtils.clamp(n, FOV_MIN, FOV_MAX);
}

// Convertit FOV effectif -> zoom, puis clamp via les bornes zoom.
// (ZOOM_MIN dépend de FOV_MAX, défini plus bas.)
const _initialFov = readInitialFovDeg();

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
  // Convertit zoom -> FOV effectif, puis clamp pour le confort.
  const fovEffective = THREE.MathUtils.clamp(FOV_BASE / zoom, FOV_MIN, FOV_MAX);
  camera.fov = fovEffective;
  camera.updateProjectionMatrix();
}
// Init zoom depuis le FOV souhaité.
// On clamp après déclaration de ZOOM_MIN/ZOOM_MAX.

// ===============================
// CUBEMAP LOADING (6 faces)
// ===============================
// Format attendu: px nx py ny pz nz
// Si l'orientation est inversée (gauche/droite, haut/bas), il faudra
// permuter les fichiers, mais on ne repasse pas en équirectangulaire.
const loader = new THREE.CubeTextureLoader();
loader.setPath('../cubemap/');
scene.background = loader.load([
  'px.jpg',
  'nx.jpg',
  'py.jpg',
  'ny.jpg',
  'pz.jpg',
  'nz.jpg',
]);

// ===============================
// ORIENTATION DE VUE (yaw/pitch)
// ===============================
// On contrôle l'orientation via lon/lat (en degrés) puis lookAt.
// lat = pitch (vertical), lon = yaw (horizontal)
let lon = 0;
let lat = 0;

// Limites verticales EXACTES (imposées)
const LAT_MIN = -4.4;
const LAT_MAX = 6.3;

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
const ZOOM_MIN = FOV_BASE / FOV_MAX; // ≈0.576 (correspond à FOV_MAX)
const ZOOM_MAX = 1.10;               // zoom-in max (plus grand => FOV plus petit)

zoom = THREE.MathUtils.clamp(FOV_BASE / _initialFov, ZOOM_MIN, ZOOM_MAX);
updateFov();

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
});
