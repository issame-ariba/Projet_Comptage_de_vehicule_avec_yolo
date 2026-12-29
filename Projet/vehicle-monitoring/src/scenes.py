"""Catalogue des scènes de démonstration (membre 4).

Une scène associe une vidéo de ``videos/input/`` à SA configuration
(``configs/scenes.json``). L'interface s'en sert pour lancer une analyse
sans saisir de chemin, et pour signaler une configuration qui ne correspond
pas à la vidéo choisie (jamais d'application silencieuse d'une autre scène).
Aucune logique d'analyse ici : seulement des chemins et des contrôles.
"""
import json
from dataclasses import dataclass
from pathlib import Path

from config import PROJECT_ROOT, resolve_path

CATALOG_PATH = PROJECT_ROOT / "configs" / "scenes.json"
# scènes créées depuis la page « Paramètres » de l'interface (non versionnées)
LOCAL_DIR = PROJECT_ROOT / "configs" / "local"
LOCAL_CATALOG_PATH = LOCAL_DIR / "scenes.json"


class SceneCatalogError(ValueError):
    """Catalogue illisible ou mal formé (message lisible)."""


@dataclass(frozen=True)
class Scene:
    id: str
    title: str
    video: Path
    config: Path
    usage: str = ""
    controlled: bool = False
    category: str = ""

    @property
    def video_exists(self):
        return self.video.is_file()

    @property
    def config_exists(self):
        return self.config.is_file()

    def missing(self):
        """Fichiers manquants (liste de messages, vide si tout est présent)."""
        out = []
        if not self.video_exists:
            out.append(f"vidéo absente : {self.video}")
        if not self.config_exists:
            out.append(f"configuration absente : {self.config}")
        return out

    def label(self):
        """Libellé de la liste déroulante (fichiers manquants signalés)."""
        text = self.title
        if not self.video_exists:
            text += "  [vidéo absente]"
        elif not self.config_exists:
            text += "  [configuration absente]"
        return text


def same_path(a, b):
    try:
        return Path(a).resolve() == Path(b).resolve()
    except (OSError, ValueError):
        return False


def load_scenes(path=None, include_local=None):
    """Scènes du catalogue (chemins résolus depuis la racine du projet).

    Sans ``path`` : catalogue du projet PUIS scènes locales (``configs/local``,
    créées depuis l'interface). Catalogue absent -> liste vide (l'interface
    garde la sélection manuelle). Catalogue mal formé -> SceneCatalogError."""
    if include_local is None:
        include_local = path is None
    scenes = _load_catalog(Path(path) if path else CATALOG_PATH)
    if include_local:
        ids = {s.id for s in scenes}
        scenes += [s for s in _load_catalog(LOCAL_CATALOG_PATH) if s.id not in ids]
    return scenes


def register_local_scene(scene_id, title, video, config, usage=""):
    """Ajoute (ou remplace) une scène du catalogue LOCAL ; retourne la Scene."""
    LOCAL_CATALOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = json.loads(LOCAL_CATALOG_PATH.read_text(encoding="utf-8"))
        entries = [e for e in data.get("scenes", []) if e.get("id") != scene_id]
    except (OSError, ValueError, AttributeError):
        entries = []

    def rel(p):
        p = Path(p).resolve()
        try:
            return p.relative_to(PROJECT_ROOT).as_posix()
        except ValueError:
            return str(p)
    entries.append({"id": scene_id, "titre": title, "video": rel(video), "config": rel(config),
                    "usage": usage})
    LOCAL_CATALOG_PATH.write_text(json.dumps(
        {"_commentaire": "Scenes creees depuis l'interface (page Parametres). Non versionne.",
         "scenes": entries}, indent=2, ensure_ascii=False), encoding="utf-8")
    return next(s for s in _load_catalog(LOCAL_CATALOG_PATH) if s.id == scene_id)


