from __future__ import annotations

import argparse
import json
import socket
import subprocess
import sys
import time
import webbrowser
from dataclasses import dataclass
from pathlib import Path

import tkinter as tk
from tkinter import messagebox

from PIL import Image


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TOUR = REPO_ROOT / "viewer-web-26" / "tour.json"


@dataclass
class Paths:
    input_image: Path
    output_image: Path
    tour_json: Path


def storage_url_for(path: Path) -> str:
    """Convertit un chemin sous /storage en URL /storage/... pour le serveur HTTP racine."""
    storage_root = (REPO_ROOT / "storage").resolve()
    p = path.resolve()
    try:
        rel = p.relative_to(storage_root)
    except Exception as e:
        raise ValueError(f"Output must be under {storage_root} to be served by the viewer: {p}") from e
    return "/storage/" + rel.as_posix()


def write_tour_single_scene(tour_path: Path, title: str, pano_url: str) -> None:
    data = {
        "scenes": [
            {
                "id": "room1",
                "title": title,
                "panoramaUrl": pano_url,
            }
        ]
    }
    tour_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def build_default_output(input_image: Path) -> Path:
    # Toujours le même nom -> le viewer peut pointer stablement.
    return input_image.with_name(input_image.stem + "_dekinder.jpg")


def open_viewer(url_fov: int = 70) -> None:
    ensure_http_server(port=8081, cwd=REPO_ROOT)
    # Cache-bust pour forcer reload.
    ts = int(time.time() * 1000)
    url = f"http://localhost:8081/viewer-web-26/index.html?fov={url_fov}&t={ts}"
    webbrowser.open(url)


def can_connect(host: str, port: int, timeout: float = 0.2) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


def ensure_http_server(port: int, cwd: Path) -> None:
    """Démarre un `python -m http.server` si le port n'écoute pas.

    On sert depuis la racine du repo pour que `/viewer-web-26` et `/storage` soient accessibles.
    """

    if can_connect("127.0.0.1", port) or can_connect("localhost", port):
        return

    creationflags = 0
    # CREATE_NO_WINDOW pour éviter un popup console (Windows)
    if sys.platform.startswith("win"):
        creationflags = 0x08000000

    subprocess.Popen(
        [sys.executable, "-m", "http.server", str(port)],
        cwd=str(cwd),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
    )

    # Attend un peu que le serveur démarre.
    for _ in range(30):
        if can_connect("127.0.0.1", port) or can_connect("localhost", port):
            return
        time.sleep(0.1)


def resize_image(input_image: Path, output_image: Path, width: int, height: int) -> None:
    if width < 64 or height < 64:
        raise ValueError("Width/height too small")

    im = Image.open(input_image)
    if im.mode != "RGB":
        im = im.convert("RGB")

    out = im.resize((width, height), Image.LANCZOS)
    output_image.parent.mkdir(parents=True, exist_ok=True)
    out.save(output_image, "JPEG", quality=92, optimize=True, progressive=True)


def main() -> int:
    ap = argparse.ArgumentParser(description="Outil interactif dekinder: ajuste W/H et relance le viewer.")
    ap.add_argument(
        "image",
        nargs="?",
        default=str(
            REPO_ROOT
            / "storage"
            / "projects"
            / "smoke"
            / "rooms"
            / "room1"
            / "pano"
            / "pano_8192_redfix.jpg"
        ),
        help="Chemin image source (défaut: smoke room1 pano_8192_redfix.jpg)",
    )
    ap.add_argument("--tour", default=str(DEFAULT_TOUR), help="Chemin vers viewer-web-26/tour.json")
    ap.add_argument("--fov", type=int, default=70, help="FOV à ouvrir dans le viewer")
    args = ap.parse_args()

    input_image = Path(args.image)
    if not input_image.exists():
        raise SystemExit(f"Input not found: {input_image}")

    tour_json = Path(args.tour)

    # Output à côté de l'input
    output_image = build_default_output(input_image)

    # Taille initiale = taille courante
    with Image.open(input_image) as im0:
        init_w, init_h = im0.size

    root = tk.Tk()
    root.title("dekinder — ajuste largeur/hauteur (+/−) puis Apply")

    state = {
        "w": tk.IntVar(master=root, value=int(init_w)),
        "h": tk.IntVar(master=root, value=int(init_h)),
    }

    header = tk.Label(
        root,
        text=(
            "Ajuste W/H (stretch). Clique Apply pour générer l'image et ouvrir le viewer 8081.\n"
            f"Source: {input_image.name} → Sortie: {output_image.name}"
        ),
        justify="left",
        anchor="w",
    )
    header.pack(fill="x", padx=10, pady=(10, 6))

    frame = tk.Frame(root)
    frame.pack(fill="x", padx=10)

    def add_row(label: str, var: tk.IntVar, step: int = 50):
        row = tk.Frame(frame)
        row.pack(fill="x", pady=4)

        tk.Label(row, text=label, width=10, anchor="w").pack(side="left")
        tk.Button(row, text="−", width=3, command=lambda: var.set(max(64, var.get() - step))).pack(side="left")
        tk.Button(row, text="+", width=3, command=lambda: var.set(var.get() + step)).pack(side="left", padx=(4, 8))
        entry = tk.Entry(row, textvariable=var, width=8)
        entry.pack(side="left")
        tk.Label(row, text=f"(pas: {step})").pack(side="left", padx=8)

    add_row("Largeur", state["w"], step=100)
    add_row("Hauteur", state["h"], step=50)

    status = tk.Label(root, text="", anchor="w", justify="left")
    status.pack(fill="x", padx=10, pady=(6, 6))

    def on_apply() -> None:
        try:
            w = int(state["w"].get())
            h = int(state["h"].get())
            resize_image(input_image, output_image, w, h)

            pano_url = storage_url_for(output_image)
            title = f"dekinder {w}x{h} — {output_image.name}"
            write_tour_single_scene(tour_json, title=title, pano_url=pano_url)

            status.config(text=f"OK: {output_image.name} ({w}x{h}) → viewer-web-26/tour.json mis à jour")
            open_viewer(url_fov=int(args.fov))
        except Exception as e:
            messagebox.showerror("dekinder", str(e))

    def on_open_viewer() -> None:
        open_viewer(url_fov=int(args.fov))

    def on_reset() -> None:
        state["w"].set(int(init_w))
        state["h"].set(int(init_h))
        status.config(text="Reset")

    buttons = tk.Frame(root)
    buttons.pack(fill="x", padx=10, pady=(0, 10))

    tk.Button(buttons, text="Apply", command=on_apply).pack(side="left")
    tk.Button(buttons, text="Open viewer", command=on_open_viewer).pack(side="left", padx=8)
    tk.Button(buttons, text="Reset", command=on_reset).pack(side="left")
    tk.Button(buttons, text="Quit", command=root.destroy).pack(side="right")

    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
