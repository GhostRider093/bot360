from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageStat


def fix_red_cast(im: Image.Image) -> tuple[Image.Image, dict]:
    if im.mode != "RGB":
        im = im.convert("RGB")

    w, h = im.size
    sample_w = 512
    sample_h = max(1, int(sample_w * h / max(1, w)))
    sample = im.resize((sample_w, sample_h))

    dark_thr = 8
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

    rg = r / g if g > 1e-6 else float("inf")
    rb = r / b if b > 1e-6 else float("inf")

    info: dict = {
        "size": (w, h),
        "mean_rgb": (r, g, b),
        "coverage": coverage,
        "ratio_rg": rg,
        "ratio_rb": rb,
        "applied": False,
    }

    if rg < 1.15 and rb < 1.15:
        return im, info

    target = (r + g + b) / 3.0
    gains = [target / r, target / g, target / b]
    gains = [max(0.70, min(1.30, x)) for x in gains]
    strength = 0.65
    gains = [1.0 + (x - 1.0) * strength for x in gains]

    info.update({"gains": gains, "strength": strength, "applied": True})

    r_ch, g_ch, b_ch = im.split()
    r_ch = r_ch.point(lambda v: 255 if v * gains[0] >= 255 else int(v * gains[0]))
    g_ch = g_ch.point(lambda v: 255 if v * gains[1] >= 255 else int(v * gains[1]))
    b_ch = b_ch.point(lambda v: 255 if v * gains[2] >= 255 else int(v * gains[2]))
    return Image.merge("RGB", (r_ch, g_ch, b_ch)), info


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--input",
        default=r"storage/projects/smoke/rooms/room1/pano/pano_8192.jpg",
        help="Chemin du JPG à corriger",
    )
    parser.add_argument(
        "--output",
        default="",
        help="Chemin de sortie (par défaut: <input>_fixed.jpg)",
    )
    parser.add_argument(
        "--inplace",
        action="store_true",
        help="Écrase le fichier d'entrée (en sauvegardant un backup *_before_redfix.jpg)",
    )
    args = parser.parse_args()

    inp = Path(args.input)
    if not inp.is_absolute():
        inp = (Path.cwd() / inp).resolve()

    if not inp.exists():
        raise SystemExit(f"Input not found: {inp}")

    out: Path
    if args.inplace:
        out = inp
    else:
        out = Path(args.output) if args.output else inp.with_name(inp.stem + "_fixed" + inp.suffix)
        if not out.is_absolute():
            out = (Path.cwd() / out).resolve()

    im = Image.open(inp).convert("RGB")
    fixed, info = fix_red_cast(im)

    print("BEFORE", info)

    if args.inplace:
        backup = inp.with_name(inp.stem + "_before_redfix" + inp.suffix)
        if not backup.exists():
            im.save(backup, "JPEG", quality=92, optimize=True, progressive=True)
            print("Backup:", backup)

    fixed.save(out, "JPEG", quality=92, optimize=True, progressive=True)
    print("Wrote:", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
