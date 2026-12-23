"""Chargement et validation de la configuration du projet.

Le fichier de configuration est un JSON (par défaut ``config.json``).
Les clés historiques ``line_y`` et ``calibration`` (utilisées par ``main.py``
à la racine et par le pipeline du membre 3) sont conservées telles quelles ;
toutes les autres clés sont optionnelles et complétées par ``DEFAULT_CONFIG``.
"""
import copy
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent

DEFAULT_CONFIG = {
    # Ligne de comptage horizontale (membre 2), en pixels.
    "line_y": 300,
    # Calibration du sol (membre 3) : 4 points image + dimensions réelles.
    # None = pas de calibration -> aucune vitesse n'est calculée.
    "calibration": None,
    "model_path": "models/best.pt",
    "detection": {"confidence": 0.1},
    "speed": {
        # "verified" uniquement si la calibration a été mesurée sur le terrain
        # ou contrôlée par une référence. Sinon les vitesses sont affichées
        # comme des estimations non validées.
        "calibration_status": "unverified",
        # Affichage des km/h quand la calibration n'est PAS vérifiée :
        # False (défaut) = valeurs masquées à l'écran (vidéo, interface,
        # captures) avec la mention « calibration non validée » ; les calculs
        # du membre 3 sont inchangés et les valeurs brutes restent dans
        # tracks.csv, la base SQLite et les exports CSV.
        # True = affichage des estimations suivies d'un astérisque.
        "show_unverified_kmh": False,
        "limit_kmh": 50.0,
        "margin_kmh": 5.0,
        "min_consecutive": 5,
    },
    "traffic_light": {
        # "off" | "hsv" (couleur dans une ROI) | "schedule" (cycle simulé)
        # | "manual" (état choisi par l'opérateur dans l'interface)
        "mode": "off",
        "roi": None,                    # [x1, y1, x2, y2]
        "hsv_ranges": None,             # None = valeurs par défaut du module
        "s_min": 90,
        "v_min": 120,
        "min_ratio": 0.03,
        "min_margin": 1.5,
        "window": 7,
        "min_votes": 5,
        "hold_frames": 15,
        "cycle": [["green", 10.0], ["yellow", 3.0], ["red", 10.0]],
        "offset_s": 0.0,
    },
    # Ligne d'arrêt (règle du feu rouge). None = règle désactivée.
    # Exemple : {"points": [[100, 400], [600, 400]], "crossing_direction": "down"}
    "stop_line": None,
    "violations": {
        "confirm_frames": 3,
        "min_red_duration_s": 0.5,
        # Sens de déplacement (fourni par le suivi du membre 2 : "up" ou
        # "down") soumis à la règle du feu rouge. None = pas de filtre.
        "allowed_directions": None,
    },
    "congestion": {
        "low_threshold": 5,
        "high_threshold": 12,
        "slow_speed_kmh": 10.0,
        "min_duration_s": 5.0,
        # Zone de surveillance : polygone d'au moins 3 points [x, y] en PIXELS
        # de l'image (même repère que line_y, stop_line et la ROI du feu).
        # Un véhicule est dans la zone si son point au sol (milieu du bas de
        # la boîte) y est. None = toute l'image (comportement d'origine).
        "zone": None,
    },
    "output": {
        "dir": "results",
        "db_path": "results/traffic_history.db",
        "save_video": True,
        "save_captures": True,
    },
}

LIGHT_MODES = ("off", "hsv", "schedule", "manual")
LIGHT_STATES = ("red", "yellow", "green")
DIRECTIONS = ("down", "up", "left", "right")
# Sens produits par le suivi du membre 2 (déplacement vertical uniquement).
TRACK_DIRECTIONS = ("down", "up")


class ConfigError(ValueError):
    """Erreur de configuration, avec un message lisible par l'utilisateur."""


def _deep_merge(base, override):
    result = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _point(value, name):
    if not (isinstance(value, (list, tuple)) and len(value) == 2
            and all(isinstance(v, (int, float)) for v in value)):
        raise ConfigError(f"{name} doit être un point [x, y], reçu : {value!r}")
    return [float(value[0]), float(value[1])]


