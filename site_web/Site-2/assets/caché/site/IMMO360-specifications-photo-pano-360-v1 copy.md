# IMMO360 — Spécifications complètes Photo + Panorama 360° (Qualité optimale)

Version: v1.0  
Cible: application photo dédiée + tête motorisée (ESP32 + A4988 + NEMA17)  
Usage: visite immobilière 360° (rendu naturel, profondeur crédible, stitching robuste)

Référentiel officiel (standard de capture Immo360 v1) : [REFERENTIEL_IMMO360_V1.md](../REFERENTIEL_IMMO360_V1.md)

Note : ce document détaille l’implémentation et les choix techniques. En cas de divergence sur le protocole terrain (pas angulaire / nombre de photos / règles à ne pas casser), le référentiel officiel prévaut.

---

## 0) Philosophie produit (ce qu’on optimise)

Objectif: un rendu immobilier **naturel et premium**, sans “murs écrasés”, avec une couture (stitching) fiable.

Principes:
- **Géométrie propre**: horizon parfaitement droit, verticales stables.
- **Perspective naturelle**: éviter les modes ultra grand-angle extrêmes qui déforment.
- **Exposition homogène**: éviter les variations photo/photo (scintillement).
- **Recouvrement suffisant**: stitching robuste, peu d’artefacts.
- **Stabilisation**: attendre après chaque rotation pour éviter flou/vibrations.

---

## 1) Standard capture (qualité optimale) — règles générales

### 1.1 Optique / FOV (critique pour “murs écrasés”)

- Priorité au mode caméra donnant une perspective naturelle.
- Recommandation par défaut (smartphone):
  - Utiliser le mode **1x** plutôt que **0.5x** (souvent moins de distorsion).
- FOV horizontal attendu (valeurs de travail):
  - **FOV_H_DEFAULT = 70°**
  - **Plage recommandée: 65° à 80°**
  - Si FOV > 85°: risque de rendu “fish-eye” et murs courbés/écrasés (à éviter si possible).

**Note**: l’application doit permettre de stocker un FOV par “profil caméra” (device/lens).

### 1.2 Résolution

- Capture en **résolution maximale** disponible sur la caméra.
- Minimum acceptable: **≥ 12 MP**
- Préféré: **≥ 4000×3000** (ou plus).
- JPEG haute qualité ou HEIC haute qualité (si pipeline compatible).  
- Ne jamais réduire la résolution durant la capture (réduction uniquement en export si besoin).

### 1.3 Exposition / Couleur (anti scintillement entre photos)

But: éviter variations de luminosité et balance des blancs d’une photo à l’autre.
- Verrouillages:
  - **AE_LOCK = ON** (exposition verrouillée)
  - **WB_LOCK = ON** (balance des blancs verrouillée)
  - **FOCUS_LOCK = ON** si possible (ou focus fixe)
- HDR:
  - **HDR = ON** recommandé pour scènes avec fenêtres / contraste fort.
  - Si HDR crée des artefacts (ghosting), proposer un mode “HDR Off”.

### 1.4 Stabilisation et netteté

- Après chaque rotation: pause “settle” obligatoire.
- Valeurs recommandées:
  - **SETTLE_MS_PRO = 600**
  - **SETTLE_MS_SAFE = 800**
  - **SETTLE_MS_FAST = 300**
- Si trépied léger / smartphone lourd: augmenter settle.

### 1.5 Anti “murs écrasés” (profondeur / placement)

C’est physique (distance + FOV). L’app doit guider l’utilisateur.

Règles de placement (affichées dans l’app):
- Hauteur caméra:
  - **HEIGHT_TARGET = 1.50 m** (plage 1.40–1.60 m)
- Distance minimale d’un mur (recommandation):
  - **WALL_MIN_DISTANCE = 0.8 m** (si possible)
  - Alerte si < 0.6 m (risque de perspective agressive)
- Position: éviter d’être collé à un mur; viser une zone “centrale visuelle” de la pièce.
- Niveau:
  - horizon **strictement horizontal** (utiliser niveau/gyro).

---

## 2) Panorama 360° — modèle mathématique (pilotage tête)

### 2.1 Paramètres d’entrée (app)

- `fov_h_deg` : FOV horizontal (degrés)
- `overlap` : recouvrement souhaité (0.40–0.65)
- `total_angle_deg` : angle total (par défaut 360)
- `direction` : `CW` (horaire) / `CCW` (anti-horaire)
- `rows_mode` : `SINGLE_ROW` (v1) / `MULTI_ROW` (option v2+)
- `settle_ms` : temps stabilisation
- `capture_mode` : `PHOTO`, `HDR_PHOTO` (selon API caméra)
- `ae_lock`, `wb_lock`, `focus_lock` : bool

