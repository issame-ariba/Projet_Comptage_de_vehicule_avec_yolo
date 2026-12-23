"""Interface graphique Tkinter (membre 4, F01/F10/F11/F13).

Architecture :
- ``AnalysisController`` (sans widget, testable) lance ``AnalysisSession.run``
  dans un thread secondaire et récupère ses résultats par une file de messages
  et un emplacement « dernière image » protégé par un verrou ;
- ``TrafficApp`` (Tk) interroge le contrôleur toutes les 40 ms avec ``after`` :
  SEUL le thread principal touche aux widgets.

Lancement : ``python -m src.main`` (ou ``python -m src.interface``).
"""
import json
import logging
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import cv2

from .main import PROJECT_ROOT, AnalysisError, AnalysisSession, speed_display_allowed
from config import ConfigError, load_config, resolve_path

from . import statistics as stats
from .database import Database
from .traffic_light import STATE_LABELS_FR, ManualTrafficLight
from .violations import EVENT_LABELS_FR

LOG_PATH = PROJECT_ROOT / "results" / "logs" / "app.log"
DISCLAIMER = ("Les alertes sont des événements POTENTIELS à vérifier par un humain ; "
              "elles ne constituent pas des constats officiels.")
LIGHT_HEX = {"red": "#d62828", "yellow": "#f4a100", "green": "#2a9d3c", "unknown": "#8d8d8d"}
CONGESTION_HEX = {"fluide": "#2a9d3c", "modérée": "#f4a100", "dense": "#d62828"}
DIRECTION_FR = {"down": "vers le bas", "up": "vers le haut", None: "—"}
BG, PANEL, ACCENT, TEXT = "#eef1f5", "#ffffff", "#1d3557", "#1f2933"
SHORT_LABELS = {"red_light": "Feu rouge", "speeding": "Excès de vitesse", "congestion": "Congestion"}