def validate_config(cfg):
    """Vérifie la configuration ; lève ConfigError avec un message clair."""
    if not isinstance(cfg.get("line_y"), (int, float)) or cfg["line_y"] < 0:
        raise ConfigError("line_y doit être un nombre positif (pixels).")

    calib = cfg.get("calibration")
    if calib is not None:
        pts = calib.get("image_points") if isinstance(calib, dict) else None
        if not pts or len(pts) != 4:
            raise ConfigError("calibration.image_points doit contenir 4 points.")
        for i, p in enumerate(pts):
            _point(p, f"calibration.image_points[{i}]")
        for key in ("width_m", "length_m"):
            if not isinstance(calib.get(key), (int, float)) or calib[key] <= 0:
                raise ConfigError(f"calibration.{key} doit être > 0 (mètres).")

    speed = cfg["speed"]
    if speed["calibration_status"] not in ("verified", "unverified"):
        raise ConfigError("speed.calibration_status : 'verified' ou 'unverified'.")
    if speed["limit_kmh"] is not None and speed["limit_kmh"] <= 0:
        raise ConfigError("speed.limit_kmh doit être > 0 (ou null pour désactiver).")
    if speed["margin_kmh"] < 0 or int(speed["min_consecutive"]) < 1:
        raise ConfigError("speed.margin_kmh >= 0 et speed.min_consecutive >= 1.")
    if not isinstance(speed.get("show_unverified_kmh"), bool):
        raise ConfigError("speed.show_unverified_kmh doit valoir true ou false.")

    light = cfg["traffic_light"]
    if light["mode"] not in LIGHT_MODES:
        raise ConfigError(f"traffic_light.mode doit être parmi {LIGHT_MODES}.")
    if light["mode"] == "hsv":
        roi = light.get("roi")
        if not (isinstance(roi, (list, tuple)) and len(roi) == 4):
            raise ConfigError("traffic_light.roi [x1, y1, x2, y2] est obligatoire en mode hsv.")
        x1, y1, x2, y2 = roi
        if x2 <= x1 or y2 <= y1:
            raise ConfigError("traffic_light.roi : il faut x2 > x1 et y2 > y1.")
    if light["mode"] == "schedule":
        cycle = light.get("cycle") or []
        if not cycle:
            raise ConfigError("traffic_light.cycle est vide.")
        for item in cycle:
            if (len(item) != 2 or item[0] not in LIGHT_STATES
                    or not isinstance(item[1], (int, float)) or item[1] <= 0):
                raise ConfigError(
                    "traffic_light.cycle : liste de [état, durée_s] avec un état "
                    f"parmi {LIGHT_STATES} et une durée > 0.")
    if int(light["min_votes"]) > int(light["window"]):
        raise ConfigError("traffic_light.min_votes doit être <= window.")

    stop = cfg.get("stop_line")
    if stop is not None:
        pts = stop.get("points") if isinstance(stop, dict) else None
        if not pts or len(pts) != 2:
            raise ConfigError("stop_line.points doit contenir 2 points.")
        a, b = _point(pts[0], "stop_line.points[0]"), _point(pts[1], "stop_line.points[1]")
        if a == b:
            raise ConfigError("stop_line : les deux points doivent être différents.")
        if stop.get("after_point") is not None:
            _point(stop["after_point"], "stop_line.after_point")
        elif stop.get("crossing_direction", "down") not in DIRECTIONS:
            raise ConfigError(f"stop_line.crossing_direction parmi {DIRECTIONS}.")

    directions = cfg["violations"].get("allowed_directions")
    if directions is not None:
        if (not isinstance(directions, list) or not directions
                or any(d not in TRACK_DIRECTIONS for d in directions)
                or len(set(directions)) != len(directions)):
            raise ConfigError(
                "violations.allowed_directions doit être null ou une liste non vide, "
                f"sans doublon, de valeurs parmi {TRACK_DIRECTIONS} (sens fournis par "
                f"le suivi), reçu : {directions!r}")

    cong = cfg["congestion"]
    if not 0 <= cong["low_threshold"] < cong["high_threshold"]:
        raise ConfigError("congestion : il faut 0 <= low_threshold < high_threshold.")
    if cong["min_duration_s"] <= 0:
        raise ConfigError("congestion.min_duration_s doit être > 0.")
    zone = cong.get("zone")
    if zone is not None:
        if not isinstance(zone, list) or len(zone) < 3:
            raise ConfigError("congestion.zone doit être null ou une liste d'au moins "
                              "3 points [x, y] en pixels.")
        pts = [_point(p, f"congestion.zone[{i}]") for i, p in enumerate(zone)]
        area2 = sum(pts[i][0] * pts[i - 1][1] - pts[i - 1][0] * pts[i][1]
                    for i in range(len(pts)))
        if abs(area2) < 1e-9:
            raise ConfigError("congestion.zone : polygone d'aire nulle (points alignés).")
    return cfg


def load_config(path=None):
    """Charge un fichier JSON, complète avec les valeurs par défaut et valide.

    ``path=None`` renvoie la configuration par défaut.
    """
    user_cfg = {}
    if path is not None:
        path = Path(path)
        if not path.exists():
            raise ConfigError(f"Fichier de configuration introuvable : {path}")
        try:
            with open(path, encoding="utf-8") as f:
                user_cfg = json.load(f)
        except json.JSONDecodeError as exc:
            raise ConfigError(f"JSON invalide dans {path} : {exc}") from exc
    return validate_config(_deep_merge(DEFAULT_CONFIG, user_cfg))


def resolve_path(value):
    """Chemin relatif -> relatif à la racine du projet."""
    p = Path(value)
    return p if p.is_absolute() else PROJECT_ROOT / p
