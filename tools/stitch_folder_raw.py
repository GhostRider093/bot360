from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")


def list_images(input_dir: Path) -> list[Path]:
    imgs = [p for p in sorted(input_dir.iterdir()) if p.is_file() and p.suffix.lower() in IMAGE_EXTS]
    return imgs


def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def run(cmd: list[str], cwd: Path, log_path: Path) -> None:
    with log_path.open("a", encoding="utf-8") as f:
        f.write("$ " + " ".join(cmd) + "\n")
        f.flush()

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=True,
        )
    except FileNotFoundError as e:
        raise RuntimeError(
            f"Binaire introuvable: {cmd[0]} (Hugin toolchain non installée ou pas dans PATH)"
        ) from e
    except subprocess.CalledProcessError as e:
        with log_path.open("a", encoding="utf-8") as f:
            f.write(e.stdout or "")
        raise RuntimeError(f"Commande échouée: {' '.join(cmd)}") from e

    with log_path.open("a", encoding="utf-8") as f:
        f.write(proc.stdout or "")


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


def patch_pto_with_session_angles(pto_path: Path, photos: list[dict], hfov: float | None) -> bool:
    """Injecte yaw/pitch/roll/hfov si possible. Retourne True si patch appliqué."""
    pose_by_stem: dict[str, dict[str, float]] = {}
    for p in photos:
        file = p.get("file")
        yaw = p.get("yaw")
        if not isinstance(file, str) or not isinstance(yaw, (int, float)):
            continue
        stem = Path(file).stem
        pose: dict[str, float] = {"yaw": float(yaw)}
        pitch = p.get("pitch")
        roll = p.get("roll")
        if isinstance(pitch, (int, float)):
            pose["pitch"] = float(pitch)
        if isinstance(roll, (int, float)):
            pose["roll"] = float(roll)
        pose_by_stem[stem] = pose

    if not pose_by_stem:
        return False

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


def has_control_points(pto_text: str) -> bool:
    # Heuristique simple: des lignes 'c ' existent.
    return any(line.startswith("c ") for line in pto_text.splitlines())


@dataclass
class Result:
    work_dir: Path
    blended_tif: Path
    pto: Path
    log_path: Path


