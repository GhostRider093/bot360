import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

app = FastAPI(title="Immo360 Backend", version="0.1.0")

# Le viewer web est souvent servi depuis un autre origin (ex: http://127.0.0.1:5500).
# Sans CORS, les appels fetch (POST open-pano-folder, GET pano, etc.) sont bloqués.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def resolve_storage_root() -> Path:
    raw = os.environ.get("IMMO360_STORAGE")
    if not raw:
        return (REPO_ROOT / "storage").resolve()
    p = Path(raw)
    if not p.is_absolute():
        p = REPO_ROOT / p
    return p.resolve()


STORAGE = resolve_storage_root()

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def find_room_session(room_dir: Path) -> dict[str, Any] | None:
    """Retourne la session (angles, fov, ordre des photos) si présente.

    Convention: session.json posé par l'app dans le dossier de la room.
    """
    session_path = room_dir / "session.json"
    if not session_path.exists():
        return None
    try:
        return load_json(session_path)
    except Exception:
        return None


def normalize_session_photos(session: dict[str, Any]) -> list[dict[str, Any]]:
    photos = session.get("photos")
    if not isinstance(photos, list):
        return []
    out: list[dict[str, Any]] = []
    for item in photos:
        if not isinstance(item, dict):
            continue
        file = item.get("file")
        yaw = item.get("yaw")
        if not isinstance(file, str):
            continue
        if not isinstance(yaw, (int, float)):
            continue
        out_item: dict[str, Any] = {"file": file, "yaw": float(yaw)}
        # Optionnel: permet de décrire des captures multi-tours (ex: rangées haut/centre/bas).
        pitch = item.get("pitch")
        roll = item.get("roll")
        if isinstance(pitch, (int, float)):
            out_item["pitch"] = float(pitch)
        if isinstance(roll, (int, float)):
            out_item["roll"] = float(roll)
        out.append(out_item)
    return out


def session_hfov(session: dict[str, Any]) -> float | None:
    for key in ("fov_h", "fov_h_deg", "fov_h_degrees", "hfov", "hfov_deg"):
        v = session.get(key)
        if isinstance(v, (int, float)):
            return float(v)
    return None


def session_output_projection(session: dict[str, Any]) -> str | None:
    v = session.get("output_projection")
    if not isinstance(v, str):
        v = session.get("projection")
    if not isinstance(v, str):
        return None
    v = v.strip().lower()
    if v in {"equirect", "equirectangular", "equirectangulaire", "eq"}:
        return "equirect"
    if v in {"rectilinear", "rectilineaire", "recti", "perspective"}:
        return "rectilinear"
    return None


def session_output_canvas(session: dict[str, Any]) -> tuple[int, int] | None:
    w = session.get("output_width")
    h = session.get("output_height")
    if not isinstance(w, int) or not isinstance(h, int):
        return None
    if w <= 0 or h <= 0:
        return None
    return (w, h)


def session_lock_orientation(session: dict[str, Any]) -> bool:
    # Verrouille yaw/pitch/roll (mode guidé): on évite les optimisations géométriques.
    v = session.get("lock_orientation")
    return bool(v)


def session_lock_axes(session: dict[str, Any]) -> tuple[bool, bool, bool]:
    """Verrous pose fins (yaw/pitch/roll), avec compat `lock_orientation` (lock all)."""
    if bool(session.get("lock_orientation", False)):
        return True, True, True
    return (
        bool(session.get("lock_yaw", False)),
        bool(session.get("lock_pitch", False)),
        bool(session.get("lock_roll", False)),
    )


def patch_pto_with_session_pose_mask(
    pto_path: Path,
    session: dict[str, Any],
    *,
    lock_yaw: bool,
    lock_pitch: bool,
    lock_roll: bool,
) -> bool:
    """Ré-injecte yaw/pitch/roll depuis la session uniquement pour les axes verrouillés."""
    photos = normalize_session_photos(session)
    if not photos:
        return False

    pose_by_stem: dict[str, dict[str, float]] = {}
    for p in photos:
        stem = Path(p["file"]).stem
        pose: dict[str, float] = {"yaw": float(p["yaw"])}
        if isinstance(p.get("pitch"), (int, float)):
            pose["pitch"] = float(p["pitch"])
        if isinstance(p.get("roll"), (int, float)):
            pose["roll"] = float(p["roll"])
        pose_by_stem[stem] = pose

    changed = False
    lines = pto_path.read_text(encoding="utf-8", errors="ignore").splitlines(keepends=True)
    out: list[str] = []
    for line in lines:
        if not line.startswith("i "):
            out.append(line)
            continue

        m = re.search(r'n\"([^\"]+)\"', line)
        if not m:
            out.append(line)
            continue

        name = Path(m.group(1)).name
        stem = Path(name).stem
        pose = pose_by_stem.get(stem)
        if pose is None:
            out.append(line)
            continue

        new_line = line
        if lock_yaw:
            new_line = update_pto_kv(new_line, "y", float(pose.get("yaw", 0.0)))
        if lock_pitch:
            new_line = update_pto_kv(new_line, "p", float(pose.get("pitch", 0.0)))
        if lock_roll:
            new_line = update_pto_kv(new_line, "r", float(pose.get("roll", 0.0)))

        if new_line != line:
            changed = True
        out.append(new_line)

    if changed:
        pto_path.write_text("".join(out), encoding="utf-8")
    return changed


