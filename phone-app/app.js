// ════════════════════════════════════════════════════════════
//  Immocore Center — Phone App  (app.js)
//  PWA pour capture panorama 360° avec tête motorisée ESP32
//
//  Protocole BLE : Nordic UART Service (NUS)
//  Commandes ESP32 : PING / INFO / HOME / ANGLE:x / STOP
//  Profils : PRO (55% overlap) / SAFE (60%) / FAST (50%)
// ════════════════════════════════════════════════════════════

'use strict';

// ──────────────────────────────────────────────────────────
//  PROFILES
// ──────────────────────────────────────────────────────────
const PROFILES = {
  PRO:  { fov_h: 70, overlap: 0.55, settle_ms: 600 },
  SAFE: { fov_h: 70, overlap: 0.60, settle_ms: 800 },
  FAST: { fov_h: 70, overlap: 0.50, settle_ms: 300 },
};

// Contraintes angulaires spec Immocore v1
const STEP_MIN_DEG = 12;
const STEP_MAX_DEG = 35;

// Nordic UART Service — ESP32 BLE
const BLE_UART_SERVICE = '6e400001-b5b3-f393-e0a9-e50e24dcca9e';
const BLE_UART_TX_CHAR = '6e400002-b5b3-f393-e0a9-e50e24dcca9e'; // phone → ESP32
const BLE_UART_RX_CHAR = '6e400003-b5b3-f393-e0a9-e50e24dcca9e'; // ESP32 → phone (notify)

// ──────────────────────────────────────────────────────────
//  STATE
// ──────────────────────────────────────────────────────────
const state = {
  // Config
  profile:    'PRO',
  fov_h:      70,
  overlap:    0.55,
  settle_ms:  600,
  direction:  'CW',
  project:    'projet',
  room:       'room1',
  // Computed
  n_photos:   12,
  actual_step: 30.0,
  // Capture
  photos:       [],     // { file, yaw, dataUrl }
  currentStep:  0,
  isSettling:   false,
  manualMode:   false,
  // Camera
  stream:         null,
  imageCapture:   null,
  aeLocked:       false,
  wbLocked:       false,
  focusLocked:    false,
  hdrOn:          false,
  // Bluetooth
  btDevice:    null,
  btTxChar:    null,
  btConnected: false,
  btLog:       [],
  // Gyro
  roll:  0,
  pitch: 0,
  gyroActive: false,
};

// ──────────────────────────────────────────────────────────
//  PARAMETER COMPUTATION
// ──────────────────────────────────────────────────────────
function computeParams() {
  const raw_step = state.fov_h * (1 - state.overlap);
  const step_clamped = Math.min(STEP_MAX_DEG, Math.max(STEP_MIN_DEG, raw_step));
  const n = Math.ceil(360 / step_clamped);
  state.n_photos   = n;
  state.actual_step = 360 / n;
  updateComputedDisplay();
}

function updateComputedDisplay() {
  setEl('c-n-photos', state.n_photos);
  setEl('c-step',     state.actual_step.toFixed(1) + '°');
  setEl('c-overlap',  Math.round(state.overlap * 100) + '%');
}

// ──────────────────────────────────────────────────────────
//  SCREEN MANAGEMENT
// ──────────────────────────────────────────────────────────
function showScreen(id) {
  document.querySelectorAll('.screen').forEach(s => s.classList.remove('active'));
  document.getElementById(id).classList.add('active');
}