def _load_catalog(path):
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        entries = data["scenes"]
        scenes, ids = [], set()
        for e in entries:
            sid = str(e["id"])
            if sid in ids:
                raise SceneCatalogError(f"Scène en double dans {path.name} : {sid}")
            ids.add(sid)
            scenes.append(Scene(id=sid, title=str(e.get("titre") or sid),
                                video=resolve_path(e["video"]), config=resolve_path(e["config"]),
                                usage=str(e.get("usage") or ""),
                                controlled=bool(e.get("controlee", False)),
                                category=str(e.get("categorie") or "")))
        return scenes
    except SceneCatalogError:
        raise
    except (ValueError, KeyError, TypeError) as exc:
        raise SceneCatalogError(f"Catalogue de scènes invalide ({path}) : {exc}") from None


def scenes_for_video(video, scenes):
    """Scènes dont la vidéo est ``video`` (ordre du catalogue)."""
    return [s for s in scenes if video and same_path(s.video, video)]


def config_warning(video, config, scenes):
    """Message si la configuration ne correspond pas à la vidéo, sinon None.

    - vidéo du catalogue + configuration d'une AUTRE scène (ou hors catalogue)
      -> avertissement (ex. config du parking appliquée à l'autoroute) ;
    - vidéo hors catalogue -> None (choix manuel assumé, rien à comparer)."""
    matching = scenes_for_video(video, scenes)
    if not matching or not config:
        return None
    if any(same_path(s.config, config) for s in matching):
        return None
    expected = ", ".join(s.config.name for s in matching)
    return (f"La configuration « {Path(config).name} » n'est pas celle prévue pour la vidéo "
            f"« {Path(video).name} » (attendue : {expected}). Les lignes, zones, calibration et "
            "limites risquent de ne pas correspondre à la scène.")


# ---------------------------------------------------------------- fiche de la sélection
_VIDEO_INFO_CACHE = {}


def video_info(path):
    """Caractéristiques lues par OpenCV : dict(width, height, fps, frames, duration_s),
    ou None si la vidéo est absente ou illisible. Résultat mis en cache (chemin, date)."""
    import cv2
    try:
        p = Path(path)
        key = (str(p.resolve()), p.stat().st_mtime_ns)
    except (OSError, ValueError):
        return None
    if key in _VIDEO_INFO_CACHE:
        return _VIDEO_INFO_CACHE[key]
    cap = cv2.VideoCapture(str(p))
    try:
        if not cap.isOpened():
            return None
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        info = {"width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
                "fps": fps, "frames": frames,
                "duration_s": frames / fps if fps > 0 and frames > 0 else None}
    finally:
        cap.release()
    if info["width"] <= 0:
        return None
    _VIDEO_INFO_CACHE[key] = info
    return info


CALIBRATION_NONE = "absente"
CALIBRATION_UNVERIFIED = "non vérifiée"
CALIBRATION_VERIFIED = "vérifiée"


def calibration_state(cfg):
    """(état, texte) de la calibration d'une configuration validée."""
    if not cfg or not cfg.get("calibration"):
        return CALIBRATION_NONE, "Calibration : absente (pas de km/h ; calibrer dans Paramètres)"
    if (cfg.get("speed") or {}).get("calibration_status") == "verified":
        return CALIBRATION_VERIFIED, "Calibration : vérifiée (km/h mesurés)"
    return CALIBRATION_UNVERIFIED, "Calibration : approximative, non vérifiée (km/h estimés « est. »)"


def format_duration(seconds):
    if seconds is None:
        return "durée inconnue"
    m, s = divmod(int(round(seconds)), 60)
    return f"{m} min {s:02d} s" if m else f"{s} s"


def describe_selection(video, cfg, scene=None):
    """Fiche affichée avant le lancement : catégorie, résolution, fréquence, durée,
    calibration. ``cfg`` : configuration validée ou None (illisible)."""
    parts = []
    if scene is not None and scene.category:
        parts.append(f"Catégorie : {scene.category}")
    info = video_info(video) if video else None
    if info:
        fps = f"{info['fps']:.2f}".rstrip("0").rstrip(".")
        parts.append(f"{info['width']}×{info['height']}")
        parts.append(f"{fps} img/s")
        parts.append(f"{format_duration(info['duration_s'])} ({info['frames']} images)")
    elif video:
        parts.append("vidéo illisible")
    parts.append(calibration_state(cfg)[1] if cfg is not None else "Calibration : configuration illisible")
    return "   •   ".join(parts)


