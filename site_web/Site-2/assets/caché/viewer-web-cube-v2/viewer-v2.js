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
// Relation imposée:
//   HFOV_effectif = HFOV_base / zoom
// Avec:
//   zoom_initial = 0.64
//   HFOV_effectif_confort = 60°
// Donc:
//   HFOV_base = 60 * 0.64 = 38.4°
const HFOV_BASE = 60 * 0.64; // 38.4°

// Limites sur le HFOV effectif (après conversion zoom→HFOV)
const HFOV_MIN = 45;
const HFOV_MAX = 120;

// Clamp zoom correspondant aux limites HFOV
const ZOOM_MIN = HFOV_BASE / HFOV_MAX; // correspond à HFOV_MAX (dézoom max)
const ZOOM_MAX = 1.10;               // zoom-in max (plus grand => FOV plus petit)

// Zoom (variable) — plus petit => FOV plus grand (dézoom)
let zoom = ZOOM_MIN; // ouvre au dézoom max (HFOV=HFOV_MAX)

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
// CUBEMAP LOADING (6 faces) - Dynamique
// ===============================
// Détection de la pièce via URL params
const urlParams = new URLSearchParams(window.location.search);
const roomParam = urlParams.get('room') || 'salon';  // Par défaut : SALON
const fovParam = parseFloat(urlParams.get('fov')) || null;

// Si FOV est passé en param, ajuster le zoom initial
if (fovParam) {
  // HFOV effectif souhaité -> calculer le zoom correspondant
  const targetHfov = THREE.MathUtils.clamp(fovParam, HFOV_MIN, HFOV_MAX);
  zoom = HFOV_BASE / targetHfov;
  zoom = THREE.MathUtils.clamp(zoom, ZOOM_MIN, ZOOM_MAX);
}

// Mapping des pièces vers leurs dossiers cubemap
const roomPaths = {
  'salon': 'cubemap-couloir/',  // L'image pano_8192_redfix_crop_pad2to1.jpg (SALON)
  'sdb': 'cubemap/',  // L'ancienne démo (SALLE DE BAIN)
  'couloir': 'cubemap-vraicouloir/'  // L'image pano_8192_crop._crop_pad2to1.jpg (COULOIR)
};

const cubemapPath = roomPaths[roomParam] || roomPaths['salon'];

// Chargement de la cubemap
const loader = new THREE.CubeTextureLoader();
loader.setPath(cubemapPath);
scene.background = loader.load([
  'px.jpg',
  'nx.jpg',
  'py.jpg',
  'ny.jpg',
  'pz.jpg',
  'nz.jpg',
], 
() => {
  console.log(`✅ Cubemap chargée: ${roomParam} (${cubemapPath})`);
},
undefined,
(error) => {
  console.error(`❌ Erreur chargement cubemap: ${roomParam}`, error);
});

// Fonction pour changer de pièce dynamiquement (exposée globalement)
window.loadRoom = function(roomId) {
  const newPath = roomPaths[roomId] || roomPaths['couloir'];
  const newLoader = new THREE.CubeTextureLoader();
  newLoader.setPath(newPath);
  scene.background = newLoader.load([
    'px.jpg',
    'nx.jpg',
    'py.jpg',
    'ny.jpg',
    'pz.jpg',
    'nz.jpg',
  ], 
  () => {
    console.log(`✅ Pièce changée: ${roomId} (${newPath})`);
  });
};

// ===============================
// HOTSPOTS 3D (Flèches de navigation)
// ===============================
const hotspots = [];
const raycaster = new THREE.Raycaster();
const mouse = new THREE.Vector2();

// Fonction pour créer une flèche 3D pointant vers le sol
function createArrowHotspot(position, targetRoom, label) {
  const group = new THREE.Group();
  
  // Cylindre vertical (tige de la flèche)
  const shaftGeometry = new THREE.CylinderGeometry(0.08, 0.08, 1.5, 16);
  const shaftMaterial = new THREE.MeshBasicMaterial({ 
    color: 0x0047AB,
    transparent: true,
    opacity: 0.9
  });
  const shaft = new THREE.Mesh(shaftGeometry, shaftMaterial);
  shaft.position.y = 0.75; // Centre le cylindre
  group.add(shaft);
  
  // Cône (pointe de la flèche vers le bas)
  const coneGeometry = new THREE.ConeGeometry(0.25, 0.6, 16);
  const coneMaterial = new THREE.MeshBasicMaterial({ 
    color: 0x2E6FD8,
    transparent: true,
    opacity: 0.95
  });
  const cone = new THREE.Mesh(coneGeometry, coneMaterial);
  cone.position.y = -0.3; // Pointe vers le bas
  cone.rotation.x = Math.PI; // Inverse le cône
  group.add(cone);
  
  // Cercle au sol (base lumineuse)
  const circleGeometry = new THREE.CircleGeometry(0.4, 32);
  const circleMaterial = new THREE.MeshBasicMaterial({ 
    color: 0x0047AB,
    transparent: true,
    opacity: 0.6,
    side: THREE.DoubleSide
  });
  const circle = new THREE.Mesh(circleGeometry, circleMaterial);
  circle.rotation.x = -Math.PI / 2; // Horizontal au sol
  circle.position.y = -0.6;
  group.add(circle);
  
  // Animation pulsation
  group.userData = {
    targetRoom: targetRoom,
    label: label,
    time: 0,
    baseY: position.y
  };
  
  group.position.copy(position);
  scene.add(group);
  hotspots.push(group);
  
  return group;
}

