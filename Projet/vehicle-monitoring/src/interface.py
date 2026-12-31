"""Interface graphique Tkinter (membre 4, F01/F10/F11/F13).

Application à navigation latérale (thème sombre, ``src/ui_theme.py``) :
Tableau de bord, Supervision vidéo, Infractions et événements, Historique,
Assistant RAG, Explicabilité, Paramètres.

Architecture :
- ``AnalysisController`` (sans widget, testable) lance ``AnalysisSession.run``
  dans un thread secondaire et récupère ses résultats par une file de messages
  et un emplacement « dernière image » protégé par un verrou ;
- ``TrafficApp`` (Tk) interroge le contrôleur toutes les 40 ms avec ``after`` :
  SEUL le thread principal touche aux widgets.

Lancement : ``python -m src.main`` (ou ``python -m src.interface``).
"""
import gc
import json
import logging
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import cv2

from .main import (PROJECT_ROOT, SPEED_ALERTS_INDICATIVE, SPEED_ALERTS_OFF, SPEED_MODE_MASKED,
                   SPEED_MODE_UNVERIFIED, SPEED_MODE_VERIFIED, AnalysisError, AnalysisSession,
                   speed_display_mode)
from config import ConfigError, load_config, resolve_path

from . import app_settings, auth
from . import statistics as stats
from . import ui_theme as theme
from .database import Database
from .scenes import (NATURE_CALIBRATED, NATURE_CONTROLLED, NATURE_DETECTION,  # noqa: F401
                     NATURE_ESTIMATE, NATURE_SIMULATION, event_nature)
from .scenes import (SceneCatalogError, config_warning, describe_selection, draw_preview_overlay,
                     load_scenes, same_path, scenes_for_video)
from .traffic_light import STATE_LABELS_FR, ManualTrafficLight
from .ui_player import VideoPlayer
from .violations import (CONGESTION, EVENT_LABELS_FR, RED_LIGHT, SPEEDING, SPEEDING_INDICATIVE,
                         WRONG_WAY)

LOG_PATH = PROJECT_ROOT / "results" / "logs" / "app.log"
DISCLAIMER = ("Les alertes sont des événements POTENTIELS à vérifier par un humain ; "
              "elles ne constituent pas des constats officiels.")
LIGHT_HEX = theme.LIGHT_HEX
CONGESTION_HEX = theme.CONGESTION_HEX
DIRECTION_FR = {"down": "vers le bas", "up": "vers le haut", "left": "vers la gauche",
                "right": "vers la droite", None: "—"}
BG, PANEL, ACCENT, TEXT = theme.BG, theme.PANEL, theme.ACCENT, theme.TEXT
SHORT_LABELS = {"red_light": "Feu rouge", "speeding": "Excès de vitesse",
                "speeding_indicative": "Vitesse indicative", "congestion": "Congestion",
                "wrong_way": "Contresens"}
# couleurs des lignes d'alerte (même code que la vidéo annotée)
EVENT_ROW_COLORS = {WRONG_WAY: "#f87171", SPEEDING: "#e879f9", SPEEDING_INDICATIVE: "#fbbf24",
                    RED_LIGHT: "#fb7185"}
WRONG_WAY_BANNER_BG, SPEEDING_BANNER_BG, INDICATIVE_BANNER_BG = "#b91c1c", "#a21caf", "#b45309"
VIDEO_FILETYPES = [("Vidéos", "*.mp4 *.webm *.avi *.mov *.mkv"), ("Tous les fichiers", "*.*")]
MANUAL_SCENE = "— sélection manuelle —"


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
SPEEDING_INDICATIVE_NOTE = ("« Vitesse indicative » : dépassement estimé avec une calibration NON "
                            "vérifiée. Ce ne sont PAS des excès de vitesse constatés.")
SPEED_ALERTS_OFF_NOTE = ("Alertes de vitesse désactivées (calibration non vérifiée, "
                         "speed.unverified_alerts = \"off\") ; estimations conservées dans les exports.")


def speed_alert_note(state):
    """Avertissement du panneau des alertes selon la politique des alertes de vitesse."""
    mode = state.get("speed_alert_mode")
    if mode == SPEED_ALERTS_INDICATIVE:
        return SPEEDING_INDICATIVE_NOTE
    if mode == SPEED_ALERTS_OFF:
        return SPEED_ALERTS_OFF_NOTE
    if mode is None and state.get("speed_available") and not state.get("calibration_verified"):
        return SPEEDING_UNVERIFIED_NOTE     # état sans politique (compatibilité)
    return ""


def event_details(event):
    """Détails d'un événement (dict en mémoire ou ligne SQLite avec details_json)."""
    d = event.get("details")
    if isinstance(d, dict):
        return d
    try:
        return json.loads(event.get("details_json") or "{}")
    except (TypeError, ValueError):
        return {}


def event_detail_text(event, mode=SPEED_MODE_VERIFIED):
    """Résumé lisible : vitesse/seuil, sens observé/autorisé... Les km/h suivent
    le mode d'affichage (masqués si la calibration n'est pas validée)."""
    d, etype = event_details(event), event.get("event_type")
    if etype == WRONG_WAY:
        return (f"observé {DIRECTION_FR.get(d.get('observed_direction'), d.get('observed_direction'))}"
                f" / autorisé {DIRECTION_FR.get(d.get('expected_direction'), d.get('expected_direction'))}"
                f" ({d.get('lane', '?')})")
    if etype in (SPEEDING, SPEEDING_INDICATIVE):
        limit, margin = event.get("speed_limit_kmh"), d.get("margin_kmh") or 0
        if mode == SPEED_MODE_MASKED:
            text = "km/h masqués (calibration non validée)"
        else:
            threshold = None if limit is None else limit + margin
            text = (f"{fmt_speed_mode(event.get('speed_kmh'), mode)} > seuil "
                    f"{fmt_speed_mode(threshold, mode)} km/h")
            if limit is not None:
                text += (f" (limite{' DEMO' if d.get('demo_limit') else ''} {limit:g}"
                         f" + marge {margin:g})")
        if d.get("smoothing_window", 1) > 1:
            text += f" (médiane {d['smoothing_window']})"
        return text
    if etype == RED_LIGHT:
        return f"sens {DIRECTION_FR.get(d.get('direction'), d.get('direction') or '—')}"
    if "duration_s" in d:
        return f"durée {d['duration_s']} s"
    return ""


LIGHT_SOURCE_SHORT = {"hsv": "couleur mesurée dans la vidéo (HSV, expérimental)",
                      "simulé": "feu SIMULÉ (cycle programmé)",
                      "manuel": "état saisi par l'opérateur"}


def event_vehicle_card(event, mode=SPEED_MODE_VERIFIED, nature=None):
    """Fiche du véhicule d'une alerte (page Infractions) : identité, moment, sens,
    vitesse, feu et sa source, revue, capture. Les km/h suivent le mode d'affichage
    (masqués si la calibration n'est pas validée). 30/12/2026."""
    d, etype = event_details(event), event.get("event_type")
    lines = [f"{EVENT_LABELS_FR.get(etype, etype).upper()} — analyse n°{event.get('analysis_id')}"]
    tid = event.get("track_id")
    lines.append(f"Véhicule : ID {tid if tid is not None else '—'} • catégorie "
                 f"{event.get('vehicle_class') or '—'}")
    moment = f"Moment : {fmt_time(event.get('video_time_s'))} de vidéo"
    if event.get("frame_index") is not None:
        moment += f" (image {event['frame_index']}"
        moment += f", confirmé image {d['confirmed_frame']})" if d.get("confirmed_frame") else ")"
    lines.append(moment)
    direction = d.get("direction") or d.get("observed_direction")
    if direction:
        lines.append(f"Sens : {DIRECTION_FR.get(direction, direction)}")
    if event.get("speed_kmh") is not None:
        lines.append(f"Vitesse : {fmt_speed_mode(event['speed_kmh'], mode)}"
                     + ("" if mode == SPEED_MODE_MASKED else " km/h"))
    if etype == RED_LIGHT or event.get("light_state"):
        light = f"Feu : {STATE_LABELS_FR.get(event.get('light_state'), event.get('light_state') or '—')}"
        if d.get("red_duration_s") is not None:
            light += f" depuis {d['red_duration_s']:g} s"
        if d.get("light_source"):
            light += f" • source : {LIGHT_SOURCE_SHORT.get(d['light_source'], d['light_source'])}"
        lines.append(light)
    detail = event_detail_text(event, mode)
    if detail and etype not in (RED_LIGHT,):
        lines.append(f"Détail : {detail}")
    status = f"Revue : {event.get('review_status') or '—'}"
    if nature:
        status += f" • nature : {nature}"
    lines.append(status)
    if event.get("snapshot_path"):
        lines.append(f"Capture : {event['snapshot_path']}")
    return "\n".join(lines)


def fmt_speed(value, shown=True, verified=True):
    """km/h formatés : ``shown=False`` -> « masquée » ; affichée mais non
    vérifiée (``verified=False``) -> valeur suivie de « * » (estimation non validée)."""
    if value is None:
        return "—"
    if not shown:
        return SPEED_MASKED
    return f"{value:.1f}" if verified else f"{value:.1f}*"


def fmt_speed_mode(value, mode):
    """``fmt_speed`` selon un mode d'affichage (masked / unverified / verified)."""
    return fmt_speed(value, mode != SPEED_MODE_MASKED, mode == SPEED_MODE_VERIFIED)


# En-têtes du tableau des véhicules : « Vitesse affichée (lissée) » = valeur de
# SpeedDisplay, identique à l'étiquette vidéo ; « Max (brute) » / « Médiane (brute) »
# = agrégats des vitesses BRUTES du membre 3, identiques à l'historique et au CSV.


SPEED_UNAVAILABLE_REASONS = {
    "calcul": "indisponible : calcul en cours (moins de 0,5 s de suivi dans la zone)",
    "hors_zone": "indisponible : hors de la zone de mesure",
    "instable": "indisponible : mesure instable (valeur > 250 km/h rejetée)",
}


def vehicle_speed_status(v, speed_available, calibration_verified, mode):
    """Statut de la vitesse d'un véhicule suivi, affiché dans le tableau de la
    supervision : « calibrée », « estimée », « dernière mesure (…) » ou
    « indisponible : raison ». Aucune valeur n'est déduite ici : on ne fait que
    nommer l'état calculé par ``SpeedDisplay`` (src/main.py)."""
    if not speed_available:
        return "indisponible : scène non calibrée (distance réelle inconnue)"
    basis = "calibrée" if calibration_verified else "estimée"
    state = v.get("speed_state")
    if state in ("mesure", "derniere"):
        if mode == SPEED_MODE_MASKED:
            return "masquée (estimation non validée)"
        return basis if state == "mesure" else f"dernière mesure ({basis}, hors zone)"
    return SPEED_UNAVAILABLE_REASONS.get(state, "indisponible")


def speed_limit_text(info):
    """Ligne « Limite » de la supervision, COURTE (le tableau des véhicules doit
    rester visible) : valeur, marge, nature, source, et ce que vaut un
    dépassement (estimé ou vérifié). Vide si aucune limite."""
    if not info:
        return ""
    head = "Limite DÉMONSTRATION" if info.get("demo") else "Limite"
    text = f"{head} {info['limit_kmh']:g} km/h (+{info.get('margin_kmh', 0):g})"
    if info.get("calibrated") is False:
        return text + " : non applicable, scène non calibrée (aucune alerte de vitesse)."
    text += f" • source : {info['source']}" if info.get("source") else " • source : non renseignée"
    text += (" • dépassement VÉRIFIÉ" if info.get("calibration_verified")
             else " • dépassement ESTIMÉ (indicatif)")
    return text


def analysis_speed_mode(analysis):
    """Mode d'affichage des km/h d'une analyse enregistrée (historique, statistiques)."""
    try:
        cfg = json.loads(analysis.get("config_json") or "null")
    except ValueError:
        cfg = None
    if cfg:
        return speed_display_mode(cfg)
    return SPEED_MODE_VERIFIED if analysis.get("calibration_status") == "verified" else SPEED_MODE_MASKED


def analysis_shows_kmh(analysis):
    """True si les km/h d'une analyse enregistrée peuvent être affichés."""
    return analysis_speed_mode(analysis) != SPEED_MODE_MASKED


NATURE_CHOICES = ("Toutes", NATURE_DETECTION, NATURE_CALIBRATED, NATURE_ESTIMATE,
                  NATURE_SIMULATION, NATURE_CONTROLLED)