// ──────────────────────────────────────────────────────────
//  SETUP SCREEN
// ──────────────────────────────────────────────────────────
function initSetupScreen() {
  // Profile selection
  document.querySelectorAll('.profile-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.profile-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      const p = btn.dataset.profile;
      state.profile = p;
      if (p !== 'CUSTOM') {
        const prof = PROFILES[p];
        state.fov_h     = prof.fov_h;
        state.overlap   = prof.overlap;
        state.settle_ms = prof.settle_ms;
        document.getElementById('param-fov').value     = state.fov_h;
        document.getElementById('param-overlap').value = state.overlap;
        document.getElementById('param-settle').value  = state.settle_ms;
        setEl('param-overlap-val', Math.round(state.overlap * 100) + '%');
        setParamInputsLocked(true);
      } else {
        setParamInputsLocked(false);
      }
      computeParams();
    });
  });

  document.getElementById('param-fov').addEventListener('input', e => {
    state.fov_h = parseFloat(e.target.value) || 70;
    computeParams();
  });

  document.getElementById('param-overlap').addEventListener('input', e => {
    state.overlap = parseFloat(e.target.value);
    setEl('param-overlap-val', Math.round(state.overlap * 100) + '%');
    computeParams();
  });

  document.getElementById('param-settle').addEventListener('input', e => {
    state.settle_ms = parseInt(e.target.value, 10) || 600;
  });

  document.getElementById('param-direction').addEventListener('change', e => {
    state.direction = e.target.value;
  });

  document.getElementById('param-project').addEventListener('input', e => {
    state.project = e.target.value.trim() || 'projet';
  });

  document.getElementById('param-room').addEventListener('input', e => {
    state.room = e.target.value.trim() || 'room1';
  });

  document.getElementById('btn-go-connect').addEventListener('click', () => {
    state.project = document.getElementById('param-project').value.trim() || 'projet';
    state.room    = document.getElementById('param-room').value.trim()    || 'room1';
    updateConnectSummary();
    showScreen('screen-connect');
  });

  // Initial state — PRO profile, params locked
  setParamInputsLocked(true);
  computeParams();
}

function setParamInputsLocked(locked) {
  ['param-fov', 'param-overlap', 'param-settle'].forEach(id => {
    const el = document.getElementById(id);
    if (locked) {
      el.setAttribute('readonly', '');
    } else {
      el.removeAttribute('readonly');
    }
  });
}

function updateConnectSummary() {
  setEl('sum-profile', state.profile);
  setEl('sum-photos',  state.n_photos);
  setEl('sum-step',    state.actual_step.toFixed(1) + '°');
  setEl('sum-settle',  state.settle_ms + 'ms');
}

// ──────────────────────────────────────────────────────────
//  CONNECT SCREEN
// ──────────────────────────────────────────────────────────
function initConnectScreen() {
  document.getElementById('btn-back-setup').addEventListener('click', () => showScreen('screen-setup'));

  document.getElementById('btn-bt-connect').addEventListener('click', connectBluetooth);

  document.getElementById('btn-bt-ping').addEventListener('click', () => btSend('PING'));
  document.getElementById('btn-bt-home').addEventListener('click', () => btSend('HOME'));
  document.getElementById('btn-bt-info').addEventListener('click', () => btSend('INFO'));

  document.getElementById('btn-manual-mode').addEventListener('click', () => {
    state.manualMode  = true;
    state.btConnected = false;
    appendBtLog('Mode manuel activé (sans tête motorisée).');
    document.getElementById('btn-go-capture').disabled = false;
  });

  document.getElementById('btn-go-capture').addEventListener('click', startCaptureFlow);
}

// ──────────────────────────────────────────────────────────
//  BLUETOOTH — Nordic UART Service
// ──────────────────────────────────────────────────────────
async function connectBluetooth() {
  if (!navigator.bluetooth) {
    appendBtLog('⚠ Web Bluetooth non disponible.\nRequiert Chrome sur Android ou Chrome Desktop.\nUtilisez le mode manuel en alternative.');
    return;
  }

  try {
    setBtIcon('connecting');
    appendBtLog('Scan des appareils BLE...');

    const device = await navigator.bluetooth.requestDevice({
      filters:          [{ services: [BLE_UART_SERVICE] }],
      optionalServices: [BLE_UART_SERVICE],
    });

    state.btDevice = device;
    appendBtLog('Appareil : ' + (device.name || device.id));
    appendBtLog('Connexion GATT...');

    const server  = await device.gatt.connect();
    const service = await server.getPrimaryService(BLE_UART_SERVICE);
    state.btTxChar = await service.getCharacteristic(BLE_UART_TX_CHAR);

    const rxChar = await service.getCharacteristic(BLE_UART_RX_CHAR);
    await rxChar.startNotifications();
    rxChar.addEventListener('characteristicvaluechanged', onBleNotify);

    device.addEventListener('gattserverdisconnected', onBleDisconnect);

    state.btConnected = true;
    setBtIcon('connected');
    appendBtLog('Connecté ✓');
    document.getElementById('bt-ping-section').style.display = '';
    document.getElementById('btn-go-capture').disabled = false;
    updateChip('chip-bt', 'BT: OK', 'ok');

    await btSend('PING');
  } catch (err) {
    setBtIcon('disconnected');
    appendBtLog('Erreur : ' + err.message);
  }
}