def draw_preview_overlay(frame, cfg):
    """Aperçu avant lancement : ligne de comptage, zone de mesure de vitesse, zone de
    congestion et ligne d'arrêt de la configuration, dessinées sur une COPIE de l'image."""
    import cv2
    import numpy as np
    out = frame.copy()
    if not cfg:
        return out
    h, w = out.shape[:2]
    thick = max(1, round(h / 540))
    scale = max(0.5, min(1.4, 0.85 * h / 720.0))

    def label(text, x, y, color):
        (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thick)
        x = int(min(max(0, x), max(0, w - tw - 6)))
        y = int(min(max(th + 4, y), h - base - 2))
        cv2.rectangle(out, (x, y - th - 4), (x + tw + 6, y + base), (20, 20, 20), -1)
        cv2.putText(out, text, (x + 3, y - 2), cv2.FONT_HERSHEY_SIMPLEX, scale, color, thick, cv2.LINE_AA)

    zone = (cfg.get("congestion") or {}).get("zone")
    if zone:
        pts = np.array(zone, np.int32)
        cv2.polylines(out, [pts], True, (0, 140, 255), thick)
        label("zone congestion", pts[:, 0].min(), pts[:, 1].max() - 6, (0, 170, 255))
    calib = cfg.get("calibration")
    if calib:
        pts = np.array(calib["image_points"], np.float32)
        for a, b in zip(pts, np.roll(pts, -1, axis=0)):
            n = max(2, int(np.hypot(*(b - a)) // 14))
            for i in range(0, n, 2):
                p1 = a + (b - a) * i / n
                p2 = a + (b - a) * min(i + 1, n) / n
                cv2.line(out, tuple(map(int, p1)), tuple(map(int, p2)), (40, 210, 230), thick + 1)
        label("zone de mesure de vitesse", pts[:, 0].min(), pts[:, 1].min() - 6, (40, 210, 230))
    line_y = cfg.get("line_y")
    if line_y is not None and 0 <= line_y < h:
        cv2.line(out, (0, int(line_y)), (w - 1, int(line_y)), (255, 140, 0), thick + 1)
        label("ligne de comptage", 8, int(line_y) - 6, (255, 170, 60))
    stop = (cfg.get("stop_line") or {}).get("points")
    if stop:
        (x1, y1), (x2, y2) = stop
        cv2.line(out, (int(x1), int(y1)), (int(x2), int(y2)), (0, 0, 255), thick + 1)
        label("ligne d'arret", min(x1, x2), min(y1, y2) - 6, (80, 80, 255))
    return out


# ----------------------------------------------------------------------
# Nature d'un événement (partagée par l'interface et l'assistant)
# ----------------------------------------------------------------------
NATURE_CALIBRATED = "Mesure calibrée"
NATURE_ESTIMATE = "Estimation"
NATURE_SIMULATION = "Simulation"
NATURE_CONTROLLED = "Séquence contrôlée"
NATURE_DETECTION = "Détection"


def event_nature(event, analysis=None, controlled_videos=()):
    """Nature d'un événement, pour ne jamais présenter une estimation ou une
    simulation comme un fait établi :

    - feu rouge avec feu SIMULÉ (mode schedule / manual) -> « Simulation » ;
    - excès de vitesse d'une analyse à calibration vérifiée -> « Mesure calibrée » ;
    - vitesse indicative, ou excès enregistré avec une calibration NON vérifiée
      (anciennes analyses) -> « Estimation » ;
    - vidéo d'une scène CONTRÔLÉE (ex. A40 lue à l'envers) -> « Séquence contrôlée » ;
    - sinon « Détection » (alerte potentielle à vérifier)."""
    from .violations import RED_LIGHT, SPEEDING, SPEEDING_INDICATIVE
    etype = event.get("event_type")
    analysis = analysis or {}
    video = analysis.get("video_path")
    if video and any(same_path(video, v) for v in controlled_videos):
        return NATURE_CONTROLLED
    if etype == RED_LIGHT and analysis.get("light_mode") in ("schedule", "manual"):
        return NATURE_SIMULATION
    if etype == SPEEDING_INDICATIVE:
        return NATURE_ESTIMATE
    if etype == SPEEDING:
        return NATURE_CALIBRATED if analysis.get("calibration_status") == "verified" else NATURE_ESTIMATE
    return NATURE_DETECTION