### 2.2 Calcul de pas angulaire optimal

Formule standard (simple, robuste):
- `angle_step_deg = fov_h_deg * (1 - overlap)`

Contraintes logicielles (clamp):
- `angle_step_deg` doit rester dans une plage de qualité:
  - **MIN_STEP = 12°** (sinon trop de photos, long, risque d’erreurs si mouvements)
  - **MAX_STEP = 35°** (sinon overlap trop faible, stitching fragile)

Si hors plage: l’app ajuste `overlap` ou recommande un autre mode.

### 2.3 Nombre de photos

- `n_photos = ceil(total_angle_deg / angle_step_deg)`
- `actual_step_deg = total_angle_deg / n_photos`
  - (on “répartit” pour fermer parfaitement à 360°)

### 2.4 Profils “Qualité”

On définit des profils officiels (standards maison).

#### Profil PRO (recommandé immobilier)

- `fov_h_deg`: 70°
- `overlap`: 0.55
- `settle_ms`: 600

Résultat typique:
- angle_step ≈ 31.5°
- n_photos ≈ 12
- actual_step = 30° si n=12 (selon arrondi)

#### Profil SAFE (stitching ultra robuste)

- `fov_h_deg`: 70°
- `overlap`: 0.60
- `settle_ms`: 800

Résultat typique:
- angle_step ≈ 28°
- n_photos ≈ 13 → on force souvent 14 pour confort
- actual_step ≈ 25.714° si n=14

#### Profil FAST (rapide)

- `fov_h_deg`: 70°
- `overlap`: 0.50
- `settle_ms`: 300

Résultat typique:
- angle_step ≈ 35°
- n_photos ≈ 11 → on force 12 pour fermeture propre
- actual_step ≈ 30° si n=12

---

## 3) Tête motorisée — modèle “mouvement” exploitable par le code

### 3.1 Paramètres moteur (référence)

- Moteur NEMA17:
  - `motor_step_deg = 1.8°`
  - `steps_per_rev = 200`
- Microstepping A4988 recommandé:
  - `microstep = 16`
  - `microsteps_per_rev = steps_per_rev * microstep = 3200`

### 3.2 Conversion angle → pas

- `steps_per_degree = microsteps_per_rev / 360.0`
- `steps_for_angle = round(actual_step_deg * steps_per_degree)`

### 3.3 Fermeture 360° (gestion erreur cumulative)

Problème: arrondis pas/angle peuvent créer une dérive.

Solution logicielle “propre”:
- Calculer `n_photos`.
- Pour chaque index `i` (0..n_photos-1), calculer une position cible:
  - `target_angle_i = i * (total_angle_deg / n_photos)`
  - Convertir en pas cible absolu:
    - `target_steps_i = round(target_angle_i * steps_per_degree)`
  - Commander la tête en “position” (pas absolus), pas en incrément.

Ainsi on corrige automatiquement les arrondis.

**Recommandé**: la tête maintient `current_steps` et accepte une consigne `GOTO_STEPS`.

---

## 4) Protocole de commande App ↔ ESP32 (Bluetooth)

Objectif: simple, robuste, débogable, compatible terminal BT.

### 4.1 Format messages

- Texte UTF-8, lignes terminées par `\n`.
- Réponses de l’ESP32 toujours en une ligne.

### 4.2 Commandes minimales (v1)

- `PING`
- `INFO`
- `SET <key>=<value> ...`
- `RUN_PANO`
- `STOP`
- `HOME` (si home logiciel; sinon `ZERO`)
- `GOTO_STEPS <int>`
- `STEP_ONCE <int_steps>` (debug)

### 4.3 Clés `SET` (contrat officiel)

- `MICROSTEP` (1,2,4,8,16) (info/config)
- `STEPS_PER_REV` (200)
- `TOTAL_ANGLE` (360)
- `N_PHOTOS` (int)
- `SETTLE_MS` (int)
- `DIR` (`CW`/`CCW`)
- `SPEED_US` (période impulsion step, en microsecondes) ou `STEP_DELAY_US`
- `ACCEL` (option future)
- `PROFILE` (`PRO`/`SAFE`/`FAST`)
- `MODE` (`PANO_SINGLE_ROW`)
- `ABS_MODE` (`1` recommandé) (position absolue)

