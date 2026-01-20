# Immo360 By NanoApp

Monorepo V1 : capture guidée mobile → upload → stitching (Hugin) → viewer web → export zip.

## Structure
- `backend/` : API FastAPI + stitching Hugin + export ZIP
- `viewer-web/` : (placeholder) viewer web (le ZIP embarque un viewer minimal)
- `mobile-android/` : (placeholder) app Android
- `docs/` : docs + samples
- `MD/` : journal quotidien
- `storage/` : stockage local backend (par défaut)

## Backend — Installation (Windows)
```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

### Important (Windows) : version Python
FastAPI/Pydantic v2 dépend de wheels natives (ex: `pydantic-core`). **Python 3.14** peut ne pas être supporté par les wheels à date, ce qui force une compilation (souvent bloquante sans toolchain C++).

Recommandé : **Python 3.12** (ou 3.11) pour un setup simple.

### Prérequis Hugin toolchain
Le backend appelle `pto_gen`, `cpfind`, `autooptimiser`, `nona`, `enblend`.
Ils doivent être installés et accessibles via le `PATH`.

## Backend — Lancer
```powershell
cd backend
.venv\Scripts\uvicorn app.main:APP --host 0.0.0.0 --port 8000 --reload
```

## Smoke test backend
1) Générer des images de test (sans assets externes) :
```powershell
cd backend
.venv\Scripts\python scripts\generate_sample_images.py
```

2) Lancer l’API (voir section précédente), puis dans un autre terminal :
```powershell
cd backend
.venv\Scripts\python scripts\smoke_test_backend.py http://127.0.0.1:8000
```

Si tu veux installer les dépendances du smoke test :
```powershell
cd backend
.venv\Scripts\python -m pip install -r requirements-dev.txt
```

## Backend — Docker (recommandé si Python local pose problème)
Pré-requis : Docker Desktop.

```powershell
cd "c:\Users\icc34\Projet\Immo360"
docker compose up --build
```

API : `http://127.0.0.1:8000/health`

## Export ZIP
- `GET /projects/{projectId}/export.zip` renvoie un zip contenant :
  - `viewer/index.html`
  - `viewer/tour.json`
  - `viewer/panos/{roomId}/pano_*.jpg` (si présents)