function onBleNotify(evt) {
  const msg = new TextDecoder().decode(evt.target.value).trim();
  appendBtLog('← ' + msg);
  handleEspResponse(msg);
}

function onBleDisconnect() {
  state.btConnected = false;
  setBtIcon('disconnected');
  appendBtLog('Connexion perdue.');
  document.getElementById('bt-ping-section').style.display = 'none';
  document.getElementById('btn-go-capture').disabled = true;
  updateChip('chip-bt', 'BT: --', '');
}

async function btSend(cmd) {
  if (!state.btTxChar) {
    appendBtLog('⚠ Non connecté — commande ignorée : ' + cmd);
    return;
  }
  appendBtLog('→ ' + cmd);
  try {
    const bytes = new TextEncoder().encode(cmd + '\n');
    await state.btTxChar.writeValueWithoutResponse(bytes);
  } catch (err) {
    appendBtLog('Erreur envoi : ' + err.message);
  }
}

function handleEspResponse(msg) {
  if (msg === 'PONG') {
    appendBtLog('ESP32 opérationnel ✓');
  }
  // 'OK', 'IDLE', 'MOVING', 'ERROR' can trigger UI updates here if needed
}

function setBtIcon(status) {
  const icon  = document.getElementById('bt-icon');
  const label = document.getElementById('bt-label');
  icon.className = 'bt-icon ' + status;
  const labels = { connected: 'Connecté ✓', connecting: 'Connexion en cours…', disconnected: 'Non connecté' };
  label.textContent = labels[status] || status;
}

function appendBtLog(msg) {
  const box = document.getElementById('bt-log');
  box.textContent += msg + '\n';
  box.scrollTop = box.scrollHeight;
  state.btLog.push(msg);
}

// ──────────────────────────────────────────────────────────
//  CAMERA
// ──────────────────────────────────────────────────────────
async function startCamera() {
  try {
    const constraints = {
      video: {
        facingMode: { ideal: 'environment' },
        width:  { ideal: 4096 },
        height: { ideal: 3072 },
      },
    };
    state.stream = await navigator.mediaDevices.getUserMedia(constraints);
    const video = document.getElementById('camera-preview');
    video.srcObject = state.stream;
    await video.play();

    if (window.ImageCapture) {
      const track = state.stream.getVideoTracks()[0];
      state.imageCapture = new ImageCapture(track);
    }
    return true;
  } catch (err) {
    console.warn('[Immocore] Camera unavailable:', err.message);
    return false;
  }
}

function stopCamera() {
  if (state.stream) {
    state.stream.getTracks().forEach(t => t.stop());
    state.stream = null;
    state.imageCapture = null;
  }
}

async function applyConstraint(constraint) {
  if (!state.stream) return false;
  const track = state.stream.getVideoTracks()[0];
  try {
    await track.applyConstraints({ advanced: [constraint] });
    return true;
  } catch {
    return false;
  }
}

async function captureFrame() {
  const video  = document.getElementById('camera-preview');
  const canvas = document.getElementById('camera-canvas');
  const w = video.videoWidth  || 1920;
  const h = video.videoHeight || 1080;
  canvas.width  = w;
  canvas.height = h;
  canvas.getContext('2d').drawImage(video, 0, 0, w, h);
  return canvas.toDataURL('image/jpeg', 0.92);
}

