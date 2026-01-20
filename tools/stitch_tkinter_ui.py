from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from queue import Queue
from typing import Any

import tkinter as tk
from tkinter import ttk, messagebox


REPO_ROOT = Path(__file__).resolve().parents[1]
STORAGE = REPO_ROOT / "storage"
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


@dataclass(frozen=True)
class GuidedDefaults:
    n_photos: int = 14
    fov_h: float = 70.0
    pitch: float = 0.0
    roll: float = 0.0
    # Overlap indicatif. En standard on force surtout: 14 photos => 360/14 ≈ 25.714°.
    overlap: float = 0.63
    # cpfind "voisins" par défaut (guidé via yaw/fov injectés)
    cpfind_strategy: str = "neighbors"  # neighbors|allpairs
    projection: str = "equirect"  # equirect|rectilinear
    output_width: int = 8192
    output_height: int = 4096
    lock_yaw: bool = False
    lock_pitch: bool = False
    lock_roll: bool = False
    preprocess: bool = True
    normalize_srgb: bool = True


def list_projects() -> list[str]:
    base = STORAGE / "projects"
    if not base.exists():
        return []
    return sorted([p.name for p in base.iterdir() if p.is_dir()])


def list_rooms(project_id: str) -> list[str]:
    rooms_dir = STORAGE / "projects" / project_id / "rooms"
    if not rooms_dir.exists():
        return []
    return sorted([p.name for p in rooms_dir.iterdir() if p.is_dir()])


def list_input_images(project_id: str, room_id: str) -> list[Path]:
    input_dir = STORAGE / "projects" / project_id / "rooms" / room_id / "input"
    if not input_dir.exists():
        return []
    imgs = [p for p in input_dir.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS]
    return sorted(imgs, key=lambda p: p.name.lower())


def read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def compute_step_deg(n_photos: int, fov_h: float, overlap: float, step_override: float | None) -> float:
    if step_override is not None and step_override > 0:
        return step_override
    # Si l'utilisateur donne overlap, on en déduit un pas conseillé.
    # Approximation simple: step ≈ HFOV * (1 - overlap).
    if overlap is not None and 0 < overlap < 1 and fov_h > 0:
        step = fov_h * (1.0 - overlap)
        if step > 0:
            return step
    # Fallback: répartition uniforme sur 360°.
    return 360.0 / max(1, n_photos)


def cpfind_args_for_strategy(strategy: str) -> list[str]:
    s = (strategy or "").strip().lower()
    # "voisins" recommandé en guidé: on injecte yaw/hfov, puis cpfind ne matche que les images
    # qui se chevauchent selon l'alignement rough.
    if s in {"neighbors", "voisins", "voisin", "prealigned"}:
        return ["--prealigned"]
    if s in {"allpairs", "tous"}:
        return ["--allpairs"]
    # défaut backend: --multirow
    return []


