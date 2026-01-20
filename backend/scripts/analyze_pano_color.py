from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageStat


def percentile_from_hist(hist: list[int], p: float) -> int:
    total = sum(hist)
    target = total * p
    acc = 0
    for i, c in enumerate(hist):
        acc += c
        if acc >= target:
            return i
    return 255


def image_stats(path: Path, sample_width: int = 800) -> dict:
    im0 = Image.open(path)
    icc = bool(im0.info.get("icc_profile"))

    im = im0.convert("RGB")
    w, h = im.size
    sh = max(1, int(sample_width * h / max(1, w)))
    sample = im.resize((sample_width, sh))

    r, g, b = (float(x) for x in ImageStat.Stat(sample).mean)
    rg = (r / g) if g else 0.0
    rb = (r / b) if b else 0.0

    hists = [sample.getchannel(i).histogram() for i in range(3)]
    p05 = [percentile_from_hist(hh, 0.05) for hh in hists]
    p50 = [percentile_from_hist(hh, 0.50) for hh in hists]
    p95 = [percentile_from_hist(hh, 0.95) for hh in hists]

    return {
        "file": path.name,
        "mode": im0.mode,
        "size": list(im0.size),
        "icc": icc,
        "mean": [round(r, 2), round(g, 2), round(b, 2)],
        "rg": round(rg, 3),
        "rb": round(rb, 3),
        "p05": p05,
        "p50": p50,
        "p95": p95,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("path", type=Path, help="Dossier pano/ ou fichier image")
    ap.add_argument("--glob", default="pano_8192*.jpg")
    ap.add_argument("--sample-width", type=int, default=800)
    args = ap.parse_args()

    paths: list[Path]
    if args.path.is_dir():
        paths = sorted(args.path.glob(args.glob))
    else:
        paths = [args.path]

    if not paths:
        raise SystemExit(f"No files found for {args.path} {args.glob}")

    for p in paths:
        s = image_stats(p, sample_width=args.sample_width)
        print(s)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