def _logger():
    log = logging.getLogger("traffic_app")
    if not log.handlers:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(LOG_PATH, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(handler)
        log.setLevel(logging.INFO)
    return log


SPEED_MASKED = "masquée"
SPEEDING_UNVERIFIED_NOTE = ("Excès de vitesse : fondés sur des vitesses estimées NON validées "
                            "(calibration non vérifiée). Indicatifs uniquement, non fiables.")


def fmt_speed(value, shown=True):
    """km/h formatés ; ``shown=False`` (calibration non validée) -> « masquée »."""
    if value is None:
        return "—"
    return f"{value:.1f}" if shown else SPEED_MASKED


def analysis_shows_kmh(analysis):
    """Règle d'affichage appliquée à une analyse enregistrée (historique)."""
    try:
        cfg = json.loads(analysis.get("config_json") or "null")
    except ValueError:
        cfg = None
    if cfg:
        return speed_display_allowed(cfg)
    return analysis.get("calibration_status") == "verified"


def fmt_time(t):
    if t is None:
        return "—"
    t = float(t)
    return f"{int(t // 60):02d}:{t % 60:05.2f}"


class AnalysisController:
    """Pilote une analyse dans un thread secondaire, sans aucun widget."""

    def __init__(self, session_factory=AnalysisSession):
        self.session_factory = session_factory
        self.messages = queue.Queue()
        self.stop_event = threading.Event()
        self.thread = None
        self.session = None
        self._lock = threading.Lock()
        self._latest = None

    def is_running(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self, video_path, cfg, **session_kwargs):
        if self.is_running():
            raise RuntimeError("Une analyse est déjà en cours.")
        self.stop_event.clear()
        self._latest = None
        self.session = self.session_factory(video_path, cfg, **session_kwargs)
        self.thread = threading.Thread(target=self._worker, name="analyse", daemon=True)
        self.thread.start()
        return self.session

    def stop(self):
        self.stop_event.set()

    def join(self, timeout=None):
        if self.thread:
            self.thread.join(timeout)

    def _on_frame(self, frame, state):
        # Appelé dans le thread d'analyse : aucune opération Tk ici.
        with self._lock:
            self._latest = (frame, state)
        if state.get("new_events"):
            self.messages.put(("events", state["new_events"]))

    def _worker(self):
        log = _logger()
        try:
            result = self.session.run(on_frame=self._on_frame, stop_event=self.stop_event)
            self.messages.put(("done", result))
        except AnalysisError as exc:
            log.warning("Analyse refusée : %s", exc)
            self.messages.put(("error", str(exc)))
        except Exception as exc:  # journalisé et expliqué à l'utilisateur
            log.error("Erreur pendant l'analyse\n%s", traceback.format_exc())
            self.messages.put(("error", f"Erreur inattendue : {type(exc).__name__}: {exc}\n"
                                        f"Détails dans {LOG_PATH}"))

    def take_latest(self):
        with self._lock:
            latest, self._latest = self._latest, None
        return latest

    def drain(self):
        out = []
        while True:
            try:
                out.append(self.messages.get_nowait())
            except queue.Empty:
                return out


def _enable_windows_dpi_awareness():
    """Évite l'agrandissement flou de Windows sur les écrans à mise à l'échelle."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass


class TrafficApp(tk.Tk):
    POLL_MS = 40

    def __init__(self, config_path=None, video_path=None):
        _enable_windows_dpi_awareness()
        super().__init__()
        self.title("Surveillance intelligente du trafic routier")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{min(1500, int(sw * 0.95))}x{min(950, int(sh * 0.9))}+10+10")
        self.minsize(min(1100, sw - 40), min(700, sh - 80))
        if sys.platform == "win32":
            self.state("zoomed")
        self.configure(bg=BG)
        self.controller = AnalysisController()
        self.config_var = tk.StringVar(value=str(config_path or PROJECT_ROOT / "config.json"))
        self.video_var = tk.StringVar(value=str(video_path or ""))
        self.status_var = tk.StringVar(value="Prêt. Sélectionnez une vidéo puis cliquez sur « Lancer ».")
        self._photo = None
        self._capture_photo = None
        self._current_analysis = None
        self._show_kmh = False
        self._style()
        self._build()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._poll_job = self.after(self.POLL_MS, self._poll)
        self.refresh_history()

    # ------------------------------------------------------------ style
    def _style(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=TEXT, font=("Segoe UI", 10))
        s.configure("Panel.TFrame", background=PANEL)
        s.configure("Panel.TLabel", background=PANEL)
        s.configure("Header.TFrame", background=ACCENT)
        s.configure("Header.TLabel", background=ACCENT, foreground="white", font=("Segoe UI", 15, "bold"))
        s.configure("Sub.TLabel", background=ACCENT, foreground="#cfd8e3", font=("Segoe UI", 9))
        s.configure("KpiTitle.TLabel", background=PANEL, foreground="#52606d", font=("Segoe UI", 9))
        s.configure("KpiValue.TLabel", background=PANEL, foreground=ACCENT, font=("Segoe UI", 20, "bold"))
        s.configure("Section.TLabel", background=PANEL, foreground=ACCENT, font=("Segoe UI", 11, "bold"))
        s.configure("Warn.TLabel", background=BG, foreground="#9a3412", font=("Segoe UI", 9, "italic"))
        s.configure("Accent.TButton", font=("Segoe UI", 10, "bold"), foreground="white", background="#2a9d3c")
        s.map("Accent.TButton", background=[("disabled", "#a7c4ad"), ("active", "#23863a")])
        s.configure("Stop.TButton", font=("Segoe UI", 10, "bold"), foreground="white", background="#d62828")
        s.map("Stop.TButton", background=[("disabled", "#e0a3a3"), ("active", "#b81f1f")])
        s.configure("Treeview", rowheight=24, fieldbackground=PANEL, background=PANEL)
        s.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))
        s.configure("TNotebook.Tab", padding=(14, 6), font=("Segoe UI", 10))

    # ------------------------------------------------------------ helpers
    @staticmethod
    def _tree(parent, columns, widths, height=8):
        frame = ttk.Frame(parent, style="Panel.TFrame")
        tree = ttk.Treeview(frame, columns=[c for c, _ in columns], show="headings", height=height)
        for (cid, title), w in zip(columns, widths):
            tree.heading(cid, text=title)
            tree.column(cid, width=w, anchor="center", stretch=True)
        sb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        return frame, tree

    def _kpi(self, parent, title, col):
        box = ttk.Frame(parent, style="Panel.TFrame", padding=(10, 6))
        box.grid(row=0, column=col, sticky="nsew", padx=4, pady=4)
        ttk.Label(box, text=title, style="KpiTitle.TLabel").pack(anchor="w")
        var = tk.StringVar(value="—")
        label = ttk.Label(box, textvariable=var, style="KpiValue.TLabel")
        label.pack(anchor="w")
        return var, label

    # ------------------------------------------------------------ layout
    def _build(self):
        header = ttk.Frame(self, style="Header.TFrame", padding=(16, 8))
        header.pack(fill="x")
        ttk.Label(header, text="Surveillance intelligente du trafic routier", style="Header.TLabel").pack(anchor="w")
        ttk.Label(header, text="Détection YOLO • Suivi ByteTrack • Comptage • Vitesse • Feux • Infractions potentielles",
                  style="Sub.TLabel").pack(anchor="w")
        # barre d'état placée AVANT le notebook : elle reste toujours visible
        bar = ttk.Frame(self, padding=(10, 2))
        bar.pack(fill="x", side="bottom")
        ttk.Label(bar, text=DISCLAIMER, style="Warn.TLabel").pack(side="top", anchor="w")
        ttk.Label(bar, textvariable=self.status_var).pack(side="top", anchor="w")
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=8, pady=6)
        self._build_dashboard()
        self._build_vehicles()
        self._build_history()
        self._build_stats()

    def _build_dashboard(self):
        tab = ttk.Frame(self.notebook, padding=6)
        self.notebook.add(tab, text="  Tableau de bord  ")
        controls = ttk.Frame(tab, style="Panel.TFrame", padding=8)
        controls.pack(fill="x")
        ttk.Label(controls, text="Vidéo :", style="Panel.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Entry(controls, textvariable=self.video_var, width=70).grid(row=0, column=1, sticky="we", padx=4)
        ttk.Button(controls, text="Parcourir…", command=self.choose_video).grid(row=0, column=2, padx=2)
        ttk.Label(controls, text="Configuration :", style="Panel.TLabel").grid(row=1, column=0, sticky="w")
        ttk.Entry(controls, textvariable=self.config_var, width=70).grid(row=1, column=1, sticky="we", padx=4)
        ttk.Button(controls, text="Parcourir…", command=self.choose_config).grid(row=1, column=2, padx=2)
        self.start_btn = ttk.Button(controls, text="▶  Lancer l'analyse", style="Accent.TButton",
                                    command=self.start_analysis)
        self.start_btn.grid(row=0, column=3, rowspan=2, padx=(14, 4), ipady=8, sticky="ns")
        self.stop_btn = ttk.Button(controls, text="■  Arrêter", style="Stop.TButton",
                                   command=self.stop_analysis, state="disabled")
        self.stop_btn.grid(row=0, column=4, rowspan=2, padx=4, ipady=8, sticky="ns")
        controls.columnconfigure(1, weight=1)
        self.progress = ttk.Progressbar(tab, mode="determinate", maximum=1.0)
        self.progress.pack(fill="x", pady=(6, 4))

        body = ttk.Frame(tab)
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body, style="Panel.TFrame", padding=6)
        left.pack(side="left", fill="both", expand=True)
        self.video_label = tk.Label(left, bg="#111", fg="#ddd", text="Aperçu de la vidéo annotée",
                                    font=("Segoe UI", 12))
        self.video_label.pack(fill="both", expand=True)

        right = ttk.Frame(body, style="Panel.TFrame", padding=6, width=500)
        right.pack(side="right", fill="y", padx=(6, 0))
        right.pack_propagate(False)
        kpis = ttk.Frame(right, style="Panel.TFrame")
        kpis.pack(fill="x")
        for c in range(2):
            kpis.columnconfigure(c, weight=1)
        self.kpi_total, _ = self._kpi(kpis, "Véhicules comptés", 0)
        self.kpi_active, _ = self._kpi(kpis, "Véhicules visibles", 1)
        kpis2 = ttk.Frame(right, style="Panel.TFrame")
        kpis2.pack(fill="x")
        for c in range(2):
            kpis2.columnconfigure(c, weight=1)
        self.kpi_light, self.kpi_light_label = self._kpi(kpis2, "État du feu", 0)
        self.kpi_cong, self.kpi_cong_label = self._kpi(kpis2, "Trafic (congestion)", 1)
        self.light_info = ttk.Label(right, text="", style="KpiTitle.TLabel")
        self.light_info.pack(anchor="w", padx=6)
        self.manual_frame = ttk.Frame(right, style="Panel.TFrame")
        self.manual_frame.pack(fill="x", pady=2)
        ttk.Label(self.manual_frame, text="Feu manuel :", style="Panel.TLabel").pack(side="left", padx=4)
        for state in ("red", "yellow", "green", "unknown"):
            tk.Button(self.manual_frame, text=STATE_LABELS_FR[state], bg=LIGHT_HEX[state], fg="white",
                      relief="flat", command=lambda s=state: self.set_manual_light(s)).pack(side="left", padx=2)
        self.manual_frame.pack_forget()

        ttk.Label(right, text="Comptage par catégorie", style="Section.TLabel").pack(anchor="w", pady=(8, 2))
        f, self.class_tree = self._tree(right, [("cls", "Catégorie"), ("n", "Comptés")], [200, 100], 4)
        f.pack(fill="x")
        self.direction_var = tk.StringVar(value="Sens : —")
        ttk.Label(right, textvariable=self.direction_var, style="Panel.TLabel").pack(anchor="w", pady=2)
        self.perf_var = tk.StringVar(value="")
        ttk.Label(right, textvariable=self.perf_var, style="KpiTitle.TLabel").pack(anchor="w")

        ttk.Label(right, text="Alertes potentielles (à vérifier)", style="Section.TLabel").pack(anchor="w", pady=(8, 2))
        self.alert_note = tk.StringVar(value="")
        ttk.Label(right, textvariable=self.alert_note, style="Warn.TLabel",
                  wraplength=420, justify="left").pack(anchor="w")
        f, self.alert_tree = self._tree(right, [("t", "Temps"), ("type", "Type"), ("id", "ID"),
                                                ("cls", "Catégorie"), ("v", "km/h")],
                                        [70, 150, 40, 80, 55], 9)
        f.pack(fill="both", expand=True)

    def _build_vehicles(self):
        tab = ttk.Frame(self.notebook, padding=6)
        self.notebook.add(tab, text="  Véhicules & vitesses  ")
        self.speed_note = tk.StringVar(value="Les vitesses s'affichent pendant l'analyse si une calibration est configurée.")
        ttk.Label(tab, textvariable=self.speed_note, style="Warn.TLabel").pack(anchor="w", pady=4)
        cols = [("id", "ID"), ("cls", "Catégorie"), ("dir", "Sens"), ("counted", "Compté"),
                ("cur", "Vitesse actuelle (km/h)"), ("max", "Vitesse max"), ("med", "Vitesse médiane"),
                ("n", "Mesures"), ("first", "Apparition"), ("last", "Dernière vue")]
        f, self.vehicle_tree = self._tree(tab, cols, [60, 110, 110, 70, 150, 100, 120, 80, 100, 100], 20)
        f.pack(fill="both", expand=True)
        self._vehicle_rows = {}

    def _build_history(self):
        tab = ttk.Frame(self.notebook, padding=6)
        self.notebook.add(tab, text="  Historique  ")
        top = ttk.Frame(tab, style="Panel.TFrame", padding=6)
        top.pack(fill="x")
        ttk.Label(top, text="Analyses enregistrées", style="Section.TLabel").pack(anchor="w")
        f, self.analysis_tree = self._tree(top, [("id", "N°"), ("date", "Début"), ("video", "Vidéo"),
                                                 ("status", "Statut"), ("frames", "Images"),
                                                 ("total", "Comptés"), ("light", "Feu"), ("calib", "Calibration")],
                                           [50, 150, 330, 90, 80, 80, 90, 100], 6)
        f.pack(fill="x")
        self.analysis_tree.bind("<<TreeviewSelect>>", lambda e: self.refresh_events())

        filters = ttk.Frame(tab, padding=(0, 6))
        filters.pack(fill="x")
        ttk.Label(filters, text="Type :").pack(side="left")
        self.filter_type = ttk.Combobox(filters, state="readonly", width=26,
                                        values=["Tous"] + list(EVENT_LABELS_FR.values()))
        self.filter_type.current(0)
        self.filter_type.pack(side="left", padx=4)
        ttk.Label(filters, text="Catégorie :").pack(side="left")
        self.filter_class = ttk.Combobox(filters, state="readonly", width=14, values=["Toutes"])
        self.filter_class.current(0)
        self.filter_class.pack(side="left", padx=4)
        ttk.Label(filters, text="Statut :").pack(side="left")
        self.filter_status = ttk.Combobox(filters, state="readonly", width=12,
                                          values=["Tous", "à vérifier", "confirmé", "rejeté"])
        self.filter_status.current(0)
        self.filter_status.pack(side="left", padx=4)
        for cb in (self.filter_type, self.filter_class, self.filter_status):
            cb.bind("<<ComboboxSelected>>", lambda e: self.refresh_events())
        ttk.Button(filters, text="Actualiser", command=self.refresh_history).pack(side="left", padx=8)
        ttk.Button(filters, text="Exporter événements CSV", command=self.export_events).pack(side="right", padx=2)
        ttk.Button(filters, text="Exporter véhicules CSV", command=self.export_vehicles).pack(side="right", padx=2)
        ttk.Button(filters, text="Ouvrir le dossier de sortie", command=self.open_output_dir).pack(side="right", padx=2)

        body = ttk.Frame(tab)
        body.pack(fill="both", expand=True)
        f, self.event_tree = self._tree(body, [("id", "N°"), ("t", "Temps vidéo"), ("type", "Type"),
                                               ("track", "ID véhicule"), ("cls", "Catégorie"),
                                               ("v", "Vitesse"), ("lim", "Limite"), ("light", "Feu"),
                                               ("status", "Statut")],
                                        [50, 90, 170, 80, 90, 70, 60, 70, 90], 12)
        f.pack(side="left", fill="both", expand=True)
        self.event_tree.bind("<<TreeviewSelect>>", lambda e: self.show_capture())
        side = ttk.Frame(body, style="Panel.TFrame", padding=6, width=380)
        side.pack(side="right", fill="y", padx=(6, 0))
        side.pack_propagate(False)
        ttk.Label(side, text="Capture associée", style="Section.TLabel").pack(anchor="w")
        self.capture_label = tk.Label(side, bg="#222", fg="#ccc", text="Sélectionnez un événement")
        self.capture_label.pack(fill="both", expand=True, pady=4)
        row = ttk.Frame(side, style="Panel.TFrame")
        row.pack(fill="x")
        ttk.Button(row, text="Marquer confirmé", command=lambda: self.set_review("confirmé")).pack(side="left", padx=2)
        ttk.Button(row, text="Marquer rejeté", command=lambda: self.set_review("rejeté")).pack(side="left", padx=2)
        ttk.Button(row, text="À vérifier", command=lambda: self.set_review("à vérifier")).pack(side="left", padx=2)

    def _build_stats(self):
        tab = ttk.Frame(self.notebook, padding=6)
        self.notebook.add(tab, text="  Statistiques  ")
        top = ttk.Frame(tab, padding=(0, 4))
        top.pack(fill="x")
        ttk.Label(top, text="Analyse :").pack(side="left")
        self.stats_analysis = ttk.Combobox(top, state="readonly", width=60)
        self.stats_analysis.pack(side="left", padx=4)
        ttk.Label(top, text="Période (s) :").pack(side="left", padx=(10, 0))
        self.period_var = tk.IntVar(value=60)
        ttk.Spinbox(top, from_=5, to=3600, increment=5, textvariable=self.period_var, width=7).pack(side="left", padx=4)
        ttk.Button(top, text="Afficher", command=self.refresh_stats).pack(side="left", padx=6)
        ttk.Button(top, text="Exporter statistiques CSV", command=self.export_stats).pack(side="right")
        self.stats_text = tk.StringVar(value="")
        ttk.Label(tab, textvariable=self.stats_text, justify="left").pack(anchor="w", pady=4)
        self.chart_frame = ttk.Frame(tab, style="Panel.TFrame")
        self.chart_frame.pack(fill="both", expand=True)
        self._canvas = None

    # ------------------------------------------------------------ actions
    def choose_video(self):
        path = filedialog.askopenfilename(
            title="Choisir une vidéo", initialdir=PROJECT_ROOT / "videos",
            filetypes=[("Vidéos", "*.mp4 *.avi *.mov *.mkv"), ("Tous les fichiers", "*.*")])
        if path:
            self.video_var.set(path)
            self._preview(path)

    def choose_config(self):
        path = filedialog.askopenfilename(title="Choisir une configuration", initialdir=PROJECT_ROOT,
                                          filetypes=[("JSON", "*.json")])
        if path:
            self.config_var.set(path)
            self.refresh_history()

    def _preview(self, path):
        cap = cv2.VideoCapture(path)
        ok, frame = cap.read()
        cap.release()
        if ok:
            self._show_frame(frame)
            self.status_var.set(f"Aperçu : {Path(path).name}")
        else:
            messagebox.showerror("Vidéo illisible", f"Impossible de lire la vidéo :\n{path}")

    def _load_config(self):
        try:
            return load_config(self.config_var.get())
        except ConfigError as exc:
            messagebox.showerror("Erreur de configuration", str(exc))
            return None

    def start_analysis(self):
        video = self.video_var.get().strip()
        if not video or not Path(video).exists():
            messagebox.showerror("Vidéo manquante", "Sélectionnez une vidéo existante.")
            return
        cfg = self._load_config()
        if cfg is None:
            return
        try:
            session = self.controller.start(video, cfg)
        except Exception as exc:
            messagebox.showerror("Démarrage impossible", str(exc))
            return
        self._current_analysis = None
        self._show_kmh = speed_display_allowed(cfg)
        for tree in (self.alert_tree, self.class_tree, self.vehicle_tree):
            tree.delete(*tree.get_children())
        self._vehicle_rows = {}
        self.start_btn.state(["disabled"])
        self.stop_btn.state(["!disabled"])
        self.progress["value"] = 0
        is_manual = isinstance(session.traffic_light, ManualTrafficLight)
        if is_manual:
            self.manual_frame.pack(fill="x", pady=2, after=self.light_info)
        else:
            self.manual_frame.pack_forget()
        self.status_var.set("Analyse en cours… (chargement du modèle)")
        _logger().info("Analyse lancée : %s (config %s)", video, self.config_var.get())

    def stop_analysis(self):
        self.controller.stop()
        self.status_var.set("Arrêt demandé…")

    def set_manual_light(self, state):
        session = self.controller.session
        if session and isinstance(session.traffic_light, ManualTrafficLight):
            session.traffic_light.set_state(state)

    # ------------------------------------------------------------ boucle UI
    def _poll(self):
        latest = self.controller.take_latest()
        if latest is not None:
            frame, state = latest
            self._show_frame(frame)
            self._update_dashboard(state)
        for kind, payload in self.controller.drain():
            if kind == "events":
                for e in payload:
                    self.alert_tree.insert("", 0, values=(
                        fmt_time(e["timestamp"]), SHORT_LABELS.get(e["event_type"], e["event_type"]),
                        e["track_id"] if e["track_id"] is not None else "—",
                        e["vehicle_class"] or "—", fmt_speed(e["speed_kmh"], self._show_kmh)))
            elif kind == "done":
                self._finish(payload)
            elif kind == "error":
                self._finish(None)
                messagebox.showerror("Erreur d'analyse", payload)
        self._poll_job = self.after(self.POLL_MS, self._poll)

    def _finish(self, result):
        self.start_btn.state(["!disabled"])
        self.stop_btn.state(["disabled"])
        if result:
            status_fr = {"completed": "terminée", "stopped": "arrêtée", "error": "en erreur"}
            self.status_var.set(
                f"Analyse n°{result['analysis_id']} {status_fr.get(result['status'], result['status'])} : "
                f"{result['frames_processed']} images, {result['total']} véhicules comptés. "
                f"Résultats : {result['output_dir']}")
            _logger().info("Analyse terminée : %s", result)
        else:
            self.status_var.set("Analyse interrompue par une erreur.")
        # l'onglet Statistiques passe sur l'analyse qui vient de se terminer
        self.refresh_history(select_analysis_id=result["analysis_id"] if result else None)
        if result:
            self.refresh_stats()

    def _show_frame(self, frame, label=None):
        from PIL import Image, ImageTk
        label = label or self.video_label
        w = max(label.winfo_width(), 320)
        h = max(label.winfo_height(), 180)
        fh, fw = frame.shape[:2]
        scale = min(w / fw, h / fh)
        size = (max(1, int(fw * scale)), max(1, int(fh * scale)))
        rgb = cv2.cvtColor(cv2.resize(frame, size, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
        photo = ImageTk.PhotoImage(Image.fromarray(rgb))
        label.configure(image=photo, text="")
        if label is self.video_label:
            self._photo = photo
        else:
            self._capture_photo = photo

    def _update_dashboard(self, s):
        self._current_analysis = s["analysis_id"]
        self.kpi_total.set(str(s["total"]))
        self.kpi_active.set(str(s["active_tracks"]))
        light = s.get("light")
        if light:
            self.kpi_light.set(STATE_LABELS_FR[light["state"]])
            self.kpi_light_label.configure(foreground=LIGHT_HEX[light["state"]])
            extra = f"Source : {light['source']}"
            if light["source"] == "hsv":
                extra += f" (brut : {STATE_LABELS_FR[light['raw_state']]}, score {light['score']:.3f})"
            if s.get("undetermined_crossings"):
                extra += f" • franchissements feu inconnu : {s['undetermined_crossings']}"
            self.light_info.configure(text=extra)
        else:
            self.kpi_light.set("désactivé")
            self.kpi_light_label.configure(foreground="#8d8d8d")
            self.light_info.configure(text="Feu non configuré (traffic_light.mode = off)")
        level = s["congestion"]["level"]
        self.kpi_cong.set(level + (" ⚠" if s["congestion"]["congested"] else ""))
        self.kpi_cong_label.configure(foreground=CONGESTION_HEX.get(level, ACCENT))
        self.class_tree.delete(*self.class_tree.get_children())
        for cls, n in sorted(s["by_class"].items()):
            self.class_tree.insert("", "end", values=(cls, n))
        bd = s["by_direction"]
        self.direction_var.set(f"Sens : vers le bas {bd.get('down', 0)} • vers le haut {bd.get('up', 0)}")
        perf = f"Image {s['frame'] + 1}"
        if s.get("frame_count"):
            perf += f"/{s['frame_count']}"
        perf += f" • t = {s['time_s']:.1f} s"
        if s.get("processing_fps"):
            perf += f" • {s['processing_fps']:.1f} img/s"
        self.perf_var.set(perf)
        if s.get("progress") is not None:
            self.progress["value"] = s["progress"]
        self.status_var.set(f"Analyse n°{s['analysis_id']} en cours…")
        shown = s.get("show_kmh", self._show_kmh)
        self._show_kmh = shown
        self.alert_note.set(SPEEDING_UNVERIFIED_NOTE
                            if s["speed_available"] and not s["calibration_verified"] else "")
        if not s["speed_available"]:
            self.speed_note.set("Aucune calibration configurée : vitesses indisponibles (pas de km/h sans calibration).")
        elif not s["calibration_verified"] and not shown:
            self.speed_note.set("Calibration non validée : vitesses en km/h masquées (estimations non fiables, "
                                "conservées seulement dans tracks.csv, la base et les exports CSV).")
        elif not s["calibration_verified"]:
            self.speed_note.set("Calibration NON vérifiée : les vitesses sont des estimations non validées.")
        else:
            self.speed_note.set("Calibration déclarée vérifiée.")
        for v in s["vehicles"]:
            values = (v["track_id"], v["vehicle_class"], DIRECTION_FR.get(v["direction"], v["direction"]),
                      "oui" if v["counted"] else "non", fmt_speed(v["current_speed_kmh"], shown),
                      fmt_speed(v["max_speed_kmh"], shown), fmt_speed(v["median_speed_kmh"], shown),
                      v["n_speed_samples"], fmt_time(v["first_time_s"]), fmt_time(v["last_time_s"]))
            iid = self._vehicle_rows.get(v["track_id"])
            if iid and self.vehicle_tree.exists(iid):
                self.vehicle_tree.item(iid, values=values)
            else:
                self._vehicle_rows[v["track_id"]] = self.vehicle_tree.insert("", 0, values=values)

    # ------------------------------------------------------------ historique
    def _db(self):
        cfg = self._load_config()
        if cfg is None:
            return None
        return Database(resolve_path(cfg["output"]["db_path"]))

    def _selected_analysis(self):
        sel = self.analysis_tree.selection()
        return int(self.analysis_tree.item(sel[0], "values")[0]) if sel else None

    def refresh_history(self, select_analysis_id=None):
        """Recharge l'historique. Onglet Statistiques : ``select_analysis_id`` si
        fourni, sinon l'analyse déjà choisie si elle existe encore, sinon la plus
        récente. Le libellé est toujours reconstruit (le statut a pu changer)."""
        db = self._db()
        if db is None:
            return
        with db:
            analyses = db.list_analyses()
            classes = sorted({e["vehicle_class"] for e in db.list_events() if e["vehicle_class"]})
        selected = self._selected_analysis()
        self.analysis_tree.delete(*self.analysis_tree.get_children())
        for a in analyses:
            iid = self.analysis_tree.insert("", "end", values=(
                a["id"], (a["started_at"] or "").replace("T", " "), a["video_path"], a["status"],
                a["frames_processed"], a["total_count"], a["light_mode"], a["calibration_status"]))
            if a["id"] == selected:
                self.analysis_tree.selection_set(iid)
        self.filter_class["values"] = ["Toutes"] + classes
        labels = [f"{a['id']} — {Path(a['video_path']).name} ({a['status']})" for a in analyses]
        ids = [a["id"] for a in analyses]
        wanted = select_analysis_id if select_analysis_id is not None else self._stats_analysis_id()
        self.stats_analysis["values"] = labels
        if labels:
            self.stats_analysis.current(ids.index(wanted) if wanted in ids else 0)
        else:
            self.stats_analysis.set("")
        self.refresh_events()

    def _event_filters(self):
        type_label = self.filter_type.get()
        event_type = next((k for k, v in EVENT_LABELS_FR.items() if v == type_label), None)
        cls = self.filter_class.get()
        status = self.filter_status.get()
        return dict(analysis_id=self._selected_analysis(), event_type=event_type,
                    vehicle_class=None if cls in ("", "Toutes") else cls,
                    review_status=None if status in ("", "Tous") else status)

    def refresh_events(self):
        db = self._db()
        if db is None:
            return
        with db:
            events = db.list_events(**self._event_filters())
            shows_kmh = {a["id"]: analysis_shows_kmh(a) for a in db.list_analyses()}
        self._events = {str(e["id"]): e for e in events}
        self.event_tree.delete(*self.event_tree.get_children())
        for e in events:
            self.event_tree.insert("", "end", iid=str(e["id"]), values=(
                e["id"], fmt_time(e["video_time_s"]), EVENT_LABELS_FR.get(e["event_type"], e["event_type"]),
                e["track_id"] if e["track_id"] is not None else "—", e["vehicle_class"] or "—",
                fmt_speed(e["speed_kmh"], shows_kmh.get(e["analysis_id"], False)),
                fmt_speed(e["speed_limit_kmh"]),
                STATE_LABELS_FR.get(e["light_state"], "—") if e["light_state"] else "—",
                e["review_status"]))

    def show_capture(self):
        sel = self.event_tree.selection()
        if not sel:
            return
        e = self._events.get(sel[0])
        path = e and e.get("snapshot_path")
        path = resolve_path(path) if path else None      # chemins relatifs à la racine
        if path and path.exists():
            import numpy as np
            img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
            if img is not None:
                self._show_frame(img, self.capture_label)
                return
        self.capture_label.configure(image="", text="Pas de capture pour cet événement")

    def set_review(self, status):
        sel = self.event_tree.selection()
        if not sel:
            messagebox.showinfo("Historique", "Sélectionnez d'abord un événement.")
            return
        db = self._db()
        if db is None:
            return
        with db:
            for iid in sel:
                db.set_review_status(int(iid), status)
        self.refresh_events()

    def _ask_csv(self, default_name):
        return filedialog.asksaveasfilename(title="Exporter en CSV", defaultextension=".csv",
                                            initialdir=PROJECT_ROOT / "results", initialfile=default_name,
                                            filetypes=[("CSV", "*.csv")])

    def export_events(self):
        db = self._db()
        if db is None:
            return
        with db:
            events = db.list_events(**self._event_filters())
            calib = {a["id"]: a["calibration_status"] for a in db.list_analyses()}
        path = self._ask_csv("evenements.csv")
        if path:
            stats.export_events_csv(events, path, calibration_status=calib)
            messagebox.showinfo("Export CSV", f"{len(events)} événements exportés :\n{path}")

    def export_vehicles(self):
        analysis_id = self._selected_analysis()
        if analysis_id is None:
            messagebox.showinfo("Export CSV", "Sélectionnez une analyse dans la liste.")
            return
        db = self._db()
        if db is None:
            return
        with db:
            rows = [{**v, "analysis_id": analysis_id} for v in db.list_vehicles(analysis_id)]
            calib = (db.get_analysis(analysis_id) or {}).get("calibration_status")
        path = self._ask_csv(f"vehicules_analyse_{analysis_id}.csv")
        if path:
            stats.export_vehicles_csv(rows, path, calibration_status=calib)
            messagebox.showinfo("Export CSV", f"{len(rows)} véhicules exportés :\n{path}")

    def open_output_dir(self):
        analysis_id = self._selected_analysis()
        cfg = self._load_config()
        if cfg is None:
            return
        target = resolve_path(cfg["output"]["dir"])
        if analysis_id is not None and (target / f"analysis_{analysis_id:04d}").exists():
            target = target / f"analysis_{analysis_id:04d}"
        target.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(target)  # noqa: S606 (ouverture de l'explorateur Windows)
        else:
            subprocess.Popen(["xdg-open", str(target)])

    # ------------------------------------------------------------ statistiques
    def _stats_analysis_id(self):
        value = self.stats_analysis.get()
        return int(value.split(" ")[0]) if value else None

    def _stats_data(self):
        analysis_id = self._stats_analysis_id()
        if analysis_id is None:
            messagebox.showinfo("Statistiques", "Aucune analyse enregistrée.")
            return None
        db = self._db()
        if db is None:
            return None
        with db:
            vehicles = db.list_vehicles(analysis_id)
            events = db.list_events(analysis_id=analysis_id)
            analysis = db.get_analysis(analysis_id)
        try:
            period = max(1, int(self.period_var.get()))
        except (tk.TclError, ValueError):
            period = 60
        return analysis_id, analysis, vehicles, events, period

    def refresh_stats(self):
        data = self._stats_data()
        if data is None:
            return
        analysis_id, analysis, vehicles, events, period = data
        counted = [v for v in vehicles if v["counted"]]
        speed = stats.speed_summary(vehicles)
        txt = (f"Analyse n°{analysis_id} — {Path(analysis['video_path']).name} — statut {analysis['status']}\n"
               f"Véhicules suivis : {len(vehicles)} • comptés (ligne) : {len(counted)} • "
               f"événements : {len(events)} {stats.stats_by_type(events) if events else ''}\n")
        if speed["n_vehicles_with_speed"] and not analysis_shows_kmh(analysis):
            txt += ("Vitesses : masquées — calibration non validée "
                    f"(statut : {analysis['calibration_status']}). Estimations brutes dans les exports CSV.")
        elif speed["n_vehicles_with_speed"]:
            txt += (f"Vitesses médianes par véhicule ({speed['n_vehicles_with_speed']} véhicules) : "
                    f"moyenne {speed['mean_kmh']} km/h, médiane {speed['median_kmh']}, max {speed['max_kmh']}"
                    f" — calibration : {analysis['calibration_status']}")
        else:
            txt += "Vitesses : indisponibles (aucune calibration ou aucune mesure)."
        self.stats_text.set(txt)
        self._draw_charts(counted, events, vehicles, period)

    def _draw_charts(self, counted, events, vehicles, period):
        try:
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            from matplotlib.figure import Figure
        except ImportError:
            self.stats_text.set(self.stats_text.get() + "\n(matplotlib absent : graphiques indisponibles)")
            return
        if self._canvas:
            self._canvas.get_tk_widget().destroy()
        fig = Figure(figsize=(12, 4.6), dpi=90)
        ax1, ax2, ax3 = fig.add_subplot(131), fig.add_subplot(132), fig.add_subplot(133)
        by_class = stats.count_by(counted, "vehicle_class")
        ax1.bar(list(by_class), list(by_class.values()), color="#1d3557")
        ax1.set_title("Véhicules comptés par catégorie")
        by_type = stats.stats_by_type(events)
        labels = [EVENT_LABELS_FR.get(k, k).replace(" (potentiel)", "") for k in by_type]
        ax2.bar(labels, list(by_type.values()), color="#d62828")
        ax2.set_title("Événements par type")
        ax2.tick_params(axis="x", labelsize=8)
        traffic = stats.traffic_by_period(vehicles, period)
        if traffic:
            starts = list(traffic)
            classes = sorted({c for g in traffic.values() for c in g})
            bottom = [0] * len(starts)
            x = [stats.period_label(s, period) for s in starts]
            for cls in classes:
                vals = [traffic[s].get(cls, 0) for s in starts]
                ax3.bar(x, vals, bottom=bottom, label=cls)
                bottom = [b + v for b, v in zip(bottom, vals)]
            ax3.legend(fontsize=8)
            ax3.tick_params(axis="x", labelrotation=45, labelsize=7)
        ax3.set_title(f"Trafic par période de {period} s")
        for ax in (ax1, ax2, ax3):
            ax.grid(axis="y", alpha=0.3)
        fig.tight_layout()
        self._canvas = FigureCanvasTkAgg(fig, master=self.chart_frame)
        self._canvas.draw()
        self._canvas.get_tk_widget().pack(fill="both", expand=True)

    def export_stats(self):
        data = self._stats_data()
        if data is None:
            return
        analysis_id, analysis, vehicles, events, period = data
        path = self._ask_csv(f"statistiques_analyse_{analysis_id}.csv")
        if path:
            rows = stats.summary_rows(analysis_id, vehicles, events, period,
                                      calibration_status=analysis["calibration_status"])
            stats.export_stats_csv(rows, path)
            messagebox.showinfo("Export CSV", f"Statistiques exportées :\n{path}")

    # ------------------------------------------------------------ fermeture
    def destroy(self):
        # annule la boucle after() : évite « invalid command name ..._poll »
        job, self._poll_job = getattr(self, "_poll_job", None), None
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        super().destroy()

    def _on_close(self):
        if self.controller.is_running():
            if not messagebox.askyesno("Quitter", "Une analyse est en cours. L'arrêter et quitter ?"):
                return
            self.controller.stop()
            self.controller.join(timeout=10)
        self.destroy()


def launch(config_path=None, video_path=None):
    app = TrafficApp(config_path, video_path)
    if video_path:
        app.after(300, lambda: app._preview(str(video_path)))
    app.mainloop()


if __name__ == "__main__":
    launch()