def session_cpclean_max_distance(session: dict[str, Any]) -> float | None:
    v = session.get("cpclean_max_distance")
    if isinstance(v, (int, float)):
        fv = float(v)
        if fv > 0:
            return fv
    return None


def order_images_from_session(imgs: list[Path], session: dict[str, Any]) -> list[Path] | None:
    """Si la session décrit les photos, retourne la liste ordonnée correspondante.

    Si la session ne décrit pas les photos, retourne None (fallback: tri normal).
    """
    photos = normalize_session_photos(session)
    if not photos:
        return None

    by_name = {p.name: p for p in imgs}
    ordered: list[Path] = []
    missing: list[str] = []
    for item in photos:
        name = Path(item["file"]).name
        p = by_name.get(name)
        if not p:
            missing.append(name)
        else:
            ordered.append(p)

    if missing:
        raise HTTPException(400, f"session.json references missing files: {missing[:5]}")

    return ordered


def update_pto_kv(line: str, key: str, value: float) -> str:
    """Met à jour un token scalaire dans une ligne 'i ' .pto.

    Hugin encode souvent les scalaires au format `y0` (sans '=') ou `y=0`.
    Pour éviter de rendre le fichier invalide (et des crashes cpfind), on ne fait
    JAMAIS d'insertion de nouveau token: on remplace uniquement si le token existe.
    """
    pattern = rf"(?<!\\S){re.escape(key)}(=)?[-0-9.]+"
    m = re.search(pattern, line)
    if not m:
        return line

    formatted = f"{value:.6f}".rstrip("0").rstrip(".")
    # IMPORTANT:
    # In .pto, the form `v=0`, `Ra=0`, etc. means "linked to image 0".
    # For angles/FOV we want a literal numeric value, therefore we always write
    # without '=' (e.g. `v70`, `y25.7`).
    repl = f"{key}{formatted}"
    return re.sub(pattern, repl, line, count=1)


def patch_pto_with_session_angles(pto_path: Path, session: dict[str, Any]) -> bool:
    """Injecte yaw/pitch/roll/hfov si possible. Retourne True si patch appliqué."""
    photos = normalize_session_photos(session)
    if not photos:
        return False

    hfov = session_hfov(session)
    # IMPORTANT: si on normalise les images (ex: .jpg -> .png), les noms changent.
    # On match donc par stem (nom sans extension) pour rester robuste.
    pose_by_stem: dict[str, dict[str, float]] = {}
    for p in photos:
        stem = Path(p["file"]).stem
        pose: dict[str, float] = {"yaw": float(p["yaw"])}
        if isinstance(p.get("pitch"), (int, float)):
            pose["pitch"] = float(p["pitch"])
        if isinstance(p.get("roll"), (int, float)):
            pose["roll"] = float(p["roll"])
        pose_by_stem[stem] = pose

    changed = False
    lines = pto_path.read_text(encoding="utf-8", errors="ignore").splitlines(keepends=True)
    out: list[str] = []
    for line in lines:
        if not line.startswith("i "):
            out.append(line)
            continue

        m = re.search(r'n\"([^\"]+)\"', line)
        if not m:
            out.append(line)
            continue

        name = Path(m.group(1)).name
        stem = Path(name).stem
        pose = pose_by_stem.get(stem)
        if pose is None:
            out.append(line)
            continue

        yaw = float(pose.get("yaw", 0.0))
        pitch = float(pose.get("pitch", 0.0))
        roll = float(pose.get("roll", 0.0))

        new_line = line
        new_line = update_pto_kv(new_line, "y", float(yaw))
        new_line = update_pto_kv(new_line, "p", float(pitch))
        new_line = update_pto_kv(new_line, "r", float(roll))
        if hfov is not None:
            new_line = update_pto_kv(new_line, "v", float(hfov))

        if new_line != line:
            changed = True
        out.append(new_line)

    if changed:
        pto_path.write_text("".join(out), encoding="utf-8")
    return changed


