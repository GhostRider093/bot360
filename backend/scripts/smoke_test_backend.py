from __future__ import annotations

import argparse
import math
from pathlib import Path

import requests


IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def iter_images(directory: Path) -> list[Path]:
    return sorted([p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS])


def pick_evenly(images: list[Path], max_images: int) -> list[Path]:
    if max_images <= 0 or len(images) <= max_images:
        return images
    step = len(images) / float(max_images)
    picked: list[Path] = []
    for i in range(max_images):
        idx = int(math.floor(i * step))
        idx = min(idx, len(images) - 1)
        picked.append(images[idx])
    # Déduplique si arrondi identique
    out: list[Path] = []
    seen = set()
    for p in picked:
        if p not in seen:
            out.append(p)
            seen.add(p)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Immo360 smoke test: upload + stitch")
    parser.add_argument("base", nargs="?", default="http://127.0.0.1:8000")
    parser.add_argument("--project", default="smoke")
    parser.add_argument("--room", default="room1")
    parser.add_argument(
        "--dir",
        dest="images_dir",
        default=None,
        help="Dossier source d'images à uploader (jpg/png/webp).",
    )
    parser.add_argument(
        "--max",
        type=int,
        default=0,
        help="Si >0, limite le nombre d'images uploadées en échantillonnant régulièrement.",
    )
    parser.add_argument(
        "--skip-upload",
        action="store_true",
        help="Ne pas uploader; lance uniquement /stitch sur les images déjà présentes côté backend.",
    )
    parser.add_argument(
        "--enhanced",
        action="store_true",
        help="Active le post-traitement visuel côté backend (mode ENHANCED).",
    )
    parser.add_argument(
        "--no-normalize-srgb",
        action="store_true",
        help=(
            "Désactive la normalisation amont (conversion PNG sRGB) côté backend. "
            "Utile pour conserver EXIF/FOV des JPEG originaux si le stitch est très décalé."
        ),
    )

    args = parser.parse_args()

    base: str = args.base
    project_id: str = args.project
    room_id: str = args.room

    image_paths: list[Path] = []
    if not args.skip_upload:
        if args.images_dir:
            src_dir = Path(args.images_dir)
        else:
            # Mode historique: samples repo
            src_dir = Path(__file__).resolve().parents[2] / "docs" / "samples" / "room1"

        if not src_dir.exists():
            print(f"Missing images directory: {src_dir}")
            return 2

        image_paths = iter_images(src_dir)
        if not image_paths:
            print(f"No images found in: {src_dir}")
            return 2

        # Par défaut, on garde le smoke test rapide pour les samples.
        if not args.images_dir and args.max <= 0:
            image_paths = image_paths[:8]
        else:
            image_paths = pick_evenly(image_paths, args.max)

        files = []
        for p in image_paths:
            # Content-Type simple: suffisant pour FastAPI.
            files.append(("files", (p.name, p.read_bytes(), "application/octet-stream")))

        print(f"Uploading {len(files)} images…")
        data: dict[str, str] = {}
        if args.enhanced:
            data["enhanced"] = "true"
        if args.no_normalize_srgb:
            data["normalize_srgb"] = "false"
        data_to_send = data if data else None
        r = requests.post(
            f"{base}/projects/{project_id}/rooms/{room_id}/upload",
            files=files,
            data=data_to_send,
        )
        r.raise_for_status()
        print(r.json())

    print("Stitching…")
    r = requests.post(f"{base}/projects/{project_id}/rooms/{room_id}/stitch")
    r.raise_for_status()
    data = r.json()
    print(data)

    if data.get("status") != "OK":
        print("Smoke test did not produce pano (status != OK)")
        return 1

    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