// AE / WB / Focus lock buttons
async function handleAeLock() {
  const ok = await applyConstraint({ exposureMode: 'manual' });
  state.aeLocked = true;
  document.getElementById('btn-ae-lock').classList.add('active');
  updateChip('chip-ae', ok ? 'AE: ✓' : 'AE: Req.', ok ? 'ok' : 'warn');
}

async function handleWbLock() {
  await applyConstraint({ whiteBalanceMode: 'manual' });
  state.wbLocked = true;
  document.getElementById('btn-wb-lock').classList.add('active');
}

async function handleFocusLock() {
  await applyConstraint({ focusMode: 'manual' });
  state.focusLocked = true;
  document.getElementById('btn-focus-lock').classList.add('active');
}

// ──────────────────────────────────────────────────────────
//  GYROSCOPE / LEVEL
// ──────────────────────────────────────────────────────────
function requestGyroPermission() {
  // iOS 13+ requires explicit permission for DeviceOrientationEvent
  if (typeof DeviceOrientationEvent !== 'undefined' &&
      typeof DeviceOrientationEvent.requestPermission === 'function') {
    DeviceOrientationEvent.requestPermission()
      .then(result => {
        if (result === 'granted') {
          window.addEventListener('deviceorientation', onDeviceOrientation, true);
          state.gyroActive = true;
        }
      })
      .catch(() => {});
  } else if (window.DeviceOrientationEvent) {
    window.addEventListener('deviceorientation', onDeviceOrientation, true);
    state.gyroActive = true;
  }
}

function onDeviceOrientation(evt) {
  // beta  = tilt front-back  (pitch)
  // gamma = tilt left-right  (roll)
  state.pitch = evt.beta  || 0;
  state.roll  = evt.gamma || 0;
  updateLevelUI(state.roll);
}

function updateLevelUI(roll) {
  const dot   = document.getElementById('level-dot');
  const label = document.getElementById('level-label');
  const bar   = document.querySelector('.level-bar');
  if (!dot || !bar) return;

  // Map roll ±45° → 0%–100% position along bar
  const pct = Math.min(1, Math.max(0, (roll + 45) / 90));
  dot.style.left = (pct * 100) + '%';

  const absRoll = Math.abs(roll);
  const isOk    = absRoll < 2.0;
  dot.className = 'level-dot ' + (isOk ? 'ok' : 'warn');
  label.textContent = roll.toFixed(1) + '°';

  // Tilt the horizon overlay line
  const horizonLine = document.getElementById('horizon-line');
  if (horizonLine) horizonLine.style.transform = `rotate(${-roll}deg)`;

  // Level chip
  updateChip('chip-level',
    isOk ? `Niv: ${roll.toFixed(1)}°` : `Niv: ${roll.toFixed(1)}° ⚠`,
    isOk ? 'ok' : 'warn');
}

// ──────────────────────────────────────────────────────────
//  CAPTURE SCREEN
// ──────────────────────────────────────────────────────────
function initCaptureScreen() {
  document.getElementById('btn-back-connect').addEventListener('click', () => {
    stopCamera();
    showScreen('screen-connect');
  });

  document.getElementById('btn-capture').addEventListener('click', doCapture);

  document.getElementById('btn-ae-lock').addEventListener('click', handleAeLock);
  document.getElementById('btn-wb-lock').addEventListener('click', handleWbLock);
  document.getElementById('btn-focus-lock').addEventListener('click', handleFocusLock);

  document.getElementById('btn-hdr').addEventListener('click', () => {
    state.hdrOn = !state.hdrOn;
    const btn = document.getElementById('btn-hdr');
    btn.textContent = `HDR: ${state.hdrOn ? 'ON' : 'OFF'}`;
    btn.classList.toggle('on', state.hdrOn);
  });
}

