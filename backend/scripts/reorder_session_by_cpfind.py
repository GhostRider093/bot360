from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}

# Ex: "i3 <> i4 : Found 0 matches"
PAIR_RE = re.compile(r"^i(?P<a>\d+)\s*<>\s*i(?P<b>\d+)\s*:\s*Found\s+(?P<m>\d+)\s+matches\s*$")


def iter_images(directory: Path) -> list[Path]:
    return sorted([p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS])


def run_cmd(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=str(cwd),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )


def parse_weights(cpfind_stdout: str, n: int) -> list[list[int]]:
    w = [[0 for _ in range(n)] for _ in range(n)]
    for line in cpfind_stdout.splitlines():
        m = PAIR_RE.match(line.strip())
        if not m:
            continue
        a = int(m.group("a"))
        b = int(m.group("b"))
        matches = int(m.group("m"))
        if 0 <= a < n and 0 <= b < n and a != b:
            # On garde le max observé (cpfind peut tester une paire plusieurs fois selon les phases)
            w[a][b] = max(w[a][b], matches)
            w[b][a] = max(w[b][a], matches)
    return w


def greedy_order(weights: list[list[int]]) -> list[int]:
    n = len(weights)
    if n <= 1:
        return list(range(n))

    totals = [sum(row) for row in weights]
    start = max(range(n), key=lambda i: totals[i])

    order = [start]
    used = {start}

    while len(order) < n:
        cur = order[-1]
        # Choisit le prochain non utilisé le plus connecté au courant (puis total)
        cand = max(
            (i for i in range(n) if i not in used),
            key=lambda i: (weights[cur][i], totals[i]),
        )
        order.append(cand)
        used.add(cand)

    return order


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description=(
            "Ré-ordonne des photos 360° en se basant sur les counts de matches cpfind, puis écrit un session.json (ordre + yaw). "
            "Utile quand l'ordre des fichiers (WhatsApp, renommage, etc.) ne correspond pas à l'ordre de rotation."
        )
    )
    ap.add_argument("--input-dir", required=True, help="Dossier contenant les images.")
    ap.add_argument("--out-session", required=True, help="Chemin de sortie session.json.")
    ap.add_argument("--hfov", type=float, default=70.0, help="HFOV (degrés) à écrire dans session.json.")
    args = ap.parse_args(argv)

    input_dir = Path(args.input_dir)
    images = iter_images(input_dir)
    if len(images) < 8:
        print(f"Not enough images in {input_dir}: {len(images)} (need >= 8)")
        return 2

    with tempfile.TemporaryDirectory(prefix="immo360_reorder_") as tmp:
        tmp_dir = Path(tmp)
        pto = tmp_dir / "project.pto"
        r = run_cmd(["pto_gen", "-o", str(pto), *[str(p.resolve()) for p in images]], cwd=tmp_dir)
        if r.returncode != 0 or not pto.exists():
            print(r.stdout)
            print("pto_gen failed")
            return 3

        cp_pto = tmp_dir / "cp.pto"
        r2 = run_cmd(["cpfind", "--multirow", "-o", str(cp_pto), str(pto)], cwd=tmp_dir)
        if r2.returncode != 0 or not cp_pto.exists():
            print(r2.stdout)
            print("cpfind failed")
            return 4

        weights = parse_weights(r2.stdout, n=len(images))
        order_idx = greedy_order(weights)

    n = len(order_idx)
    step = 360.0 / n
    photos = [{"file": images[i].name, "yaw": round(k * step, 6)} for k, i in enumerate(order_idx)]

    session = {
        "fov_h": float(args.hfov),
        "normalize_srgb": True,
        "preprocess": False,
        "profile": "reordered",
        "n_selected": n,
        "score": {
            "method": "cpfind_greedy_order",
        },
        "photos": photos,
    }

    out_path = Path(args.out_session)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(session, indent=2), encoding="utf-8")

    print(f"Reordered {n} images.")
    for item in photos:
        print(f"- {item['file']} yaw={item['yaw']}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
