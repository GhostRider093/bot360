from __future__ import annotations

import argparse
import time
import webbrowser
from pathlib import Path

import numpy as np
from PIL import Image

try:
    import cv2  # type: ignore
except Exception:  # pragma: no cover
    cv2 = None


REPO_ROOT = Path(__file__).resolve().parents[2]


FACE_NAMES = [
    "px",  # +X
    "nx",  # -X
    "py",  # +Y
    "ny",  # -Y
    "pz",  # +Z
    "nz",  # -Z
]


def _report_black_borders(arr: np.ndarray, thr: int, ratio_thr: float) -> None:
    """Estime des bandes 'noires' en haut/bas/gauche/droite.

    Détection simple: une ligne/colonne est considérée 'utile' si
    la proportion de pixels dont max(R,G,B) > thr dépasse ratio_thr.
    """
    if arr.ndim != 3 or arr.shape[2] != 3:
        return
    h, w, _ = arr.shape
    if h < 2 or w < 2:
        return

    row_max = arr.max(axis=2)
    row_nonblack = (row_max > thr).mean(axis=1)
    col_nonblack = (row_max > thr).mean(axis=0)

    top = 0
    while top < h and row_nonblack[top] < ratio_thr:
        top += 1
    bot = h - 1
    while bot >= 0 and row_nonblack[bot] < ratio_thr:
        bot -= 1

    left = 0
    while left < w and col_nonblack[left] < ratio_thr:
        left += 1
    right = w - 1
    while right >= 0 and col_nonblack[right] < ratio_thr:
        right -= 1

    top_px = int(top)
    bot_px = int((h - 1) - bot)
    left_px = int(left)
    right_px = int((w - 1) - right)

    print(
        "Black-border estimate "
        f"(thr={thr}, ratio={ratio_thr:.3f}): "
        f"top={top_px}px bottom={bot_px}px left={left_px}px right={right_px}px"
    )


def _auto_crop_black_borders(arr: np.ndarray, thr: int, ratio_thr: float) -> tuple[np.ndarray, dict[str, int]]:
    """Auto-crop des zones quasi-noires sur 4 côtés.

    Méthode: une ligne/colonne est considérée 'utile' si
    la proportion de pixels dont max(R,G,B) > thr dépasse ratio_thr.
    """
    if arr.ndim != 3 or arr.shape[2] != 3:
        return arr, {"top": 0, "bottom": 0, "left": 0, "right": 0}

    h, w, _ = arr.shape
    if h < 2 or w < 2:
        return arr, {"top": 0, "bottom": 0, "left": 0, "right": 0}

    row_max = arr.max(axis=2)
    row_nonblack = (row_max > thr).mean(axis=1)
    col_nonblack = (row_max > thr).mean(axis=0)

    top = 0
    while top < h and row_nonblack[top] < ratio_thr:
        top += 1
    bot = h - 1
    while bot >= 0 and row_nonblack[bot] < ratio_thr:
        bot -= 1

    left = 0
    while left < w and col_nonblack[left] < ratio_thr:
        left += 1
    right = w - 1
    while right >= 0 and col_nonblack[right] < ratio_thr:
        right -= 1

    if bot < top or right < left:
        return arr, {"top": 0, "bottom": 0, "left": 0, "right": 0}

    new_h = int(bot - top + 1)
    new_w = int(right - left + 1)

    # Garde-fou: éviter un crop trop agressif.
    if new_h < int(h * 0.55) or new_w < int(w * 0.55):
        return arr, {"top": 0, "bottom": 0, "left": 0, "right": 0}

    cropped = arr[top : bot + 1, left : right + 1, :]
    info = {
        "top": int(top),
        "bottom": int((h - 1) - bot),
        "left": int(left),
        "right": int((w - 1) - right),
    }
    return cropped, info


def _fill_near_black_with_white(arr: np.ndarray, thr: int) -> np.ndarray:
    """Remplace les pixels quasi-noirs par du blanc.

    'Noir' = max(R,G,B) <= thr.
    """
    if arr.ndim != 3 or arr.shape[2] != 3:
        return arr
    mask = arr.max(axis=2) <= int(thr)
    if not np.any(mask):
        return arr
    out = arr.copy()
    out[mask] = 255
    return out


