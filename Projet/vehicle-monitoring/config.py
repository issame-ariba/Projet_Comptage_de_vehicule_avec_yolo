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
        # Alertes de vitesse quand la calibration n'est PAS vérifiée :
        # "indicative" (défaut) = événements « speeding_indicative » (Vitesse
        #   indicative), jamais présentés comme des excès de vitesse ;
        # "off" = aucune alerte de vitesse (estimations conservées dans
        #   tracks.csv et la table vehicles).
        # Calibration "verified" : événements « speeding » normaux.
        "unverified_alerts": "indicative",
        "limit_kmh": 50.0,
        "margin_kmh": 5.0,
        "min_consecutive": 5,
        # Stabilisation temporelle (membre 4, en aval du membre 3) : médiane
        # glissante des N dernières estimations brutes d'un véhicule, utilisée
        # pour la comparaison à la limite et l'affichage. 1 = pas de lissage.
        # Les valeurs brutes du membre 3 restent dans tracks.csv (speed_kmh).
        "smoothing_window": 5,
        # true = limit_kmh est un réglage de DÉMONSTRATION (pour faire
        # apparaître des alertes), pas la limite réglementaire de la scène :
        # affiché « Limite DEMO » dans la vidéo et recopié dans les événements.
        "demo_limit": False,
        # origine de limit_kmh, affichée dans la supervision (ex. « panneau
        # 60 km/h visible dans la vidéo ») ; None = source non renseignée.
        "limit_source": None,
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
    # Circulation à contresens (membre 4). None = règle désactivée.
    # Le sens autorisé est défini VOIE PAR VOIE selon la scène : « up » ou
    # « down » ne signifie jamais à lui seul « contresens ». Exemple :
    # {"lanes": [{"name": "voie droite", "zone": [[400, 0], [768, 0], [768, 432], [400, 432]],
    #             "allowed_direction": "down"}],
    #  "min_displacement_px": 20, "min_observations": 5, "window": 5,
    #  "max_angle_deg": 45, "max_gap_frames": 5}
    # - zone : polygone en pixels (point au sol), null = toute l'image ;
    # - allowed_direction : "down" | "up" | "left" | "right" | [dx, dy] (pixels) ;
    # - window : écart (en observations du même ID) entre les deux positions comparées ;
    # - min_displacement_px : déplacement minimal sur cet écart (en deçà :
    #   tremblement de boîte ou arrêt, aucune conclusion) ;
    # - min_observations : observations à contresens CONSÉCUTIVES exigées ;
    # - max_angle_deg : écart angulaire maximal avec le sens interdit ;
    # - max_gap_frames : absence au-delà de laquelle l'historique d'un ID repart de zéro ;
    # - duplicate_iou (0.8) : une boîte qui recouvre (IoU >=) celle d'un véhicule DÉJÀ
    #   signalé à la même image est une double détection : pas de 2e alerte
    #   (null = contrôle désactivé).
    # Conseil (vraies vidéos) : min_observations > window. Un saut isolé de la boîte
    # (occultation, boîte qui passe sur un autre véhicule) fausse exactement
    # « window » comparaisons ; avec min_observations > window il ne peut pas
    # déclencher seul une alerte (fausse alerte observée sur l'A40 avec 5/5).
    "wrong_way": None,
    # Vérification des deux-roues par un modèle EXTERNE pré-entraîné sur COCO
    # (src/two_wheelers.py). best.pt n'a pas de classe vélo : pour les véhicules
    # qu'il classe « motorbike », le modèle externe donne une MENTION distincte
    # (« vélo probable », « moto confirmée », « non confirmé »). La classe de
    # best.pt, les comptages et les alertes ne changent pas. Désactivée par
    # défaut ; modèle absent -> vérification non faite, avec un statut explicite.
    "two_wheeler_check": {
        "enabled": False,
        "model_path": "models/externe/yolo11n.pt",
        "conf": 0.25,
        "max_checks": 5,          # vérifications au plus par véhicule
        "every_n_frames": 2,      # écart minimal entre deux vérifications d'un même véhicule
        # Mode EXPLICITE (désactivé par défaut) : un véhicule « motorbike » dont
        # l'avis du modèle externe est « vélo probable » est compté dans la
        # catégorie « bicycle » au lieu de « motorbike » (même ID, compté une
        # seule fois). Exige enabled = true. Voir src/categories.py.
        "count_bicycles_separately": False,
    },
    # Assistant documentaire (RAG) local, voir docs/RAG.md.
    "rag": {
        # Liste des sources et de leur catégorie (technique / reglementaire /
        # pedagogique). Seuls les fichiers listés sont indexés.
        "manifest": "docs/rag/sources.json",
        "index_dir": "results/rag_index",
        # "tfidf" : vecteurs lexicaux calculés localement (numpy, sans modèle) ;
        # "ollama" : modèle d'embeddings servi par un Ollama local (ex. bge-m3).
        "embedding_backend": "tfidf",
        "embedding_model": "bge-m3",
        # "none" : recherche documentaire seule (passages cités, aucune réponse
        # rédigée) ; "ollama" : réponse rédigée par un LLM local à partir des passages.
        "llm_backend": "none",
        "llm_model": "qwen2.5:1.5b",
        "ollama_url": "http://127.0.0.1:11434",
        "top_k": 5,
        # Score minimal (cosinus) d'un passage pour être utilisé ; null = valeur
        # par défaut du type d'embeddings (tfidf 0.08, ollama 0.45).
        "min_score": None,
        "chunk_size": 900,
        "chunk_overlap": 150,
    },
    "output": {
        "dir": "results",
        "db_path": "results/traffic_history.db",
        "save_video": True,
        "save_captures": True,
    },
}

