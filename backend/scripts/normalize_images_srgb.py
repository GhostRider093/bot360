from __future__ import annotations

import argparse
import io
from pathlib import Path

from PIL import Image, ImageCms

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def _iter_images(src_dir: Path) -> list[Path]:
    return sorted([p for p in src_dir.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS])


def _convert_to_srgb(im: Image.Image) -> tuple[Image.Image, bool, str | None]:
    """Returns (rgb_image, converted, note).

    - If an embedded ICC profile exists, converts pixels to sRGB.
    - Otherwise, just converts to RGB.

    We intentionally do NOT embed an ICC profile in outputs, to avoid downstream tools
    misinterpreting profiles; outputs are "assume sRGB".
    """

    icc_bytes = im.info.get("icc_profile")
    if not icc_bytes:
        return im.convert("RGB"), False, None

    try:
        src_prof = ImageCms.ImageCmsProfile(io.BytesIO(icc_bytes))
        dst_prof = ImageCms.createProfile("sRGB")
        rgb = im.convert("RGB")
        out = ImageCms.profileToProfile(rgb, src_prof, dst_prof, outputMode="RGB")
        return out, True, ImageCms.getProfileName(src_prof)
    except Exception as e:  # pragma: no cover
        return im.convert("RGB"), False, f"icc_unreadable:{e}"


def main() -> int:
    ap = argparse.ArgumentParser(description="Normalise des images d'entrée en sRGB (conversion ICC->sRGB si profil présent).")
    ap.add_argument("src", type=Path, help="Dossier source (jpg/png/webp)")
    ap.add_argument("dst", type=Path, help="Dossier destination")
    ap.add_argument("--format", choices=["png", "jpg"], default="png", help="Format de sortie")
    ap.add_argument("--jpg-quality", type=int, default=95, help="Qualité JPG si --format=jpg")
    args = ap.parse_args()

    src: Path = args.src
    dst: Path = args.dst
    if not src.exists() or not src.is_dir():
        raise SystemExit(f"Source introuvable: {src}")

    dst.mkdir(parents=True, exist_ok=True)

    images = _iter_images(src)
    if not images:
        raise SystemExit(f"Aucune image trouvée dans: {src}")

    converted_count = 0
    for p in images:
        im = Image.open(p)
        rgb, converted, note = _convert_to_srgb(im)
        if converted:
            converted_count += 1

        out_name = p.stem + (".png" if args.format == "png" else ".jpg")
        out_path = dst / out_name

        if args.format == "png":
            rgb.save(out_path, format="PNG", optimize=True)
        else:
            rgb.save(out_path, format="JPEG", quality=int(args.jpg_quality), optimize=True, progressive=True)

        if note:
            print(f"{p.name} -> {out_name} ({'converted' if converted else 'rgb'}) profile={note}")

    print(f"OK: {len(images)} images écrites dans {dst} (converted={converted_count})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