### 4.4 Séquence standard “Panorama PRO”

1) App calcule: `n_photos`, `target_steps_i`, `settle_ms`
2) App envoie:
- `SET PROFILE=PRO TOTAL_ANGLE=360 N_PHOTOS=12 SETTLE_MS=600 DIR=CW ABS_MODE=1`
- `RUN_PANO`
3) ESP32 exécute:
- pour i=0..n-1:
  - `GOTO target_steps_i`
  - `WAIT settle_ms`
  - envoyer `READY_SHOT i=<i> angle=<deg> steps=<s>`
  - attendre `SHOT_DONE i=<i>` (ack de l’app) OU timeout (option)
4) Fin:
- envoyer `PANO_DONE`

### 4.5 Messages retour (ESP32 → App)

- `OK`
- `ERR <code> <message>`
- `STATUS state=<...> steps=<...> angle=<...> i=<...>`
- `READY_SHOT i=... angle=... steps=...`
- `PANO_DONE`
- `STOPPED`

### 4.6 Codes d’erreur (v1)

- `ERR 01 BAD_CMD`
- `ERR 02 BAD_PARAM`
- `ERR 03 MOTOR_FAULT` (option)
- `ERR 04 TIMEOUT_SHOT`
- `ERR 05 LOW_VOLTAGE` (si mesure batterie future)

---

## 5) Pipeline application photo (spécification “logiciel photo”)

### 5.1 États (state machine)

- `IDLE`
- `CONFIGURING_CAMERA`
- `CONNECTING_HEAD`
- `CALCULATING_PLAN`
- `RUNNING_PANO`
- `WAITING_STABILIZATION`
- `CAPTURING_PHOTO`
- `WAITING_ACK`
- `DONE`
- `ERROR`
- `CANCELLED`

### 5.2 Données de session (à enregistrer)

Créer un objet `PanoramaSession`:
- `session_id`
- `timestamp`
- `device_model`
- `lens_mode` (0.5x/1x/2x)
- `fov_h_deg`
- `overlap`
- `profile`
- `n_photos`
- `total_angle_deg`
- `actual_step_deg`
- `settle_ms`
- `direction`
- `resolution` (w,h)
- `hdr_enabled`
- `ae_lock/wb_lock/focus_lock`
- `photos[]` (liste fichiers + meta)
  - index
  - angle cible
  - steps cible
  - path
  - exif important (si dispo)
- `stitch_status` (option)
- `notes` (ex: “pièce sombre”, “fenêtre forte”)

### 5.3 Règles caméra (verrouillages)

À activer AVANT la première photo:
- AE lock
- WB lock
- focus lock (si possible)
- HDR selon profil (PRO: ON; SAFE: ON; FAST: option)

Si API caméra ne permet pas le lock:
- fallback: exposer un avertissement “Risque de variations photo/photo”.

### 5.4 Gestion fenêtres / dynamique

Mode PRO:
- HDR ON par défaut.
- Option “Fenêtres fortes”:
  - exposure compensation légèrement négative (si dispo)
  - sinon HDR + AE lock sur zone médiane (intérieur)

### 5.5 Déclenchement synchronisé

Chaque photo doit être prise uniquement après:
- réception `READY_SHOT i=...`
- attente `settle_ms` déjà effectuée côté tête (ou côté app)

L’app envoie ensuite:
- `SHOT_DONE i=...`

après capture réussie.

---

## 6) Plan de rotation (ce que l’app calcule et envoie)

### 6.1 Génération plan (single row)

Inputs:
- `fov_h_deg`, `overlap`, `total_angle_deg=360`

Compute:
- `angle_step_deg = fov_h_deg*(1-overlap)`
- `n = ceil(360/angle_step_deg)`
- `actual_step_deg = 360/n`

Generate arrays:
- `angles[i] = i*actual_step_deg`
- `steps[i] = round(angles[i]*steps_per_degree)`

Important:
- Toujours finir à `i=n` proche de 360 (mais on capture i=0..n-1)
- Option: ne pas capturer i=0 si l’utilisateur préfère “démarrer après 1er pas”
  - Standard recommandé: capturer i=0 à angle 0 (repère simple)

### 6.2 Validation plan (qualité)

- Overlap cible PRO: 55%
- Si `n < 10`: alerte “trop peu de photos, stitching risqué”
- Si `n > 24`: alerte “trop de photos, long, risque fantômes”

---

## 7) UI/UX (spécification app)

### 7.1 Trois modes visibles

