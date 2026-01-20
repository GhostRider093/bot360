from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw


def main() -> None:
    out_dir = Path(__file__).resolve().parents[2] / "docs" / "samples" / "room1"
    out_dir.mkdir(parents=True, exist_ok=True)

    w, h = 1920, 1080
    for i in range(8):
        im = Image.new("RGB", (w, h), (30, 30, 30))
        draw = ImageDraw.Draw(im)
        draw.rectangle([40, 40, w - 40, h - 40], outline=(200, 200, 200), width=6)
        draw.text((80, 80), f"Immo360 sample {i+1}/8", fill=(255, 255, 255))

        # add shifted vertical features to help matching
        x0 = 200 + i * 90
        for k in range(6):
            x = (x0 + k * 240) % w
            draw.rectangle([x, 140, x + 40, h - 140], fill=(60 + 20 * k, 80 + 10 * k, 140 + 5 * k))

        im.save(out_dir / f"img_{i+1:04d}.jpg", "JPEG", quality=92)

    print(f"Wrote samples to: {out_dir}")


if __name__ == "__main__":
    main()
