from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str((REPO_ROOT / "backend").resolve()))

from app.main import maybe_fix_red_cast_rgb  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("input", type=Path)
    ap.add_argument("--output", type=Path, default=None)
    ap.add_argument("--inplace", action="store_true", help="Écrase le fichier d'entrée (avec backup)")
    ap.add_argument("--backup", action="store_true", help="Crée un backup *_before_redfix.jpg")
    ap.add_argument("--log", type=Path, default=None)
    args = ap.parse_args()

    inp: Path = args.input
    if not inp.exists():
        raise SystemExit(f"Input not found: {inp}")

    log_path = args.log or (inp.parent / "redfix.log")

    if args.inplace:
        out = inp
    else:
        out = args.output or inp.with_name(inp.stem + "_redfix" + inp.suffix)

    if args.backup and out == inp:
        backup = inp.with_name(inp.stem + "_before_redfix" + inp.suffix)
        if not backup.exists():
            backup.write_bytes(inp.read_bytes())

    im = Image.open(inp)
    fixed = maybe_fix_red_cast_rgb(im, log_path)

    fixed.save(out, "JPEG", quality=92, optimize=True, progressive=True)
    print(f"Wrote: {out}")
    print(f"Log: {log_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