- **PRO (recommandé)**: qualité max, 12–14 photos typiques
- **SAFE**: plus de photos, stitching blindé
- **FAST**: rapide, qualité correcte

### 7.2 Assistant “Profondeur”

Avant lancement:
- afficher:
  - hauteur recommandée 1.50m
  - distance murs ≥ 0.8m si possible
  - niveau/horizon OK (gyro)

### 7.3 Indicateurs pendant capture

- Progress: `i/n`
- Angle actuel
- Temps restant approximatif (option)
- Alerte si mouvement détecté (option future via gyro)

---

## 8) Spécifications tête motorisée (côté firmware)

### 8.1 Exigences

- Exécuter `GOTO_STEPS` de manière stable
- Répondre `READY_SHOT` uniquement une fois stable
- Support `STOP` immédiat (désactivation driver)
- Maintenir `current_steps` et état

### 8.2 Vitesse & vibration

Paramètre `SPEED_US`:
- PRO: plus lent, moins de vibration
- FAST: plus rapide

### 8.3 Sécurité

- Ne jamais débrancher moteur sous tension (rappel doc)
- Option future: mesurer tension batterie et lever `LOW_VOLTAGE`.

---

## 9) Valeurs par défaut “officielles” (standard maison)

PRO:
- `FOV_H_DEFAULT = 70`
- `OVERLAP = 0.55`
- `TOTAL_ANGLE = 360`
- `SETTLE_MS = 600`
- `MICROSTEP = 16`
- `ABS_MODE = 1`
- `DIR = CW`

SAFE:
- `OVERLAP = 0.60`
- `SETTLE_MS = 800`
- `MICROSTEP = 16`
- forcer `N_PHOTOS` à 14 si calcul donne 13

FAST:
- `OVERLAP = 0.50`
- `SETTLE_MS = 300`
- `MICROSTEP = 16`
- forcer `N_PHOTOS` à 12 si calcul donne 11

---

## 10) Extensions futures (sans impacter v1)

- Multi-row (plafond/sol):
  - lignes à inclinaison fixe (si axe tilt futur)
  - ou capture “nadir/zenith” manuelle
- Calibration FOV automatique (profil par smartphone)
- Détection mouvement (gyro) pour bloquer shot si tremblement
- Correction dérive (capteur angle) si ajout encodeur

---

## 11) Contrat final (ce que Copilot / code doit respecter)

- Le logiciel calcule un plan:
  - `n_photos`, `angles[]`, `steps[]`, `settle_ms`
- La tête motorisée exécute:
  - `GOTO_STEPS` + `READY_SHOT`
- L’app capture photo:
  - sur `READY_SHOT`
  - puis renvoie `SHOT_DONE`
- Tout est journalisé dans `PanoramaSession`

---

Fin du document.

---

# 🎥 Spécifications techniques – Tête motorisée panoramique (v1)

Ce document décrit l’architecture matérielle, électrique et logique
de la tête motorisée panoramique afin de servir de référence pour
le développement logiciel (ESP32 + application mobile).

---

## 1️⃣ Objectif fonctionnel

- Rotation panoramique motorisée (axe Y / yaw)
- Mouvement précis et répétable
- Pilotage à distance via Bluetooth
- Intégration dans une application mobile
- Utilisation pour photographie / visite virtuelle / panorama

---

## 2️⃣ Architecture matérielle

### 2.1 Composants principaux

- Moteur pas à pas : **NEMA 17**
- Driver moteur : **A4988**
- Microcontrôleur : **ESP32**
- Alimentation moteur : **Batterie Li-ion 14,4V (4S, BMS intégré)**
- Alimentation logique : **Convertisseur DC-DC buck 14,4V → 5V**
- Condensateur VMOT : **100 µF / ≥25V**
- Fixation mécanique : plaque 31×31 mm + filetage 1/4"-20 UNC
- Plateau supérieur pour appareil photo

---

## 3️⃣ Alimentation électrique

### 3.1 Tensions

| Élément | Tension |
|------|-------|
| Moteur (VMOT A4988) | 14,4–16,8 V |
| ESP32 | 5 V |
| Logique A4988 (VDD) | 5 V |
| Logique GPIO | 3,3 V |

⚠️ L’ESP32 **ne doit jamais recevoir plus de 5 V**.

---

### 3.2 Schéma d’alimentation (logique)

BATTERIE 14,4V
├──> VMOT (A4988)
│ └── Condensateur 100µF
│
└──> Buck DC-DC
└── 5V ──> ESP32 (VIN / 5V)

MASSE COMMUNE :

