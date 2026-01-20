from __future__ import annotations

import argparse
import json
import time
import webbrowser
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageTk

import tkinter as tk
from tkinter import messagebox


REPO_ROOT = Path(__file__).resolve().parents[2]


def _default_quad_json_for_output(out: Path) -> Path:
    return out.with_suffix(out.suffix + ".quad.json")


def save_quad_json(path: Path, src_w: int, src_h: int, pts: np.ndarray) -> None:
    data = {
        "version": 1,
        "src_size": [int(src_w), int(src_h)],
        # points en coords image source, ordre: TL, TR, BR, BL
        "points": [[float(x), float(y)] for x, y in pts.astype(np.float32).tolist()],
    }
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_quad_json(path: Path) -> tuple[int, int, np.ndarray]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or int(data.get("version", 0)) != 1:
        raise ValueError("quad json invalide (version)")
    src_size = data.get("src_size")
    pts = data.get("points")
    if (
        not isinstance(src_size, list)
        or len(src_size) != 2
        or not isinstance(src_size[0], (int, float))
        or not isinstance(src_size[1], (int, float))
    ):
        raise ValueError("quad json invalide (src_size)")
    if not isinstance(pts, list) or len(pts) != 4:
        raise ValueError("quad json invalide (points)")
    arr = np.array(pts, dtype=np.float32)
    if arr.shape != (4, 2):
        raise ValueError("quad json invalide (points shape)")
    return int(src_size[0]), int(src_size[1]), arr


def path_to_web_path(p: Path) -> str | None:
    """Convertit un chemin disque dans le repo en URL web /... (pour http.server)."""
    try:
        rel = p.resolve().relative_to(REPO_ROOT.resolve())
    except Exception:
        return None
    return "/" + "/".join(rel.parts)


def maybe_update_viewer_tour(panorama_web_path: str, viewer: str, tour_json: Path) -> None:
    if not tour_json.exists():
        return
    try:
        data = json.loads(tour_json.read_text(encoding="utf-8"))
    except Exception:
        return

    scenes = data.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        return

    first = scenes[0]
    if not isinstance(first, dict):
        return

    first["panoramaUrl"] = panorama_web_path
    if isinstance(first.get("title"), str):
        first["title"] = Path(panorama_web_path).name
    else:
        first["title"] = Path(panorama_web_path).name

    # Backup simple (1 fois)
    bak = tour_json.with_suffix(tour_json.suffix + ".bak")
    if not bak.exists():
        try:
            bak.write_text(tour_json.read_text(encoding="utf-8"), encoding="utf-8")
        except Exception:
            pass

    tour_json.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    # Ouvre le viewer avec un param cache-buster
    url = viewer
    sep = "&" if "?" in url else "?"
    url = f"{url}{sep}v={int(time.time())}"
    webbrowser.open(url)


def imread_unicode(path: Path) -> np.ndarray:
    data = np.fromfile(str(path), dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        raise RuntimeError(f"Impossible de lire l'image: {path}")
    return img


def imwrite_unicode(path: Path, img: np.ndarray, quality: int = 95) -> None:
    ext = path.suffix.lower() or ".jpg"
    if ext not in {".jpg", ".jpeg", ".png"}:
        ext = ".jpg"
        path = path.with_suffix(ext)

    params: list[int] = []
    if ext in {".jpg", ".jpeg"}:
        params = [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)]

    ok, buf = cv2.imencode(ext, img, params)
    if not ok:
        raise RuntimeError(f"Impossible d'écrire l'image: {path}")
    buf.tofile(str(path))


def order_points(pts: np.ndarray) -> np.ndarray:
    # pts: (4,2)
    s = pts.sum(axis=1)
    diff = np.diff(pts, axis=1).reshape(-1)

    tl = pts[np.argmin(s)]
    br = pts[np.argmax(s)]
    tr = pts[np.argmin(diff)]
    bl = pts[np.argmax(diff)]
    return np.array([tl, tr, br, bl], dtype=np.float32)


def warp_four_point(img: np.ndarray, pts: np.ndarray) -> np.ndarray:
    rect = order_points(pts.astype(np.float32))
    (tl, tr, br, bl) = rect

    width_a = np.linalg.norm(br - bl)
    width_b = np.linalg.norm(tr - tl)
    max_width = int(round(max(width_a, width_b)))

    height_a = np.linalg.norm(tr - br)
    height_b = np.linalg.norm(tl - bl)
    max_height = int(round(max(height_a, height_b)))

    max_width = max(2, max_width)
    max_height = max(2, max_height)

    dst = np.array(
        [
            [0, 0],
            [max_width - 1, 0],
            [max_width - 1, max_height - 1],
            [0, max_height - 1],
        ],
        dtype=np.float32,
    )

    m = cv2.getPerspectiveTransform(rect, dst)
    warped = cv2.warpPerspective(img, m, (max_width, max_height))
    return warped


