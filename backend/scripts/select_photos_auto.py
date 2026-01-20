from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


CP_RE = re.compile(r"^c\s+n(?P<a>\d+)\s+N(?P<b>\d+)\b")


def run_cmd(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=str(cwd),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )


def iter_images(directory: Path) -> list[Path]:
    exts = {".jpg", ".jpeg", ".png", ".webp"}
    return sorted([p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in exts])


def update_pto_kv(line: str, key: str, value: float) -> str:
    pattern = rf"(?<!\\S){re.escape(key)}(=)?[-0-9.]+"
    m = re.search(pattern, line)
    if not m:
        return line

    formatted = f"{value:.6f}".rstrip("0").rstrip(".")
    repl = f"{key}{formatted}"
    return re.sub(pattern, repl, line, count=1)


def patch_pto(pto_path: Path, hfov: float | None, yaws: list[float] | None) -> None:
    lines = pto_path.read_text(encoding="utf-8", errors="ignore").splitlines(keepends=True)
    out: list[str] = []
    img_index = 0
    for line in lines:
        if not line.startswith("i "):
            out.append(line)
            continue

        new_line = line
        if yaws is not None and img_index < len(yaws):
            new_line = update_pto_kv(new_line, "y", float(yaws[img_index]))
            new_line = update_pto_kv(new_line, "p", 0.0)
            new_line = update_pto_kv(new_line, "r", 0.0)

        if hfov is not None:
            new_line = update_pto_kv(new_line, "v", float(hfov))

        out.append(new_line)
        img_index += 1

    pto_path.write_text("".join(out), encoding="utf-8")


def indices_for_n(total: int, n: int, offset: int) -> list[int]:
    # Même logique que pick_evenly, mais on permet de décaler l'échantillonnage.
    step = total / float(n)
    idxs: list[int] = []
    seen = set()
    for i in range(n):
        raw = int(math.floor(i * step))
        raw = min(raw, total - 1)
        j = (raw + offset) % total
        if j not in seen:
            idxs.append(j)
            seen.add(j)
    return idxs


@dataclass(frozen=True)
class MatchScore:
    adjacent_sum: int
    adjacent_min: int
    adjacent_zero: int
    parsed_pairs: int


def parse_adjacent_matches_from_pto(cp_pto_path: Path, n_images: int) -> MatchScore:
    """Score les matches adjacents à partir du .pto écrit par cpfind.

    On compte le nombre de points de contrôle (lignes `c ...`) entre les paires
    d'images adjacentes (0-1, 1-2, ...). C'est plus robuste que parser stdout
    (formats différents selon versions/builds).
    """
    if not cp_pto_path.exists():
        return MatchScore(adjacent_sum=0, adjacent_min=0, adjacent_zero=n_images - 1, parsed_pairs=0)

    # Scoring de connectivité globale:
    # - adjacent_sum   => total de points de contrôle (plus = mieux)
    # - adjacent_min   => degré minimal par image (évite les images isolées)
    # - adjacent_zero  => nombre d'images isolées (degré=0)
    degree = [0] * int(n_images)
    parsed_cp = 0
    for raw in cp_pto_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        m = CP_RE.match(raw.strip())
        if not m:
            continue
        a = int(m.group("a"))
        b = int(m.group("b"))
        if a == b:
            continue
        if not (0 <= a < n_images and 0 <= b < n_images):
            continue
        degree[a] += 1
        degree[b] += 1
        parsed_cp += 1

    if parsed_cp <= 0:
        return MatchScore(adjacent_sum=0, adjacent_min=0, adjacent_zero=n_images - 1, parsed_pairs=0)

    min_deg = min(degree) if degree else 0
    zero_deg = sum(1 for d in degree if d == 0)
    return MatchScore(
        adjacent_sum=parsed_cp,
        adjacent_min=min_deg,
        adjacent_zero=zero_deg,
        parsed_pairs=parsed_cp,
    )


def choose_best_subset(images: list[Path], n: int, hfov: float) -> tuple[list[Path], MatchScore, int]:
    total = len(images)
    if n > total:
        raise ValueError(f"n ({n}) > total images ({total})")

    best: tuple[list[Path], MatchScore, int] | None = None

    with tempfile.TemporaryDirectory(prefix="immo360_select_") as tmp:
        tmp_dir = Path(tmp)

        for offset in range(total):
            idxs = indices_for_n(total, n, offset)
            if len(idxs) != n:
                continue

            subset = [images[i] for i in idxs]

            pto = tmp_dir / f"project_off{offset:02d}.pto"
            # pto_gen écrit des chemins; on lui passe des paths absolus.
            r = run_cmd(["pto_gen", "-o", str(pto), *[str(p) for p in subset]], cwd=tmp_dir)
            if r.returncode != 0 or not pto.exists():
                continue

            # IMPORTANT: on évite d'injecter des yaws théoriques avant cpfind.
            # Sur des captures difficiles (couloir, motifs répétitifs, ordre incertain),
            # une hypothèse d'angles trop stricte peut faire chuter les matches.
            # On se contente de stabiliser le HFOV.
            patch_pto(pto, hfov=hfov, yaws=None)

            cp_pto = tmp_dir / f"cp_off{offset:02d}.pto"
            r2 = run_cmd(["cpfind", "--multirow", "-o", str(cp_pto), str(pto)], cwd=tmp_dir)
            if r2.returncode != 0:
                continue

            score = parse_adjacent_matches_from_pto(cp_pto, n_images=n)

            # Comparateur: on maximise d'abord le min adjacent (évite les ruptures),
            # puis on minimise le nombre de zéros, puis on maximise la somme.
            if best is None:
                best = (subset, score, offset)
                continue

            _, best_score, _ = best
            cand_key = (score.adjacent_min, -score.adjacent_zero, score.adjacent_sum)
            best_key = (best_score.adjacent_min, -best_score.adjacent_zero, best_score.adjacent_sum)
            if cand_key > best_key:
                best = (subset, score, offset)

    if best is None:
        # fallback: échantillonnage sans scoring
        subset = [images[i] for i in indices_for_n(len(images), n, 0)][:n]
        score = MatchScore(adjacent_sum=0, adjacent_min=0, adjacent_zero=n - 1, parsed_pairs=0)
        return subset, score, 0

    return best


