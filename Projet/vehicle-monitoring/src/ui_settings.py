"""Page « Paramètres » de l'interface (membre 4).

- Préférences d'affichage (``results/app_settings.json``) ;
- règles de la scène sélectionnée (limite, marge, lissage, ligne de comptage,
  calibration) : modifiées dans un formulaire, VALIDÉES par
  ``config.validate_config`` et enregistrées comme NOUVELLE scène dans
  ``configs/local/`` (les configurations de l'équipe ne sont jamais écrasées) ;
- calibration cliquée sur la première image de la vidéo (4 coins d'une zone
  rectangulaire au sol, puis la ligne de comptage).

Une calibration saisie ici reste « unverified » tant que les dimensions
n'ont pas été mesurées sur le terrain : les km/h sont alors des estimations.
"""
import copy
import json
import re
import tkinter as tk
from pathlib import Path
from tkinter import ttk

import cv2

from config import DEFAULT_CONFIG, PROJECT_ROOT, ConfigError, _deep_merge, validate_config

from . import app_settings, auth
from . import scenes as scenes_mod
from . import ui_theme as theme

CORNERS = ("haut-gauche", "haut-droit", "bas-droit", "bas-gauche")


def slugify(text):
    import unicodedata
    ascii_text = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_text).strip("_")
    return slug[:48] or "scene"


def parse_points(text):
    """« x,y; x,y; x,y; x,y » -> [[x, y], ...] (ConfigError si mal formé)."""
    pts = []
    for part in [p for p in re.split(r"[;\n]", text) if p.strip()]:
        try:
            x, y = (float(v) for v in part.replace(" ", "").split(","))
        except ValueError:
            raise ConfigError(f"Point de calibration illisible : « {part.strip()} » (format x,y).") from None
        pts.append([round(x, 1), round(y, 1)])
    if len(pts) != 4:
        raise ConfigError("La calibration demande exactement 4 points (haut-gauche, haut-droit, "
                          "bas-droit, bas-gauche).")
    return pts


def format_points(points):
    return "; ".join(f"{p[0]:g},{p[1]:g}" for p in points or [])


def apply_form(raw, form):
    """Applique les valeurs du formulaire (chaînes) à une configuration JSON
    brute ; retourne (config brute modifiée, config complète validée)."""
    out = copy.deepcopy(raw)
    speed = out.setdefault("speed", {})

    def number(key, label, allow_empty=False, integer=False):
        value = form[key].strip()
        if not value and allow_empty:
            return None
        try:
            n = float(value.replace(",", "."))
        except ValueError:
            raise ConfigError(f"{label} : nombre attendu (reçu « {value} »).") from None
        return int(n) if integer else n

    out["line_y"] = number("line_y", "Ligne de comptage (y)")
    speed["limit_kmh"] = number("limit_kmh", "Limite de vitesse", allow_empty=True)
    speed["margin_kmh"] = number("margin_kmh", "Marge")
    speed["min_consecutive"] = number("min_consecutive", "Mesures consécutives", integer=True)
    speed["smoothing_window"] = number("smoothing_window", "Fenêtre de lissage", integer=True)
    speed["demo_limit"] = bool(form["demo_limit"])
    speed["show_unverified_kmh"] = bool(form["show_unverified_kmh"])
    speed["calibration_status"] = form["calibration_status"]
    if form["points"].strip():
        out["calibration"] = {"image_points": parse_points(form["points"]),
                              "width_m": number("width_m", "Largeur de la zone (m)"),
                              "length_m": number("length_m", "Longueur de la zone (m)")}
    else:
        out["calibration"] = None
    full = validate_config(_deep_merge(DEFAULT_CONFIG, out))
    return out, full