def preprocess_images_opencv(imgs: list[Path], out_dir: Path, log_path: Path) -> list[Path]:
    """Pré-traitement léger OpenCV (optionnel).

    Si OpenCV n'est pas installé, retourne imgs sans modification.
    """
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
    except Exception:
        with log_path.open("a", encoding="utf-8") as f:
            f.write("OpenCV not available; skipping preprocessing.\n")
        return imgs

    out_dir.mkdir(parents=True, exist_ok=True)
    out_paths: list[Path] = []

    # CLAHE très doux sur la luminance (LAB) + débruitage léger
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))

    for p in imgs:
        img = cv2.imdecode(np.fromfile(str(p), dtype=np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            out_paths.append(p)
            continue

        lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        l2 = clahe.apply(l)
        lab2 = cv2.merge((l2, a, b))
        img2 = cv2.cvtColor(lab2, cv2.COLOR_LAB2BGR)
        img2 = cv2.fastNlMeansDenoisingColored(img2, None, 3, 3, 7, 21)

        out_path = out_dir / p.name
        # Ecriture robuste Windows (gère chemins unicode): via imencode + tofile
        ok, buf = cv2.imencode(".jpg", img2, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        if ok:
            buf.tofile(str(out_path))
            out_paths.append(out_path)
        else:
            out_paths.append(p)

    with log_path.open("a", encoding="utf-8") as f:
        f.write(f"OpenCV preprocessing done: {len(out_paths)} images -> {out_dir}\n")

    return out_paths


def normalize_images_for_hugin(imgs: list[Path], out_dir: Path, log_path: Path) -> list[Path]:
    """Normalise les images d'entrée pour Hugin/nona (évite des surprises de gamma/couleur).

    Stratégie simple et robuste: ré-encoder en PNG RGB.
    - force un décodage explicite par Pillow
    - applique l'orientation EXIF si présente
    - génère des PNG (souvent plus prévisibles côté outils CLI)

    Note: on conserve l'ordre, mais les extensions peuvent changer (match session par stem).
    """

    from PIL import Image, ImageOps

    out_dir.mkdir(parents=True, exist_ok=True)
    out_paths: list[Path] = []
    converted = 0

    for p in imgs:
        try:
            with Image.open(p) as im:
                im = ImageOps.exif_transpose(im)
                if im.mode != "RGB":
                    im = im.convert("RGB")

                out_path = out_dir / f"{p.stem}.png"
                im.save(out_path, format="PNG")
                out_paths.append(out_path)
                converted += 1
        except Exception:
            out_paths.append(p)

    with log_path.open("a", encoding="utf-8") as f:
        f.write(f"Input normalization (PNG RGB) done: {converted}/{len(imgs)} -> {out_dir}\n")

    return out_paths


def maybe_fix_red_cast_rgb(im, log_path: Path):
    """Corrige un dominant rouge très marqué (souvent perçu comme un voile/contraste rouge).

    Heuristique: si R/G et R/B sont trop élevés, applique une balance des blancs gray-world
    (gains par canal) avec une intensité modérée.
    """
    from PIL import Image
    from PIL import ImageStat

    if im.mode != "RGB":
        im = im.convert("RGB")

    w, h = im.size
    sample_w = 512
    sample_h = max(1, int(sample_w * h / max(1, w)))
    sample = im.resize((sample_w, sample_h))

    # IMPORTANT: les panos peuvent contenir de grandes zones noires (pôles / padding / crop).
    # Si on prend la moyenne globale, ces zones "éteignent" la mesure et masquent une vraie
    # dominante de couleur dans la partie utile de l'image.
    # On calcule donc les stats sur les pixels suffisamment lumineux.
    dark_thr = 8  # 0-255, seuil volontairement bas
    sum_r = 0.0
    sum_g = 0.0
    sum_b = 0.0
    n = 0
    for pr, pg, pb in sample.getdata():
        if max(pr, pg, pb) <= dark_thr:
            continue
        sum_r += float(pr)
        sum_g += float(pg)
        sum_b += float(pb)
        n += 1

    if n > 0:
        r, g, b = sum_r / n, sum_g / n, sum_b / n
        coverage = n / float(sample.size[0] * sample.size[1])
    else:
        r, g, b = (float(x) for x in ImageStat.Stat(sample).mean)
        coverage = 0.0
    if g <= 1e-6 or b <= 1e-6:
        return im

    rg = r / g
    rb = r / b

    with log_path.open("a", encoding="utf-8") as f:
        f.write(
            f"Mean RGB(sample,non-dark)={r:.2f},{g:.2f},{b:.2f} "
            f"coverage={coverage:.3f} ratios R/G={rg:.3f} R/B={rb:.3f}\n"
        )

    # Seuils prudents: n'agir que si une dominante est claire.
    if rg < 1.15 and rb < 1.15 and (g / b if b else 0.0) < 1.15 and (b / g if g else 0.0) < 1.15:
        return im

    # Cible: moyenne des 2 canaux NON dominants (plus efficace si un canal est saturé).
    dominant = max(("r", r), ("g", g), ("b", b), key=lambda kv: kv[1])[0]
    if dominant == "r":
        target = (g + b) / 2.0
    elif dominant == "g":
        target = (r + b) / 2.0
    else:
        target = (r + g) / 2.0

    gains = [target / r, target / g, target / b]

    # Ajustement selon sévérité: on permet une correction plus forte uniquement
    # quand les ratios indiquent un cast massif.
    severity = max(rg, rb, (g / b if b else 0.0), (b / g if g else 0.0))
    if severity >= 1.50:
        min_gain, max_gain, strength = 0.45, 1.55, 1.00
    elif severity >= 1.30:
        min_gain, max_gain, strength = 0.55, 1.45, 0.90
    else:
        min_gain, max_gain, strength = 0.70, 1.30, 0.65

    gains = [max(min_gain, min(max_gain, x)) for x in gains]
    gains = [1.0 + (x - 1.0) * strength for x in gains]

    with log_path.open("a", encoding="utf-8") as f:
        f.write(
            f"Applying WB dominant={dominant} severity={severity:.3f} "
            f"min_gain={min_gain} max_gain={max_gain} gains={gains} strength={strength}\\n"
        )

    r_ch, g_ch, b_ch = im.split()
    r_ch = r_ch.point(lambda v: 255 if v * gains[0] >= 255 else int(v * gains[0]))
    g_ch = g_ch.point(lambda v: 255 if v * gains[1] >= 255 else int(v * gains[1]))
    b_ch = b_ch.point(lambda v: 255 if v * gains[2] >= 255 else int(v * gains[2]))
    return Image.merge("RGB", (r_ch, g_ch, b_ch))


def ensure_equirect_2to1_canvas(im):
    """Assure un canvas équirectangulaire 2:1 sans déformer le contenu.

    Si l'image est trop basse (H < W/2), on redimensionne en hauteur vers 2:1.
    Le padding rend la zone utile plus petite (effet "écrasé" visuellement) quand
    Hugin sort une pano fortement crop.
    Si elle est trop haute (H > W/2), on crop au centre.
    """
    from PIL import Image

    if im.mode != "RGB":
        im = im.convert("RGB")

    w, h = im.size
    target_h = int(round(w / 2))
    if h == target_h:
        return im

    if h > target_h:
        top = (h - target_h) // 2
        return im.crop((0, top, w, top + target_h))

    return im.resize((w, target_h), Image.LANCZOS)


def run(cmd: list[str], cwd: Path, log_path: Path) -> None:
    with log_path.open("a", encoding="utf-8") as f:
        f.write("\n$ " + " ".join(cmd) + "\n")
        p = subprocess.run(cmd, cwd=str(cwd), stdout=f, stderr=f)
    if p.returncode != 0:
        raise RuntimeError(f"Command failed: {cmd[0]} (code={p.returncode})")


def neutralize_pto_photometric(pto_path: Path, log_path: Path) -> bool:
    """Force une balance photométrique neutre dans un .pto.

    Dans certains cas, on observe une dérive rouge dès `nona` alors que les inputs ne le sont pas.
    En pratique, on a constaté que `Er` peut se retrouver à 0 sur certains projets. On force donc
    `Er1` et `Eb1` sur toutes les lignes image (`i `).

    Retourne True si au moins une ligne a été modifiée.
    """

    lines = pto_path.read_text(encoding="utf-8", errors="ignore").splitlines(keepends=True)
    out: list[str] = []
    changed = False

    for line in lines:
        if not line.startswith("i "):
            out.append(line)
            continue

        new_line = line
        for key in ("Er", "Eb"):
            pattern = rf"(?<!\\S){key}(=)?[-0-9.]+"
            if re.search(pattern, new_line):
                new_line2 = re.sub(pattern, f"{key}1", new_line)
                if new_line2 != new_line:
                    changed = True
                new_line = new_line2

        out.append(new_line)

    if changed:
        pto_path.write_text("".join(out), encoding="utf-8")
        with log_path.open("a", encoding="utf-8") as f:
            f.write("Neutralized photometric params in .pto: forced Er1 Eb1\n")

    return changed


def list_input_images(input_dir: Path) -> list[Path]:
    return sorted([p for p in input_dir.glob("*") if p.suffix.lower() in IMAGE_EXTS])


def has_control_points(pto_text: str) -> bool:
    return re.search(r"(?m)^c ", pto_text) is not None


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/projects/{project_id}/rooms/{room_id}/open-pano-folder")
def open_pano_folder(project_id: str, room_id: str):
    """Ouvre le dossier pano dans l'explorateur (outil local de confort).

    Sécurité: on ne peut ouvrir que dans le sous-arbre STORAGE.
    """
    room_dir = STORAGE / "projects" / project_id / "rooms" / room_id
    pano_dir = (room_dir / "pano").resolve()

    try:
        pano_dir.relative_to(STORAGE)
    except Exception:
        raise HTTPException(400, "Invalid path")

    pano_dir.mkdir(parents=True, exist_ok=True)

    try:
        if sys.platform.startswith("win"):
            subprocess.Popen(["explorer.exe", str(pano_dir)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(pano_dir)])
        else:
            subprocess.Popen(["xdg-open", str(pano_dir)])
    except Exception as e:
        raise HTTPException(500, f"Failed to open folder: {e}")

    return {"ok": True, "path": str(pano_dir)}


@app.post("/projects/{project_id}/rooms/{room_id}/upload")
async def upload_room_images(
    project_id: str,
    room_id: str,
    files: list[UploadFile] = File(...),
    enhanced: bool = Form(False),
    preprocess: bool = Form(False),
    normalize_srgb: bool = Form(True),
):
    room_dir = STORAGE / "projects" / project_id / "rooms" / room_id
    input_dir = room_dir / "input"
    work_dir = room_dir / "work"
    pano_dir = room_dir / "pano"
    logs_dir = room_dir / "logs"
    for d in (input_dir, work_dir, pano_dir, logs_dir):
        d.mkdir(parents=True, exist_ok=True)

    # Ne pas perdre des photos déposées manuellement : si un upload arrive,
    # on archive l'ancien dossier input au lieu de le supprimer.
    if input_dir.exists():
        existing = [p for p in input_dir.glob("*") if p.is_file()]
        if existing:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
            backup_dir = room_dir / f"input_prev_{stamp}"
            suffix = 2
            while backup_dir.exists():
                backup_dir = room_dir / f"input_prev_{stamp}_{suffix}"
                suffix += 1

            shutil.move(str(input_dir), str(backup_dir))

    input_dir.mkdir(parents=True, exist_ok=True)

    for uf in files:
        dest = input_dir / (uf.filename or "upload.bin")
        with dest.open("wb") as out:
            out.write(await uf.read())

    meta = {
        "uploadedAt": utc_now_iso(),
        "count": len(files),
        "enhanced": bool(enhanced),
        "preprocess": bool(preprocess),
        "normalize_srgb": bool(normalize_srgb),
    }
    (room_dir / "upload.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    return {"ok": True, **meta}


@app.post("/projects/{project_id}/rooms/{room_id}/stitch")
def stitch_room(project_id: str, room_id: str):
    room_dir = STORAGE / "projects" / project_id / "rooms" / room_id
    input_dir = room_dir / "input"
    work_dir = room_dir / "work"
    pano_dir = room_dir / "pano"
    logs_dir = room_dir / "logs"
    log_path = logs_dir / "stitch.log"

    imgs = list_input_images(input_dir)
    # Un panorama 360° peut être capturé avec seulement 6 photos (pas de 60°).
    # On garde un seuil minimal pour éviter les runs inutiles avec trop peu de recouvrement.
    if len(imgs) < 6:
        raise HTTPException(400, f"Not enough images: {len(imgs)} (need >= 6)")

    for d in (work_dir, pano_dir, logs_dir):
        d.mkdir(parents=True, exist_ok=True)

    pto = work_dir / "project.pto"
    pto_session = work_dir / "project_session.pto"
    pto_cp = work_dir / "project_cp.pto"
    pto_opt = work_dir / "project_opt.pto"

    log_path.write_text("", encoding="utf-8")

    enhanced = False
    preprocess = False
    normalize_srgb = True
    meta_path = room_dir / "upload.json"
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            enhanced = bool(meta.get("enhanced", False))
            preprocess = bool(meta.get("preprocess", False))
            normalize_srgb = bool(meta.get("normalize_srgb", True))
        except Exception:
            enhanced = False
            preprocess = False
            normalize_srgb = True

    session = find_room_session(room_dir)
    neutralize_photometric = True
    lock_yaw = False
    lock_pitch = False
    lock_roll = False
    output_projection: str | None = None
    output_canvas: tuple[int, int] | None = None
    cpclean_max_distance: float | None = None
    if session is not None:
        # Le pré-traitement OpenCV est volontairement OFF par défaut car certains
        # binaires Hugin/cpfind sont sensibles aux JPEG ré-encodés (crash).
        if isinstance(session.get("preprocess"), bool):
            preprocess = bool(session.get("preprocess"))

        if isinstance(session.get("normalize_srgb"), bool):
            normalize_srgb = bool(session.get("normalize_srgb"))

        # Permet de revenir à un pipeline "legacy" (souvent plus rouge) en désactivant
        # la neutralisation photométrique automatique du .pto.
        if isinstance(session.get("neutralize_photometric"), bool):
            neutralize_photometric = bool(session.get("neutralize_photometric"))
        if bool(session.get("legacy_red_pipeline", False)):
            neutralize_photometric = False

        lock_yaw, lock_pitch, lock_roll = session_lock_axes(session)
        output_projection = session_output_projection(session)
        output_canvas = session_output_canvas(session)
        cpclean_max_distance = session_cpclean_max_distance(session)

        ordered = order_images_from_session(imgs, session)
        if ordered is not None:
            imgs = ordered

    try:
        # Pré-traitement optionnel OpenCV (désactivé par défaut)
        imgs_for_hugin = imgs
        if preprocess:
            pre_dir = work_dir / "pre"
            imgs_for_hugin = preprocess_images_opencv(imgs, pre_dir, log_path)
        else:
            with log_path.open("a", encoding="utf-8") as f:
                f.write("Preprocess disabled; using original input images.\n")

        # Normalisation amont (par défaut ON) : convertit en PNG RGB pour stabiliser la colorimétrie/gamma.
        if normalize_srgb:
            pre_srgb_dir = work_dir / "pre_srgb"
            imgs_for_hugin = normalize_images_for_hugin(imgs_for_hugin, pre_srgb_dir, log_path)
        else:
            with log_path.open("a", encoding="utf-8") as f:
                f.write("Input normalization disabled; using images as-is for Hugin.\n")

        run(
            ["pto_gen", "-o", str(pto), *[str(p) for p in imgs_for_hugin]],
            cwd=work_dir,
            log_path=log_path,
        )

        pto_to_match = pto
        if session is not None:
            shutil.copyfile(pto, pto_session)
            if patch_pto_with_session_angles(pto_session, session):
                with log_path.open("a", encoding="utf-8") as f:
                    f.write("Applied session.json angles (yaw/hfov) to project_session.pto\n")
                pto_to_match = pto_session
            else:
                with log_path.open("a", encoding="utf-8") as f:
                    f.write("session.json present but no valid photos/yaw found; skipping angle injection.\n")

        extra_cpfind_args: list[str] = []
        if session is not None:
            raw_args = session.get("cpfind_args")
            if isinstance(raw_args, list):
                for a in raw_args:
                    if isinstance(a, str) and a.startswith("--"):
                        extra_cpfind_args.append(a)

        # cpfind: certains modes sont mutuellement exclusifs (linearmatch, multirow, prealigned, allpairs).
        # Par défaut on utilise --multirow, mais si l'utilisateur demande un autre mode exclusif,
        # on ne doit PAS ajouter --multirow.
        exclusive_modes = {"--linearmatch", "--prealigned", "--allpairs", "--multirow"}
        requested_exclusive = [a for a in extra_cpfind_args if a in exclusive_modes]
        use_multirow_default = True
        if any(a in {"--linearmatch", "--prealigned", "--allpairs"} for a in requested_exclusive):
            use_multirow_default = False

        # Évite les doublons/contradictions: on ne garde pas --multirow si on l'ajoute par défaut.
        filtered_extra = [a for a in extra_cpfind_args if a != "--multirow"]

        cpfind_cmd = ["cpfind"]
        if use_multirow_default:
            cpfind_cmd.append("--multirow")
        cpfind_cmd.extend(filtered_extra)
        cpfind_cmd.extend(["-o", str(pto_cp), str(pto_to_match)])

        run(cpfind_cmd, cwd=work_dir, log_path=log_path)

        txt = pto_cp.read_text(encoding="utf-8", errors="ignore")
        if not has_control_points(txt):
            return JSONResponse(
                status_code=200,
                content={
                    "status": "FAILED_NO_MATCHES",
                    "detail": "No control points found. Recapture needed.",
                },
            )

        # Nettoyage des mauvais points de contrôle (tolérance réglable)
        pto_after_cp = pto_cp
        if cpclean_max_distance is not None:
            pto_clean = work_dir / "project_clean.pto"
            run(
                [
                    "cpclean",
                    "-o",
                    str(pto_clean),
                    "-n",
                    f"{cpclean_max_distance}",
                    str(pto_cp),
                ],
                cwd=work_dir,
                log_path=log_path,
            )
            txt_clean = pto_clean.read_text(encoding="utf-8", errors="ignore")
            if not has_control_points(txt_clean):
                return JSONResponse(
                    status_code=200,
                    content={
                        "status": "FAILED_NO_MATCHES",
                        "detail": "Control points were removed by cpclean; recapture needed.",
                    },
                )
            pto_after_cp = pto_clean

        # Optimisation
        lock_all = lock_yaw and lock_pitch and lock_roll
        if lock_all:
            # Mode guidé strict: pas d'optimisation géométrique, uniquement photométrique.
            run(["autooptimiser", "-m", "-o", str(pto_opt), str(pto_after_cp)], cwd=work_dir, log_path=log_path)
        else:
            run(
                ["autooptimiser", "-a", "-l", "-s", "-o", str(pto_opt), str(pto_after_cp)],
                cwd=work_dir,
                log_path=log_path,
            )

            # Si des axes sont verrouillés, on ré-injecte les poses session après autooptimiser.
            if session is not None and (lock_yaw or lock_pitch or lock_roll):
                if patch_pto_with_session_pose_mask(
                    pto_opt,
                    session,
                    lock_yaw=lock_yaw,
                    lock_pitch=lock_pitch,
                    lock_roll=lock_roll,
                ):
                    with log_path.open("a", encoding="utf-8") as f:
                        f.write(
                            f"Re-applied locked pose axes after autooptimiser (yaw={lock_yaw}, pitch={lock_pitch}, roll={lock_roll})\n"
                        )

        # Neutralisation photométrique (évite certains casts forts dès `nona`).
        if neutralize_photometric:
            neutralize_pto_photometric(pto_opt, log_path)
        else:
            with log_path.open("a", encoding="utf-8") as f:
                f.write("Photometric neutralization disabled (legacy pipeline)\n")

        # Réglage projection + canvas (si demandé) avant `nona`
        pto_for_nona = pto_opt
        if output_projection is not None or output_canvas is not None:
            pto_mod = work_dir / "project_out.pto"
            cmd = ["pano_modify", "-o", str(pto_mod)]
            if output_projection is not None:
                # Hugin projection numbers: equirectangular = 2, rectilinear = 0
                proj_num = 2 if output_projection == "equirect" else 0
                cmd.extend(["-p", str(proj_num)])
            if output_canvas is not None:
                cmd.append(f"--canvas={output_canvas[0]}x{output_canvas[1]}")
            cmd.append(str(pto_opt))
            run(cmd, cwd=work_dir, log_path=log_path)
            pto_for_nona = pto_mod

        # Important: nettoyer les sorties précédentes. Sinon, on peut re-mélanger
        # des panoXXXX.tif obsolètes et provoquer un échec de enblend.
        for old in work_dir.glob("pano*.tif"):
            try:
                old.unlink()
            except Exception:
                pass
        try:
            (work_dir / "blended.tif").unlink()
        except Exception:
            pass

        run(["nona", "-o", str(work_dir / "pano"), str(pto_for_nona)], cwd=work_dir, log_path=log_path)
        produced = sorted(work_dir.glob("pano*.tif"))
        if not produced:
            raise RuntimeError("nona output not found (pano*.tif)")
        if len(produced) < 2:
            raise RuntimeError(
                "nona produced <2 warped images; stitching cannot blend (need overlap/control points)"
            )

        blended = work_dir / "blended.tif"
        run(["enblend", "-o", str(blended), *[str(p) for p in produced]], cwd=work_dir, log_path=log_path)

        from PIL import Image, ImageEnhance, ImageFilter, ImageOps

        im = Image.open(blended).convert("RGB")

        if enhanced:
            # Amélioration "non-structurelle" (post-traitement) :
            # - autocontrast léger (évite les noirs/gris plats)
            # - micro-contraste et couleur très modérés
            # - netteté douce (unsharp)
            im = ImageOps.autocontrast(im, cutoff=1)
            im = ImageEnhance.Contrast(im).enhance(1.06)
            im = ImageEnhance.Color(im).enhance(1.04)
            im = im.filter(ImageFilter.UnsharpMask(radius=2, percent=120, threshold=3))

        # IMPORTANT viewer: Marzipano EquirectGeometry attend une équirect 2:1.
        # Si la projection est equirect (par défaut), on force 2:1.
        if output_projection in (None, "equirect"):
            im = ensure_equirect_2to1_canvas(im)

        pano8192 = pano_dir / "pano_8192.jpg"
        pano4096 = pano_dir / "pano_4096.jpg"
        pano_main = pano_dir / "pano_main.jpg"
        pano_preview = pano_dir / "pano_preview.jpg"

        main_w, main_h = (8192, 4096)
        if output_canvas is not None:
            main_w, main_h = output_canvas

        prev_w, prev_h = (max(1, int(main_w) // 2), max(1, int(main_h) // 2))

        im_main = im.resize((int(main_w), int(main_h)), Image.LANCZOS)
        # Noms historiques conservés pour compat (même si la taille a changé).
        im_main.save(pano8192, "JPEG", quality=92, optimize=True, progressive=True)
        im_main.save(pano_main, "JPEG", quality=92, optimize=True, progressive=True)

        im_prev = im.resize((int(prev_w), int(prev_h)), Image.LANCZOS)
        im_prev.save(pano4096, "JPEG", quality=90, optimize=True, progressive=True)
        im_prev.save(pano_preview, "JPEG", quality=90, optimize=True, progressive=True)

        return {
            "status": "OK",
            "pano8192": str(pano8192),
            "pano4096": str(pano4096),
            "pano_main": str(pano_main),
            "pano_preview": str(pano_preview),
            "output_size": {"w": int(main_w), "h": int(main_h)},
            "preview_size": {"w": int(prev_w), "h": int(prev_h)},
        }
    except Exception as e:
        return JSONResponse(status_code=200, content={"status": "ERROR", "detail": str(e)})


@app.get("/projects/{project_id}/rooms/{room_id}/pano/{size}")
def get_pano(project_id: str, room_id: str, size: str):
    room_dir = STORAGE / "projects" / project_id / "rooms" / room_id
    pano_dir = room_dir / "pano"
    fname = "pano_4096.jpg" if size == "4096" else "pano_8192.jpg"
    f = pano_dir / fname
    if not f.exists():
        raise HTTPException(404, "Panorama not found")
    return FileResponse(str(f))


def build_default_tour_json(project_id: str) -> dict:
    project_dir = STORAGE / "projects" / project_id
    rooms_root = project_dir / "rooms"
    scenes = []

    if not rooms_root.exists():
        return {"scenes": []}

    for room_dir in sorted([p for p in rooms_root.iterdir() if p.is_dir()]):
        room_id = room_dir.name
        pano4096 = room_dir / "pano" / "pano_4096.jpg"
        if not pano4096.exists():
            continue

        scenes.append(
            {
                "id": room_id,
                "title": room_id,
                "panoramaUrl": f"panos/{room_id}/pano_4096.jpg",
                "hotspots": [],
            }
        )

    return {"scenes": scenes}


@app.get("/projects/{project_id}/export.zip")
def export_project_zip(project_id: str):
    project_dir = STORAGE / "projects" / project_id
    if not project_dir.exists():
        raise HTTPException(404, "Project not found")

    out_dir = project_dir / "exports"
    out_dir.mkdir(parents=True, exist_ok=True)

    zip_path = out_dir / f"immo360_{project_id}.zip"

    viewer_root = Path(__file__).parent / "templates" / "viewer"
    viewer_index = viewer_root / "index.html"

    tour = build_default_tour_json(project_id)

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        if viewer_index.exists():
            z.write(viewer_index, arcname="viewer/index.html")

        z.writestr("viewer/tour.json", json.dumps(tour, indent=2))

        rooms_root = project_dir / "rooms"
        if rooms_root.exists():
            for room_dir in sorted([p for p in rooms_root.iterdir() if p.is_dir()]):
                room_id = room_dir.name
                pano4096 = room_dir / "pano" / "pano_4096.jpg"
                pano8192 = room_dir / "pano" / "pano_8192.jpg"

                if pano4096.exists():
                    z.write(pano4096, arcname=f"viewer/panos/{room_id}/pano_4096.jpg")
                if pano8192.exists():
                    z.write(pano8192, arcname=f"viewer/panos/{room_id}/pano_8192.jpg")

    return FileResponse(str(zip_path), filename=zip_path.name)