// Configuration des hotspots par pièce
const hotspotsConfig = {
  'salon': [
    {
      position: new THREE.Vector3(3, -0.5, -2),
      targetRoom: 'couloir',
      label: 'Couloir'
    }
  ],
  'couloir': [
    {
      position: new THREE.Vector3(2, -0.5, -3),
      targetRoom: 'salon',
      label: 'Salon'
    },
    {
      position: new THREE.Vector3(-2, -0.5, 3),
      targetRoom: 'sdb',
      label: 'Salle de Bain'
    }
  ],
  'sdb': [
    {
      position: new THREE.Vector3(-3, -0.5, 2),
      targetRoom: 'couloir',
      label: 'Couloir'
    }
  ]
};

// Charger les hotspots pour la pièce actuelle
function loadHotspots(roomId) {
  // Supprimer les anciens hotspots
  hotspots.forEach(hotspot => {
    scene.remove(hotspot);
  });
  hotspots.length = 0;
  
  // Charger les nouveaux hotspots
  const roomHotspots = hotspotsConfig[roomId] || [];
  roomHotspots.forEach(config => {
    createArrowHotspot(config.position, config.targetRoom, config.label);
  });
}

// Charger les hotspots initiaux
loadHotspots(roomParam);

// ===============================
// INTERACTION HOTSPOTS (Click)
// ===============================
let hoveredHotspot = null;

renderer.domElement.addEventListener('click', (event) => {
  if (isDragging) return; // Ne pas cliquer si on est en train de drag
  
  // Calculer la position de la souris en coordonnées normalisées
  mouse.x = (event.clientX / window.innerWidth) * 2 - 1;
  mouse.y = -(event.clientY / window.innerHeight) * 2 + 1;
  
  // Raycasting pour détecter les clics sur les hotspots
  raycaster.setFromCamera(mouse, camera);
  const intersects = raycaster.intersectObjects(hotspots, true);
  
  if (intersects.length > 0) {
    const clickedHotspot = intersects[0].object.parent;
    const targetRoom = clickedHotspot.userData.targetRoom;
    
    if (targetRoom) {
      console.log(`Navigation vers: ${targetRoom}`);
      // Changer de pièce
      window.location.search = `?room=${targetRoom}&fov=${fovParam || 120}`;
    }
  }
});

// Hover effect sur les hotspots
renderer.domElement.addEventListener('mousemove', (event) => {
  if (isDragging) return;
  
  mouse.x = (event.clientX / window.innerWidth) * 2 - 1;
  mouse.y = -(event.clientY / window.innerHeight) * 2 + 1;
  
  raycaster.setFromCamera(mouse, camera);
  const intersects = raycaster.intersectObjects(hotspots, true);
  
  // Reset ancien hover
  if (hoveredHotspot) {
    hoveredHotspot.children.forEach(child => {
      if (child.material) {
        child.material.opacity *= 0.9;
      }
    });
    hoveredHotspot = null;
  }
  
  // Nouveau hover
  if (intersects.length > 0) {
    hoveredHotspot = intersects[0].object.parent;
    hoveredHotspot.children.forEach(child => {
      if (child.material) {
        child.material.opacity = 1.0;
      }
    });
    renderer.domElement.style.cursor = 'pointer';
  } else if (!isDragging) {
    renderer.domElement.style.cursor = 'grab';
  }
});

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
  
  // Animation des hotspots (pulsation)
  hotspots.forEach(hotspot => {
    hotspot.userData.time += 0.02;
    const pulse = Math.sin(hotspot.userData.time) * 0.1;
    hotspot.position.y = hotspot.userData.baseY + pulse;
    
    // Rotation douce
    hotspot.rotation.y += 0.01;
  });
  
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
