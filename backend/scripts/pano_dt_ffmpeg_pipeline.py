from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]


FACE_NAMES = [
    "px",  # +X (right)
    "nx",  # -X (left)
    "py",  # +Y (up)
    "ny",  # -Y (down)
    "pz",  # +Z (forward)
    "nz",  # -Z (back)
]


@dataclass(frozen=True)
class PipelinePaths:
    input_path: Path
    work_dir: Path
    cleaned_path: Path
    dt_out_path: Path
    cubemap_dir: Path


def _abs_in_repo(p: Path) -> Path:
    if p.is_absolute():
        return p
    return (REPO_ROOT / p).resolve()


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    print("$", " ".join(cmd))
    return subprocess.run(cmd, check=False)


def _dt_path_arg(p: Path) -> str:
    """darktable-cli (Windows) gère plus fiablement les chemins en slash (C:/...)."""

    return p.resolve().as_posix()


def _ensure_2to1_padding(src: Path, dst: Path, *, mode: str, quality: int) -> Path:
    """Pads vertically to reach 2:1 (H = round(W/2)). Non-destructive: writes dst."""

    im = Image.open(src).convert("RGB")
    w, h = im.size
    expected_h = int(round(w / 2))

    if h == expected_h:
        # No-op: just reuse src.
        return src

    if expected_h < h:
        raise SystemExit(
            f"Image non 2:1 et trop haute pour pad: {w}x{h} (attendu ~{w}x{expected_h}). "
            "Refaire un crop, ou désactiver --ensure-2to1."
        )

    top_pad = max(0, (expected_h - h) // 2)
    bot_pad = max(0, expected_h - h - top_pad)

    arr = np.asarray(im, dtype=np.uint8)

    if mode == "edge":
        top = np.repeat(arr[0:1, :, :], top_pad, axis=0) if top_pad else arr[0:0, :, :]
        bot = np.repeat(arr[-1:, :, :], bot_pad, axis=0) if bot_pad else arr[0:0, :, :]
        padded = np.concatenate([top, arr, bot], axis=0)
    elif mode == "blur":
        # Pillow-only blur to keep deps minimal.
        from PIL import ImageFilter

        blurred = Image.fromarray(arr, mode="RGB").filter(ImageFilter.GaussianBlur(radius=12))
        background = np.asarray(blurred.resize((w, expected_h), resample=Image.BILINEAR), dtype=np.uint8)
        padded = background
        y0 = int(top_pad)
        y1 = min(y0 + h, expected_h)
        padded[y0:y1, :, :] = arr[0 : (y1 - y0), :, :]
    else:
        raise ValueError(f"pad mode inconnu: {mode}")

    if padded.shape[0] != expected_h:
        padded = padded[:expected_h, :, :]

    dst.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(padded, mode="RGB").save(dst, quality=int(quality), optimize=True)
    return dst


def _build_ffmpeg_filter(face: int, *, out_forder: str, out_pad: float, h_flip: bool, v_flip: bool) -> str:
    """Returns a filter_complex that produces 6 labeled streams: [px]...[nz]."""

    w = face * 3
    h = face * 2
    flip_opts = []
    if h_flip:
        flip_opts.append("h_flip=1")
    if v_flip:
        flip_opts.append("v_flip=1")

    v360 = f"v360=e:c3x2:w={w}:h={h}:out_forder={out_forder}:out_pad={out_pad}"
    if flip_opts:
        v360 = v360 + ":" + ":".join(flip_opts)

    # Layout assumption for c3x2: positions 0..2 on first row, 3..5 on second row.
    # With out_forder=rludfb, we map:
    # (0,0)=r -> px, (1,0)=l -> nx, (2,0)=u -> py, (0,1)=d -> ny, (1,1)=f -> pz, (2,1)=b -> nz
    return (
        f"[0:v]{v360}[cm];"
        "[cm]split=6[a][b][c][d][e][f];"
        f"[a]crop={face}:{face}:0:0[px];"
        f"[b]crop={face}:{face}:{face}:0[nx];"
        f"[c]crop={face}:{face}:{face*2}:0[py];"
        f"[d]crop={face}:{face}:0:{face}[ny];"
        f"[e]crop={face}:{face}:{face}:{face}[pz];"
        f"[f]crop={face}:{face}:{face*2}:{face}[nz]"
    )


def _find_exe(explicit: str | None, default_name: str) -> str:
    if explicit:
        return explicit
    found = shutil.which(default_name)
    return found or default_name


def _paths(input_path: Path, work_dir: Path, *, face: int) -> PipelinePaths:
    work_dir.mkdir(parents=True, exist_ok=True)

    stem = input_path.stem

    cleaned_ext = input_path.suffix.lower() if input_path.suffix.lower() in {".jpg", ".jpeg", ".png", ".tif", ".tiff"} else ".jpg"
    cleaned_path = work_dir / f"{stem}_cleaned{cleaned_ext}"

    # Darktable output: keep as TIFF for quality + stability for ffmpeg.
    dt_out_path = work_dir / f"{stem}_dt.tif"

    # Cubemap faces output
    cubemap_dir = work_dir / f"{stem}_cubemap_{face}"

    return PipelinePaths(
        input_path=input_path,
        work_dir=work_dir,
        cleaned_path=cleaned_path,
        dt_out_path=dt_out_path,
        cubemap_dir=cubemap_dir,
    )


def main() -> int:
    ap = argparse.ArgumentParser(
        description=(
            "Pipeline pano pré-cubemap: (optionnel) ensure 2:1 -> Darktable CLI (style) -> FFmpeg v360 -> 6 faces cubemap.\n"
            "Objectif: l'humain règle une fois (style dt), la machine exécute toujours."
        )
    )

    ap.add_argument("input", type=Path, help="Panorama source (jpg/tif), idéalement équirect 2:1")
    ap.add_argument(
        "--work-dir",
        type=Path,
        default=(REPO_ROOT / "storage" / "projects" / "smoke" / "rooms" / "room1" / "pano" / "work" / "dt_pipeline"),
        help="Dossier de travail/sortie intermédiaire",
    )

    # Stage 1 (OpenCV/Pillow placeholder)
    ap.add_argument(
        "--ensure-2to1",
        action="store_true",
        help="Si l'image n'est pas en 2:1, pad verticalement vers 2:1 avant Darktable (non destructif).",
    )
    ap.add_argument("--pad-mode", choices=["edge", "blur"], default="edge", help="Mode de padding si --ensure-2to1")
    ap.add_argument("--quality", type=int, default=92, help="Qualité JPEG (si padding écrit une image)")

    # Stage 2 (Darktable)
    ap.add_argument(
        "--style",
        type=str,
        default=None,
        help=(
            "Nom du style Darktable (ex: pano_pre_cubemap). "
            "Si omis, Darktable exporte sans appliquer de style (utile pour tester l'installation)."
        ),
    )
    ap.add_argument(
        "--darktable-cli",
        type=str,
        default=None,
        help="Chemin vers darktable-cli (sinon cherche dans PATH)",
    )
    ap.add_argument(
        "--dt-configdir",
        type=Path,
        default=None,
        help=(
            "Configdir Darktable à utiliser (recommandé pour rendre le pipeline reproductible). "
            "Requis par darktable-cli quand --style est utilisé."
        ),
    )
    ap.add_argument(
        "--dt-cachedir",
        type=Path,
        default=None,
        help="Cachedir Darktable (optionnel, conseillé si vous isolez le configdir)",
    )
    ap.add_argument(
        "--dt-icctype",
        type=int,
        default=3,
        help="plugins/lighttable/export/icctype (défaut 3).",
    )
    ap.add_argument(
        "--dt-style-overwrite",
        action="store_true",
        help="Passe --style-overwrite (le style remplace la stack au lieu de l'ajouter)",
    )

    # Stage 3 (FFmpeg)
    ap.add_argument("--ffmpeg", type=str, default=None, help="Chemin vers ffmpeg (sinon cherche dans PATH)")
    ap.add_argument("--face", type=int, default=2048, help="Taille d'une face cubemap (ex: 2048)")
    ap.add_argument(
        "--out-forder",
        type=str,
        default="rludfb",
        help=(
            "Ordre des faces FFmpeg v360 out_forder (défaut rludfb = right,left,up,down,forward,back). "
            "Mapping attendu: px,nx,py,ny,pz,nz."
        ),
    )
    ap.add_argument("--out-pad", type=float, default=0.0, help="FFmpeg v360 out_pad (0..0.1)")
    ap.add_argument("--ff-hflip", action="store_true", help="FFmpeg v360 h_flip=1 (si miroir gauche/droite)")
    ap.add_argument("--ff-vflip", action="store_true", help="FFmpeg v360 v_flip=1")
    ap.add_argument(
        "--faces-format",
        choices=["jpg", "png"],
        default="jpg",
        help="Format de sortie des faces cubemap",
    )
    ap.add_argument(
        "--faces-quality",
        type=int,
        default=2,
        help=(
            "Qualité FFmpeg pour JPG (qscale: 2=meilleure, 31=moins bonne). Ignoré pour PNG. "
            "NB: ce n'est pas la même échelle que Pillow." 
        ),
    )

    args = ap.parse_args()

    input_path = _abs_in_repo(args.input)
    if not input_path.exists():
        raise SystemExit(f"Input introuvable: {input_path}")

    work_dir = _abs_in_repo(args.work_dir)
    p = _paths(input_path, work_dir, face=int(args.face))

    t0 = time.time()

    # 1) Ensure 2:1 (optional, non destructive)
    cleaned = input_path
    if args.ensure_2to1:
        cleaned = _ensure_2to1_padding(
            input_path,
            p.cleaned_path,
            mode=str(args.pad_mode),
            quality=int(args.quality),
        )

    # 2) Darktable CLI
    dt_cli = _find_exe(args.darktable_cli, "darktable-cli")

    dt_cmd: list[str] = [dt_cli, _dt_path_arg(cleaned), _dt_path_arg(p.dt_out_path)]
    if args.style:
        dt_cmd += ["--style", str(args.style)]
        if args.dt_style_overwrite:
            dt_cmd.append("--style-overwrite")

    core_args: list[str] = []

    if args.style and args.dt_configdir is None:
        # Recommandé (pour reproductibilité): utiliser un configdir dédié.
        # Mais pour itérer vite, on autorise le style sans configdir (Darktable utilisera
        # alors sa config utilisateur par défaut).
        print(
            "WARN: --style utilisé sans --dt-configdir; utilisation du configdir Darktable par défaut (moins reproductible).",
            file=sys.stderr,
        )

    if args.dt_configdir is not None:
        core_args += ["--configdir", _dt_path_arg(_abs_in_repo(args.dt_configdir))]
    if args.dt_cachedir is not None:
        core_args += ["--cachedir", _dt_path_arg(_abs_in_repo(args.dt_cachedir))]

    # Force export ICC type (matches the prompt example)
    core_args += ["--conf", f"plugins/lighttable/export/icctype={int(args.dt_icctype)}"]

    # TIFF bpp workaround (darktable-cli --bpp not functional per man page)
    core_args += ["--conf", "plugins/imageio/format/tiff/bpp=16"]

    dt_cmd += ["--core", *core_args]

    # Darktable CLI ne force pas l'écrasement: si le fichier existe, il renomme en _01.
    # Pour un pipeline déterministe, on supprime la cible avant l'export.
    if p.dt_out_path.exists():
        p.dt_out_path.unlink()

    r = _run(dt_cmd)
    if r.returncode != 0:
        if args.style:
            print(
                f"WARN: darktable-cli a échoué avec --style={args.style}; retry sans style (le look sera différent).",
                file=sys.stderr,
            )
            dt_cmd_retry = [dt_cli, _dt_path_arg(cleaned), _dt_path_arg(p.dt_out_path), "--core", *core_args]
            r2 = _run(dt_cmd_retry)
            if r2.returncode != 0:
                raise SystemExit(r2.returncode)
        else:
            raise SystemExit(r.returncode)

    # 3) FFmpeg v360 -> 6 faces (px/nx/py/ny/pz/nz)
    ffmpeg = _find_exe(args.ffmpeg, "ffmpeg")
    p.cubemap_dir.mkdir(parents=True, exist_ok=True)

    filter_complex = _build_ffmpeg_filter(
        int(args.face),
        out_forder=str(args.out_forder),
        out_pad=float(args.out_pad),
        h_flip=bool(args.ff_hflip),
        v_flip=bool(args.ff_vflip),
    )

    ext = str(args.faces_format)
    outputs: list[str] = []

    # Map labels -> filenames
    for name in FACE_NAMES:
        outputs += ["-map", f"[{name}]", str(p.cubemap_dir / f"{name}.{ext}")]

    ff_cmd: list[str] = [
        ffmpeg,
        "-y",
        "-i",
        str(p.dt_out_path),
        "-filter_complex",
        filter_complex,
    ]

    if ext == "jpg":
        ff_cmd += ["-q:v", str(int(args.faces_quality))]

    ff_cmd += outputs

    r3 = _run(ff_cmd)
    if r3.returncode != 0:
        raise SystemExit(r3.returncode)

    dt = time.time() - t0
    print(f"OK: cubemap -> {p.cubemap_dir} ({dt:.2f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