def generate_guided_session(
    project_id: str,
    room_id: str,
    *,
    n_photos: int,
    fov_h: float,
    overlap: float,
    step_deg: float | None,
    projection: str,
    output_width: int,
    output_height: int,
    lock_yaw: bool,
    lock_pitch: bool,
    lock_roll: bool,
    cpfind_strategy: str,
    ransac_dist_px: int | None,
    preprocess: bool,
    normalize_srgb: bool,
) -> dict[str, Any]:
    imgs = list_input_images(project_id, room_id)
    if len(imgs) < 6:
        raise ValueError(f"Pas assez d'images dans input/: {len(imgs)} (min 6)")

    requested = max(6, int(n_photos))
    if len(imgs) < requested:
        raise ValueError(
            f"input/ contient {len(imgs)} images, mais {requested} sont requises (réglage n_photos)."
        )

    n = requested
    imgs = imgs[:requested]

    # Par défaut (standard), on vise un tour complet uniforme.
    # En expert, l'utilisateur peut override le pas, sinon overlap peut suggérer un pas.
    step = compute_step_deg(n, fov_h, overlap, step_deg)

    photos: list[dict[str, Any]] = []
    for i, p in enumerate(imgs):
        yaw = float(i) * float(step)
        photos.append({"file": p.name, "yaw": yaw, "pitch": 0.0, "roll": 0.0})

    session: dict[str, Any] = {
        "project": project_id,
        "room": room_id,
        "profile": "AUTOMATIQUE_GUIDE_V1",
        "fov_h": float(fov_h),
        "n_selected": int(n),
        "overlap": float(overlap),
        "step_deg": float(step),
        "projection": projection,
        "output_width": int(output_width),
        "output_height": int(output_height),
        "lock_yaw": bool(lock_yaw),
        "lock_pitch": bool(lock_pitch),
        "lock_roll": bool(lock_roll),
        "cpfind_args": cpfind_args_for_strategy(cpfind_strategy),
        "preprocess": bool(preprocess),
        "normalize_srgb": bool(normalize_srgb),
        "photos": photos,
    }
    if isinstance(ransac_dist_px, int) and ransac_dist_px > 0:
        session.setdefault("cpfind_args", [])
        if isinstance(session["cpfind_args"], list):
            session["cpfind_args"].append(f"--ransacdist={int(ransac_dist_px)}")
    return session


def tail_text(path: Path, max_bytes: int = 40_000) -> str:
    if not path.exists():
        return ""
    try:
        data = path.read_bytes()
        if len(data) > max_bytes:
            data = data[-max_bytes:]
        return data.decode("utf-8", errors="ignore")
    except Exception:
        return ""