class CalibrationDialog:
    """Fenêtre NON modale : clic des 4 coins puis de la ligne de comptage sur la
    première image de la vidéo. ``on_done(points, line_y)`` en coordonnées vidéo."""

    def __init__(self, app, video_path, points=None, line_y=None, on_done=None):
        cap = cv2.VideoCapture(str(video_path))
        ok, frame = cap.read()
        cap.release()
        if not ok:
            raise ValueError(f"Vidéo illisible : {video_path}")
        self.app, self.frame, self.on_done = app, frame, on_done
        self.points = [list(p) for p in (points or [])][:4] if points and len(points) == 4 else []
        self.line_y = line_y if self.points else None
        h, w = frame.shape[:2]
        sw, sh = app.winfo_screenwidth() * 0.8, app.winfo_screenheight() * 0.75
        self.scale = min(sw / w, sh / h, 1.5)
        self.win = tk.Toplevel(app)
        self.win.title("Calibration de la scène")
        self.win.configure(bg=theme.BG)
        self.help = tk.StringVar()
        tk.Label(self.win, textvariable=self.help, bg=theme.BG, fg=theme.TEXT, font=app.fonts.semibold,
                 anchor="w", justify="left").pack(fill="x", padx=12, pady=(10, 4))
        self.canvas = tk.Canvas(self.win, width=int(w * self.scale), height=int(h * self.scale),
                                bg=theme.VIDEO_BG, highlightthickness=0, cursor="crosshair")
        self.canvas.pack(padx=12)
        row = ttk.Frame(self.win, padding=(12, 8))
        row.pack(fill="x")
        ttk.Button(row, text="Recommencer", command=self.reset).pack(side="left")
        ttk.Button(row, text="Annuler", command=self.win.destroy).pack(side="right")
        self.ok_btn = ttk.Button(row, text="Utiliser cette calibration", style="Accent.TButton",
                                 command=self.accept)
        self.ok_btn.pack(side="right", padx=8)
        from PIL import Image, ImageTk
        rgb = cv2.cvtColor(cv2.resize(frame, (int(w * self.scale), int(h * self.scale))),
                           cv2.COLOR_BGR2RGB)
        self._photo = ImageTk.PhotoImage(Image.fromarray(rgb))
        self.canvas.create_image(0, 0, image=self._photo, anchor="nw")
        self.canvas.bind("<Button-1>", self.click)
        self.redraw()

    def reset(self):
        self.points, self.line_y = [], None
        self.redraw()

    def click(self, event):
        x, y = event.x / self.scale, event.y / self.scale
        if len(self.points) < 4:
            self.points.append([round(x, 1), round(y, 1)])
        else:
            self.line_y = int(round(y))
        self.redraw()

    def redraw(self):
        c, s = self.canvas, self.scale
        c.delete("overlay")
        pts = [(p[0] * s, p[1] * s) for p in self.points]
        for i, (x, y) in enumerate(pts):
            c.create_oval(x - 5, y - 5, x + 5, y + 5, outline=theme.ACCENT, width=2, tags="overlay")
            c.create_text(x + 8, y - 8, text=CORNERS[i], fill=theme.ACCENT, anchor="w", tags="overlay",
                          font=self.app.fonts.small)
        if len(pts) > 1:
            c.create_line(*[v for p in pts + ([pts[0]] if len(pts) == 4 else []) for v in p],
                          fill=theme.ACCENT, width=2, tags="overlay")
        if self.line_y is not None:
            y = self.line_y * s
            c.create_line(0, y, c.winfo_reqwidth(), y, fill=theme.ORANGE, width=2, dash=(6, 4),
                          tags="overlay")
            c.create_text(8, y - 10, text="ligne de comptage", fill=theme.ORANGE, anchor="w",
                          tags="overlay", font=self.app.fonts.small)
        if len(self.points) < 4:
            self.help.set(f"Cliquez le coin {CORNERS[len(self.points)]} d'une zone RECTANGULAIRE au sol "
                          "(ex. voie entre deux marquages) dont vous connaissez les dimensions.")
        elif self.line_y is None:
            self.help.set("Cliquez maintenant la hauteur de la ligne de comptage (ligne horizontale).")
        else:
            self.help.set("Calibration prête. Cliquez à nouveau pour déplacer la ligne de comptage, "
                          "ou « Recommencer ».")
        self.ok_btn.state(["!disabled"] if len(self.points) == 4 else ["disabled"])

    def accept(self):
        if len(self.points) == 4 and self.on_done:
            self.on_done(self.points, self.line_y)
        self.win.destroy()