async function startCaptureFlow() {
  // Reset capture state
  state.photos      = [];
  state.currentStep = 0;
  state.isSettling  = false;
  state.aeLocked    = false;
  state.wbLocked    = false;
  state.focusLocked = false;
  state.hdrOn       = false;

  showScreen('screen-capture');

  // Reset lock buttons
  ['btn-ae-lock', 'btn-wb-lock', 'btn-focus-lock'].forEach(id =>
    document.getElementById(id).classList.remove('active')
  );
  document.getElementById('btn-hdr').textContent = 'HDR: OFF';
  document.getElementById('btn-hdr').classList.remove('on');

  // Start camera
  const camOk = await startCamera();
  if (!camOk) {
    setEl('capture-instruction', '⚠ Caméra non accessible — captures sans aperçu');
  }

  // Start gyro
  requestGyroPermission();

  // BT chip
  updateChip('chip-bt',
    state.btConnected ? 'BT: OK' : (state.manualMode ? 'BT: Manuel' : 'BT: Off'),
    state.btConnected ? 'ok' : '');

  // Reset chips
  updateChip('chip-settle', 'Prêt', 'ok');
  updateChip('chip-ae', 'AE: --', '');

  // Send HOME to position the head at 0°
  if (state.btConnected) {
    await btSend('HOME');
  }

  updateCaptureUI();

  document.getElementById('btn-capture').disabled = false;
  setEl('capture-instruction',
    state.manualMode
      ? 'Positionnez la caméra à 0°, puis appuyez'
      : 'Tête en position HOME — appuyez pour commencer');
}

function updateCaptureUI() {
  const i     = state.currentStep;
  const n     = state.n_photos;
  const angle = i * state.actual_step;
  const next  = (i + 1) * state.actual_step;

  setEl('step-counter', `Photo ${i + 1} / ${n}`);
  setEl('angle-display', angle.toFixed(1) + '°');
  setEl('next-angle', i + 1 < n ? next.toFixed(1) + '°' : '—');

  const progress = (i / n) * 100;
  document.getElementById('progress-bar').style.width = progress + '%';
}

async function doCapture() {
  if (state.isSettling) return;

  const btn         = document.getElementById('btn-capture');
  const instruction = document.getElementById('capture-instruction');

  const i     = state.currentStep;
  const angle = i * state.actual_step;

  // Flash capture button
  btn.classList.add('shooting');
  btn.disabled = true;

  setEl('capture-instruction', '📸 Capture…');

  // Capture frame from camera
  let dataUrl = null;
  try {
    dataUrl = await captureFrame();
  } catch (err) {
    console.warn('[Immocore] Frame capture failed:', err);
  }

  const filename = `img_${String(i).padStart(3, '0')}.jpg`;
  state.photos.push({
    file:    filename,
    yaw:     parseFloat(angle.toFixed(2)),
    dataUrl: dataUrl,
  });

  btn.classList.remove('shooting');
  state.currentStep++;

  // Check if panorama is complete
  if (state.currentStep >= state.n_photos) {
    updateProgressBar(100);
    setEl('capture-instruction', '✅ Panorama complet !');
    setTimeout(showExportScreen, 1200);
    return;
  }

  // Move to next angle
  const nextAngle = state.currentStep * state.actual_step;
  if (state.btConnected) {
    await btSend(`ANGLE:${nextAngle.toFixed(2)}`);
  }

  updateCaptureUI();

  // Settle countdown
  await runSettleCountdown(state.settle_ms, nextAngle);

  btn.disabled = false;
  setEl('capture-instruction',
    state.manualMode
      ? `Pivotez à ${nextAngle.toFixed(1)}°, puis appuyez`
      : `Appuyez pour la photo ${state.currentStep + 1}`);
}

function updateProgressBar(pct) {
  document.getElementById('progress-bar').style.width = pct + '%';
}

function runSettleCountdown(ms, nextAngle) {
  return new Promise(resolve => {
    state.isSettling = true;
    updateChip('chip-settle', 'Stabilisation…', 'warn');

    let remaining = ms;
    const tick = 100;

    const id = setInterval(() => {
      remaining -= tick;
      if (remaining > 0) {
        updateChip('chip-settle', (remaining / 1000).toFixed(1) + 's', 'warn');
      } else {
        clearInterval(id);
        state.isSettling = false;
        updateChip('chip-settle', 'Prêt', 'ok');
        resolve();
      }
    }, tick);
  });
}