def infer_progress_from_log(log_text: str) -> tuple[int, str]:
    """Estimation simple de progression à partir des commandes logguées.

    `backend.app.main.run()` préfixe les commandes par `$ `.
    """
    if not log_text:
        return 0, "En attente…"

    markers: list[tuple[str, int, str]] = [
        ("$ pto_gen ", 10, "Génération du .pto"),
        ("Applied session.json angles", 15, "Injection yaw/FOV"),
        ("$ cpfind ", 30, "Recherche de points de contrôle (cpfind)"),
        ("$ cpclean ", 40, "Nettoyage des points (cpclean)"),
        ("$ autooptimiser ", 55, "Optimisation (autooptimiser)"),
        ("$ pano_modify ", 60, "Projection/canvas (pano_modify)"),
        ("$ nona ", 75, "Warping (nona)"),
        ("$ enblend ", 90, "Blending (enblend)"),
    ]

    progress = 5
    label = "Initialisation…"
    for needle, pct, lbl in markers:
        if needle in log_text:
            progress = pct
            label = lbl
    return progress, label


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Immo360 — Stitch (Automatique guidé V1)")
        self.geometry("980x720")

        self.defaults = GuidedDefaults()
        self.msg_queue: Queue[tuple[str, Any]] = Queue()

        self._running = False
        self._standard_ready = False
        self._standard_session: dict[str, Any] | None = None

        self.project_var = tk.StringVar(value="")
        self.room_var = tk.StringVar(value="")
        self.expert_var = tk.BooleanVar(value=False)

        # Expert fields
        self.fov_var = tk.DoubleVar(value=self.defaults.fov_h)
        self.overlap_var = tk.DoubleVar(value=self.defaults.overlap)
        self.nphotos_var = tk.IntVar(value=self.defaults.n_photos)
        self.step_var = tk.StringVar(value="")  # optional override
        self.projection_var = tk.StringVar(value=self.defaults.projection)
        self.output_var = tk.StringVar(value=f"{self.defaults.output_width}x{self.defaults.output_height}")
        self.lock_yaw_var = tk.BooleanVar(value=self.defaults.lock_yaw)
        self.lock_pitch_var = tk.BooleanVar(value=self.defaults.lock_pitch)
        self.lock_roll_var = tk.BooleanVar(value=self.defaults.lock_roll)
        self.cpfind_var = tk.StringVar(value=self.defaults.cpfind_strategy)
        self.ransac_var = tk.IntVar(value=50)

        self.progress_var = tk.IntVar(value=0)
        self.progress_label_var = tk.StringVar(value="")

        self._build_ui()
        self._refresh_projects()
        self.after(150, self._poll_queue)

    def _build_ui(self) -> None:
        root = ttk.Frame(self, padding=12)
        root.pack(fill=tk.BOTH, expand=True)

        top = ttk.LabelFrame(root, text="Sélection")
        top.pack(fill=tk.X)

        row = ttk.Frame(top)
        row.pack(fill=tk.X, padx=8, pady=8)

        ttk.Label(row, text="Projet").pack(side=tk.LEFT)
        self.project_cb = ttk.Combobox(row, textvariable=self.project_var, state="readonly", width=28)
        self.project_cb.pack(side=tk.LEFT, padx=(6, 16))
        self.project_cb.bind("<<ComboboxSelected>>", lambda _e: self._refresh_rooms())

        ttk.Label(row, text="Room").pack(side=tk.LEFT)
        self.room_cb = ttk.Combobox(row, textvariable=self.room_var, state="readonly", width=28)
        self.room_cb.pack(side=tk.LEFT, padx=(6, 16))
        self.room_cb.bind("<<ComboboxSelected>>", lambda _e: self._on_room_changed())

        ttk.Checkbutton(row, text="Mode expert", variable=self.expert_var, command=self._toggle_expert).pack(
            side=tk.LEFT
        )

        std = ttk.LabelFrame(root, text="Mode standard (par défaut)")
        std.pack(fill=tk.X, pady=(12, 0))

        std_row = ttk.Frame(std)
        std_row.pack(fill=tk.X, padx=8, pady=10)

        self.btn_check = ttk.Button(
            std_row,
            text="1) Contrôle images (Standard)",
            command=self._on_check_standard,
        )
        self.btn_check.pack(side=tk.LEFT)

        self.btn_auto = ttk.Button(
            std_row,
            text="2) Lancer stitch automatique (14 – 25.7° – FOV 70°)",
            command=self._on_run_standard,
        )
        self.btn_auto.pack(side=tk.LEFT, padx=(10, 0))
        self.btn_auto.configure(state="disabled")

        self.btn_open = ttk.Button(std_row, text="Ouvrir dossier room", command=self._open_room_dir)
        self.btn_open.pack(side=tk.LEFT, padx=(10, 0))

        self.lbl_input = ttk.Label(std_row, text="")
        self.lbl_input.pack(side=tk.LEFT, padx=(12, 0))

        self.expert_frame = ttk.LabelFrame(root, text="Mode expert (options autorisées)")

        grid = ttk.Frame(self.expert_frame)
        grid.pack(fill=tk.X, padx=8, pady=8)

        # row 0
        ttk.Label(grid, text="FOV horizontal (°)").grid(row=0, column=0, sticky="w")
        ttk.Entry(grid, textvariable=self.fov_var, width=10).grid(row=0, column=1, sticky="w", padx=(6, 18))

        ttk.Label(grid, text="Overlap cible (0..1)").grid(row=0, column=2, sticky="w")
        ttk.Entry(grid, textvariable=self.overlap_var, width=10).grid(row=0, column=3, sticky="w", padx=(6, 18))

        ttk.Label(grid, text="Nombre de photos").grid(row=0, column=4, sticky="w")
        ttk.Entry(grid, textvariable=self.nphotos_var, width=10).grid(row=0, column=5, sticky="w", padx=(6, 0))

        # row 1
        ttk.Label(grid, text="Angle de pas (°) [optionnel]").grid(row=1, column=0, sticky="w", pady=(8, 0))
        ttk.Entry(grid, textvariable=self.step_var, width=10).grid(
            row=1, column=1, sticky="w", padx=(6, 18), pady=(8, 0)
        )

        ttk.Label(grid, text="Projection").grid(row=1, column=2, sticky="w", pady=(8, 0))
        ttk.Combobox(
            grid,
            textvariable=self.projection_var,
            state="readonly",
            values=["equirect", "rectilinear"],
            width=12,
        ).grid(row=1, column=3, sticky="w", padx=(6, 18), pady=(8, 0))

        ttk.Label(grid, text="Résolution finale").grid(row=1, column=4, sticky="w", pady=(8, 0))
        ttk.Combobox(
            grid,
            textvariable=self.output_var,
            state="readonly",
            values=["8192x4096", "6144x3072", "4096x2048", "3000x1500"],
            width=12,
        ).grid(row=1, column=5, sticky="w", padx=(6, 0), pady=(8, 0))

        # row 2
        lock_row = ttk.Frame(grid)
        lock_row.grid(row=2, column=0, columnspan=2, sticky="w", pady=(10, 0))
        ttk.Label(lock_row, text="Verrouillage").pack(side=tk.LEFT)
        ttk.Checkbutton(lock_row, text="yaw", variable=self.lock_yaw_var).pack(side=tk.LEFT, padx=(10, 0))
        ttk.Checkbutton(lock_row, text="pitch", variable=self.lock_pitch_var).pack(side=tk.LEFT, padx=(10, 0))
        ttk.Checkbutton(lock_row, text="roll", variable=self.lock_roll_var).pack(side=tk.LEFT, padx=(10, 0))

        ttk.Label(grid, text="Tolérance optimisation (RANSAC px)").grid(row=2, column=2, sticky="w", pady=(10, 0))
        ttk.Entry(grid, textvariable=self.ransac_var, width=10).grid(
            row=2, column=3, sticky="w", padx=(6, 18), pady=(10, 0)
        )

        ttk.Label(grid, text="Stratégie cpfind").grid(row=2, column=4, sticky="w", pady=(10, 0))
        ttk.Combobox(
            grid,
            textvariable=self.cpfind_var,
            state="readonly",
            values=["neighbors", "allpairs"],
            width=12,
        ).grid(row=2, column=5, sticky="w", padx=(6, 0), pady=(10, 0))

        expert_actions = ttk.Frame(self.expert_frame)
        expert_actions.pack(fill=tk.X, padx=8, pady=(0, 8))

        ttk.Button(expert_actions, text="Sauver session.json", command=self._on_save_expert).pack(side=tk.LEFT)
        ttk.Button(expert_actions, text="Relancer stitch", command=self._on_run_expert).pack(side=tk.LEFT, padx=(10, 0))

        # Logs
        logs = ttk.LabelFrame(root, text="Logs / Résultat")
        logs.pack(fill=tk.BOTH, expand=True, pady=(12, 0))

        prog = ttk.Frame(logs)
        prog.pack(fill=tk.X, padx=8, pady=(8, 0))
        ttk.Label(prog, textvariable=self.progress_label_var).pack(side=tk.LEFT)
        self.pbar = ttk.Progressbar(prog, orient="horizontal", mode="determinate", maximum=100)
        self.pbar.pack(side=tk.RIGHT, fill=tk.X, expand=True, padx=(10, 0))
        self.pbar["value"] = 0

        self.text = tk.Text(logs, height=18, wrap="none")
        self.text.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        self._toggle_expert()

    def _toggle_expert(self) -> None:
        # Exigence: en mode standard, aucun réglage complexe visible.
        if self.expert_var.get():
            self.expert_frame.pack(fill=tk.X, pady=(12, 0))
        else:
            self.expert_frame.pack_forget()

    def _refresh_projects(self) -> None:
        projects = list_projects()
        self.project_cb["values"] = projects
        if projects and not self.project_var.get():
            self.project_var.set(projects[0])
        self._refresh_rooms()

    def _refresh_rooms(self) -> None:
        project = self.project_var.get().strip()
        rooms = list_rooms(project) if project else []
        self.room_cb["values"] = rooms
        if rooms and (self.room_var.get() not in rooms):
            self.room_var.set(rooms[0])
        self._on_room_changed()

    def _on_room_changed(self) -> None:
        self._refresh_input_label()

        # Reset standard state when changing room.
        self._standard_ready = False
        self._standard_session = None
        try:
            self.btn_auto.configure(state="disabled")
        except Exception:
            pass

    def _refresh_input_label(self) -> None:
        project = self.project_var.get().strip()
        room = self.room_var.get().strip()
        if not project or not room:
            self.lbl_input.configure(text="")
            return
        imgs = list_input_images(project, room)
        self.lbl_input.configure(text=f"input: {len(imgs)} images")

        # Reset standard state when inputs change.
        self._standard_ready = False
        self._standard_session = None
        try:
            self.btn_auto.configure(state="disabled")
        except Exception:
            pass

    def _room_dir(self) -> Path:
        return STORAGE / "projects" / self.project_var.get().strip() / "rooms" / self.room_var.get().strip()

    def _open_room_dir(self) -> None:
        room_dir = self._room_dir()
        if not room_dir.exists():
            messagebox.showerror("Erreur", "Room introuvable")
            return
        try:
            import os

            os.startfile(room_dir)  # type: ignore[attr-defined]
        except Exception as e:
            messagebox.showerror("Erreur", str(e))

    def _session_path(self) -> Path:
        return self._room_dir() / "session.json"

    def _log_path(self) -> Path:
        return self._room_dir() / "logs" / "stitch.log"

    def _append(self, s: str) -> None:
        self.text.insert(tk.END, s)
        self.text.see(tk.END)

    def _set_text(self, s: str) -> None:
        self.text.delete("1.0", tk.END)
        self.text.insert(tk.END, s)
        self.text.see(tk.END)

    def _set_running(self, running: bool) -> None:
        self._running = running
        state = "disabled" if running else "normal"
        try:
            self.btn_check.configure(state=state)
        except Exception:
            pass
        try:
            # Lancer stitch standard uniquement si contrôle OK.
            self.btn_auto.configure(state=("disabled" if (running or not self._standard_ready) else "normal"))
        except Exception:
            pass
        try:
            self.btn_open.configure(state=state)
        except Exception:
            pass

    def _set_progress(self, pct: int, label: str) -> None:
        pct_i = max(0, min(100, int(pct)))
        self.progress_var.set(pct_i)
        self.pbar["value"] = pct_i
        self.progress_label_var.set(f"{pct_i}% — {label}")

    def _update_progress_from_log(self) -> None:
        if not self._running:
            return
        txt = tail_text(self._log_path(), max_bytes=40_000)
        pct, lbl = infer_progress_from_log(txt)
        # Petite inertie: ne jamais revenir en arrière.
        current = int(self.pbar["value"])
        if pct < current:
            pct = current
        self._set_progress(pct, lbl)

    def _on_check_standard(self) -> None:
        project = self.project_var.get().strip()
        room = self.room_var.get().strip()
        if not project or not room:
            messagebox.showerror("Erreur", "Sélectionne un projet et une room")
            return

        imgs = list_input_images(project, room)
        requested = int(self.defaults.n_photos)

        self._set_text("[STANDARD] Contrôle des images…\n")
        self._append(f"- input/: {len(imgs)} images\n")
        if len(imgs) < 6:
            messagebox.showerror("Erreur", "Pas assez d'images (min 6).")
            self._standard_ready = False
            self.btn_auto.configure(state="disabled")
            return

        if len(imgs) < requested:
            self._append(f"- Manque {requested - len(imgs)} image(s) pour le Standard (14).\n")
            go_expert = messagebox.askyesno(
                "Standard — images manquantes",
                f"Il n'y a que {len(imgs)} images dans input/.\n\n"
                "Standard attend 14 images.\n"
                "Passer en mode Expert pour choisir un nombre de photos ?",
            )
            if go_expert:
                self.expert_var.set(True)
                self._toggle_expert()
                self.nphotos_var.set(max(6, len(imgs)))
            self._standard_ready = False
            self.btn_auto.configure(state="disabled")
            return

        if len(imgs) > requested:
            self._append(f"- Attention: {len(imgs) - requested} image(s) en trop.\n")
            proceed = messagebox.askyesno(
                "Standard — trop d'images",
                f"Il y a {len(imgs)} images dans input/.\n\n"
                "Standard utilise 14 images (les 14 premières par nom).\n"
                "Continuer comme ça ?",
            )
            if not proceed:
                self.expert_var.set(True)
                self._toggle_expert()
                self.nphotos_var.set(min(len(imgs), 50))
                self._standard_ready = False
                self.btn_auto.configure(state="disabled")
                return

        # OK, on prépare la session mais on ne lance pas le stitch ici.
        step_deg = 360.0 / float(max(1, requested))
        self._standard_session = generate_guided_session(
            project,
            room,
            n_photos=requested,
            fov_h=self.defaults.fov_h,
            overlap=self.defaults.overlap,
            step_deg=step_deg,
            projection=self.defaults.projection,
            output_width=self.defaults.output_width,
            output_height=self.defaults.output_height,
            lock_yaw=self.defaults.lock_yaw,
            lock_pitch=self.defaults.lock_pitch,
            lock_roll=self.defaults.lock_roll,
            cpfind_strategy=self.defaults.cpfind_strategy,
            ransac_dist_px=50,
            preprocess=self.defaults.preprocess,
            normalize_srgb=self.defaults.normalize_srgb,
        )
        write_json(self._session_path(), self._standard_session)
        self._append("[STANDARD] OK — session.json générée.\n")
        self._append(f"- n_photos: {requested}\n- step: {step_deg:.3f}°\n- fov_h: {self.defaults.fov_h}°\n")
        self._standard_ready = True
        self.btn_auto.configure(state="normal")
        # Met à jour l'affichage en haut (sinon il peut rester sur une valeur stale).
        self._refresh_input_label()

    def _on_run_standard(self) -> None:
        project = self.project_var.get().strip()
        room = self.room_var.get().strip()
        if not project or not room:
            messagebox.showerror("Erreur", "Sélectionne un projet et une room")
            return
        if not self._standard_ready or self._standard_session is None:
            messagebox.showerror("Erreur", "Fais d'abord le contrôle des images (Standard).")
            return
        self._append("[STANDARD] Lancement stitch…\n")
        self._run_stitch_in_thread(mode="standard")

    def _on_save_expert(self) -> None:
        project = self.project_var.get().strip()
        room = self.room_var.get().strip()
        if not project or not room:
            messagebox.showerror("Erreur", "Sélectionne un projet et une room")
            return

        try:
            session = self._build_expert_session(project, room)
            write_json(self._session_path(), session)
            self._append("[EXPERT] session.json sauvegardée.\n")
        except Exception as e:
            messagebox.showerror("Erreur", str(e))

    def _on_run_expert(self) -> None:
        project = self.project_var.get().strip()
        room = self.room_var.get().strip()
        if not project or not room:
            messagebox.showerror("Erreur", "Sélectionne un projet et une room")
            return
        self._set_text("[EXPERT] Sauvegarde session + stitch…\n")
        self._run_stitch_in_thread(mode="expert")

    def _build_expert_session(self, project: str, room: str) -> dict[str, Any]:
        output = self.output_var.get().strip().lower()
        if "x" not in output:
            raise ValueError("Résolution invalide")
        w_s, h_s = output.split("x", 1)
        w, h = int(w_s), int(h_s)

        step_override = None
        step_txt = self.step_var.get().strip()
        if step_txt:
            step_override = float(step_txt)

        return generate_guided_session(
            project,
            room,
            n_photos=int(self.nphotos_var.get()),
            fov_h=float(self.fov_var.get()),
            overlap=float(self.overlap_var.get()),
            step_deg=step_override,
            projection=self.projection_var.get().strip().lower(),
            output_width=w,
            output_height=h,
            lock_yaw=bool(self.lock_yaw_var.get()),
            lock_pitch=bool(self.lock_pitch_var.get()),
            lock_roll=bool(self.lock_roll_var.get()),
            cpfind_strategy=self.cpfind_var.get().strip().lower(),
            ransac_dist_px=int(self.ransac_var.get()),
            preprocess=self.defaults.preprocess,
            normalize_srgb=self.defaults.normalize_srgb,
        )

    def _run_stitch_in_thread(self, *, mode: str) -> None:
        project = self.project_var.get().strip()
        room = self.room_var.get().strip()

        def worker() -> None:
            try:
                # Ensure repo root is on sys.path for backend imports
                import sys

                if str(REPO_ROOT) not in sys.path:
                    sys.path.insert(0, str(REPO_ROOT))

                if mode == "standard":
                    # Standard: session déjà générée au contrôle.
                    if self._standard_session is None:
                        raise RuntimeError("Standard session missing; run image check first")
                    session = self._standard_session
                else:
                    session = self._build_expert_session(project, room)

                write_json(self._session_path(), session)
                self.msg_queue.put(("log", f"[{mode.upper()}] session.json écrite.\n"))

                from backend.app.main import stitch_room  # type: ignore

                self.msg_queue.put(("log", f"[{mode.upper()}] Lancement stitch_room…\n"))
                t0 = time.time()
                result = stitch_room(project, room)
                dt = time.time() - t0

                # stitch_room peut renvoyer une Response
                try:
                    from starlette.responses import Response  # type: ignore

                    if isinstance(result, Response):
                        body = getattr(result, "body", b"") or b""
                        try:
                            payload = json.loads(body.decode("utf-8", errors="ignore"))
                        except Exception:
                            payload = {"status": "ERROR", "detail": body.decode("utf-8", errors="ignore")}
                        payload["http_status"] = getattr(result, "status_code", None)
                        result = payload
                except Exception:
                    pass

                self.msg_queue.put(("result", {"elapsed_s": round(dt, 2), "result": result}))
            except Exception as e:
                self.msg_queue.put(("error", str(e)))

            self._set_running(True)
            self._set_progress(0, "Démarrage…")
            threading.Thread(target=worker, daemon=True).start()

    def _poll_queue(self) -> None:
        # Update progress while running
        if self._running:
            self._update_progress_from_log()

        while True:
            try:
                kind, payload = self.msg_queue.get_nowait()
            except Exception:
                break

            if kind == "log":
                self._append(str(payload))
            elif kind == "result":
                self._set_progress(100, "Terminé")
                self._set_running(False)
                self._append(f"\n[OK] Terminé en {payload['elapsed_s']}s\n")
                self._append(json.dumps(payload["result"], indent=2, ensure_ascii=False, default=str) + "\n")
                self._append("\n--- tail stitch.log ---\n")
                self._append(tail_text(self._log_path()) + "\n")
                self._refresh_input_label()
            elif kind == "error":
                self._set_running(False)
                self._append(f"\n[ERREUR] {payload}\n")
                self._append("\n--- tail stitch.log ---\n")
                self._append(tail_text(self._log_path()) + "\n")
                messagebox.showerror("Erreur", str(payload))

        self.after(200, self._poll_queue)


def main() -> int:
    if not STORAGE.exists():
        raise SystemExit(f"storage/ introuvable: {STORAGE}")

    app = App()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