def stitch_raw_folder(
    input_dir: Path,
    output_dir: Path,
    count: int,
    hfov: float | None,
    yaw_step: float | None,
    yaw_start: float,
    cpfind_allpairs: bool,
    reverse: bool,
) -> Result:
    imgs = list_images(input_dir)
    if not imgs:
        raise ValueError(f"Aucune image trouvée dans {input_dir}")

    if count <= 0:
        raise ValueError("--count doit être > 0")

    if len(imgs) < count:
        raise ValueError(f"Pas assez d'images: {len(imgs)} (demandé: {count})")

    imgs = imgs[:count]
    if reverse:
        imgs = list(reversed(imgs))
    if yaw_step is None:
        yaw_step = 360.0 / float(count)

    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir = output_dir / "work"
    work_dir.mkdir(parents=True, exist_ok=True)

    log_path = output_dir / "stitch_raw.log"
    log_path.write_text("", encoding="utf-8")

    # Prépare une session minimale (angles + hfov) uniquement pour patch du .pto.
    photos = []
    for idx, p in enumerate(imgs):
        photos.append(
            {
                "file": p.name,
                "yaw": float(yaw_start + idx * float(yaw_step)),
                "pitch": 0.0,
                "roll": 0.0,
            }
        )
    write_json(output_dir / "session_raw8.json", {"photos": photos, "hfov": hfov})

    pto = work_dir / "project.pto"
    pto_cp = work_dir / "project_cp.pto"
    pto_opt = work_dir / "project_opt.pto"

    # pto_gen est exécuté depuis work_dir: il faut des chemins absolus pour éviter
    # les surprises avec des chemins relatifs (sinon: "No valid image files given").
    run(["pto_gen", "-o", str(pto), *[str(p.resolve()) for p in imgs]], cwd=work_dir, log_path=log_path)
    patched = patch_pto_with_session_angles(pto, photos, hfov)
    with log_path.open("a", encoding="utf-8") as f:
        f.write(f"Patched PTO with session angles/hfov: {patched}\n")

    # Control points
    cpfind_cmd = ["cpfind"]
    if cpfind_allpairs:
        cpfind_cmd.append("--allpairs")
    else:
        cpfind_cmd.append("--multirow")
    cpfind_cmd.extend(["-o", str(pto_cp), str(pto)])
    run(cpfind_cmd, cwd=work_dir, log_path=log_path)

    if not has_control_points(pto_cp.read_text(encoding="utf-8", errors="ignore")):
        raise RuntimeError("Aucun point de contrôle trouvé (cpfind).")

    # Optimisation géométrique
    run(["autooptimiser", "-a", "-m", "-l", "-s", "-o", str(pto_opt), str(pto_cp)], cwd=work_dir, log_path=log_path)

    # Warping
    for old in work_dir.glob("pano*.tif"):
        try:
            old.unlink()
        except Exception:
            pass
    blended = output_dir / "blended.tif"
    try:
        blended.unlink()
    except Exception:
        pass

    run(["nona", "-o", str(work_dir / "pano"), str(pto_opt)], cwd=work_dir, log_path=log_path)
    produced = sorted(work_dir.glob("pano*.tif"))
    if not produced:
        raise RuntimeError("Sortie nona introuvable (pano*.tif)")

    # Blend (sortie brute)
    run(["enblend", "-o", str(blended), *[str(p) for p in produced]], cwd=work_dir, log_path=log_path)
    if not blended.exists():
        raise RuntimeError("enblend n'a pas produit blended.tif")

    return Result(work_dir=work_dir, blended_tif=blended, pto=pto_opt, log_path=log_path)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Stitch Hugin brut d'un dossier (sans pré-traitement ni post-traitement: sortie blended.tif)."
    )
    ap.add_argument("input_dir", type=Path, help="Dossier contenant les images source")
    ap.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Dossier de sortie (défaut: tmp/stitch_raw_<timestamp>)",
    )
    ap.add_argument("--count", type=int, default=8, help="Nombre d'images à prendre (défaut: 8)")
    ap.add_argument(
        "--hfov",
        type=float,
        default=80.0,
        help="HFOV (degrés) injecté dans le .pto si possible (défaut: 80)",
    )
    ap.add_argument(
        "--yaw-step",
        type=float,
        default=None,
        help="Pas yaw en degrés (défaut: 360/count)",
    )
    ap.add_argument("--yaw-start", type=float, default=0.0, help="Yaw de départ en degrés (défaut: 0)")
    ap.add_argument(
        "--allpairs",
        action="store_true",
        help="cpfind --allpairs (plus lent mais parfois plus robuste)",
    )
    ap.add_argument(
        "--reverse",
        action="store_true",
        help="Inverser l'ordre des photos (rotation anti-horaire)",
    )

    args = ap.parse_args()
    input_dir: Path = args.input_dir
    if not input_dir.exists() or not input_dir.is_dir():
        raise SystemExit(f"input_dir invalide: {input_dir}")

    if args.output_dir is None:
        repo_root = Path(__file__).resolve().parents[1]
        output_dir = repo_root / "tmp" / f"stitch_raw_{utc_stamp()}"
    else:
        output_dir = args.output_dir

    hfov = float(args.hfov) if args.hfov is not None else None

    res = stitch_raw_folder(
        input_dir=input_dir,
        output_dir=output_dir,
        count=int(args.count),
        hfov=hfov,
        yaw_step=args.yaw_step,
        yaw_start=float(args.yaw_start),
        cpfind_allpairs=bool(args.allpairs),
        reverse=bool(args.reverse),
    )

    print(str(res.blended_tif))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