def analysis_quality(analysis):
    """Diagnostic ``quality.json`` d'une analyse (dict vide s'il n'existe pas)."""
    tracks = (analysis or {}).get("tracks_csv")
    if not tracks:
        return {}
    try:
        return json.loads((resolve_path(tracks).parent / "quality.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def fmt_time(t):
    if t is None:
        return "—"
    t = float(t)
    return f"{int(t // 60):02d}:{t % 60:05.2f}"


MODEL_CLASSES_NOTE = ("Classes du modèle de l'équipe (best.pt) : bus, car, motorbike, truck. "
                      "Pas de classe vélo : un vélo est compté « motorbike ».")


def model_classes_note(model_path):
    """Note des classes pour le modèle utilisé (fichier <modèle>.json voisin s'il existe)."""
    if not model_path or Path(model_path).name == "best.pt":
        return MODEL_CLASSES_NOTE
    info = app_settings.model_info(resolve_path(model_path))
    return info.get("classes_note") or f"Modèle utilisé : {Path(model_path).name} (classes lues dans le modèle)."
TWO_WHEELER_FR = {"velo probable": "vélo probable", "moto confirmee": "moto confirmée",
                  "non confirme": "non confirmé"}
SPEED_NOTE_IDLE = "Les vitesses s'affichent pendant l'analyse si une calibration est configurée."


def release_tk_garbage():
    """Libère DANS LE THREAD PRINCIPAL les objets Tk devenus inutiles.

    Les graphiques matplotlib remplacés (et d'autres objets Tk pris dans des
    cycles de références) ne sont détruits que par le ramasse-miettes. S'il se
    déclenche dans le thread d'analyse pendant que le thread principal n'est
    pas dans mainloop() (boîte de dialogue modale, attente de fin d'analyse à
    la fermeture), Tkinter lève « RuntimeError: main thread is not in main
    loop » dans Image.__del__ (reproduit, voir tests/test_tk_thread_gc.py).
    """
    gc.collect()


class AnalysisController:
    """Pilote une analyse dans un thread secondaire, sans aucun widget."""

    def __init__(self, session_factory=AnalysisSession):
        self.session_factory = session_factory
        self.messages = queue.Queue()
        self.stop_event = threading.Event()
        self.pause_event = threading.Event()        # posé = analyse en pause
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
        self.pause_event.clear()
        self._latest = None
        self.session = self.session_factory(video_path, cfg, **session_kwargs)
        self.thread = threading.Thread(target=self._worker, name="analyse", daemon=True)
        self.thread.start()
        return self.session

    def stop(self):
        self.stop_event.set()
        self.pause_event.clear()

    def pause(self):
        if self.is_running():
            self.pause_event.set()

    def resume(self):
        self.pause_event.clear()

    @property
    def paused(self):
        return self.pause_event.is_set() and self.is_running()

    def join(self, timeout=None):
        if self.thread:
            self.thread.join(timeout)

    def _on_frame(self, frame, state):
        # Appelé dans le thread d'analyse : aucune opération Tk ici.
        with self._lock:
            self._latest = (frame, state)
        if state.get("new_events"):
            self.messages.put(("events", state["new_events"]))
        # pause : le thread d'analyse attend ici (l'arrêt reste immédiat)
        while self.pause_event.is_set() and not self.stop_event.is_set():
            time.sleep(0.05)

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


PAGES = (("dashboard", "Tableau de bord", "dashboard"),
         ("supervision", "Supervision vidéo", "video"),
         ("events", "Infractions et événements", "events"),
         ("history", "Historique", "history"),
         ("assistant", "Assistant RAG", "assistant"),
         ("explain", "Explicabilité", "explain"),
         ("settings", "Paramètres", "settings"),
         ("indexing", "Indexation RAG", "library"),
         ("users", "Utilisateurs", "users"))
# Permission nécessaire pour ouvrir chaque page (src/auth.py).
PAGE_PERMISSIONS = {"dashboard": auth.RESULTS_VIEW, "supervision": auth.ANALYSIS_RUN,
                    "events": auth.ALERTS_VIEW, "history": auth.HISTORY_VIEW,
                    "assistant": auth.RAG_ASK, "explain": auth.EXPLAIN_VIEW,
                    "settings": auth.SETTINGS_EDIT, "indexing": auth.RAG_REBUILD,
                    "users": auth.USERS_MANAGE}
ANALYSIS_STATUS_FR = {"completed": "terminée", "stopped": "arrêtée", "error": "en erreur",
                      "running": "en cours"}
ALL_ANALYSES = "Toutes les analyses"


def analysis_status_fr(analysis):
    """Statut lisible. Une analyse close au démarrage parce que son processus
    avait disparu (voir Database.close_orphan_analyses) est dite « interrompue »."""
    status = analysis.get("status")
    if status == "error" and str(analysis.get("error_message") or "").startswith("Analyse interrompue"):
        return "interrompue"
    return ANALYSIS_STATUS_FR.get(status, status)


class TrafficApp(tk.Tk):
    POLL_MS = 40

    def __init__(self, config_path=None, video_path=None, session=None, auth_service=None):
        """``session`` / ``auth_service`` : session ouverte par la page de connexion
        (``launch``). Sans eux (tests, scripts), l'application fonctionne sans
        authentification, avec tous les droits : la protection par mot de passe
        concerne l'application lancée normalement (``python -m src.main``)."""
        _enable_windows_dpi_awareness()
        super().__init__()
        if (session is None) != (auth_service is None):
            raise ValueError("session et auth_service vont ensemble")
        self.session, self.auth = session, auth_service
        self.logout_requested = False
        self.title("Surveillance intelligente du trafic routier")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{min(1600, int(sw * 0.95))}x{min(980, int(sh * 0.9))}+10+10")
        self.minsize(min(1180, sw - 40), min(720, sh - 80))
        if sys.platform == "win32":
            self.state("zoomed")
        self.fonts = theme.apply_theme(self)
        self.settings = app_settings.load()
        self.controller = AnalysisController()
        self.config_var = tk.StringVar(value=str(config_path or PROJECT_ROOT / "config.json"))
        self.video_var = tk.StringVar(value=str(video_path or ""))
        self.scene_var = tk.StringVar(value=MANUAL_SCENE)
        self.selection_var = tk.StringVar(value="")
        self.scene_usage_var = tk.StringVar(value="")
        # fiche de la vidéo choisie : catégorie, résolution, img/s, durée, calibration
        self.scene_info_var = tk.StringVar(value="")
        try:
            self.scenes = load_scenes()
            self._scene_error = None
        except SceneCatalogError as exc:
            self.scenes, self._scene_error = [], str(exc)
        self.status_var = tk.StringVar(value="Prêt. Choisissez une scène ou une vidéo dans "
                                             "« Supervision vidéo » puis lancez l'analyse.")
        self._photo = None
        self._capture_photo = None
        self._current_analysis = None
        self._speed_mode = SPEED_MODE_MASKED
        self._event_modes = {}
        self._mode = "idle"                     # idle / analysis / replay
        self._fullscreen = False
        self._events = {}
        self._analyses = {}
        self.player = VideoPlayer(self, self._show_frame, self._on_player_update)
        self._build()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Escape>", lambda e: self.toggle_fullscreen(False))
        self.bind("<F11>", lambda e: self.toggle_fullscreen())
        self.video_var.trace_add("write", lambda *_: self._update_selection_info())
        self.config_var.trace_add("write", lambda *_: self._update_selection_info())
        self._update_selection_info()
        self._poll_job = self.after(self.POLL_MS, self._poll)
        self._session_job = None
        if self.auth is not None:
            # activité clavier / souris : repousse l'expiration de la session
            self.bind_all("<KeyPress>", lambda e: self.auth.touch(self.session), add="+")
            self.bind_all("<ButtonPress>", lambda e: self.auth.touch(self.session), add="+")
            self._session_job = self.after(self.SESSION_CHECK_MS, self._check_session)
        self.refresh_history()
        self.refresh_stats(interactive=False)
        theme.enable_dark_title_bar(self)

    # ------------------------------------------------------------ authentification
    SESSION_CHECK_MS = 30_000

    def allowed(self, permission):
        """Affichage : la session a-t-elle cette permission ? (sans message)"""
        return self.session is None or self.session.can(permission)

    def require(self, permission):
        """Contrôle d'accès avant une action : True si autorisée ; sinon message
        « Accès refusé » (ou session expirée -> retour à la connexion) et False.
        Vérifié auprès d'AuthService (compte relu en base), pas seulement à l'affichage."""
        if self.auth is None:
            return True
        try:
            self.auth.require(self.session, permission)
        except auth.PermissionDenied as exc:
            _logger().warning("Accès refusé : %s -> %s", self.session.username, permission)
            messagebox.showerror("Accès refusé", str(exc))
            return False
        except auth.SessionExpired as exc:
            self.session_lost(str(exc))
            return False
        return True

    def _check_session(self):
        """Expiration par inactivité (jamais pendant une analyse en cours)."""
        self._session_job = None
        if self.auth is None or self.logout_requested:
            return
        if not self.controller.is_running():
            try:
                self.auth.validate(self.session)
            except auth.SessionExpired as exc:
                self.session_lost(str(exc))
                return
        else:
            self.auth.touch(self.session)
        self._session_job = self.after(self.SESSION_CHECK_MS, self._check_session)

    def session_lost(self, reason):
        """Session expirée ou compte désactivé : retour à la page de connexion."""
        if self.logout_requested:
            return
        _logger().info("Session fermée : %s", reason)
        self.logout_requested = True
        self.auth.logout(self.session, "session perdue")
        messagebox.showwarning("Session fermée", reason)
        self._on_close(force=True)

    def logout(self):
        """Bouton « Se déconnecter » : ferme la session et revient à la connexion."""
        if self.auth is None:
            return
        if self.controller.is_running():
            release_tk_garbage()
            if not messagebox.askyesno("Se déconnecter",
                                       "Une analyse est en cours. L'arrêter et se déconnecter ?"):
                return
        self.logout_requested = True
        self.auth.logout(self.session)
        _logger().info("Déconnexion : %s", self.session.username)
        self._on_close(force=True)

    # ------------------------------------------------------------ helpers
    def _tree(self, parent, columns, widths, height=8, hscroll=False):
        frame = ttk.Frame(parent, style="Panel.TFrame")
        tree = ttk.Treeview(frame, columns=[c for c, _ in columns], show="headings", height=height)
        for (cid, title), w in zip(columns, widths):
            tree.heading(cid, text=title)
            tree.column(cid, width=w, minwidth=40, anchor="center", stretch=not hscroll)
        sb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        if hscroll:
            hsb = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
            tree.configure(xscrollcommand=hsb.set)
            hsb.pack(side="bottom", fill="x")
        sb.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        tree.tag_configure("odd", background=theme.PANEL)
        tree.tag_configure("even", background="#0f1a2b")
        return frame, tree

    def _card(self, parent, title=None, padding=14):
        """Carte : cadre fin + fond de panneau ; retourne le contenu (ttk.Frame)."""
        outer = tk.Frame(parent, bg=theme.PANEL, highlightthickness=1,
                         highlightbackground=theme.BORDER, highlightcolor=theme.BORDER)
        inner = ttk.Frame(outer, style="Panel.TFrame", padding=padding)
        inner.pack(fill="both", expand=True)
        if title:
            ttk.Label(inner, text=title, style="Section.TLabel").pack(anchor="w", pady=(0, 8))
        inner.outer = outer
        return inner

    def _kpi(self, parent, title, col, row=0, sub=False):
        box = self._card(parent, padding=(14, 10))
        box.outer.grid(row=row, column=col, sticky="nsew", padx=5, pady=5)
        ttk.Label(box, text=title.upper(), style="KpiTitle.TLabel").pack(anchor="w")
        var = tk.StringVar(value="—")
        label = ttk.Label(box, textvariable=var, style="KpiValue.TLabel")
        label.pack(anchor="w")
        if sub:
            sub_var = tk.StringVar(value="")
            ttk.Label(box, textvariable=sub_var, style="Muted.TLabel", wraplength=230,
                      justify="left").pack(anchor="w")
            return var, label, sub_var
        return var, label

    def _page(self, key, title, subtitle=""):
        """Page du notebook (onglets masqués) : en-tête + zone d'actions à droite."""
        frame = ttk.Frame(self.notebook, padding=(24, 18, 24, 10))
        self.notebook.add(frame, text=f"  {title}  ")
        self.pages[key] = frame
        head = ttk.Frame(frame)
        head.pack(fill="x", pady=(0, 12))
        ttk.Label(head, text=title, style="PageTitle.TLabel").grid(row=0, column=0, sticky="w")
        actions = ttk.Frame(head)
        actions.grid(row=0, column=1, sticky="e")
        var = tk.StringVar(value=subtitle)
        ttk.Label(head, textvariable=var, style="PageMuted.TLabel", wraplength=1200,
                  justify="left").grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 0))
        head.columnconfigure(0, weight=1)
        frame.subtitle, frame.actions = var, actions
        return frame

    def _button(self, parent, text, command, icon=None, style="TButton", **kw):
        glyph = self.fonts.glyph(icon) if icon else ""
        return ttk.Button(parent, text=(f"{glyph}  {text}" if glyph and text else glyph or text),
                          command=command, style=style, **kw)

    @staticmethod
    def _stripe(tree):
        for i, iid in enumerate(tree.get_children()):
            tags = [t for t in tree.item(iid, "tags") if t not in ("odd", "even")]
            tree.item(iid, tags=tags + ["even" if i % 2 else "odd"])

    # ------------------------------------------------------------ layout
    def _build(self):
        self.pages = {}
        self._build_sidebar()
        main = ttk.Frame(self)
        main.pack(side="left", fill="both", expand=True)
        self.main_area = main
        bar = tk.Frame(main, bg=theme.SIDEBAR, highlightthickness=1,
                       highlightbackground=theme.BORDER)
        bar.pack(fill="x", side="bottom")
        self.status_bar = bar
        tk.Label(bar, textvariable=self.status_var, bg=theme.SIDEBAR, fg=theme.TEXT,
                 font=self.fonts.small, anchor="w").pack(side="left", padx=14, pady=5)
        tk.Label(bar, text=DISCLAIMER, bg=theme.SIDEBAR, fg=theme.MUTED, font=self.fonts.small,
                 anchor="e").pack(side="right", padx=14)
        self.notebook = ttk.Notebook(main, style="Pages.TNotebook")
        self.notebook.pack(fill="both", expand=True)
        self.notebook.bind("<<NotebookTabChanged>>", lambda e: self._tab_changed())
        self._build_dashboard()
        self._build_supervision()
        self._build_events()
        self._build_history()
        # Assistant RAG et Explicabilité (src/interface_xai.py)
        from .interface_xai import AssistantTab, ExplainTab
        self.assistant_tab = AssistantTab(self)
        self.pages["assistant"] = self.assistant_tab.frame
        self.explain_tab = ExplainTab(self)
        self.pages["explain"] = self.explain_tab.frame
        from .ui_settings import SettingsPage
        self.settings_page = SettingsPage(self)
        self.pages["settings"] = self.settings_page.frame
        # indexation des documents du RAG : administrateur seulement (30/12/2026)
        if self.allowed(auth.RAG_REBUILD):
            from .interface_xai import IndexPage
            self.index_page = IndexPage(self, self.assistant_tab)
        # gestion des comptes : construite seulement pour un administrateur connecté
        if self.auth is not None and self.allowed(auth.USERS_MANAGE):
            from .ui_users import UsersPage
            self.users_page = UsersPage(self)
            self.pages["users"] = self.users_page.frame
        self._apply_role()
        self.show_page("supervision")

    def _apply_role(self):
        """Masque la navigation vers les pages interdites et désactive les boutons
        d'actions réservées (le contrôle qui fait foi reste ``require``)."""
        for key, (row, *_rest) in self._nav.items():
            if key not in self.pages or not self.allowed(PAGE_PERMISSIONS.get(key, auth.RESULTS_VIEW)):
                row.pack_forget()
        if not self.allowed(auth.CONFIG_CHOOSE):
            self.config_button.state(["disabled"])

    def _build_sidebar(self):
        side = tk.Frame(self, bg=theme.SIDEBAR, width=272, highlightthickness=0)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        self.sidebar = side
        brand = tk.Frame(side, bg=theme.SIDEBAR)
        brand.pack(fill="x", padx=20, pady=(22, 26))
        tk.Label(brand, text="Surveillance", bg=theme.SIDEBAR, fg=theme.TEXT,
                 font=(self.fonts.title[0], 16, "bold"), anchor="w").pack(anchor="w")
        tk.Label(brand, text="du trafic routier", bg=theme.SIDEBAR, fg=theme.ACCENT,
                 font=(self.fonts.title[0], 13), anchor="w").pack(anchor="w")
        tk.Label(brand, text="Détection · suivi · vitesse · alertes", bg=theme.SIDEBAR,
                 fg=theme.MUTED, font=self.fonts.small, anchor="w").pack(anchor="w", pady=(4, 0))
        self._nav = {}
        for key, title, icon in PAGES:
            row = tk.Frame(side, bg=theme.SIDEBAR, cursor="hand2")
            row.pack(fill="x", padx=10, pady=1)
            mark = tk.Frame(row, bg=theme.SIDEBAR, width=3)
            mark.pack(side="left", fill="y")
            ic = tk.Label(row, text=self.fonts.glyph(icon), bg=theme.SIDEBAR, fg=theme.MUTED,
                          font=self.fonts.icon, width=2)
            ic.pack(side="left", padx=(10, 6), pady=9)
            tx = tk.Label(row, text=title, bg=theme.SIDEBAR, fg=theme.MUTED, font=self.fonts.nav,
                          anchor="w")
            tx.pack(side="left", fill="x", expand=True)
            self._nav[key] = (row, mark, ic, tx)
            for w in (row, ic, tx):
                w.bind("<Button-1>", lambda e, k=key: self.show_page(k))
                w.bind("<Enter>", lambda e, k=key: self._nav_hover(k, True))
                w.bind("<Leave>", lambda e, k=key: self._nav_hover(k, False))
        if self.session is not None:
            who = tk.Frame(side, bg=theme.SIDEBAR)
            who.pack(side="bottom", fill="x", padx=20, pady=(0, 4))
            tk.Label(who, text=f"Connecté : {self.session.display_name}", bg=theme.SIDEBAR,
                     fg=theme.TEXT, font=self.fonts.small, anchor="w").pack(anchor="w")
            tk.Label(who, text=f"Rôle : {self.session.role_label}", bg=theme.SIDEBAR,
                     fg=theme.ACCENT, font=self.fonts.small, anchor="w").pack(anchor="w")
            self.logout_btn = self._button(who, "Se déconnecter", self.logout, "logout",
                                           style="Ghost.TButton")
            self.logout_btn.pack(fill="x", pady=(6, 0))
        foot = tk.Frame(side, bg=theme.SIDEBAR)
        foot.pack(side="bottom", fill="x", padx=20, pady=16)
        self.run_dot = tk.Label(foot, text="●", bg=theme.SIDEBAR, fg=theme.MUTED, font=self.fonts.body)
        self.run_dot.pack(side="left")
        self.run_state = tk.StringVar(value="Aucune analyse en cours")
        tk.Label(foot, textvariable=self.run_state, bg=theme.SIDEBAR, fg=theme.MUTED,
                 font=self.fonts.small, anchor="w", wraplength=190, justify="left").pack(
            side="left", padx=6)

    def _nav_hover(self, key, inside):
        row, mark, ic, tx = self._nav[key]
        if key == self._current_page():
            return
        bg = theme.HOVER if inside else theme.SIDEBAR
        for w in (row, mark, ic, tx):
            w.configure(bg=bg)

    def _current_page(self):
        current = self.notebook.select() if hasattr(self, "notebook") else ""
        return next((k for k, f in self.pages.items() if str(f) == current), None)

    def _tab_changed(self):
        """Sélection directe d'une page (hors menu) : même contrôle que ``show_page``."""
        key = self._current_page()
        if key in PAGE_PERMISSIONS and not self.allowed(PAGE_PERMISSIONS[key]):
            self.require(PAGE_PERMISSIONS[key])          # message « Accès refusé »
            if "supervision" in self.pages:
                self.notebook.select(self.pages["supervision"])
            return
        self._sync_nav()

    def _sync_nav(self):
        current = self._current_page()
        for key, (row, mark, ic, tx) in self._nav.items():
            on = key == current
            bg = theme.PANEL_2 if on else theme.SIDEBAR
            for w in (row, ic, tx):
                w.configure(bg=bg)
            mark.configure(bg=theme.ACCENT if on else bg)
            ic.configure(fg=theme.ACCENT if on else theme.MUTED)
            tx.configure(fg=theme.TEXT if on else theme.MUTED)

    def show_page(self, key):
        if key in self.pages and key in PAGE_PERMISSIONS and not self.require(PAGE_PERMISSIONS[key]):
            return
        if key in self.pages:
            self.notebook.select(self.pages[key])
            self._sync_nav()
            if key == "dashboard":
                self.refresh_stats(interactive=False)

    # ------------------------------------------------------------ tableau de bord
    def _build_dashboard(self):
        page = self._page("dashboard", "Tableau de bord",
                          "Synthèse d'une analyse enregistrée : comptages, vitesses, alertes et "
                          "graphiques calculés sur les données réelles de la base.")
        self.dashboard_page = page
        acts = page.actions
        ttk.Label(acts, text="Analyse", style="PageMuted.TLabel").pack(side="left", padx=(0, 6))
        self.stats_analysis = ttk.Combobox(acts, state="readonly", width=44)
        self.stats_analysis.pack(side="left")
        self.stats_analysis.bind("<<ComboboxSelected>>", lambda e: self.refresh_stats(interactive=False))
        ttk.Label(acts, text="Période (s)", style="PageMuted.TLabel").pack(side="left", padx=(12, 6))
        self.period_var = tk.IntVar(value=60)
        ttk.Spinbox(acts, from_=5, to=3600, increment=5, textvariable=self.period_var,
                    width=6).pack(side="left")
        self._button(acts, "Afficher", self.refresh_stats, "refresh").pack(side="left", padx=(8, 0))
        self._button(acts, "CSV", self.export_stats, "export").pack(side="left", padx=(8, 0))
        self._button(acts, "Rapport PDF", self.export_report_pdf, "export").pack(side="left", padx=(8, 0))
        self._button(acts, "Nouvelle analyse", lambda: self.show_page("supervision"), "play",
                     style="Accent.TButton").pack(side="left", padx=(8, 0))

        kpis = ttk.Frame(page)
        kpis.pack(fill="x")
        for c in range(6):
            kpis.columnconfigure(c, weight=1, uniform="kpi")
        self.dash_counted = self._kpi(kpis, "Véhicules comptés", 0, sub=True)
        self.dash_tracked = self._kpi(kpis, "Véhicules suivis", 1, sub=True)
        self.dash_speed_mean = self._kpi(kpis, "Vitesse moyenne", 2, sub=True)
        self.dash_speed_max = self._kpi(kpis, "Vitesse max", 3, sub=True)
        self.dash_alerts = self._kpi(kpis, "Alertes potentielles", 4, sub=True)
        self.dash_quality = self._kpi(kpis, "Doublons possibles", 5, sub=True)

        body = ttk.Frame(page)
        body.pack(fill="both", expand=True, pady=(6, 0))
        right = ttk.Frame(body, width=420)
        right.pack(side="right", fill="y", padx=(10, 0))
        right.pack_propagate(False)
        charts = self._card(body, "Graphiques", padding=(14, 10))
        charts.outer.pack(side="left", fill="both", expand=True, padx=5, pady=5)
        self.chart_frame = ttk.Frame(charts, style="Panel.TFrame")
        self.chart_frame.pack(fill="both", expand=True)
        self._canvas = None
        recent = self._card(right, "Analyses récentes", padding=(14, 10))
        recent.outer.pack(fill="x", pady=5)
        f, self.recent_tree = self._tree(recent, [("id", "N°"), ("video", "Vidéo"),
                                                  ("status", "Statut"), ("n", "Comptés"),
                                                  ("ev", "Alertes")], [36, 150, 78, 64, 56], 6)
        f.pack(fill="x")
        self.recent_tree.bind("<Double-1>", lambda e: self._open_recent())
        ttk.Label(recent, text="Double-clic : afficher cette analyse.", style="Muted.TLabel").pack(
            anchor="w", pady=(4, 0))
        details = self._card(right, "Détails de l'analyse", padding=(14, 10))
        details.outer.pack(fill="both", expand=True, pady=5)
        self.stats_text = tk.StringVar(value="")
        self.stats_label = ttk.Label(details, textvariable=self.stats_text, style="Muted.TLabel",
                                     justify="left", wraplength=380)
        self.stats_label.pack(anchor="nw", fill="x")

    def _open_recent(self):
        sel = self.recent_tree.selection()
        if not sel:
            return
        aid = int(self.recent_tree.item(sel[0], "values")[0])
        values = list(self.stats_analysis["values"])
        match = [i for i, v in enumerate(values) if v.split(" ")[0] == str(aid)]
        if match:
            self.stats_analysis.current(match[0])
            self.refresh_stats(interactive=False)

    # ------------------------------------------------------------ supervision
    def _build_supervision(self):
        page = self._page("supervision", "Supervision vidéo",
                          "Importez une vidéo ou choisissez une scène prête à l'emploi, puis lancez "
                          "l'analyse : boîtes, ID, classes, vitesses et zones s'affichent en direct.")
        self.supervision_page = page
        source = self._card(page, padding=(14, 10))
        source.outer.pack(fill="x")
        self.source_card = source.outer
        ttk.Label(source, text="Scène", style="Panel.TLabel").grid(row=0, column=0, sticky="w", pady=3)
        self.scene_combo = ttk.Combobox(source, textvariable=self.scene_var, state="readonly",
                                        values=[MANUAL_SCENE] + [sc.label() for sc in self.scenes])
        self.scene_combo.grid(row=0, column=1, sticky="we", padx=8)
        self.scene_combo.bind("<<ComboboxSelected>>",
                              lambda _e: self.apply_scene(self.scene_combo.current() - 1))
        ttk.Label(source, textvariable=self.scene_usage_var, style="Muted.TLabel",
                  wraplength=520, justify="left").grid(row=0, column=2, columnspan=2, sticky="w")
        ttk.Label(source, text="Vidéo", style="Panel.TLabel").grid(row=1, column=0, sticky="w", pady=3)
        ttk.Entry(source, textvariable=self.video_var).grid(row=1, column=1, columnspan=2,
                                                            sticky="we", padx=8)
        self._button(source, "Importer une vidéo…", self.choose_video, "folder").grid(
            row=1, column=3, sticky="we")
        ttk.Label(source, text="Configuration", style="Panel.TLabel").grid(row=2, column=0, sticky="w", pady=3)
        ttk.Entry(source, textvariable=self.config_var).grid(row=2, column=1, columnspan=2,
                                                             sticky="we", padx=8)
        self.config_button = self._button(source, "Choisir…", self.choose_config, "folder")
        self.config_button.grid(row=2, column=3, sticky="we")
        self.selection_label = ttk.Label(source, textvariable=self.selection_var, style="Muted.TLabel",
                                         wraplength=1100, justify="left")
        self.selection_label.grid(row=3, column=0, columnspan=4, sticky="w", pady=(4, 0))
        self.scene_info_label = ttk.Label(source, textvariable=self.scene_info_var, style="Panel.TLabel",
                                          wraplength=1100, justify="left")
        self.scene_info_label.grid(row=4, column=0, columnspan=4, sticky="w", pady=(2, 0))
        source.columnconfigure(1, weight=1)
        source.columnconfigure(2, weight=1)

        progress_row = ttk.Frame(page)
        progress_row.pack(fill="x", pady=(10, 6))
        self.progress = ttk.Progressbar(progress_row, mode="determinate", maximum=1.0)
        self.progress.pack(side="left", fill="x", expand=True)
        self.perf_var = tk.StringVar(value="")
        ttk.Label(progress_row, textvariable=self.perf_var, style="PageMuted.TLabel").pack(
            side="right", padx=(12, 0))

        self.sup_paned = ttk.Panedwindow(page, orient="horizontal")
        self.sup_paned.pack(fill="both", expand=True)
        left = self._card(self.sup_paned, padding=8)
        self.video_card = left.outer
        self.sup_paned.add(left.outer, weight=3)
        # bandeaux d'alerte : rouge = contresens ; magenta = excès (calibration vérifiée) ;
        # orange = dépassement INDICATIF (calibration non vérifiée, jamais un excès confirmé)
        banner_font = self.fonts.semibold
        self.wrong_way_banner = tk.Label(left, text="", bg=WRONG_WAY_BANNER_BG, fg="white",
                                         font=banner_font, anchor="w", padx=10, pady=4)
        self.speeding_banner = tk.Label(left, text="", bg=SPEEDING_BANNER_BG, fg="white",
                                        font=banner_font, anchor="w", padx=10, pady=4)
        self.indicative_banner = tk.Label(left, text="", bg=INDICATIVE_BANNER_BG, fg="white",
                                          font=banner_font, anchor="w", padx=10, pady=4)
        video_head = ttk.Frame(left, style="Panel.TFrame")
        video_head.pack(side="top", fill="x", pady=(0, 6))
        self.video_title = tk.StringVar(value="Aperçu")
        ttk.Label(video_head, textvariable=self.video_title, style="Section.TLabel").pack(side="left")
        transport = ttk.Frame(left, style="Panel.TFrame")
        transport.pack(side="bottom", fill="x", pady=(8, 0))
        self.video_label = tk.Label(left, bg=theme.VIDEO_BG, fg=theme.MUTED,
                                    text="Aperçu de la vidéo annotée\n\nChoisissez une scène ou "
                                         "importez une vidéo", font=self.fonts.section)
        self.video_label.pack(fill="both", expand=True)
        self._last_video_frame = None
        self._resize_job = None
        self.video_label.bind("<Configure>", self._on_video_resize)
        self.start_btn = self._button(transport, "Lancer l'analyse", self.start_analysis, "play",
                                      style="Accent.TButton")
        self.start_btn.pack(side="left")
        self.pause_btn = self._button(transport, "Pause", self.toggle_pause, "pause")
        self.pause_btn.pack(side="left", padx=(6, 0))
        self.pause_btn.state(["disabled"])
        self.stop_btn = self._button(transport, "Arrêter", self.stop_current, "stop",
                                     style="Stop.TButton", state="disabled")
        self.stop_btn.pack(side="left", padx=(6, 0))
        self.replay_btn = self._button(transport, "Revoir la vidéo annotée",
                                       lambda: self.replay_analysis(), "replay")
        self.replay_btn.pack(side="left", padx=(14, 0))
        self.fullscreen_btn = self._button(video_head, "Plein écran", self.toggle_fullscreen,
                                           "fullscreen", style="Ghost.TButton")
        self.fullscreen_btn.pack(side="right")
        self.layer_vars = {}
        for key, text in (("zones", "Zones"), ("labels", "Étiquettes"), ("boxes", "Boîtes")):
            var = tk.BooleanVar(value=self.settings["layers"].get(key, True))
            self.layer_vars[key] = var
            ttk.Checkbutton(video_head, text=text, variable=var,
                            command=self._layers_changed).pack(side="right", padx=8)
        ttk.Label(video_head, text="Afficher :", style="Muted.TLabel").pack(side="right", padx=(0, 2))
        seek = ttk.Frame(left, style="Panel.TFrame")
        self.seek_row = seek
        self.seek_var = tk.DoubleVar(value=0.0)
        self.seek_scale = ttk.Scale(seek, from_=0, to=1, variable=self.seek_var,
                                    command=self._on_seek_drag)
        self.seek_scale.bind("<ButtonRelease-1>", lambda e: self._seek_release())
        self.seek_scale.pack(side="left", fill="x", expand=True)
        self.seek_time = tk.StringVar(value="")
        ttk.Label(seek, textvariable=self.seek_time, style="Muted.TLabel").pack(side="right", padx=(8, 0))
        self._seeking = False
        self.replay_info = tk.StringVar(value="")
        ttk.Label(seek, textvariable=self.replay_info, style="Muted.TLabel").pack(side="right", padx=8)

        right = ttk.Frame(self.sup_paned, width=460)
        right.pack_propagate(False)            # largeur fixe : la vidéo prend le reste
        self.sup_side = right
        self.sup_paned.add(right, weight=0)
        kpis = ttk.Frame(right)
        kpis.pack(fill="x")
        for c in range(2):
            kpis.columnconfigure(c, weight=1, uniform="k")
        self.kpi_total, _ = self._kpi(kpis, "Véhicules comptés", 0)
        self.kpi_active, _ = self._kpi(kpis, "Véhicules visibles", 1)
        self.kpi_light, self.kpi_light_label = self._kpi(kpis, "État du feu", 0, row=1)
        self.kpi_cong, self.kpi_cong_label = self._kpi(kpis, "Trafic", 1, row=1)
        info = self._card(right, padding=(14, 8))
        info.outer.pack(fill="x", padx=5, pady=5)
        self.light_info = ttk.Label(info, text="", style="Muted.TLabel", wraplength=420, justify="left")
        self.light_info.pack(anchor="w")
        self.manual_frame = ttk.Frame(info, style="Panel.TFrame")
        self.manual_frame.pack(fill="x", pady=2)
        ttk.Label(self.manual_frame, text="Feu manuel :", style="Panel.TLabel").pack(side="left", padx=(0, 4))
        for state in ("red", "yellow", "green", "unknown"):
            tk.Button(self.manual_frame, text=STATE_LABELS_FR[state], bg=LIGHT_HEX[state],
                      fg="#0b1220", activebackground=LIGHT_HEX[state], relief="flat", padx=8,
                      font=self.fonts.small, command=lambda s=state: self.set_manual_light(s)).pack(
                side="left", padx=2)
        self.manual_frame.pack_forget()
        self.direction_var = tk.StringVar(value="Sens : —")
        ttk.Label(info, textvariable=self.direction_var, style="Panel.TLabel").pack(anchor="w", pady=(2, 0))

        tabs = ttk.Notebook(right)
        tabs.pack(fill="both", expand=True, padx=5, pady=5)
        self.side_tabs = tabs
        alerts = ttk.Frame(tabs, style="Panel.TFrame", padding=8)
        tabs.add(alerts, text="Alertes")
        self.alert_note = tk.StringVar(value="")
        self.alert_note_label = ttk.Label(alerts, textvariable=self.alert_note, style="PanelWarn.TLabel",
                                          wraplength=430, justify="left")
        self.alert_note_label.pack(anchor="w")
        f, self.alert_tree = self._tree(alerts, [("t", "Temps"), ("type", "Type"), ("id", "ID"),
                                                 ("cls", "Catégorie"), ("v", "km/h"),
                                                 ("detail", "Détail")],
                                        [70, 120, 40, 70, 60, 260], 8, hscroll=True)
        for etype, color in EVENT_ROW_COLORS.items():
            self.alert_tree.tag_configure(etype, foreground=color)
        f.pack(fill="both", expand=True, pady=(4, 0))
        vehicles = ttk.Frame(tabs, style="Panel.TFrame", padding=8)
        tabs.add(vehicles, text="Véhicules et vitesses")
        self.speed_note = tk.StringVar(value=SPEED_NOTE_IDLE)
        ttk.Label(vehicles, textvariable=self.speed_note, style="PanelWarn.TLabel", wraplength=430,
                  justify="left").pack(anchor="w")
        self.limit_note = tk.StringVar(value="")
        ttk.Label(vehicles, textvariable=self.limit_note, style="Muted.TLabel", wraplength=430,
                  justify="left").pack(anchor="w")
        cols = [("id", "ID"), ("cls", "Catégorie"), ("dir", "Sens"), ("counted", "Compté"),
                ("cur", "Vitesse affichée (lissée)"), ("max", "Max (brute)"), ("med", "Médiane (brute)"),
                ("vstat", "Statut vitesse"), ("n", "Mesures"), ("first", "Apparition"),
                ("last", "Dernière vue")]
        f, self.vehicle_tree = self._tree(vehicles, cols,
                                          [45, 75, 90, 60, 150, 85, 110, 300, 65, 80, 85],
                                          10, hscroll=True)
        f.pack(fill="both", expand=True, pady=(4, 0))
        self._vehicle_rows = {}
        classes = ttk.Frame(tabs, style="Panel.TFrame", padding=8)
        tabs.add(classes, text="Catégories")
        # notes packées EN BAS avant le tableau : elles restent visibles quelle que
        # soit la hauteur du panneau (le tableau prend la place restante).
        self.two_wheeler_var = tk.StringVar(value="")
        ttk.Label(classes, textvariable=self.two_wheeler_var, style="Panel.TLabel", wraplength=430,
                  justify="left").pack(side="bottom", anchor="w", pady=(4, 0))
        self.model_note = ttk.Label(classes, text=MODEL_CLASSES_NOTE, style="PanelWarn.TLabel",
                                    wraplength=430, justify="left")
        self.model_note.pack(side="bottom", anchor="w", pady=(6, 0))
        f, self.class_tree = self._tree(classes, [("cls", "Catégorie"), ("n", "Comptés")], [200, 100], 6)
        f.pack(fill="both", expand=True)

    def _on_video_resize(self, _event):
        """Redessine la dernière image à la nouvelle taille (plein écran, fenêtre)."""
        if self._last_video_frame is None:
            return
        if self._resize_job is not None:
            self.after_cancel(self._resize_job)
        self._resize_job = self.after(80, self._redraw_video)

    def _redraw_video(self):
        self._resize_job = None
        if self._last_video_frame is not None:
            self._show_frame(self._last_video_frame)

    def _layers_changed(self):
        layers = {k: bool(v.get()) for k, v in self.layer_vars.items()}
        self.settings["layers"] = layers
        app_settings.save(self.settings)
        session = self.controller.session
        if session is not None and self.controller.is_running():
            session.display_layers = dict(layers)

    # ------------------------------------------------------------ infractions et événements
    def _build_events(self):
        page = self._page("events", "Infractions et événements",
                          "Alertes POTENTIELLES enregistrées, à vérifier par un humain. La colonne "
                          "« Nature » distingue détection, mesure calibrée, estimation, simulation "
                          "et séquence contrôlée.")
        self.events_page = page
        self._button(page.actions, "Exporter CSV", self.export_events, "export").pack(side="left")
        self._button(page.actions, "Dossier de sortie", self.open_output_dir, "folder").pack(
            side="left", padx=(8, 0))
        filters = self._card(page, padding=(14, 10))
        filters.outer.pack(fill="x")
        ttk.Label(filters, text="Analyse", style="Panel.TLabel").pack(side="left")
        self.event_analysis = ttk.Combobox(filters, state="readonly", width=34, values=[ALL_ANALYSES])
        self.event_analysis.current(0)
        self.event_analysis.pack(side="left", padx=(6, 14))
        self.event_analysis.bind("<<ComboboxSelected>>", lambda e: self._event_analysis_changed())
        ttk.Label(filters, text="Type", style="Panel.TLabel").pack(side="left")
        self.filter_type = ttk.Combobox(filters, state="readonly", width=24,
                                        values=["Tous"] + list(EVENT_LABELS_FR.values()))
        self.filter_type.current(0)
        self.filter_type.pack(side="left", padx=(6, 14))
        ttk.Label(filters, text="Catégorie", style="Panel.TLabel").pack(side="left")
        self.filter_class = ttk.Combobox(filters, state="readonly", width=11, values=["Toutes"])
        self.filter_class.current(0)
        self.filter_class.pack(side="left", padx=(6, 14))
        ttk.Label(filters, text="Statut", style="Panel.TLabel").pack(side="left")
        self.filter_status = ttk.Combobox(filters, state="readonly", width=11,
                                          values=["Tous", "à vérifier", "confirmé", "rejeté"])
        self.filter_status.current(0)
        self.filter_status.pack(side="left", padx=(6, 14))
        ttk.Label(filters, text="Nature", style="Panel.TLabel").pack(side="left")
        self.filter_nature = ttk.Combobox(filters, state="readonly", width=18, values=list(NATURE_CHOICES))
        self.filter_nature.current(0)
        self.filter_nature.pack(side="left", padx=(6, 0))
        for cb in (self.filter_type, self.filter_class, self.filter_status, self.filter_nature):
            cb.bind("<<ComboboxSelected>>", lambda e: self.refresh_events())
        self.event_count = tk.StringVar(value="")
        ttk.Label(filters, textvariable=self.event_count, style="Muted.TLabel").pack(side="right")

        body = ttk.Panedwindow(page, orient="horizontal")
        body.pack(fill="both", expand=True, pady=(10, 0))
        table = self._card(body, padding=8)
        body.add(table.outer, weight=3)
        f, self.event_tree = self._tree(table, [("id", "N°"), ("t", "Temps vidéo"), ("type", "Type"),
                                                ("track", "ID véhicule"), ("cls", "Catégorie"),
                                                ("v", "Vitesse"), ("lim", "Limite"), ("light", "Feu"),
                                                ("status", "Statut"), ("detail", "Détail"),
                                                ("nature", "Nature")],
                                        [50, 112, 205, 100, 95, 90, 70, 80, 95, 360, 170], 14,
                                        hscroll=True)
        # ordre d'AFFICHAGE (les valeurs gardent leur ordre : Nature reste la 11e)
        self.event_tree.configure(displaycolumns=("id", "t", "type", "nature", "track", "cls", "v",
                                                  "lim", "light", "status", "detail"))
        for etype, color in EVENT_ROW_COLORS.items():
            self.event_tree.tag_configure(etype, foreground=color)
        f.pack(fill="both", expand=True)
        self.event_tree.bind("<<TreeviewSelect>>", lambda e: self.show_capture())
        side = self._card(body, "Capture et vérification", padding=12)
        side.outer.configure(width=430)
        side.outer.pack_propagate(False)       # largeur fixe, le tableau prend le reste
        body.add(side.outer, weight=0)
        self.capture_label = tk.Label(side, bg=theme.VIDEO_BG, fg=theme.MUTED,
                                      text="Sélectionnez un événement", font=self.fonts.body, height=14)
        self.capture_label.pack(fill="both", expand=True)
        self.event_summary = tk.StringVar(value="")
        summary = ttk.Label(side, textvariable=self.event_summary, style="Panel.TLabel", wraplength=420,
                            justify="left")
        summary.pack(anchor="w", fill="x", pady=8)
        side.bind("<Configure>", lambda e: summary.configure(wraplength=max(200, e.width - 30)))
        row = ttk.Frame(side, style="Panel.TFrame")
        row.pack(fill="x")
        self._button(row, "Voir la séquence", self.play_event_sequence, "play",
                     style="Accent.TButton").grid(row=0, column=0, sticky="we", padx=(0, 3))
        self._button(row, "Expliquer", self.explain_selected_event, "explain").grid(
            row=0, column=1, sticky="we", padx=(3, 0))
        row.columnconfigure(0, weight=1, uniform="b")
        row.columnconfigure(1, weight=1, uniform="b")
        ttk.Label(side, text="Revue humaine de l'alerte :", style="Muted.TLabel").pack(anchor="w", pady=(8, 2))
        row2 = ttk.Frame(side, style="Panel.TFrame")
        row2.pack(fill="x")
        for i, (text, status) in enumerate((("Confirmée", "confirmé"), ("Rejetée", "rejeté"),
                                            ("À vérifier", "à vérifier"))):
            ttk.Button(row2, text=text, style="Ghost.TButton",
                       command=lambda s=status: self.set_review(s)).grid(row=0, column=i, sticky="we", padx=2)
            row2.columnconfigure(i, weight=1)

    def _event_analysis_changed(self):
        """Le filtre « Analyse » suit la même sélection que l'Historique."""
        aid = self._analyses.get(self.event_analysis.get())
        if aid is None:
            self.analysis_tree.selection_remove(self.analysis_tree.selection())
        else:
            iid = next((i for i in self.analysis_tree.get_children()
                        if self.analysis_tree.item(i, "values")[0] == str(aid)), None)
            if iid:
                self.analysis_tree.selection_set(iid)
                self.analysis_tree.see(iid)
        self.refresh_events()

    # ------------------------------------------------------------ historique
    def _build_history(self):
        page = self._page("history", "Historique",
                          "Analyses enregistrées dans la base SQLite (persistantes entre deux "
                          "lancements). Sélectionnez une analyse pour ses détails et ses événements.")
        self.history_page = page
        a = page.actions
        self._button(a, "Actualiser", self.refresh_history, "refresh").pack(side="left")
        self._button(a, "Véhicules CSV", self.export_vehicles, "export").pack(side="left", padx=(8, 0))
        self._button(a, "Rapport PDF", self.export_report_pdf, "export").pack(side="left", padx=(8, 0))
        self._button(a, "Dossier", self.open_output_dir, "folder").pack(side="left", padx=(8, 0))
        self._button(a, "Revoir la vidéo", lambda: self.replay_analysis(self._selected_analysis()),
                     "replay", style="Accent.TButton").pack(side="left", padx=(8, 0))
        filters = self._card(page, padding=(14, 10))
        filters.outer.pack(fill="x")
        ttk.Label(filters, text="Rechercher", style="Panel.TLabel").pack(side="left")
        self.history_search = tk.StringVar(value="")
        entry = ttk.Entry(filters, textvariable=self.history_search, width=34)
        entry.pack(side="left", padx=(6, 14))
        entry.bind("<KeyRelease>", lambda e: self.refresh_history())
        ttk.Label(filters, text="Statut", style="Panel.TLabel").pack(side="left")
        self.history_status = ttk.Combobox(filters, state="readonly", width=12,
                                           values=["Tous", "terminée", "arrêtée", "interrompue", "en erreur", "en cours"])
        self.history_status.current(0)
        self.history_status.pack(side="left", padx=6)
        self.history_status.bind("<<ComboboxSelected>>", lambda e: self.refresh_history())
        self.history_count = tk.StringVar(value="")
        ttk.Label(filters, textvariable=self.history_count, style="Muted.TLabel").pack(side="right")

        body = ttk.Panedwindow(page, orient="vertical")
        body.pack(fill="both", expand=True, pady=(10, 0))
        table = self._card(body, padding=8)
        body.add(table.outer, weight=3)
        f, self.analysis_tree = self._tree(table, [("id", "N°"), ("date", "Début"), ("video", "Vidéo"),
                                                   ("status", "Statut"), ("frames", "Images"),
                                                   ("total", "Comptés"), ("light", "Feu"),
                                                   ("calib", "Calibration"), ("events", "Alertes"),
                                                   ("quality", "Doublons suspects")],
                                           [50, 150, 260, 90, 70, 75, 85, 100, 70, 150], 10)
        f.pack(fill="both", expand=True)
        self.analysis_tree.bind("<<TreeviewSelect>>", lambda e: self._analysis_selected())
        details = self._card(body, "Détails", padding=12)
        body.add(details.outer, weight=2)
        f, self.history_details = theme.dark_text(details, 9, self.fonts.mono)
        f.pack(fill="both", expand=True)
        self.history_details.configure(state="normal")
        self.history_details.insert("1.0", "Sélectionnez une analyse pour afficher ses détails : vidéo, "
                                    "comptages, alertes, diagnostic de qualité et fichiers produits.")
        self.history_details.configure(state="disabled")

    def _analysis_selected(self):
        aid = self._selected_analysis()
        label = next((k for k, v in self._analyses.items() if v == aid), ALL_ANALYSES)
        if self.event_analysis.get() != label:
            self.event_analysis.set(label)
        self.refresh_events()
        self._show_analysis_details(aid)

    def _show_analysis_details(self, aid):
        text = "Sélectionnez une analyse."
        if aid is not None:
            db = self._db()
            if db is None:
                return
            with db:
                a = db.get_analysis(aid)
                vehicles = db.list_vehicles(aid)
                events = db.list_events(analysis_id=aid)
            if a:
                text = self._analysis_report(a, vehicles, events)
        self.history_details.configure(state="normal")
        self.history_details.delete("1.0", "end")
        self.history_details.insert("1.0", text)
        self.history_details.configure(state="disabled")

    def _analysis_report(self, a, vehicles, events):
        counted = [v for v in vehicles if v["counted"]]
        by_class = stats.count_by(counted, "vehicle_class")
        by_dir = stats.count_by(counted, "direction")
        quality = analysis_quality(a)
        fps = a.get("fps") or 0
        duration = (a.get("frames_processed") or 0) / fps if fps else None
        lines = [f"Analyse n°{a['id']} — {Path(a['video_path']).name} — "
                 f"{analysis_status_fr(a)}",
                 f"Début {(a.get('started_at') or '').replace('T', ' ')}   fin "
                 f"{(a.get('finished_at') or '—').replace('T', ' ')}",
                 f"Vidéo {a.get('width')}x{a.get('height')} à {fps:g} img/s ; images traitées "
                 f"{a.get('frames_processed')} ({fmt_time(duration)} de vidéo)",
                 f"Comptés : {len(counted)} / suivis : {len(vehicles)}   par catégorie : "
                 + (", ".join(f"{k} {n}" for k, n in sorted(by_class.items())) or "—")
                 + "   par sens : " + (", ".join(f"{DIRECTION_FR.get(k, k)} {n}"
                                                 for k, n in sorted(by_dir.items(), key=str)) or "—"),
                 "Alertes : " + (", ".join(f"{EVENT_LABELS_FR.get(k, k)} {n}"
                                           for k, n in stats.stats_by_type(events).items()) or "aucune"),
                 f"Feu : {a.get('light_mode')}   calibration : {a.get('calibration_status')}   "
                 f"affichage des km/h : {analysis_speed_mode(a)}"]
        if quality:
            pairs = quality.get("duplicate_pairs", [])
            sup = quality.get("wrong_way_duplicates_suppressed", {})
            lines.append(f"Qualité : {len(pairs)} paire(s) d'ID suspectée(s) d'être un même véhicule "
                         f"(IoU >= {quality.get('iou_threshold')}), dont "
                         f"{quality.get('possible_double_counts', 0)} comptée(s) deux fois"
                         + (" : " + ", ".join(f"{p['ids'][0]}/{p['ids'][1]}" for p in pairs)
                            if pairs else ""))
            avoided = quality.get("suppressed_double_counts") or {}
            if avoided:
                lines.append("Doubles comptages évités (franchissement non compté) : " + ", ".join(
                    f"ID {k} = ID {v['duplicate_of']} ({v['rule'].split()[0]})" for k, v in avoided.items()))
            late = quality.get("late_entry_counts") or {}
            if late:
                lines.append("Comptés par la règle E1 (apparus juste après la ligne) : " + ", ".join(
                    f"ID {k} (image {v['frame']})" for k, v in late.items()))
            if sup:
                lines.append("Alertes de contresens écartées comme doublons : "
                             + ", ".join(f"ID {k} (doublon de {v})" for k, v in sup.items()))
        else:
            lines.append("Qualité : diagnostic non disponible (analyse antérieure à quality.json).")
        lines.append(f"Sorties : {a.get('output_video') or '—'}")
        return "\n".join(lines)

    # ------------------------------------------------------------ actions
    def choose_video(self):
        path = filedialog.askopenfilename(
            title="Choisir une vidéo", initialdir=PROJECT_ROOT / "videos",
            filetypes=VIDEO_FILETYPES)
        if path:
            self.set_video(path)

    def set_video(self, path):
        """Vidéo choisie à la main : si elle appartient au catalogue et que la
        configuration actuelle n'est pas la sienne, sa configuration est proposée
        ET appliquée de façon visible (message), jamais silencieusement."""
        self.video_var.set(str(path))
        self.scene_var.set(MANUAL_SCENE)
        self.scene_usage_var.set("")
        self._preview(path)          # avant le message : l'aperçu réécrit la barre d'état
        matching = scenes_for_video(path, self.scenes)
        if matching and config_warning(path, self.config_var.get(), self.scenes):
            scene = matching[0]
            if scene.config_exists:
                self.config_var.set(str(scene.config))
                self.scene_var.set(scene.label())
                self.scene_usage_var.set(scene.usage)
                self.refresh_history()
                self.status_var.set(f"Configuration associée à cette vidéo appliquée : {scene.config.name}")
        elif not matching:
            self.status_var.set(f"Vidéo importée : {Path(path).name}. Pour des vitesses en km/h, "
                                "calibrez la scène dans « Paramètres ».")

    def apply_scene(self, index):
        """Applique la scène n° ``index`` du catalogue (vidéo + configuration).
        Retourne True si appliquée ; fichier manquant -> message, rien n'est changé."""
        if index < 0 or index >= len(self.scenes):
            self.scene_var.set(MANUAL_SCENE)
            self.scene_usage_var.set("")
            return False
        scene = self.scenes[index]
        missing = scene.missing()
        if missing:
            self.scene_var.set(MANUAL_SCENE)
            self.scene_usage_var.set("")
            messagebox.showerror(
                "Scène incomplète",
                f"Impossible d'utiliser la scène « {scene.title} » :\n- " + "\n- ".join(missing)
                + "\n\nLes vidéos ne sont pas versionnées : voir docs/VIDEOS_TEST.md "
                  "(sources et téléchargement).")
            return False
        self.video_var.set(str(scene.video))
        self.config_var.set(str(scene.config))
        self.scene_var.set(scene.label())
        self.scene_usage_var.set(scene.usage + ("  [séquence CONTRÔLÉE]" if scene.controlled else ""))
        self.refresh_history()
        self._preview(str(scene.video))
        return True

    def reload_scenes(self, select_id=None):
        """Recharge le catalogue (après création d'une scène dans Paramètres)."""
        try:
            self.scenes, self._scene_error = load_scenes(), None
        except SceneCatalogError as exc:
            self.scenes, self._scene_error = [], str(exc)
        self.scene_combo["values"] = [MANUAL_SCENE] + [sc.label() for sc in self.scenes]
        if select_id is not None:
            idx = next((i for i, sc in enumerate(self.scenes) if sc.id == select_id), None)
            if idx is not None:
                self.apply_scene(idx)

    def selection_summary(self):
        """Texte « vidéo + configuration » affiché avant le lancement (+ avertissement)."""
        video, config = self.video_var.get().strip(), self.config_var.get().strip()
        parts = [f"Vidéo : {Path(video).name if video else '(aucune)'}",
                 f"Configuration : {Path(config).name if config else '(aucune)'}"]
        if video and not Path(video).is_file():
            parts.append("⚠ vidéo introuvable")
        if config and not Path(config).is_file():
            parts.append("⚠ configuration introuvable")
        warning = config_warning(video, config, self.scenes)
        text = "   •   ".join(parts)
        if warning:
            text += "\n⚠ " + warning
        if self._scene_error:
            text += "\n⚠ " + self._scene_error
        return text, warning

    def _update_selection_info(self):
        # la liste « Scène » suit la paire (vidéo, configuration) réellement choisie
        video, config = self.video_var.get().strip(), self.config_var.get().strip()
        current = next((sc for sc in scenes_for_video(video, self.scenes)
                        if config and same_path(sc.config, config)), None)
        if current is None and self.scene_var.get() != MANUAL_SCENE:
            self.scene_var.set(MANUAL_SCENE)
            self.scene_usage_var.set("")
        text, warning = self.selection_summary()
        self.selection_var.set(text)
        self.selection_label.configure(foreground=theme.ORANGE if warning else theme.MUTED)
        self._update_scene_info(video, config, current)
        if hasattr(self, "settings_page"):
            self.settings_page.on_selection_changed()

    def _selected_config(self, config=None):
        """Configuration validée de la sélection, ou None (absente ou invalide), sans boîte."""
        config = self.config_var.get().strip() if config is None else config
        if not config or not Path(config).is_file():
            return None
        try:
            return load_config(config)
        except ConfigError:
            return None

    def _update_scene_info(self, video, config, scene=None):
        """Fiche affichée avant le lancement (vidéo réellement lue par OpenCV)."""
        if not video:
            self.scene_info_var.set("")
            return
        cfg = self._selected_config(config)
        self.scene_info_var.set(describe_selection(video, cfg, scene))
        # aperçu affiché : redessiner les lignes/zones de la NOUVELLE configuration
        raw = getattr(self, "_preview_raw", None)
        if raw is not None and self._mode == "idle" and same_path(raw[0], video):
            self._show_frame(draw_preview_overlay(raw[1], cfg))

    def choose_config(self):
        if not self.require(auth.CONFIG_CHOOSE):
            return
        path = filedialog.askopenfilename(title="Choisir une configuration", initialdir=PROJECT_ROOT,
                                          filetypes=[("JSON", "*.json")])
        if path:
            self.config_var.set(path)
            self.refresh_history()

    def _preview(self, path):
        if self._mode == "replay":
            self._end_replay()
        cap = cv2.VideoCapture(path)
        ok, frame = cap.read()
        cap.release()
        if ok:
            # aperçu avant lancement : ligne de comptage et zones de la configuration choisie
            self._preview_raw = (path, frame)
            if self._mode == "idle":
                self._clear_live_panel()     # pas de chiffres d'une autre analyse à côté de l'aperçu
            self._show_frame(draw_preview_overlay(frame, self._selected_config()))
            self.status_var.set(f"Aperçu : {Path(path).name}")
            self.video_title.set(f"Aperçu — {Path(path).name}")
        else:
            messagebox.showerror("Vidéo illisible", f"Impossible de lire la vidéo :\n{path}")

    def _load_config(self):
        try:
            return load_config(self.config_var.get())
        except ConfigError as exc:
            messagebox.showerror("Erreur de configuration", str(exc))
            return None

    def start_analysis(self):
        if not self.require(auth.ANALYSIS_RUN):
            return
        video = self.video_var.get().strip()
        if not video or not Path(video).exists():
            messagebox.showerror("Vidéo manquante", "Sélectionnez une vidéo existante."
                                 + (f"\nIntrouvable : {video}" if video else ""))
            return
        warning = config_warning(video, self.config_var.get().strip(), self.scenes)
        if warning and not messagebox.askyesno(
                "Configuration non prévue pour cette vidéo",
                warning + "\n\nLancer quand même avec cette configuration ?"):
            self.status_var.set("Lancement annulé : choisissez la scène ou la configuration adaptée.")
            return
        cfg = self._load_config()
        if cfg is None:
            return
        # préférence d'affichage : vitesses estimées visibles (marquées « ~ … est. »)
        cfg = app_settings.session_config(cfg, self.settings)
        if self._mode == "replay":
            self._end_replay()
        # aucun déchet Tk ne doit rester pour le ramasse-miettes du thread d'analyse
        release_tk_garbage()
        try:
            session = self.controller.start(video, cfg)
        except Exception as exc:
            messagebox.showerror("Démarrage impossible", str(exc))
            return
        self.model_note.configure(text=model_classes_note(cfg.get("model_path")))
        if hasattr(session, "display_layers"):
            session.display_layers = {k: bool(v.get()) for k, v in self.layer_vars.items()}
        self._mode = "analysis"
        self._preview_raw = None             # l'image affichée sera celle de l'analyse
        self._current_analysis = None
        self._speed_mode = speed_display_mode(cfg)
        self._clear_live_panel("Chargement du modèle…")
        self.start_btn.state(["disabled"])
        self.stop_btn.state(["!disabled"])
        self.pause_btn.state(["!disabled"])
        self.replay_btn.state(["disabled"])
        self._set_pause_label(False)
        is_manual = isinstance(session.traffic_light, ManualTrafficLight)
        if is_manual:
            self.manual_frame.pack(fill="x", pady=2, after=self.light_info)
        else:
            self.manual_frame.pack_forget()
        self._set_run_state("Analyse en cours", theme.GREEN)
        self.status_var.set(f"Analyse en cours… (chargement du modèle) — {Path(video).name} "
                            f"avec {Path(self.config_var.get()).name}")
        _logger().info("Analyse lancée : %s (config %s)", video, self.config_var.get())

    def _clear_live_panel(self, perf_text=""):
        """Aucune valeur d'une analyse précédente ne reste affichée (KPI, tableaux,
        progression) : au lancement, et à l'aperçu d'une nouvelle sélection. Les
        résultats restent consultables dans Historique et le tableau de bord."""
        for tree in (self.alert_tree, self.class_tree, self.vehicle_tree):
            tree.delete(*tree.get_children())
        self._vehicle_rows = {}
        self._hide_banners()
        for var in (self.kpi_total, self.kpi_active, self.kpi_light, self.kpi_cong):
            var.set("—")
        for label in (self.kpi_light_label, self.kpi_cong_label):
            label.configure(foreground="")       # couleur du style KpiValue
        self.perf_var.set(perf_text)
        self.direction_var.set("Sens : —")
        self.light_info.configure(text="")
        self.alert_note.set("")
        self.speed_note.set(SPEED_NOTE_IDLE)
        self.two_wheeler_var.set("")
        self.limit_note.set("")
        self.progress["value"] = 0

    def _set_run_state(self, text, color):
        self.run_state.set(text)
        self.run_dot.configure(fg=color)

    def _set_pause_label(self, paused):
        glyph = self.fonts.glyph("play" if paused else "pause")
        text = "Reprendre" if paused else "Pause"
        self.pause_btn.configure(text=f"{glyph}  {text}" if glyph else text)

    def toggle_pause(self):
        if self._mode == "analysis" and self.controller.is_running():
            if self.controller.paused:
                self.controller.resume()
                self._set_pause_label(False)
                self._set_run_state("Analyse en cours", theme.GREEN)
                self.status_var.set("Analyse reprise.")
            else:
                self.controller.pause()
                self.video_title.set(self.video_title.get() + "  (en pause)")
                self._set_pause_label(True)
                self._set_run_state("Analyse en pause", theme.ORANGE)
                self.status_var.set("Analyse en pause (cliquez sur « Reprendre »).")
        elif self._mode == "replay":
            self.player.toggle()

    def stop_current(self):
        if self._mode == "replay":
            self._end_replay()
            self.status_var.set("Lecture arrêtée.")
        else:
            self.stop_analysis()

    def toggle_fullscreen(self, value=None):
        """Plein écran : la vidéo occupe tout l'écran (Échap pour quitter)."""
        value = (not self._fullscreen) if value is None else bool(value)
        if value == self._fullscreen:
            return
        self._fullscreen = value
        if value:
            self.show_page("supervision")
            self.sidebar.pack_forget()
            self.status_bar.pack_forget()
            self.source_card.pack_forget()
            self.supervision_page.winfo_children()[0].pack_forget()       # en-tête de page
            self.sup_paned.forget(self.sup_side)
            self.fullscreen_btn.configure(text=f"{self.fonts.glyph('fullscreen')}  Quitter (Échap)")
        else:
            self.sidebar.pack(side="left", fill="y", before=self.main_area)
            self.status_bar.pack(fill="x", side="bottom", before=self.notebook)
            header = self.supervision_page.winfo_children()[0]
            self.source_card.pack(fill="x", before=self.progress.master)
            header.pack(fill="x", pady=(0, 12), before=self.source_card)
            self.sup_paned.add(self.sup_side, weight=0)
            self.fullscreen_btn.configure(text=f"{self.fonts.glyph('fullscreen')}  Plein écran")
        self.attributes("-fullscreen", value)

    # ------------------------------------------------------------ relecture
    def replay_analysis(self, analysis_id=None, start_s=0.0):
        if not self.require(auth.ANALYSIS_RUN):
            return False
        """Relit la vidéo annotée d'une analyse (la dernière si ``analysis_id`` est None)."""
        if self.controller.is_running():
            messagebox.showinfo("Lecture", "Attendez la fin de l'analyse en cours (ou arrêtez-la).")
            return False
        db = self._db()
        if db is None:
            return False
        with db:
            analyses = db.list_analyses()
            if analysis_id is None:
                analysis_id = self._current_analysis or (analyses[0]["id"] if analyses else None)
            a = db.get_analysis(analysis_id) if analysis_id is not None else None
        if not a:
            messagebox.showinfo("Lecture", "Aucune analyse enregistrée à relire.")
            return False
        annotated = resolve_path(a["output_video"]) if a.get("output_video") else None
        if annotated and annotated.exists():
            path, note = annotated, f"Vidéo annotée — analyse n°{a['id']}"
        else:
            path = resolve_path(a["video_path"])
            note = f"Vidéo SOURCE (non annotée : output.save_video désactivé) — analyse n°{a['id']}"
        self.show_page("supervision")
        if not self.player.open(path, start_s):
            messagebox.showerror("Lecture", f"Impossible de lire la vidéo :\n{path}")
            return False
        self._mode = "replay"
        self.replay_info.set(note)
        self.video_title.set(f"Relecture — analyse n°{a['id']}")
        self.seek_scale.configure(to=max(self.player.duration_s, 0.1))
        if not self.seek_row.winfo_manager():
            self.seek_row.pack(side="bottom", fill="x", pady=(6, 0), before=self.video_label)
        self.stop_btn.state(["!disabled"])
        self.pause_btn.state(["!disabled"])
        self.status_var.set(f"Lecture : {Path(path).name} à partir de {fmt_time(start_s)}")
        return True

    def _end_replay(self):
        self.player.close()
        self._mode = "idle"
        if self.seek_row.winfo_manager():
            self.seek_row.pack_forget()
        self.replay_info.set("")
        self.stop_btn.state(["disabled"])
        self.pause_btn.state(["disabled"])
        self._set_pause_label(False)

    def _on_player_update(self, position, duration, playing):
        if not self._seeking:
            self.seek_var.set(position)
        self.seek_time.set(f"{fmt_time(position)} / {fmt_time(duration)}")
        self._set_pause_label(not playing)

    def _on_seek_drag(self, _value):
        self._seeking = True

    def _seek_release(self):
        self._seeking = False
        if self._mode == "replay":
            self.player.seek(self.seek_var.get())

    def play_event_sequence(self):
        """Séquence de l'événement sélectionné : 2 s avant l'alerte."""
        sel = self.event_tree.selection()
        if not sel:
            messagebox.showinfo("Événements", "Sélectionnez d'abord un événement.")
            return
        e = self._events.get(sel[0])
        if e:
            self.replay_analysis(e["analysis_id"], max(0.0, (e["video_time_s"] or 0) - 2.0))

    # ------------------------------------------------------------ alertes
    def _hide_banners(self):
        for banner in (self.wrong_way_banner, self.speeding_banner, self.indicative_banner):
            banner.configure(text="")
            banner.pack_forget()

    def _show_banner(self, banner, text):
        banner.configure(text=text)
        if not banner.winfo_manager():
            banner.pack(fill="x", pady=(0, 4), before=self.video_label)

    def _alert_banner(self, e):
        """Bandeau de la DERNIÈRE alerte de contresens / d'excès de vitesse."""
        tid = e["track_id"] if e["track_id"] is not None else "—"
        if e["event_type"] == WRONG_WAY:
            self._show_banner(self.wrong_way_banner,
                              f"⚠ Véhicule à contresens (potentiel) — #{tid} {e['vehicle_class'] or ''} "
                              f"à {fmt_time(e['timestamp'])} : {event_detail_text(e)}")
        elif e["event_type"] == SPEEDING:
            self._show_banner(self.speeding_banner,
                              f"⚠ Excès de vitesse (potentiel) — #{tid} {e['vehicle_class'] or ''} "
                              f"à {fmt_time(e['timestamp'])} : "
                              f"{event_detail_text(e, self._speed_mode)}")
        elif e["event_type"] == SPEEDING_INDICATIVE:
            self._show_banner(self.indicative_banner,
                              f"⚠ Dépassement potentiel INDICATIF — #{tid} {e['vehicle_class'] or ''} "
                              f"à {fmt_time(e['timestamp'])} : "
                              f"{event_detail_text(e, self._speed_mode)} — calibration non vérifiée, "
                              "PAS un excès confirmé")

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
        if latest is not None and self._mode != "replay":
            frame, state = latest
            self._show_frame(frame)
            self._update_dashboard(state)
        for kind, payload in self.controller.drain():
            if kind == "events":
                for e in payload:
                    shown_kmh = ("—" if e["event_type"] == WRONG_WAY
                                 else fmt_speed_mode(e["speed_kmh"], self._speed_mode))
                    self.alert_tree.insert("", 0, tags=(e["event_type"],), values=(
                        fmt_time(e["timestamp"]), SHORT_LABELS.get(e["event_type"], e["event_type"]),
                        e["track_id"] if e["track_id"] is not None else "—",
                        e["vehicle_class"] or "—", shown_kmh,
                        event_detail_text(e, self._speed_mode)))
                    self._alert_banner(e)
            elif kind == "done":
                self._finish(payload)
            elif kind == "error":
                self._finish(None)
                messagebox.showerror("Erreur d'analyse", payload)
        self._poll_job = self.after(self.POLL_MS, self._poll)

    def _finish(self, result):
        self._mode = "idle"
        self.start_btn.state(["!disabled"])
        self.stop_btn.state(["disabled"])
        self.pause_btn.state(["disabled"])
        self.replay_btn.state(["!disabled"])
        self._set_pause_label(False)
        if result:
            status_fr = {"completed": "terminée", "stopped": "arrêtée", "error": "en erreur"}
            self.status_var.set(
                f"Analyse n°{result['analysis_id']} {status_fr.get(result['status'], result['status'])} : "
                f"{result['frames_processed']} images, {result['total']} véhicules comptés. "
                f"Résultats : {result['output_dir']}")
            self._set_run_state(f"Dernière analyse : n°{result['analysis_id']} "
                                f"{status_fr.get(result['status'], result['status'])}", theme.ACCENT)
            quality = result.get("quality") or {}
            if quality.get("possible_double_counts"):
                self.status_var.set(self.status_var.get() + f"  ⚠ {quality['possible_double_counts']} "
                                    "double(s) comptage(s) possible(s) : voir Historique.")
            _logger().info("Analyse terminée : %s", result)
        else:
            self.status_var.set("Analyse interrompue par une erreur.")
            self._set_run_state("Analyse interrompue (erreur)", theme.RED)
        # le tableau de bord passe sur l'analyse qui vient de se terminer.
        # Rafraîchissement AUTOMATIQUE : jamais de boîte modale (une fenêtre
        # « Aucune analyse enregistrée » bloquait la fin d'analyse quand aucune
        # analyse n'était enregistrée dans la base de la configuration courante).
        analysis_id = result.get("analysis_id") if result else None
        if analysis_id is not None:
            self._current_analysis = analysis_id
        self.refresh_history(select_analysis_id=analysis_id)
        if analysis_id is not None:
            self.refresh_stats(interactive=False)

    def _show_frame(self, frame, label=None):
        from PIL import Image, ImageTk
        label = label or self.video_label
        w = max(label.winfo_width() - 4, 320)
        h = max(label.winfo_height() - 4, 180)
        fh, fw = frame.shape[:2]
        scale = min(w / fw, h / fh)
        size = (max(1, int(fw * scale)), max(1, int(fh * scale)))
        interp = cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR
        rgb = cv2.cvtColor(cv2.resize(frame, size, interpolation=interp), cv2.COLOR_BGR2RGB)
        photo = ImageTk.PhotoImage(Image.fromarray(rgb))
        label.configure(image=photo, text="")
        label.image = photo          # chaque zone d'image garde sa propre référence
        if label is self.video_label:
            self._photo = photo
            self._last_video_frame = frame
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
            extra = f"Feu — source : {light['source']}"
            if light["source"] == "hsv":
                extra += f" (brut : {STATE_LABELS_FR[light['raw_state']]}, score {light['score']:.3f})"
            elif light["source"] in ("schedule", "manual"):
                extra += " (feu SIMULÉ : pas une lecture de la vidéo)"
            if s.get("undetermined_crossings"):
                extra += f" • franchissements feu inconnu : {s['undetermined_crossings']}"
            self.light_info.configure(text=extra)
        else:
            self.kpi_light.set("désactivé")
            self.kpi_light_label.configure(foreground=theme.MUTED)
            self.light_info.configure(text="Feu non configuré (traffic_light.mode = off)")
        level = s["congestion"]["level"]
        self.kpi_cong.set(level + (" ⚠" if s["congestion"]["congested"] else ""))
        self.kpi_cong_label.configure(foreground=CONGESTION_HEX.get(level, theme.TEXT))
        self.class_tree.delete(*self.class_tree.get_children())
        for cls, n in sorted(s["by_class"].items()):
            label = "bicycle (modèle externe)" if cls == "bicycle" else cls
            self.class_tree.insert("", "end", values=(label, n))
        status = s.get("two_wheeler_status")
        if s.get("bicycle_mode"):
            note = (f"Vérification des deux-roues : {status}. Mode « vélos comptés à part » ACTIF : "
                    "« bicycle » = « motorbike » de best.pt jugé vélo par le modèle externe, "
                    "compté une seule fois (retiré de motorbike).")
        elif not status or status == "désactivée":
            note = ""
        else:
            note = (f"Vérification des deux-roues : {status}. Mention « ext. » = avis du "
                    "modèle externe ; la catégorie comptée reste celle de best.pt.")
        self.two_wheeler_var.set(note)
        bd = s["by_direction"]
        self.direction_var.set(f"Sens : vers le bas {bd.get('down', 0)} • vers le haut {bd.get('up', 0)}")
        perf = f"Image {s['frame'] + 1}"
        if s.get("frame_count"):
            perf += f"/{s['frame_count']}"
        perf += f" • t = {s['time_s']:.1f} s"
        if s.get("video_fps"):
            perf += f" • vidéo {s['video_fps']:g} img/s"
        if s.get("processing_fps"):
            perf += f" • traitement {s['processing_fps']:.1f} img/s"
        self.perf_var.set(perf)
        if s.get("progress") is not None:
            self.progress["value"] = s["progress"]
        self.status_var.set(f"Analyse n°{s['analysis_id']} en cours…")
        self.video_title.set(f"En direct — analyse n°{s['analysis_id']}"
                             + ("  (en pause)" if self.controller.paused else ""))
        mode = s.get("speed_mode", self._speed_mode)
        self._speed_mode = mode
        shown = mode != SPEED_MODE_MASKED
        self.alert_note.set(speed_alert_note(s))
        if not s["speed_available"]:
            self.speed_note.set("Aucune calibration configurée : vitesses indisponibles (pas de km/h "
                                "sans calibration). Calibrez la scène dans « Paramètres ».")
        elif not s["calibration_verified"] and not shown:
            self.speed_note.set("Calibration non validée : vitesses en km/h masquées (estimations non fiables, "
                                "conservées seulement dans tracks.csv, la base et les exports CSV). "
                                "Paramètres > « Afficher les vitesses estimées » pour les voir.")
        elif not s["calibration_verified"]:
            self.speed_note.set("Calibration NON vérifiée : valeurs marquées * (et « ~ … est. » sur la "
                                "vidéo) = estimations NON validées, pas des vitesses mesurées.")
        else:
            self.speed_note.set("Calibration déclarée vérifiée : vitesses calibrées.")
        self.limit_note.set(speed_limit_text(s.get("speed_limit")))
        for v in s["vehicles"]:
            category = v["vehicle_class"]
            if v.get("two_wheeler") and category == "motorbike":   # avis externe : boîtes motorbike
                category += f" ({TWO_WHEELER_FR.get(v['two_wheeler'], v['two_wheeler'])}, ext.)"
            values = (v["track_id"], category, DIRECTION_FR.get(v["direction"], v["direction"]),
                      "oui" if v["counted"] else "non",
                      # même valeur que l'étiquette de la vidéo (lissée, dernière mesure)
                      fmt_speed_mode(v.get("displayed_speed_kmh"), mode),
                      fmt_speed_mode(v["max_speed_kmh"], mode), fmt_speed_mode(v["median_speed_kmh"], mode),
                      vehicle_speed_status(v, s["speed_available"], s["calibration_verified"], mode),
                      v["n_speed_samples"], fmt_time(v["first_time_s"]), fmt_time(v["last_time_s"]))
            iid = self._vehicle_rows.get(v["track_id"])
            if iid and self.vehicle_tree.exists(iid):
                self.vehicle_tree.item(iid, values=values)
            else:
                self._vehicle_rows[v["track_id"]] = self.vehicle_tree.insert("", 0, values=values)

    # ------------------------------------------------------------ historique (données)
    def _db(self):
        cfg = self._load_config()
        if cfg is None:
            return None
        return Database(resolve_path(cfg["output"]["db_path"]))

    def _selected_analysis(self):
        sel = self.analysis_tree.selection()
        return int(self.analysis_tree.item(sel[0], "values")[0]) if sel else None

    def _controlled_videos(self):
        return [sc.video for sc in self.scenes if sc.controlled]

    def refresh_history(self, select_analysis_id=None):
        """Recharge l'historique. Tableau de bord : ``select_analysis_id`` si
        fourni, sinon l'analyse déjà choisie si elle existe encore, sinon la plus
        récente. Le libellé est toujours reconstruit (le statut a pu changer)."""
        db = self._db()
        if db is None:
            return
        with db:
            analyses = db.list_analyses()
            all_events = db.list_events()
        classes = sorted({e["vehicle_class"] for e in all_events if e["vehicle_class"]})
        n_events = {}
        for e in all_events:
            n_events[e["analysis_id"]] = n_events.get(e["analysis_id"], 0) + 1
        selected = self._selected_analysis()
        query = self.history_search.get().strip().lower()
        wanted_status = self.history_status.get()
        self.analysis_tree.delete(*self.analysis_tree.get_children())
        shown = 0
        for a in analyses:
            status_fr = analysis_status_fr(a)
            if query and query not in f"{a['id']} {a['video_path']} {a['started_at']}".lower():
                continue
            if wanted_status not in ("", "Tous") and status_fr != wanted_status:
                continue
            quality = analysis_quality(a)
            q_text = ("—" if not quality else
                      f"{len(quality.get('duplicate_pairs', []))} paire(s)"
                      + (f", {quality['possible_double_counts']} compt. x2"
                         if quality.get("possible_double_counts") else "")
                      + (f", {len(quality['suppressed_double_counts'])} évité(s)"
                         if quality.get("suppressed_double_counts") else ""))
            iid = self.analysis_tree.insert("", "end", values=(
                a["id"], (a["started_at"] or "").replace("T", " "), Path(a["video_path"]).name, status_fr,
                a["frames_processed"], a["total_count"], a["light_mode"], a["calibration_status"],
                n_events.get(a["id"], 0), q_text))
            shown += 1
            if a["id"] == selected:
                self.analysis_tree.selection_set(iid)
        self._stripe(self.analysis_tree)
        self.history_count.set(f"{shown} analyse(s) affichée(s) sur {len(analyses)}")
        self.filter_class["values"] = ["Toutes"] + classes
        labels = [f"{a['id']} — {Path(a['video_path']).name} ({a['status']})" for a in analyses]
        self._analyses = dict(zip(labels, [a["id"] for a in analyses]))
        self.event_analysis["values"] = [ALL_ANALYSES] + labels
        sel_label = next((k for k, v in self._analyses.items() if v == self._selected_analysis()),
                         ALL_ANALYSES)
        self.event_analysis.set(sel_label)
        if hasattr(self, "explain_tab"):
            self.explain_tab.refresh_analyses(analyses)
            self.assistant_tab.refresh_analyses(analyses)
        ids = [a["id"] for a in analyses]
        wanted = select_analysis_id if select_analysis_id is not None else self._stats_analysis_id()
        self.stats_analysis["values"] = labels
        if labels:
            self.stats_analysis.current(ids.index(wanted) if wanted in ids else 0)
        else:
            self.stats_analysis.set("")
        self.recent_tree.delete(*self.recent_tree.get_children())
        for a in analyses[:8]:
            self.recent_tree.insert("", "end", values=(
                a["id"], Path(a["video_path"]).name, analysis_status_fr(a),
                a["total_count"], n_events.get(a["id"], 0)))
        self._stripe(self.recent_tree)
        self.refresh_events()

    def _event_filters(self):
        type_label = self.filter_type.get()
        event_type = next((k for k, v in EVENT_LABELS_FR.items() if v == type_label), None)
        cls = self.filter_class.get()
        status = self.filter_status.get()
        return dict(analysis_id=self._selected_analysis(), event_type=event_type,
                    vehicle_class=None if cls in ("", "Toutes") else cls,
                    review_status=None if status in ("", "Tous") else status)

    def _filtered_events(self, db):
        events = db.list_events(**self._event_filters())
        analyses = {a["id"]: a for a in db.list_analyses()}
        controlled = self._controlled_videos()
        nature = self.filter_nature.get()
        out = []
        for e in events:
            n = event_nature(e, analyses.get(e["analysis_id"]), controlled)
            if nature in ("", "Toutes") or n == nature:
                out.append((e, n))
        return out, analyses

    def refresh_events(self):
        db = self._db()
        if db is None:
            return
        with db:
            rows, analyses = self._filtered_events(db)
        self._events = {str(e["id"]): e for e, _ in rows}
        self._event_modes = {}
        self.event_tree.delete(*self.event_tree.get_children())
        for e, nature in rows:
            a = analyses.get(e["analysis_id"])
            mode = analysis_speed_mode(a) if a else SPEED_MODE_MASKED
            self._event_modes[e["analysis_id"]] = mode
            self.event_tree.insert("", "end", iid=str(e["id"]), tags=(e["event_type"],), values=(
                e["id"], fmt_time(e["video_time_s"]), EVENT_LABELS_FR.get(e["event_type"], e["event_type"]),
                e["track_id"] if e["track_id"] is not None else "—", e["vehicle_class"] or "—",
                fmt_speed_mode(e["speed_kmh"], mode),
                fmt_speed(e["speed_limit_kmh"]),
                STATE_LABELS_FR.get(e["light_state"], "—") if e["light_state"] else "—",
                e["review_status"], event_detail_text(e, mode), nature))
        self._stripe(self.event_tree)
        self.event_count.set(f"{len(rows)} événement(s)")

    def show_capture(self):
        sel = self.event_tree.selection()
        if not sel:
            return
        e = self._events.get(sel[0])
        if e:
            values = self.event_tree.item(sel[0], "values")
            self.event_summary.set(event_vehicle_card(e, self._event_modes.get(e["analysis_id"],
                                                                               SPEED_MODE_MASKED),
                                                      nature=values[10]))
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
        if not self.require(auth.ALERTS_REVIEW):
            return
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
        # la liste est rechargée : garder la sélection (sinon « Expliquer cet
        # événement » ou une 2e revue exigent de resélectionner la ligne)
        kept = [iid for iid in sel if self.event_tree.exists(iid)]
        if kept:
            self.event_tree.selection_set(kept)
            self.event_tree.see(kept[0])

    def _ask_csv(self, default_name):
        return filedialog.asksaveasfilename(title="Exporter en CSV", defaultextension=".csv",
                                            initialdir=PROJECT_ROOT / "results", initialfile=default_name,
                                            filetypes=[("CSV", "*.csv")])

    def _ask_pdf(self, default_name):
        return filedialog.asksaveasfilename(title="Rapport PDF", defaultextension=".pdf",
                                            initialdir=PROJECT_ROOT / "results", initialfile=default_name,
                                            filetypes=[("PDF", "*.pdf")])

    def export_events(self):
        if not self.require(auth.REPORTS_EXPORT):
            return
        db = self._db()
        if db is None:
            return
        with db:
            rows, analyses = self._filtered_events(db)
        events = [e for e, _ in rows]
        calib = {aid: a["calibration_status"] for aid, a in analyses.items()}
        path = self._ask_csv("evenements.csv")
        if path:
            stats.export_events_csv(events, path, calibration_status=calib)
            messagebox.showinfo("Export CSV", f"{len(events)} événements exportés :\n{path}")

    def export_vehicles(self):
        if not self.require(auth.REPORTS_EXPORT):
            return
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

    def export_report_pdf(self):
        if not self.require(auth.REPORTS_EXPORT):
            return
        """Rapport PDF de l'analyse affichée (tableau de bord) ou sélectionnée (historique)."""
        current = self._current_page()
        aid = self._selected_analysis() if current == "history" else self._stats_analysis_id()
        if aid is None:
            messagebox.showinfo("Rapport PDF", "Aucune analyse sélectionnée.")
            return
        db = self._db()
        if db is None:
            return
        with db:
            analysis = db.get_analysis(aid)
            vehicles = db.list_vehicles(aid)
            events = db.list_events(analysis_id=aid)
        path = self._ask_pdf(f"rapport_analyse_{aid}.pdf")
        if path:
            try:
                period = max(1, int(self.period_var.get()))
            except (tk.TclError, ValueError):
                period = 60
            controlled = self._controlled_videos()
            natures = {e["id"]: event_nature(e, analysis, controlled) for e in events}
            stats.export_report_pdf(path, analysis, vehicles, events, period,
                                    speed_mode=analysis_speed_mode(analysis),
                                    quality=analysis_quality(analysis), natures=natures,
                                    report_text=self._analysis_report(analysis, vehicles, events))
            messagebox.showinfo("Rapport PDF", f"Rapport enregistré :\n{path}")

    def open_output_dir(self):
        analysis_id = self._selected_analysis()
        cfg = self._load_config()
        if cfg is None:
            return
        target = resolve_path(cfg["output"]["dir"])
        if analysis_id is not None and (target / f"analysis_{analysis_id:04d}").exists():
            target = target / f"analysis_{analysis_id:04d}"
        target.mkdir(parents=True, exist_ok=True)
        self._open_path(target)

    @staticmethod
    def _open_path(target):
        if sys.platform == "win32":
            os.startfile(target)  # noqa: S606 (ouverture avec l'application Windows associée)
        else:
            subprocess.Popen(["xdg-open", str(target)])

    def explain_selected_event(self):
        sel = self.event_tree.selection()
        if not sel:
            messagebox.showinfo("Historique", "Sélectionnez d'abord un événement.")
            return
        self.explain_tab.show_event(int(sel[0]))
        self.notebook.select(self.explain_tab.frame)

    # ------------------------------------------------------------ statistiques
    def _stats_analysis_id(self):
        value = self.stats_analysis.get()
        return int(value.split(" ")[0]) if value else None

    def _stats_data(self, interactive=True):
        """``interactive=False`` (rafraîchissement automatique) : pas de boîte
        modale si aucune analyse n'est enregistrée, seulement le texte de la page."""
        analysis_id = self._stats_analysis_id()
        if analysis_id is None:
            if interactive:
                messagebox.showinfo("Statistiques", "Aucune analyse enregistrée.")
            else:
                self.stats_text.set("Aucune analyse enregistrée dans la base de la configuration courante.")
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

    def refresh_stats(self, interactive=True):
        data = self._stats_data(interactive)
        if data is None:
            self._reset_kpis()
            return
        analysis_id, analysis, vehicles, events, period = data
        counted = [v for v in vehicles if v["counted"]]
        speed = stats.speed_summary(vehicles)
        txt = (f"Analyse n°{analysis_id} — {Path(analysis['video_path']).name} — statut {analysis['status']}\n"
               f"Véhicules suivis : {len(vehicles)} • comptés (ligne) : {len(counted)} • "
               f"événements : {len(events)} {stats.stats_by_type(events) if events else ''}\n")
        counts = stats.alert_counts(events)
        txt += (f"Alertes (rubriques séparées) : excès de vitesse (calibration vérifiée) "
                f"{counts['excès_de_vitesse_calibration_vérifiée']} • vitesses indicatives "
                f"(non validées, pas des infractions) {counts['vitesses_indicatives_non_validées']} • "
                f"contresens {counts['contresens_potentiels']} • feu rouge "
                f"{counts['feux_rouges_potentiels']}\n")
        mode = analysis_speed_mode(analysis)
        if speed["n_vehicles_with_speed"] and mode == SPEED_MODE_UNVERIFIED:
            txt += (f"Vitesses médianes par véhicule ({speed['n_vehicles_with_speed']} véhicules), "
                    "ESTIMATIONS NON VALIDÉES (* = calibration non vérifiée) : "
                    f"moyenne {fmt_speed(speed['mean_kmh'], True, False)} km/h, "
                    f"médiane {fmt_speed(speed['median_kmh'], True, False)}, "
                    f"max {fmt_speed(speed['max_kmh'], True, False)}")
        elif speed["n_vehicles_with_speed"] and mode == SPEED_MODE_MASKED:
            txt += ("Vitesses : masquées — calibration non validée "
                    f"(statut : {analysis['calibration_status']}). Estimations brutes dans les exports CSV.")
        elif speed["n_vehicles_with_speed"]:
            txt += (f"Vitesses médianes par véhicule ({speed['n_vehicles_with_speed']} véhicules) : "
                    f"moyenne {speed['mean_kmh']} km/h, médiane {speed['median_kmh']}, max {speed['max_kmh']}"
                    f" — calibration : {analysis['calibration_status']}")
        else:
            txt += "Vitesses : indisponibles (aucune calibration ou aucune mesure)."
        self.stats_text.set(txt)
        self._update_kpis(analysis, vehicles, counted, events, speed, mode, counts)
        self.dashboard_page.subtitle.set(
            f"Analyse n°{analysis_id} — {Path(analysis['video_path']).name} — "
            f"{analysis_status_fr(analysis)}. Données réelles de la base.")
        self._draw_charts(counted, events, vehicles, period, analysis)

    def _reset_kpis(self):
        for var, _label, sub in (self.dash_counted, self.dash_tracked, self.dash_speed_mean,
                                 self.dash_speed_max, self.dash_alerts, self.dash_quality):
            var.set("—")
            sub.set("")

    def _update_kpis(self, analysis, vehicles, counted, events, speed, mode, counts):
        by_dir = stats.count_by(counted, "direction")
        self.dash_counted[0].set(str(len(counted)))
        self.dash_counted[2].set("ligne de comptage • " + (" / ".join(
            f"{DIRECTION_FR.get(k, k)} {n}" for k, n in sorted(by_dir.items(), key=str)) or "—"))
        self.dash_tracked[0].set(str(len(vehicles)))
        by_class = stats.count_by(vehicles, "vehicle_class")
        self.dash_tracked[2].set(", ".join(f"{k} {n}" for k, n in sorted(by_class.items())) or "—")
        if not speed["n_vehicles_with_speed"]:
            for kpi in (self.dash_speed_mean, self.dash_speed_max):
                kpi[0].set("—")
                kpi[2].set("aucune mesure (scène non calibrée ?)")
        elif mode == SPEED_MODE_MASKED:
            for kpi in (self.dash_speed_mean, self.dash_speed_max):
                kpi[0].set("masquée")
                kpi[2].set("calibration non validée")
        else:
            est = mode != SPEED_MODE_VERIFIED
            pre = "~" if est else ""
            self.dash_speed_mean[0].set(f"{pre}{speed['mean_kmh']:.0f} km/h")
            self.dash_speed_max[0].set(f"{pre}{speed['max_kmh']:.0f} km/h")
            note = (f"estimation (calibration non vérifiée) • {speed['n_vehicles_with_speed']} véh."
                    if est else f"calibrée • {speed['n_vehicles_with_speed']} véhicules")
            self.dash_speed_mean[2].set("moyenne des médianes • " + note)
            self.dash_speed_max[2].set("max des médianes • " + note)
        total = len(events)
        self.dash_alerts[0].set(str(total))
        parts = [f"contresens {counts['contresens_potentiels']}",
                 f"feu rouge {counts['feux_rouges_potentiels']}",
                 f"excès {counts['excès_de_vitesse_calibration_vérifiée']}",
                 f"indicatives {counts['vitesses_indicatives_non_validées']}",
                 f"congestion {sum(1 for e in events if e['event_type'] == CONGESTION)}"]
        self.dash_alerts[2].set(" • ".join(parts))
        self.dash_alerts[1].configure(foreground=theme.ORANGE if total else theme.TEXT)
        quality = analysis_quality(analysis)
        if quality:
            n = quality.get("possible_double_counts", 0)
            pairs = len(quality.get("duplicate_pairs", []))
            self.dash_quality[0].set(str(n))
            self.dash_quality[1].configure(foreground=theme.GREEN if not n else theme.ORANGE)
            self.dash_quality[2].set(
                f"double(s) comptage(s) possible(s) (paires d'ID superposées, à vérifier) • "
                f"{pairs} paire(s) suspecte(s) au total" if pairs else
                "aucune double détection suspectée")
            avoided = len(quality.get("suppressed_double_counts") or {})
            if avoided:
                self.dash_quality[2].set(self.dash_quality[2].get()
                                         + f" • {avoided} double(s) évité(s) par la garde")
        else:
            self.dash_quality[0].set("—")
            self.dash_quality[1].configure(foreground=theme.TEXT)
            self.dash_quality[2].set("diagnostic indisponible (ancienne analyse)")

    def _draw_charts(self, counted, events, vehicles, period, analysis=None):
        try:
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            from matplotlib.figure import Figure
        except ImportError:
            self.stats_text.set(self.stats_text.get() + "\n(matplotlib absent : graphiques indisponibles)")
            return
        if self._canvas:
            self._canvas.get_tk_widget().destroy()
            self._canvas = None
            release_tk_garbage()        # ancien graphique libéré ici, pas dans le thread d'analyse
        fig = Figure(figsize=(10, 5.4), dpi=90)
        ax1, ax2, ax3, ax4 = (fig.add_subplot(2, 2, i) for i in range(1, 5))
        theme.style_figure(fig, (ax1, ax2, ax3, ax4))
        from matplotlib.ticker import MaxNLocator
        by_class = stats.count_by(counted, "vehicle_class")
        ax1.bar(list(by_class), list(by_class.values()), color=theme.ACCENT, width=0.6)
        ax1.set_title("Véhicules comptés par catégorie")
        by_dir = stats.count_by(counted, "direction")
        ax2.bar([DIRECTION_FR.get(k, str(k)) for k in by_dir], list(by_dir.values()),
                color="#818cf8", width=0.5)
        ax2.set_title("Véhicules comptés par sens")
        # 30/12/2026 : les 5 types sont toujours affichés (0 compris) ; un type dont la
        # règle est inactive sur la scène porte sa raison, au lieu d'un graphique vide.
        by_type = stats.stats_by_type(events)
        try:
            scene_cfg = json.loads((analysis or {}).get("config_json") or "null")
        except ValueError:
            scene_cfg = None
        availability = stats.alert_availability(scene_cfg)
        types = list(stats.ALERT_TYPES_ORDER) + [k for k in by_type if k not in stats.ALERT_TYPES_ORDER]
        values = [by_type.get(k, 0) for k in types]
        ypos = list(range(len(types)))[::-1]
        ax3.barh(ypos, values, height=0.55,
                 color=[EVENT_ROW_COLORS.get(k, CONGESTION_HEX.get("dense") if k == CONGESTION
                                             else theme.MUTED) for k in types])
        ax3.set_yticks(ypos)
        ax3.set_yticklabels([SHORT_LABELS.get(k, k) for k in types])
        xmax = max(values + [1])
        ax3.set_xlim(0, xmax * 1.25 + 0.5)
        for y, k, v in zip(ypos, types, values):
            reason = availability.get(k)
            text = f"{v}" if v or not reason else f"0 — règle inactive : {reason}"
            ax3.text(v + xmax * 0.02, y, " " + text, va="center", fontsize=7,
                     color=theme.TEXT if v else theme.MUTED)
        ax3.set_title(f"Alertes potentielles par type ({sum(values)} au total)")
        ax3.grid(axis="x", color=theme.BORDER, alpha=0.8, linewidth=0.6)
        ax3.grid(axis="y", visible=False)
        ax3.xaxis.set_major_locator(MaxNLocator(integer=True))
        traffic = stats.traffic_by_period(vehicles, period)
        if traffic:
            starts = list(traffic)
            classes = sorted({c for g in traffic.values() for c in g})
            bottom = [0] * len(starts)
            x = [stats.period_label(s, period) for s in starts]
            for i, cls in enumerate(classes):
                vals = [traffic[s].get(cls, 0) for s in starts]
                ax4.bar(x, vals, bottom=bottom, label=cls,
                        color=theme.CHART_COLORS[i % len(theme.CHART_COLORS)])
                bottom = [b + v for b, v in zip(bottom, vals)]
            legend = ax4.legend(fontsize=7, facecolor=theme.PANEL, edgecolor=theme.BORDER)
            for t in legend.get_texts():
                t.set_color(theme.TEXT)
            ax4.tick_params(axis="x", labelrotation=30, labelsize=7)
        ax4.set_title(f"Trafic par période de {period} s (véhicules suivis)")
        for ax, data in ((ax1, by_class), (ax2, by_dir), (ax4, traffic)):
            if not data:
                ax.set_xticks([])
                ax.set_yticks([])
                ax.text(0.5, 0.5, "aucune donnée", ha="center", va="center", color=theme.MUTED,
                        transform=ax.transAxes)
                continue
            ax.yaxis.set_major_locator(MaxNLocator(integer=True))
        for ax, data in ((ax1, by_class), (ax2, by_dir)):
            if 0 < len(data) < 4:                 # barres d'épaisseur raisonnable
                ax.set_xlim(-1.5, len(data) + 0.5)
        fig.tight_layout(pad=1.6)
        self._canvas = FigureCanvasTkAgg(fig, master=self.chart_frame)
        self._canvas.draw()
        self._canvas.get_tk_widget().configure(bg=theme.PANEL, highlightthickness=0)
        self._canvas.get_tk_widget().pack(fill="both", expand=True)

    def export_stats(self):
        if not self.require(auth.REPORTS_EXPORT):
            return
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
        # annule les boucles after() : évite « invalid command name ..._poll »
        for tab in (getattr(self, "assistant_tab", None), getattr(self, "explain_tab", None),
                    getattr(self, "settings_page", None)):
            if tab is not None:
                tab.cancel()
        player = getattr(self, "player", None)
        if player is not None:
            player.close()
        for name in ("_resize_job",):
            pending = getattr(self, name, None)
            if pending is not None:
                try:
                    self.after_cancel(pending)
                except tk.TclError:
                    pass
        sjob, self._session_job = getattr(self, "_session_job", None), None
        if sjob is not None:
            try:
                self.after_cancel(sjob)
            except tk.TclError:
                pass
        job, self._poll_job = getattr(self, "_poll_job", None), None
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        release_tk_garbage()
        super().destroy()

    CLOSE_WAIT_MS = 100
    CLOSE_TIMEOUT_S = 10.0

    def _on_close(self, force=False):
        if self.controller.is_running() and force:
            self.controller.stop()
            self._close_deadline = time.monotonic() + self.CLOSE_TIMEOUT_S
            self._close_when_stopped()
            return
        if self.controller.is_running():
            release_tk_garbage()
            if not messagebox.askyesno("Quitter", "Une analyse est en cours. L'arrêter et quitter ?"):
                return
            self.controller.stop()
            self.status_var.set("Arrêt de l'analyse avant fermeture…")
            # attente NON bloquante : la boucle Tk continue de tourner pendant
            # que le thread d'analyse se termine (un join() bloquant sortait le
            # thread principal de mainloop() : « main thread is not in main loop »)
            self._close_deadline = time.monotonic() + self.CLOSE_TIMEOUT_S
            self._close_when_stopped()
            return
        self.destroy()

    def _close_when_stopped(self):
        if self.controller.is_running() and time.monotonic() < self._close_deadline:
            self.after(self.CLOSE_WAIT_MS, self._close_when_stopped)
            return
        if self.controller.is_running():
            _logger().warning("Fermeture : l'analyse ne s'est pas arrêtée en %.0f s",
                              self.CLOSE_TIMEOUT_S)
        self.destroy()