def main() -> int:
    ap = argparse.ArgumentParser(description="4 points -> découpe/rectification perspective")
    ap.add_argument("image", type=Path, help="Image d'entrée")
    ap.add_argument("--output", type=Path, default=None, help="Chemin de sortie (défaut: *_crop.jpg)")
    ap.add_argument(
        "--save-quad",
        type=Path,
        default=None,
        help="Sauvegarde les 4 points dans un JSON (défaut: <output>.quad.json)",
    )
    ap.add_argument(
        "--apply-quad",
        type=Path,
        default=None,
        help="Applique un crop existant depuis un JSON (mode non-interactif).",
    )
    ap.add_argument("--quality", type=int, default=95, help="Qualité JPG")
    ap.add_argument(
        "--open-viewer",
        action="store_true",
        help="Après Save, met à jour viewer-web-26/tour.json et ouvre le viewer",
    )
    ap.add_argument(
        "--viewer-url",
        default="http://localhost:8081/viewer-web-26/index.html",
        help="URL du viewer à ouvrir",
    )
    ap.add_argument(
        "--tour-json",
        type=Path,
        default=(REPO_ROOT / "viewer-web-26" / "tour.json"),
        help="Chemin vers viewer-web-26/tour.json",
    )
    args = ap.parse_args()

    img_path: Path = args.image
    img_bgr = imread_unicode(img_path)
    img_rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)

    # Mode non-interactif: appliquer un quad JSON et sortir.
    if args.apply_quad is not None:
        quad_src_w, quad_src_h, quad_pts = load_quad_json(args.apply_quad)
        src_h, src_w = img_rgb.shape[0], img_rgb.shape[1]

        # Si la taille d'entrée change, on scale les points proportionnellement.
        sx = src_w / float(max(1, quad_src_w))
        sy = src_h / float(max(1, quad_src_h))
        pts_arr = quad_pts.copy()
        pts_arr[:, 0] *= sx
        pts_arr[:, 1] *= sy

        warped_rgb = warp_four_point(img_rgb, pts_arr)
        warped_bgr = cv2.cvtColor(warped_rgb, cv2.COLOR_RGB2BGR)

        out = args.output
        if out is None:
            out = img_path.with_name(img_path.stem + "_crop" + ".jpg")
        imwrite_unicode(out, warped_bgr, quality=args.quality)

        if args.save_quad is not None:
            # En apply mode, on permet de resauver le quad (ex: après scaling) si demandé.
            save_quad_json(args.save_quad, src_w, src_h, pts_arr)

        return 0

    # Downscale d'affichage pour que ça tienne à l'écran.
    scale = 1.0
    max_display_w = 1400
    if img_rgb.shape[1] > max_display_w:
        scale = max_display_w / float(img_rgb.shape[1])

    disp_rgb = cv2.resize(img_rgb, (int(img_rgb.shape[1] * scale), int(img_rgb.shape[0] * scale)))
    disp_pil = Image.fromarray(disp_rgb)

    pts: list[tuple[int, int]] = []

    root = tk.Tk()
    root.title("quad_crop — clique 4 points: TL, TR, BR, BL")

    info = tk.Label(
        root,
        text="Clique 4 points dans l'ordre: 1=TL, 2=TR, 3=BR, 4=BL | Reset pour recommencer | Save pour découper",
        anchor="w",
        justify="left",
    )
    info.pack(fill="x", padx=8, pady=(8, 4))

    canvas = tk.Canvas(root, width=disp_pil.size[0], height=disp_pil.size[1], bg="black", highlightthickness=0)
    canvas.pack(padx=8, pady=8)

    tk_img = ImageTk.PhotoImage(disp_pil)
    canvas.create_image(0, 0, image=tk_img, anchor="nw")

    marker_ids: list[int] = []

    def redraw_markers() -> None:
        nonlocal marker_ids
        for mid in marker_ids:
            try:
                canvas.delete(mid)
            except Exception:
                pass
        marker_ids = []

        for i, (x, y) in enumerate(pts):
            r = 5
            mid = canvas.create_oval(x - r, y - r, x + r, y + r, fill="#00ffff", outline="")
            tid = canvas.create_text(x + 10, y - 10, text=str(i + 1), fill="#00ffff", anchor="w")
            marker_ids.extend([mid, tid])

        if len(pts) == 4:
            poly = [pts[0], pts[1], pts[2], pts[3], pts[0]]
            flat = [c for xy in poly for c in xy]
            pid = canvas.create_line(*flat, fill="#00ffff", width=2)
            marker_ids.append(pid)

    def on_click(event):
        if len(pts) >= 4:
            return
        pts.append((int(event.x), int(event.y)))
        redraw_markers()

    def on_reset():
        pts.clear()
        redraw_markers()

    def on_save():
        if len(pts) != 4:
            messagebox.showwarning("quad_crop", "Il faut 4 points avant de sauvegarder.")
            return

        pts_arr = (np.array(pts, dtype=np.float32) / scale).astype(np.float32)
        warped_rgb = warp_four_point(img_rgb, pts_arr)
        warped_bgr = cv2.cvtColor(warped_rgb, cv2.COLOR_RGB2BGR)

        out = args.output
        if out is None:
            out = img_path.with_name(img_path.stem + "_crop" + ".jpg")

        imwrite_unicode(out, warped_bgr, quality=args.quality)

        # Sauvegarde des points pour reproduction
        quad_path = args.save_quad
        if quad_path is None:
            quad_path = _default_quad_json_for_output(out)
        try:
            save_quad_json(quad_path, img_rgb.shape[1], img_rgb.shape[0], pts_arr)
        except Exception:
            pass

        # Option: ouvrir le viewer directement sur la nouvelle image
        if args.open_viewer:
            web_path = path_to_web_path(out)
            if web_path:
                try:
                    maybe_update_viewer_tour(web_path, args.viewer_url, args.tour_json)
                except Exception:
                    pass

        messagebox.showinfo(
            "quad_crop",
            f"OK: {out}\nQuad: {quad_path}\nSortie: {warped_bgr.shape[1]}x{warped_bgr.shape[0]}",
        )

    btns = tk.Frame(root)
    btns.pack(fill="x", padx=8, pady=(0, 8))

    tk.Button(btns, text="Reset", command=on_reset).pack(side="left")
    tk.Button(btns, text="Save", command=on_save).pack(side="left", padx=8)
    tk.Button(btns, text="Quit", command=root.destroy).pack(side="right")

    canvas.bind("<Button-1>", on_click)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