// ──────────────────────────────────────────────────────────
//  EXPORT SCREEN
// ──────────────────────────────────────────────────────────
function buildSessionJson() {
  return {
    project:     state.project,
    room:        state.room,
    profile:     state.profile,
    fov_h:       state.fov_h,
    overlap:     state.overlap,
    settle_ms:   state.settle_ms,
    direction:   state.direction,
    n_photos:    state.n_photos,
    actual_step: parseFloat(state.actual_step.toFixed(4)),
    captured_at: new Date().toISOString(),
    photos:      state.photos.map(p => ({ file: p.file, yaw: p.yaw })),
  };
}

function showExportScreen() {
  stopCamera();

  const session    = buildSessionJson();
  const sessionStr = JSON.stringify(session, null, 2);
  const n          = state.photos.length;

  setEl('export-subtitle', `${state.project} / ${state.room}`);
  setEl('export-summary',  `${n} photo${n > 1 ? 's' : ''} capturée${n > 1 ? 's' : ''}`);
  document.getElementById('session-preview').textContent = sessionStr;

  // Gallery
  const gallery = document.getElementById('photo-gallery');
  gallery.innerHTML = '';
  state.photos.forEach(p => {
    if (p.dataUrl) {
      const img = document.createElement('img');
      img.className = 'photo-thumb';
      img.src       = p.dataUrl;
      img.title     = `${p.file} — ${p.yaw}°`;
      gallery.appendChild(img);
    } else {
      const div = document.createElement('div');
      div.className = 'photo-placeholder';
      div.textContent = p.file;
      gallery.appendChild(div);
    }
  });

  // Download session.json
  document.getElementById('btn-download-session').onclick = () => {
    downloadBlob(
      new Blob([sessionStr], { type: 'application/json' }),
      'session.json'
    );
  };

  // Download ZIP (uses JSZip if loaded, otherwise sequential single downloads)
  document.getElementById('btn-download-photos').onclick = () => downloadBundle(session);

  // New capture
  document.getElementById('btn-new-capture').onclick = () => {
    state.photos      = [];
    state.currentStep = 0;
    showScreen('screen-setup');
  };

  showScreen('screen-export');
}

async function downloadBundle(session) {
  if (typeof JSZip !== 'undefined') {
    const zip = new JSZip();
    state.photos.forEach(p => {
      if (p.dataUrl) {
        const b64 = p.dataUrl.split(',')[1];
        zip.file(p.file, b64, { base64: true });
      }
    });
    zip.file('session.json', JSON.stringify(session, null, 2));
    const blob = await zip.generateAsync({ type: 'blob', compression: 'DEFLATE' });
    downloadBlob(blob, `${state.project}_${state.room}.zip`);
  } else {
    // Fallback: download photos individually with a small delay between each
    state.photos.forEach((p, idx) => {
      if (p.dataUrl) {
        setTimeout(() => {
          const a = Object.assign(document.createElement('a'), {
            href:     p.dataUrl,
            download: p.file,
          });
          a.click();
        }, idx * 350);
      }
    });
  }
}

function downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a   = Object.assign(document.createElement('a'), { href: url, download: filename });
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

// ──────────────────────────────────────────────────────────
//  UTILITIES
// ──────────────────────────────────────────────────────────
function setEl(id, value) {
  const el = document.getElementById(id);
  if (el) el.textContent = value;
}

function updateChip(id, text, cls) {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = text;
  el.className   = 'status-chip' + (cls ? ' ' + cls : '');
}

// ──────────────────────────────────────────────────────────
//  INIT
// ──────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  initSetupScreen();
  initConnectScreen();
  initCaptureScreen();
  computeParams();

  // Register service worker for PWA offline support
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('sw.js').catch(() => {});
  }
});