LIGHT_MODES = ("off", "hsv", "schedule", "manual")
UNVERIFIED_ALERT_MODES = ("indicative", "off")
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
    # bool est un sous-type de int en Python : True/False ne sont pas des coordonnées
    if not (isinstance(value, (list, tuple)) and len(value) == 2
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)):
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
    if not isinstance(speed.get("demo_limit"), bool):
        raise ConfigError("speed.demo_limit doit valoir true ou false.")
    src = speed.get("limit_source")
    if src is not None and (not isinstance(src, str) or not src.strip()):
        raise ConfigError("speed.limit_source doit être un texte non vide (ou null).")
    sw =speed.get("smoothing_window")
    if isinstance(sw, bool) or not isinstance(sw, int) or sw < 1:
        raise ConfigError(f"speed.smoothing_window doit être un entier >= 1, reçu : {sw!r}")
    if speed.get("unverified_alerts") not in UNVERIFIED_ALERT_MODES:
        raise ConfigError(f"speed.unverified_alerts doit valoir l'une de {UNVERIFIED_ALERT_MODES}, "
                          f"reçu : {speed.get('unverified_alerts')!r}")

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
        # Ligne d'arrêt plutôt horizontale franchie vers le haut/bas : le sens du
        # point au sol au franchissement vaut crossing_direction ; s'il est exclu
        # de allowed_directions, aucune alerte feu rouge ne serait jamais possible.
        if isinstance(stop, dict) and stop.get("after_point") is None:
            cross = stop.get("crossing_direction", "down")
            (ax, ay), (bx, by) = stop["points"]
            if cross in TRACK_DIRECTIONS and abs(bx - ax) >= abs(by - ay) and cross not in directions:
                raise ConfigError(
                    f"Configuration contradictoire : stop_line.crossing_direction = {cross!r} "
                    f"mais violations.allowed_directions = {directions!r} ; aucun passage au "
                    "feu rouge ne pourrait être signalé.")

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
        for i, p in enumerate(zone):
            _point(p, f"congestion.zone[{i}]")
        from src.congestion import CongestionZone   # même règle que la classe
        try:
            CongestionZone.validate(zone)
        except ValueError as exc:
            raise ConfigError(f"congestion.zone : {exc}") from None
    _validate_wrong_way(cfg.get("wrong_way"))
    _validate_two_wheelers(cfg.get("two_wheeler_check"))
    _validate_rag(cfg.get("rag"))
    return cfg