def _estimate_edge_pad_rows(arr: np.ndarray, max_rows: int | None = None) -> tuple[int, int]:
    """Estime un padding haut/bas de type 'edge' (lignes répétées).

    Heuristique: compte combien de lignes initiales sont exactement identiques à la 1ère ligne,
    puis combien de lignes finales sont identiques à la dernière ligne.
    """
    if arr.ndim != 3 or arr.shape[2] != 3:
        return 0, 0
    h = int(arr.shape[0])
    if h < 2:
        return 0, 0

    # On ne scanne jamais plus de h//2 pour éviter que le padding haut/bas se chevauche.
    if max_rows is None:
        n = max(1, min(h // 2, h - 1))
    else:
        n = max(1, min(int(max_rows), h // 2, h - 1))

    top = 0
    row0 = arr[0]
    for i in range(n):
        if (arr[i] == row0).all():
            top += 1
        else:
            break

    bottom = 0
    row_last = arr[h - 1]
    for i in range(n):
        if (arr[h - 1 - i] == row_last).all():
            bottom += 1
        else:
            break

    # Si l'image n'a pas de padding edge, top/bottom va souvent valoir 1 (la ligne elle-même).
    # On ne considère 'padding' que si on a au moins 2 lignes répétées.
    if top <= 1:
        top = 0
    if bottom <= 1:
        bottom = 0

    return int(top), int(bottom)


def _center_crop_vertical(arr: np.ndarray, target_h: int) -> np.ndarray:
    if arr.ndim != 3 or arr.shape[2] != 3:
        return arr
    h = int(arr.shape[0])
    if target_h >= h or target_h <= 1:
        return arr
    start = max(0, (h - int(target_h)) // 2)
    end = start + int(target_h)
    return arr[start:end, :, :]


def _make_uv_grid(size: int) -> tuple[np.ndarray, np.ndarray]:
    """Returns u,v in [-1,1] with v positive upwards."""
    a = (np.arange(size, dtype=np.float32) + 0.5) / size
    u = (2.0 * a - 1.0)[None, :].repeat(size, axis=0)
    v = (1.0 - 2.0 * a)[:, None].repeat(size, axis=1)
    return u, v


def _dir_from_face_uv(face: str, u: np.ndarray, v: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    # Common cube mapping convention compatible with THREE.CubeTextureLoader order:
    # posx, negx, posy, negy, posz, negz.
    if face == "px":
        x, y, z = np.ones_like(u), v, -u
    elif face == "nx":
        x, y, z = -np.ones_like(u), v, u
    elif face == "py":
        x, y, z = u, np.ones_like(u), -v
    elif face == "ny":
        x, y, z = u, -np.ones_like(u), v
    elif face == "pz":
        x, y, z = u, v, np.ones_like(u)
    elif face == "nz":
        x, y, z = -u, v, -np.ones_like(u)
    else:
        raise ValueError(f"Face inconnue: {face}")

    inv_len = 1.0 / np.sqrt(x * x + y * y + z * z)
    return x * inv_len, y * inv_len, z * inv_len


def _sample_equirect_bilinear(img: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Bilinear sample of equirect image with horizontal wrap."""
    h, w, _ = img.shape

    x = np.mod(x, w - 1).astype(np.float32)
    y = np.clip(y, 0, h - 1).astype(np.float32)

    x0 = np.floor(x).astype(np.int32)
    y0 = np.floor(y).astype(np.int32)
    x1 = (x0 + 1) % w
    y1 = np.clip(y0 + 1, 0, h - 1)

    dx = (x - x0).astype(np.float32)
    dy = (y - y0).astype(np.float32)

    p00 = img[y0, x0]
    p10 = img[y0, x1]
    p01 = img[y1, x0]
    p11 = img[y1, x1]

    top = p00 * (1.0 - dx)[..., None] + p10 * dx[..., None]
    bot = p01 * (1.0 - dx)[..., None] + p11 * dx[..., None]
    out = top * (1.0 - dy)[..., None] + bot * dy[..., None]
    return out


def equirect_to_cubemap_faces(equirect_path: Path, out_dir: Path, face_size: int, quality: int) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)

    im = Image.open(equirect_path)
    im = im.convert("RGB")
    w, h = im.size
    if w < 2 or h < 2:
        raise RuntimeError("Image invalide")

    img = np.asarray(im, dtype=np.float32)

    u, v = _make_uv_grid(face_size)

    for face in FACE_NAMES:
        t0 = time.time()
        dx, dy, dz = _dir_from_face_uv(face, u, v)

        # Correction orientation: si le rendu cubique apparaît miroir gauche/droite,
        # on inverse la longitude (équivalent à un flip horizontal global).
        lon = np.arctan2(-dz, dx)  # [-pi, pi]
        lat = np.arcsin(dy)       # [-pi/2, pi/2]

        # Equirect mapping:
        # x: 0..W (wrap), y: 0..H (clamp)
        x = (lon / (2.0 * np.pi) + 0.5) * (w - 1)
        y = (0.5 - lat / np.pi) * (h - 1)

        face_rgb = _sample_equirect_bilinear(img, x, y)
        face_u8 = np.clip(face_rgb + 0.5, 0, 255).astype(np.uint8)

        out_path = out_dir / f"{face}.jpg"
        Image.fromarray(face_u8, mode="RGB").save(out_path, quality=int(quality), optimize=True)

        dt = time.time() - t0
        print(f"Wrote {out_path} ({face_size}x{face_size}) in {dt:.2f}s")


def main() -> int:
    ap = argparse.ArgumentParser(description="Convertit une pano équirectangulaire 2:1 en cubemap (px/nx/py/ny/pz/nz).")
    ap.add_argument("pano", type=Path, help="Panorama équirectangulaire (ex: 8192x4096)")
    ap.add_argument(
        "--out",
        type=Path,
        default=(REPO_ROOT / "viewer-web-cube-v2" / "cubemap"),
        help="Dossier de sortie (défaut: viewer-web-cube-v2/cubemap)",
    )
    ap.add_argument(
        "--size",
        type=int,
        default=2048,
        help="Taille d'une face (défaut 2048 pour une pano 8192x4096)",
    )
    ap.add_argument("--quality", type=int, default=92, help="Qualité JPG")
    ap.add_argument(
        "--pad-to-2to1",
        action="store_true",
        help=(
            "Si l'image n'est pas en 2:1, pad verticalement pour atteindre H = round(W/2) avant conversion. "
            "Utile après un crop, mais la pano n'est plus une équirectangulaire 'pure'."
        ),
    )
    ap.add_argument(
        "--auto-crop-black-bands",
        action="store_true",
        help=(
            "Crop automatiquement les bandes quasi-noires en haut/bas (pôles) avant conversion. "
            "Utile quand la pano 2:1 contient des 'oreilles/auréoles noires'. "
            "À utiliser idéalement avec --pad-to-2to1 pour re-remplir vers 2:1."
        ),
    )
    ap.add_argument(
        "--auto-crop-black-borders",
        action="store_true",
        help=(
            "Crop automatiquement les bords quasi-noirs sur 4 côtés (haut/bas/gauche/droite) avant conversion. "
            "Utile après stitch/crop quand des zones noires existent aussi sur les côtés. "
            "À utiliser idéalement avec --pad-to-2to1 pour re-remplir vers 2:1."
        ),
    )
    ap.add_argument(
        "--black-thr",
        type=int,
        default=10,
        help="Seuil 0-255 pour considérer un pixel comme 'non-noir' (défaut 10).",
    )
    ap.add_argument(
        "--band-nonblack-ratio",
        type=float,
        default=0.02,
        help=(
            "Ratio minimal de pixels non-noirs dans une ligne pour la considérer 'utile'. "
            "Plus petit = crop plus agressif (défaut 0.02 = 2%%)."
        ),
    )
    ap.add_argument(
        "--pad-mode",
        choices=["edge", "blur", "white"],
        default="edge",
        help=(
            "Mode de padding si --pad-to-2to1 est utilisé: "
            "'edge' = répète les bords (ancien comportement, souvent le plus naturel), "
            "'blur' = fond flouté + image nette centrée (plus doux mais peut dégrader), "
            "'white' = fond blanc (utile pour visualiser les zones hors contenu)."
        ),
    )
    ap.add_argument(
        "--match-reference-edge-pad",
        type=Path,
        default=None,
        help=(
            "Chemin d'une image de référence (2:1) contenant un padding haut/bas de type edge (lignes répétées). "
            "Si fourni, on estime son padding haut/bas et on recadre verticalement l'image courante pour obtenir la même "
            "hauteur utile (puis on pad vers 2:1 selon --pad-mode)."
        ),
    )
    ap.add_argument(
        "--report-black-borders",
        action="store_true",
        help="Affiche une estimation des bandes noires (haut/bas/gauche/droite) avant traitement.",
    )
    ap.add_argument(
        "--fill-black-with-white",
        action="store_true",
        help="Remplace les pixels quasi-noirs par du blanc (avant conversion cubemap).",
    )
    ap.add_argument(
        "--write-processed",
        type=Path,
        default=None,
        help=(
            "Écrit une version équirect 'traitée' (crop/pad/fill) à ce chemin et l'utilise pour la conversion. "
            "Si absent, un fichier temporaire *_crop/*_pad2to1/*_fillwhite peut être créé à côté de la pano."
        ),
    )
    ap.add_argument(
        "--open",
        type=str,
        default="http://localhost:8081/viewer-web-cube-v2/index.html",
        help="Ouvre le viewer à la fin (URL). Mettre vide pour désactiver.",
    )
    args = ap.parse_args()

    pano_path = args.pano
    if not pano_path.is_absolute():
        pano_path = (REPO_ROOT / pano_path).resolve()

    out_dir = args.out
    if not out_dir.is_absolute():
        out_dir = (REPO_ROOT / out_dir).resolve()

    if not pano_path.exists():
        raise SystemExit(f"Panorama introuvable: {pano_path}")

    # Chargement et (optionnel) crop des bandes noires haut/bas
    with Image.open(pano_path) as im:
        im = im.convert("RGB")
        w, h = im.size
        arr = np.asarray(im, dtype=np.uint8)

        if args.report_black_borders:
            _report_black_borders(arr, int(args.black_thr), float(args.band_nonblack_ratio))

        if args.auto_crop_black_borders:
            thr = int(args.black_thr)
            ratio_thr = float(args.band_nonblack_ratio)

            arr2, info = _auto_crop_black_borders(arr, thr, ratio_thr)
            if arr2 is not arr:
                new_h, new_w = arr2.shape[0], arr2.shape[1]
                print(
                    "Auto-crop black borders: "
                    f"top={info['top']}px bottom={info['bottom']}px "
                    f"left={info['left']}px right={info['right']}px "
                    f"(size {w}x{h}->{new_w}x{new_h})"
                )
                arr = arr2
                w, h = new_w, new_h
            else:
                print("Auto-crop black borders: skipped (no safe crop detected)")

        if args.auto_crop_black_bands and not args.auto_crop_black_borders:
            thr = int(args.black_thr)
            ratio_thr = float(args.band_nonblack_ratio)

            # Mesure, par ligne, la proportion de pixels dont max(R,G,B) > thr
            row_max = arr.max(axis=2)
            row_nonblack = (row_max > thr).mean(axis=1)

            top = 0
            while top < h and row_nonblack[top] < ratio_thr:
                top += 1
            bot = h - 1
            while bot >= 0 and row_nonblack[bot] < ratio_thr:
                bot -= 1

            # Coupe seulement si ça laisse une hauteur raisonnable.
            if top > 0 or bot < h - 1:
                new_h = max(0, bot - top + 1)
                if new_h >= int(h * 0.55):
                    print(f"Auto-crop black bands: top={top}px bottom={h - 1 - bot}px (h {h}->{new_h})")
                    arr = arr[top : bot + 1, :, :]
                    h = new_h
                else:
                    print(
                        f"Auto-crop skipped (too aggressive): top={top}px bottom={h - 1 - bot}px would give h={new_h}"
                    )

        # Vérif ratio 2:1 (+ padding optionnel)
        expected_h = int(round(w / 2))

        # Option: matcher la hauteur utile/padding d'une référence (typiquement le couloir).
        if args.match_reference_edge_pad is not None:
            ref_path = args.match_reference_edge_pad
            if not ref_path.is_absolute():
                ref_path = (REPO_ROOT / ref_path).resolve()
            if ref_path.exists():
                with Image.open(ref_path) as ref_im:
                    ref_im = ref_im.convert("RGB")
                    ref_arr = np.asarray(ref_im, dtype=np.uint8)
                ref_w, ref_h = ref_im.size
                ref_expected_h = int(round(ref_w / 2))
                if ref_h != ref_expected_h:
                    print(
                        f"match-reference-edge-pad: référence non 2:1 ({ref_w}x{ref_h}), ignorée"
                    )
                else:
                    ref_top, ref_bot = _estimate_edge_pad_rows(ref_arr)
                    if ref_top or ref_bot:
                        # Mise à l'échelle en proportion de la hauteur attendue.
                        scale = float(expected_h) / float(ref_expected_h) if ref_expected_h > 0 else 1.0
                        want_top = int(round(ref_top * scale))
                        want_bot = int(round(ref_bot * scale))
                        want_content_h = max(2, expected_h - (want_top + want_bot))
                        if h > want_content_h:
                            old_h = h
                            arr = _center_crop_vertical(arr, want_content_h)
                            h = int(arr.shape[0])
                            print(
                                "match-reference-edge-pad: "
                                f"ref(top={ref_top},bot={ref_bot}) -> want(top={want_top},bot={want_bot}), "
                                f"content_h {old_h}->{h}"
                            )
                    else:
                        print("match-reference-edge-pad: référence sans padding edge détectable, ignorée")
            else:
                print(f"match-reference-edge-pad: référence introuvable, ignorée: {ref_path}")
        if h != expected_h:
            msg = f"ATTENTION: image non 2:1: {w}x{h} (attendu ~{w}x{expected_h})."
            if not args.pad_to_2to1:
                raise SystemExit(msg + " Utiliser une pano 2:1, ou relancer avec --pad-to-2to1.")

            print(msg + " => padding vertical vers 2:1…")
            pad_h = expected_h
            top_pad = max(0, (pad_h - h) // 2)
            bot_pad = max(0, pad_h - h - top_pad)

            if args.pad_mode == "blur":
                # Fond flouté + image nette centrée.
                if cv2 is not None:
                    blurred = cv2.GaussianBlur(arr, (0, 0), sigmaX=24, sigmaY=24)
                    background = cv2.resize(blurred, (w, pad_h), interpolation=cv2.INTER_LINEAR)
                else:
                    from PIL import ImageFilter

                    blurred_im = Image.fromarray(arr, mode="RGB").filter(ImageFilter.GaussianBlur(radius=12))
                    background = np.asarray(
                        blurred_im.resize((w, pad_h), resample=Image.BILINEAR), dtype=np.uint8
                    )

                # Certains backends/versions peuvent produire un ndarray non inscriptible.
                arr2 = background.copy()
                y0 = int(top_pad)
                y1 = min(y0 + h, pad_h)
                arr2[y0:y1, :, :] = arr[0 : (y1 - y0), :, :]
            elif args.pad_mode == "white":
                arr2 = np.full((pad_h, w, 3), 255, dtype=np.uint8)
                y0 = int(top_pad)
                y1 = min(y0 + h, pad_h)
                arr2[y0:y1, :, :] = arr[0 : (y1 - y0), :, :]
            else:
                # Mode 'edge' (ancien): répète la première/dernière ligne.
                if top_pad > 0:
                    top = np.repeat(arr[0:1, :, :], top_pad, axis=0)
                else:
                    top = arr[0:0, :, :]
                if bot_pad > 0:
                    bot = np.repeat(arr[-1:, :, :], bot_pad, axis=0)
                else:
                    bot = arr[0:0, :, :]
                arr2 = np.concatenate([top, arr, bot], axis=0)
                if arr2.shape[0] != pad_h:
                    arr2 = arr2[:pad_h, :, :]

            tmp_path = (
                args.write_processed
                if args.write_processed is not None
                else pano_path.with_name(pano_path.stem + "_pad2to1" + pano_path.suffix)
            )
            tmp_path.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(arr2, mode="RGB").save(tmp_path, quality=int(args.quality), optimize=True)
            pano_path = tmp_path
        elif args.auto_crop_black_bands or args.auto_crop_black_borders:
            # Si on a croppé mais qu'on est retombé pile en 2:1, on doit quand même matérialiser
            # l'image temporaire pour que la conversion utilise bien les pixels crop.
            tmp_path = (
                args.write_processed
                if args.write_processed is not None
                else pano_path.with_name(pano_path.stem + "_crop" + pano_path.suffix)
            )
            tmp_path.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(arr, mode="RGB").save(tmp_path, quality=int(args.quality), optimize=True)
            pano_path = tmp_path

    # Option: remplacer le noir par du blanc (utile quand la pano contient des zones 'vides' noires).
    if args.fill_black_with_white:
        with Image.open(pano_path) as im2:
            im2 = im2.convert("RGB")
            arr2 = np.asarray(im2, dtype=np.uint8)
        arr2 = _fill_near_black_with_white(arr2, int(args.black_thr))
        out_path = (
            args.write_processed
            if args.write_processed is not None
            else pano_path.with_name(pano_path.stem + "_fillwhite" + pano_path.suffix)
        )
        out_path.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(arr2, mode="RGB").save(out_path, quality=int(args.quality), optimize=True)
        pano_path = out_path

    equirect_to_cubemap_faces(pano_path, out_dir, int(args.size), int(args.quality))

    if isinstance(args.open, str) and args.open.strip():
        webbrowser.open(args.open.strip())

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