def infer_profile(room_type: str | None, length: float | None, width: float | None) -> str:
    if room_type:
        return room_type
    if length and width and width > 0:
        ratio = length / width
        if ratio >= 2.0:
            return "corridor"
    return "room"


def recommend_n(hfov: float, profile: str) -> int:
    # Référentiel Immo360 v1 (standard officiel):
    # - petites pièces (WC/salle d'eau): 8 (45°)
    # - pièces standard (chambre/bureau/cuisine): 12 (30°)
    # - grandes pièces: 15–18 (20–24°) => on prend 16 par défaut
    #
    # Cas couloir: en pratique, c'est souvent un cas difficile (motifs répétitifs/parallaxe).
    # On garde un mode dédié un peu plus "SAFE".
    if profile == "small":
        return 8
    if profile == "room":
        return 12
    if profile == "wide":
        return 16
    if profile == "corridor":
        return 14

    # Fallback: si profil inconnu, on reste sur 12.
    return 12


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description=(
            "Sélection automatique d'un sous-ensemble de photos 360° en scorant les matches cpfind \
(via Hugin). Écrit un session.json compatible backend Immo360."
        )
    )
    ap.add_argument("--input-dir", required=True, help="Dossier contenant les images (jpg/png/webp).")
    ap.add_argument("--out-session", required=True, help="Chemin de sortie session.json.")
    ap.add_argument("--hfov", type=float, default=70.0, help="HFOV à injecter dans le .pto (degrés).")
    ap.add_argument("--n", type=int, default=0, help="Nombre de photos à sélectionner (0 = auto).")
    ap.add_argument("--room-type", choices=["corridor", "room", "small", "wide"], default=None)
    ap.add_argument("--length", type=float, default=None, help="Longueur pièce (m), optionnel.")
    ap.add_argument("--width", type=float, default=None, help="Largeur pièce (m), optionnel.")

    args = ap.parse_args(argv)

    input_dir = Path(args.input_dir)
    images = iter_images(input_dir)
    # Mode auto (0) suit le référentiel (>= 8). Mode forcé (--n) peut descendre
    # plus bas pour des tests/expérimentations, mais on garde une limite minimale
    # pour éviter des projets dégénérés.
    min_n_allowed = 6
    if args.n and int(args.n) > 0:
        if len(images) < int(args.n):
            print(f"Not enough images in {input_dir}: {len(images)} (need >= {int(args.n)})")
            return 2
    else:
        if len(images) < 8:
            print(f"Not enough images in {input_dir}: {len(images)} (need >= 8)")
            return 2

    profile = infer_profile(args.room_type, args.length, args.width)

    n = int(args.n)
    if n <= 0:
        n = recommend_n(args.hfov, profile)

    if n < min_n_allowed:
        print(f"Requested n={n} is too small (min={min_n_allowed}).")
        return 2

    if n > len(images):
        print(f"Requested n={n} but only {len(images)} images are available in {input_dir}.")
        return 2

    subset, score, offset = choose_best_subset(images, n=n, hfov=float(args.hfov))

    step = 360.0 / n
    photos = [{"file": p.name, "yaw": round(i * step, 6)} for i, p in enumerate(subset)]
    session = {
        "fov_h": float(args.hfov),
        "normalize_srgb": True,
        "preprocess": False,
        "profile": profile,
        "n_selected": n,
        "offset": offset,
        "score": {
            "adjacent_min": score.adjacent_min,
            "adjacent_sum": score.adjacent_sum,
            "adjacent_zero": score.adjacent_zero,
            "parsed_pairs": score.parsed_pairs,
        },
        "photos": photos,
    }

    out_path = Path(args.out_session)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(session, indent=2), encoding="utf-8")

    print(f"Selected {n}/{len(images)} images (profile={profile}, hfov={args.hfov}).")
    print(f"Score: min={score.adjacent_min} sum={score.adjacent_sum} zero={score.adjacent_zero} (offset={offset})")
    for item in photos:
        print(f"- {item['file']} yaw={item['yaw']}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