WRONG_WAY_DEFAULTS = {"min_displacement_px": 20.0, "min_observations": 5, "window": 5,
                      "max_angle_deg": 45.0, "max_gap_frames": 5, "duplicate_iou": 0.8}


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _validate_wrong_way(ww):
    """Valide la section wrong_way et complète les paramètres absents."""
    if ww is None:
        return
    if not isinstance(ww, dict):
        raise ConfigError("wrong_way doit être null ou un objet.")
    for key, value in WRONG_WAY_DEFAULTS.items():
        ww.setdefault(key, value)
    lanes = ww.get("lanes")
    if not isinstance(lanes, list) or not lanes:
        raise ConfigError("wrong_way.lanes doit être une liste non vide de voies "
                          "{name, zone, allowed_direction}.")
    names = set()
    from src.congestion import CongestionZone   # même règle de polygone que la congestion
    for i, lane in enumerate(lanes):
        where = f"wrong_way.lanes[{i}]"
        if not isinstance(lane, dict):
            raise ConfigError(f"{where} doit être un objet.")
        name = lane.get("name") or f"voie {i + 1}"
        if name in names:
            raise ConfigError(f"{where}.name : nom de voie en double ({name!r}).")
        names.add(name)
        direction = lane.get("allowed_direction")
        if isinstance(direction, str):
            if direction not in DIRECTIONS:
                raise ConfigError(f"{where}.allowed_direction parmi {DIRECTIONS} ou [dx, dy], "
                                  f"reçu : {direction!r}")
        else:
            dx, dy = _point(direction, f"{where}.allowed_direction")
            if dx == 0 and dy == 0:
                raise ConfigError(f"{where}.allowed_direction : vecteur nul.")
        zone = lane.get("zone")
        if zone is not None:
            if not isinstance(zone, list) or len(zone) < 3:
                raise ConfigError(f"{where}.zone doit être null ou une liste d'au moins "
                                  "3 points [x, y] en pixels.")
            for j, p in enumerate(zone):
                _point(p, f"{where}.zone[{j}]")
            try:
                CongestionZone.validate(zone)
            except ValueError as exc:
                raise ConfigError(f"{where}.zone : {exc}") from None
    if not _number(ww["min_displacement_px"]) or ww["min_displacement_px"] <= 0:
        raise ConfigError("wrong_way.min_displacement_px doit être > 0 (pixels).")
    for key in ("min_observations", "window", "max_gap_frames"):
        v = ww[key]
        if isinstance(v, bool) or not isinstance(v, int) or v < 1:
            raise ConfigError(f"wrong_way.{key} doit être un entier >= 1.")
    if not _number(ww["max_angle_deg"]) or not 0 < ww["max_angle_deg"] < 90:
        raise ConfigError("wrong_way.max_angle_deg doit être dans ]0, 90[.")
    dup = ww["duplicate_iou"]
    if dup is not None and (not _number(dup) or not 0 < dup <= 1):
        raise ConfigError("wrong_way.duplicate_iou doit être null ou dans ]0, 1].")


def _validate_two_wheelers(tw):
    if not isinstance(tw, dict):
        raise ConfigError("two_wheeler_check doit être un objet.")
    if not isinstance(tw.get("enabled"), bool):
        raise ConfigError("two_wheeler_check.enabled doit être true ou false.")
    if not isinstance(tw.get("model_path"), str) or not tw["model_path"].strip():
        raise ConfigError("two_wheeler_check.model_path doit être un texte non vide.")
    if not _number(tw.get("conf")) or not 0 < tw["conf"] < 1:
        raise ConfigError("two_wheeler_check.conf doit être dans ]0, 1[.")
    for key, low in (("max_checks", 2), ("every_n_frames", 1)):
        v = tw.get(key)
        if isinstance(v, bool) or not isinstance(v, int) or v < low:
            raise ConfigError(f"two_wheeler_check.{key} doit être un entier >= {low}.")
    if not isinstance(tw.get("count_bicycles_separately", False), bool):
        raise ConfigError("two_wheeler_check.count_bicycles_separately doit être true ou false.")
    if tw.get("count_bicycles_separately") and not tw["enabled"]:
        raise ConfigError("two_wheeler_check.count_bicycles_separately exige enabled = true "
                          "(l'avis vélo vient du modèle externe).")


RAG_EMBEDDING_BACKENDS = ("tfidf", "ollama")
RAG_LLM_BACKENDS = ("none", "ollama")


def _validate_rag(rag):
    if not isinstance(rag, dict):
        raise ConfigError("rag doit être un objet.")
    if rag.get("embedding_backend") not in RAG_EMBEDDING_BACKENDS:
        raise ConfigError(f"rag.embedding_backend parmi {RAG_EMBEDDING_BACKENDS}.")
    if rag.get("llm_backend") not in RAG_LLM_BACKENDS:
        raise ConfigError(f"rag.llm_backend parmi {RAG_LLM_BACKENDS}.")
    for key in ("manifest", "index_dir", "embedding_model", "llm_model", "ollama_url"):
        if not isinstance(rag.get(key), str) or not rag[key].strip():
            raise ConfigError(f"rag.{key} doit être un texte non vide.")
    for key, low in (("top_k", 1), ("chunk_size", 200)):
        v = rag.get(key)
        if not isinstance(v, int) or isinstance(v, bool) or v < low:
            raise ConfigError(f"rag.{key} doit être un entier >= {low}.")
    ov = rag.get("chunk_overlap")
    if not isinstance(ov, int) or isinstance(ov, bool) or not 0 <= ov < rag["chunk_size"] // 2:
        raise ConfigError("rag.chunk_overlap doit être un entier >= 0 et < chunk_size / 2.")
    ms = rag.get("min_score")
    if ms is not None and (not isinstance(ms, (int, float)) or isinstance(ms, bool) or not 0 <= ms < 1):
        raise ConfigError("rag.min_score doit être null ou un nombre dans [0, 1[.")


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