GND batterie

GND A4988

GND ESP32

---

## 4️⃣ Driver moteur A4988

### 4.1 Connexions obligatoires

| A4988 | ESP32 |
|-----|------|
| STEP | GPIO configurable |
| DIR | GPIO configurable |
| EN (optionnel) | GPIO configurable |
| VDD | 5 V |
| GND | GND commun |
| VMOT | 14,4 V |
| A1/A2/B1/B2 | Moteur NEMA 17 |

---

### 4.2 Micro-pas (config matériel)

| MS1 | MS2 | MS3 | Micro-pas |
|----|----|----|---------|
| 0 | 0 | 0 | Full step |
| 1 | 0 | 0 | 1/2 |
| 1 | 1 | 0 | 1/4 |
| 1 | 1 | 1 | 1/16 |

👉 Configuration recommandée : **1/16 micro-pas**

---

## 5️⃣ Moteur pas à pas

### 5.1 Caractéristiques typiques

- Type : Bipolaire
- Pas moteur : **1,8°**
- Pas par tour : **200**
- Micro-pas (1/16) : **3200 pas / tour**

---

## 6️⃣ Logique de mouvement (côté code)

### 6.1 Paramètres fondamentaux

```c
const int STEPS_PER_REV = 200;
const int MICROSTEP = 16;
const int TOTAL_STEPS = STEPS_PER_REV * MICROSTEP; // 3200
```

### 6.2 Conversion angle → pas

```c
steps = (angle / 360.0) * TOTAL_STEPS;
```

Exemples :

- 90° → 800 pas
- 180° → 1600 pas
- 360° → 3200 pas

---

## 7️⃣ Commandes attendues (Bluetooth)

### 7.1 Commandes simples

| Commande | Action |
|---|---|
| `LEFT` | rotation antihoraire |
| `RIGHT` | rotation horaire |
| `STOP` | arrêt moteur |
| `HOME` | retour position 0 |
| `ANGLE:x` | rotation vers angle `x` |

### 7.2 Paramètres logiciels

- Vitesse (delay STEP)
- Accélération / décélération (optionnel)
- Limites logicielles (0–360°)
- Sens de rotation configurable

---

## 8️⃣ États internes (logique logicielle)

- `IDLE`
- `MOVING`
- `STOPPED`
- `ERROR`
- `CALIBRATION`

---

## 9️⃣ Sécurité logicielle

- Interdiction de mouvement si batterie basse (option future)
- Désactivation driver via EN
- Timeout Bluetooth
- Reset position au démarrage (option HOME)

---

## 10) Pipeline “FULL” — Backend (OpenCV + Hugin + angles injectés)

Objectif: rendre le stitching **plus déterministe** et **plus robuste** en exploitant les angles connus (tête motorisée), tout en gardant Hugin pour le matching/optimisation.

### 10.1 Contrat `session.json` (room)

À déposer dans: `storage/projects/<project>/rooms/<room>/session.json`

Format minimal attendu:

```json
{
  "profile": "PRO",
  "fov_h": 70.0,
  "overlap": 0.55,
  "photos": [
    { "file": "img_000.jpg", "yaw": 0.0 },
    { "file": "img_001.jpg", "yaw": 30.0 },
    { "file": "img_002.jpg", "yaw": 60.0 }
  ]
}
```

Règles:
- `photos[]` définit l’ordre “officiel” de stitching.
- `yaw` est en degrés.
- `fov_h` est le HFOV (degrés) utilisé pour initialiser Hugin.

### 10.2 Pré-traitement OpenCV (optionnel, recommandé)

Rôle: homogénéiser légèrement les images **avant** Hugin (pas de stitching via OpenCV).

Traitements appliqués (léger):
- CLAHE doux sur luminance (LAB)
- Débruitage couleur léger

⚠️ Le pré-traitement est automatiquement ignoré si OpenCV n’est pas installé.

### 10.3 Injection angles dans Hugin

Dans le projet `.pto` (généré par `pto_gen`), on injecte:
- `y` (yaw) depuis `session.json`
- `p=0`, `r=0` (pitch/roll) en v1
- `v` (HFOV) si `fov_h` présent

### 10.4 Pipeline CLI utilisé

1) `pto_gen` (projet)
2) (optionnel) patch `.pto` avec angles
3) `cpfind` (control points)
4) `autooptimiser` (optimisation)
5) `nona` (warp)
6) `enblend` (blend final)

Le backend blend **tous** les `pano*.tif` produits par `nona`.

🔚 Fin du document