def launch(config_path=None, video_path=None, auth_db=None, credentials_path=None):
    """Page de connexion, puis application ; « Se déconnecter » revient à la
    connexion. Base des comptes vide : crée les 2 comptes de démonstration."""
    from .ui_login import ask_login
    store = auth.AuthStore(auth_db or auth.DEFAULT_DB_PATH)
    service = auth.AuthService(store)
    credentials = credentials_path or auth.DEMO_CREDENTIALS_PATH
    created = auth.ensure_demo_accounts(store, credentials)
    notice = (f"Comptes de démonstration créés : identifiants dans {credentials}."
              if created else "Deux rôles : Administrateur (accès complet) et Opérateur "
                              "(analyses, alertes, explicabilité, RAG, historique, rapports).")
    try:
        while True:
            session = ask_login(service, notice)
            gc.collect()
            if session is None:
                return
            _logger().info("Connexion : %s (%s)", session.username, session.role)
            app = TrafficApp(config_path, video_path, session=session, auth_service=service)
            if video_path:
                app.after(300, lambda a=app: a._preview(str(video_path)))
            app.mainloop()
            # après la fermeture : attendre la fin du thread d'analyse dans le thread
            # principal, pour qu'aucun objet Tk ne soit détruit ailleurs à l'arrêt
            app.controller.join(timeout=5)
            service.logout(session, "fermeture de l'application")
            logout = app.logout_requested
            del app
            gc.collect()
            if not logout:
                return
            notice = "Vous êtes déconnecté."
    finally:
        store.close()


if __name__ == "__main__":
    launch()