class SettingsPage:
    DEFAULT_MODEL_LABEL = "Celui de la configuration (models/best.pt par défaut)"
    FIELDS = (("limit_kmh", "Limite de vitesse (km/h, vide = désactivée)"),
              ("margin_kmh", "Marge de tolérance (km/h)"),
              ("min_consecutive", "Mesures consécutives avant alerte"),
              ("smoothing_window", "Lissage des vitesses (médiane sur N mesures)"),
              ("line_y", "Ligne de comptage : y (pixels)"),
              ("width_m", "Zone calibrée : largeur réelle (m)"),
              ("length_m", "Zone calibrée : longueur réelle (m)"))

    def __init__(self, app):
        self.app = app
        self.frame = app._page("settings", "Paramètres",
                               "Préférences d'affichage et règles de la scène (limites, lissage, ligne de "
                               "comptage, calibration). Les modifications sont validées puis enregistrées "
                               "comme nouvelle scène locale : les configurations de l'équipe ne sont "
                               "jamais écrasées.")
        self.dialog = None
        self._raw = {}
        body = ttk.Frame(self.frame)
        body.pack(fill="both", expand=True)
        left = ttk.Frame(body, width=440)
        left.pack(side="left", fill="y", padx=(0, 10))
        left.pack_propagate(False)
        right = ttk.Frame(body)
        right.pack(side="left", fill="both", expand=True)

        disp = app._card(left, "Affichage")
        disp.outer.pack(fill="x", pady=5)
        self.show_est = tk.BooleanVar(value=app.settings["show_estimated_speeds"])
        ttk.Checkbutton(disp, text="Afficher les vitesses estimées (calibration non vérifiée)",
                        variable=self.show_est, command=self.save_display).pack(anchor="w")
        ttk.Label(disp, text="Les valeurs estimées sont toujours marquées « ~ … est. » sur la vidéo et "
                             "« * » dans les tableaux. Désactivé : la politique du fichier de "
                             "configuration s'applique (km/h souvent masqués).",
                  style="Muted.TLabel", wraplength=390, justify="left").pack(anchor="w", pady=(4, 8))
        ttk.Label(disp, text="Calques de l'aperçu vidéo (boîtes, étiquettes, zones) : cases à cocher sous "
                             "la vidéo, mémorisées automatiquement. La vidéo enregistrée garde toujours "
                             "toutes les annotations.",
                  style="Muted.TLabel", wraplength=390, justify="left").pack(anchor="w")

        model_card = app._card(left, "Modèle de détection")
        model_card.outer.pack(fill="x", pady=5)
        self._models = app_settings.available_models()
        self.model_choices = [self.DEFAULT_MODEL_LABEL] + [f"{rel} — {label}" for rel, label in self._models]
        self.model_combo = ttk.Combobox(model_card, state="readonly", width=52, values=self.model_choices)
        current = app.settings.get("detection_model", "")
        idx = next((i + 1 for i, (rel, _l) in enumerate(self._models) if rel == current), 0)
        self.model_combo.current(idx)
        self.model_combo.bind("<<ComboboxSelected>>", lambda _e: self.save_model())
        self.model_combo.pack(anchor="w")
        ttk.Label(model_card, text="best.pt (4 classes, modèle de l'équipe) reste le modèle par défaut ; "
                                   "un autre modèle du dossier models/ peut être choisi pour les "
                                   "prochaines analyses. Le modèle utilisé est enregistré dans "
                                   "l'historique de chaque analyse.",
                  style="Muted.TLabel", wraplength=390, justify="left").pack(anchor="w", pady=(4, 0))

        help_card = app._card(left, "Calibrer une nouvelle vidéo")
        help_card.outer.pack(fill="both", expand=True, pady=5)
        ttk.Label(help_card, style="Muted.TLabel", wraplength=390, justify="left", text=(
            "1. Importez la vidéo dans « Supervision vidéo ».\n"
            "2. Ici, « Calibrer sur la vidéo… » : cliquez les 4 coins d'une zone rectangulaire au sol "
            "(haut-gauche, haut-droit, bas-droit, bas-gauche), puis la ligne de comptage.\n"
            "3. Saisissez la largeur et la longueur RÉELLES de cette zone (marquages, plan, mesure).\n"
            "4. Validez, nommez la scène et enregistrez : elle apparaît dans la liste « Scène ».\n\n"
            "Statut « verified » uniquement si les dimensions ont été mesurées sur le terrain ; sinon "
            "les vitesses restent des estimations. Hors du quadrilatère, aucune vitesse n'est "
            "calculée (« hors zone de mesure »).")).pack(anchor="w")

        form = app._card(right, "Règles de la scène")
        form.outer.pack(fill="both", expand=True, pady=5)
        self.config_label = tk.StringVar(value="")
        ttk.Label(form, textvariable=self.config_label, style="Muted.TLabel", wraplength=760,
                  justify="left").pack(anchor="w", pady=(0, 8))
        grid = ttk.Frame(form, style="Panel.TFrame")
        grid.pack(fill="x")
        self.vars = {}
        for i, (key, label) in enumerate(self.FIELDS):
            ttk.Label(grid, text=label, style="Panel.TLabel").grid(row=i, column=0, sticky="w", pady=3)
            var = tk.StringVar()
            ttk.Entry(grid, textvariable=var, width=16).grid(row=i, column=1, sticky="w", padx=10)
            self.vars[key] = var
        r = len(self.FIELDS)
        ttk.Label(grid, text="Coins de la zone calibrée (pixels vidéo)", style="Panel.TLabel").grid(
            row=r, column=0, sticky="w", pady=3)
        self.points_var = tk.StringVar()
        ttk.Entry(grid, textvariable=self.points_var, width=60).grid(row=r, column=1, columnspan=2,
                                                                     sticky="we", padx=10)
        ttk.Label(grid, text="Statut de la calibration", style="Panel.TLabel").grid(
            row=r + 1, column=0, sticky="w", pady=3)
        self.status_combo = ttk.Combobox(grid, state="readonly", width=14,
                                         values=["unverified", "verified"])
        self.status_combo.grid(row=r + 1, column=1, sticky="w", padx=10)
        self.demo_var = tk.BooleanVar()
        ttk.Checkbutton(grid, text="Limite de DÉMONSTRATION (affichée « Limite DEMO »)",
                        variable=self.demo_var).grid(row=r + 2, column=0, columnspan=2, sticky="w", pady=3)
        self.show_unverified_var = tk.BooleanVar()
        ttk.Checkbutton(grid, text="Fichier : afficher les km/h non vérifiés (show_unverified_kmh)",
                        variable=self.show_unverified_var).grid(row=r + 3, column=0, columnspan=2,
                                                                sticky="w", pady=3)
        grid.columnconfigure(2, weight=1)

        actions = ttk.Frame(form, style="Panel.TFrame")
        actions.pack(fill="x", pady=(12, 4))
        app._button(actions, "Calibrer sur la vidéo…", self.open_calibration, "video").pack(side="left")
        app._button(actions, "Valider", self.validate, "refresh").pack(side="left", padx=8)
        app._button(actions, "Recharger", self.load_current, "refresh", style="Ghost.TButton").pack(
            side="left")
        save = ttk.Frame(form, style="Panel.TFrame")
        save.pack(fill="x", pady=(8, 0))
        ttk.Label(save, text="Nom de la nouvelle scène", style="Panel.TLabel").pack(side="left")
        self.name_var = tk.StringVar()
        ttk.Entry(save, textvariable=self.name_var, width=34).pack(side="left", padx=10)
        app._button(save, "Enregistrer comme scène", self.save_scene, "export",
                    style="Accent.TButton").pack(side="left")
        self.message = tk.StringVar(value="")
        self.message_label = ttk.Label(form, textvariable=self.message, style="Panel.TLabel",
                                       wraplength=760, justify="left")
        self.message_label.pack(anchor="w", pady=(10, 0))
        self.load_current()

    # ---------------------------------------------------------------- données
    def on_selection_changed(self):
        self.load_current()

    def load_current(self):
        path = self.app.config_var.get().strip()
        try:
            with open(path, encoding="utf-8") as f:
                self._raw = json.load(f)
        except (OSError, ValueError) as exc:
            self._raw = {}
            self.config_label.set(f"Configuration illisible ({path}) : {exc}")
            return
        full = _deep_merge(DEFAULT_CONFIG, self._raw)
        speed, calib = full["speed"], full.get("calibration")
        video = self.app.video_var.get().strip()
        self.config_label.set(f"Configuration : {Path(path).name}   •   vidéo : "
                              f"{Path(video).name if video else '(aucune)'}")
        values = {"limit_kmh": "" if speed["limit_kmh"] is None else f"{speed['limit_kmh']:g}",
                  "margin_kmh": f"{speed['margin_kmh']:g}",
                  "min_consecutive": str(speed["min_consecutive"]),
                  "smoothing_window": str(speed.get("smoothing_window", 5)),
                  "line_y": f"{full['line_y']:g}",
                  "width_m": f"{calib['width_m']:g}" if calib else "",
                  "length_m": f"{calib['length_m']:g}" if calib else ""}
        for key, var in self.vars.items():
            var.set(values[key])
        self.points_var.set(format_points(calib["image_points"]) if calib else "")
        self.status_combo.set(speed["calibration_status"])
        self.demo_var.set(bool(speed.get("demo_limit")))
        self.show_unverified_var.set(bool(speed.get("show_unverified_kmh")))
        if not self.name_var.get() and video:
            self.name_var.set(Path(video).stem.replace("_", " "))
        self._say("", None)

    def form(self):
        return {**{k: v.get() for k, v in self.vars.items()}, "points": self.points_var.get(),
                "calibration_status": self.status_combo.get() or "unverified",
                "demo_limit": self.demo_var.get(), "show_unverified_kmh": self.show_unverified_var.get()}

    def _say(self, text, ok):
        self.message.set(text)
        color = theme.TEXT if ok is None else (theme.GREEN if ok else theme.RED)
        self.message_label.configure(foreground=color)

    def validate(self):
        try:
            _raw, full = apply_form(self._raw, self.form())
        except ConfigError as exc:
            self._say(f"Configuration refusée : {exc}", False)
            return None
        calib = full.get("calibration")
        note = ("vitesses CALIBRÉES (statut verified : dimensions mesurées sur le terrain)"
                if calib and full["speed"]["calibration_status"] == "verified"
                else "vitesses ESTIMÉES (calibration non vérifiée)" if calib
                else "pas de calibration : aucune vitesse en km/h")
        self._say(f"Configuration valide — {note}.", True)
        return _raw

    def save_display(self):
        if not self.app.require(auth.SETTINGS_EDIT):
            self.show_est.set(self.app.settings["show_estimated_speeds"])
            return
        self.app.settings["show_estimated_speeds"] = bool(self.show_est.get())
        app_settings.save(self.app.settings)
        self.app.status_var.set("Préférence d'affichage enregistrée (appliquée à la prochaine analyse).")

    def save_model(self):
        if not self.app.require(auth.SETTINGS_EDIT):
            return
        idx = self.model_combo.current()
        chosen = self._models[idx - 1][0] if idx > 0 else ""
        self.app.settings["detection_model"] = chosen
        app_settings.save(self.app.settings)
        self.app.status_var.set(f"Modèle de détection : {chosen or 'celui de la configuration'} "
                                "(appliqué à la prochaine analyse).")

    def save_scene(self):
        if not self.app.require(auth.SETTINGS_EDIT):
            return None
        raw = self.validate()
        if raw is None:
            return None
        name = self.name_var.get().strip()
        video = self.app.video_var.get().strip()
        if not name:
            self._say("Donnez un nom à la scène.", False)
            return None
        if not video or not Path(video).is_file():
            self._say("Choisissez d'abord une vidéo existante (page « Supervision vidéo »).", False)
            return None
        slug = "local_" + slugify(name)
        raw = dict(raw)
        raw["_commentaire"] = (f"Scene creee depuis l'interface pour {Path(video).name}. "
                               f"Calibration : statut {raw.get('speed', {}).get('calibration_status')}.")
        scenes_mod.LOCAL_DIR.mkdir(parents=True, exist_ok=True)
        cfg_path = scenes_mod.LOCAL_DIR / f"{slug}.json"
        cfg_path.write_text(json.dumps(raw, indent=2, ensure_ascii=False), encoding="utf-8")
        status = raw.get("speed", {}).get("calibration_status", "unverified")
        scenes_mod.register_local_scene(
            slug, name, video, cfg_path,
            usage=f"Scène locale (Paramètres) — calibration {status}.")
        self.app.reload_scenes(select_id=slug)
        try:
            shown = cfg_path.relative_to(PROJECT_ROOT)
        except ValueError:
            shown = cfg_path
        self._say(f"Scène « {name} » enregistrée : {shown} "
                  "(sélectionnée dans « Supervision vidéo »).", True)
        return cfg_path

    # ---------------------------------------------------------------- calibration
    def open_calibration(self):
        if not self.app.require(auth.SETTINGS_EDIT):
            return
        video = self.app.video_var.get().strip()
        if not video or not Path(video).is_file():
            self._say("Choisissez d'abord une vidéo existante (page « Supervision vidéo »).", False)
            return
        try:
            points = parse_points(self.points_var.get()) if self.points_var.get().strip() else None
        except ConfigError:
            points = None
        try:
            line_y = float(self.vars["line_y"].get())
        except ValueError:
            line_y = None
        try:
            self.dialog = CalibrationDialog(self.app, video, points, line_y, self._calibrated)
        except ValueError as exc:
            self._say(str(exc), False)

    def _calibrated(self, points, line_y):
        self.points_var.set(format_points(points))
        if line_y is not None:
            self.vars["line_y"].set(str(line_y))
        self.status_combo.set("unverified")
        self._say("Points enregistrés dans le formulaire. Saisissez les dimensions réelles de la zone, "
                  "puis « Valider » et « Enregistrer comme scène ».", None)

    def cancel(self):
        if self.dialog is not None:
            try:
                self.dialog.win.destroy()
            except tk.TclError:
                pass
            self.dialog = None
