"""Explicabilité des décisions du système (membre 4).

Le module n'a besoin d'aucun modèle de langage. Il explique, à partir des
seules données réellement enregistrées :
- une détection YOLO / un suivi : classe, confiance, boîte, ID ByteTrack,
  déplacement du point au sol (``tracks.csv``) ;
- un événement (feu rouge, vitesse, vitesse indicative, contresens, congestion) : faits,
  valeurs calculées, paramètres et hypothèses, règle déclenchée, conclusion et
  limites (tables ``events`` et ``analyses`` de SQLite + ``tracks.csv``).

Chaque élément porte une nature :
- ``observé``   : sortie directe d'un capteur ou d'un modèle (YOLO, suivi, feu HSV) ;
- ``calculé``   : obtenu par une règle du système à partir d'éléments observés ;
- ``paramètre`` : valeur fixée dans la configuration (non mesurée) ;
- ``supposé``   : hypothèse non vérifiée (calibration non validée, feu simulé…).
Une information absente des données est signalée « non enregistrée », jamais
reconstituée.

Visualisation : ``render_event_image`` dessine, sur l'image brute de la vidéo
(ou à défaut sur la capture), les boîtes et IDs, le point au sol, sa
trajectoire, la ligne d'arrêt et la ligne de comptage.

Carte d'occlusion (``occlusion_map``, expérimental) : on masque tour à tour des
cases de la boîte et on mesure la baisse de confiance du modèle pour la même
détection. C'est une méthode « boîte noire » fidèle à une détection précise ;
elle ne décrit pas le raisonnement interne du réseau. EigenCAM a été étudié
puis écarté (voir docs/EXPLICABILITE.md).
"""
import csv
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np

from .main import _put
from .violations import (CONGESTION, EVENT_LABELS_FR, RED_LIGHT, SPEEDING, SPEEDING_INDICATIVE,
                         WRONG_WAY, StopLine)

OBSERVED, CALCULATED, PARAMETER, ASSUMED = "observé", "calculé", "paramètre", "supposé"
KINDS = (OBSERVED, CALCULATED, PARAMETER, ASSUMED)
KIND_TITLES = {OBSERVED: "Informations observées", CALCULATED: "Valeurs calculées",
               PARAMETER: "Paramètres de configuration", ASSUMED: "Hypothèses (non vérifiées)"}
NOT_RECORDED = "non enregistré"
SYSTEM_RULES_LIMIT = ("Le comptage et les alertes sont décidés par des règles du système appliquées APRÈS "
                      "la détection (franchissement de ligne, garde anti-double R1-R3/E1, contresens, feu) : "
                      "cette explication décrit ces règles, pas le raisonnement interne du réseau YOLO.")
CONFIDENCE_LIMIT = ("La confiance YOLO est le score de sortie du modèle pour cette boîte : elle "
                    "indique à quel point le modèle est sûr, pas POURQUOI il a reconnu cette "
                    "classe. Ce n'est pas une explication du modèle.")
MODEL_CLASSES_LIMIT = ("Le modèle de l'équipe (best.pt) ne connaît que 4 classes : bus, car, "
                       "motorbike, truck. Il n'a pas de classe vélo : un vélo reçoit la classe "
                       "« motorbike » ; piétons ou objets peuvent aussi être pris pour un véhicule.")
CATEGORY_RULE = ("Catégorie d'un véhicule : celle de best.pt à l'image où il franchit la ligne "
                 "(figée, identique au comptage) ; avant le comptage, la classe la plus fréquente "
                 "sur les images vues. Vidéo, alertes, base, exports et réponses utilisent cette "
                 "même catégorie ; la classe brute de chaque image reste dans tracks.csv.")
BICYCLE_MODE_LIMIT = ("Catégorie « bicycle » : mode explicite « vélos comptés à part ». Ce n'est pas "
                      "une classe de best.pt : c'est un véhicule « motorbike » de best.pt jugé « vélo "
                      "probable » par un modèle EXTERNE pré-entraîné (COCO), compté une seule fois "
                      "(retiré de motorbike). Vérifié à l'image sur peu de cas : à confirmer par un humain.")
COUNTING_RULE = ("Un véhicule est compté une seule fois, quand le CENTRE de sa boîte franchit la "
                 "ligne de comptage horizontale ; sa catégorie et son sens sont ceux de l'image du "
                 "franchissement.")
LIGHT_SOURCE_FR = {"hsv": "couleur mesurée dans la vidéo (HSV, expérimental)",
                   "simulé": "feu SIMULÉ (cycle programmé, mode schedule)",
                   "manuel": "état saisi manuellement par l'opérateur"}
DIRECTION_FR = {"down": "vers le bas de l'image", "up": "vers le haut de l'image",
                "left": "vers la gauche de l'image", "right": "vers la droite de l'image"}


@dataclass
class Item:
    label: str
    value: str
    kind: str
    source: str = ""


@dataclass
class Explanation:
    title: str
    items: list = field(default_factory=list)
    rule: str | None = None
    conclusion: str = ""
    limits: list = field(default_factory=list)
    data_sources: list = field(default_factory=list)

    def add(self, label, value, kind, source=""):
        assert kind in KINDS, kind
        self.items.append(Item(label, NOT_RECORDED if value is None else str(value), kind, source))

    def by_kind(self, kind):
        return [i for i in self.items if i.kind == kind]

    def to_dict(self):
        return asdict(self)

    def render(self):
        lines = [self.title, "=" * min(len(self.title), 80)]
        for kind in KINDS:
            items = self.by_kind(kind)
            if items:
                lines.append(f"\n{KIND_TITLES[kind]} :")
                for i in items:
                    src = f"  [{i.source}]" if i.source else ""
                    lines.append(f"  • {i.label} : {i.value}{src}")
        if self.rule:
            lines.append(f"\nRègle déclenchée :\n  {self.rule}")
        if self.conclusion:
            lines.append(f"\nConclusion :\n  {self.conclusion}")
        if self.limits:
            lines.append("\nLimites :")
            lines += [f"  - {x}" for x in self.limits]
        if self.data_sources:
            lines.append("\nDonnées utilisées : " + ", ".join(self.data_sources))
        return "\n".join(lines)


# ----------------------------------------------------------------------
# Données
# ----------------------------------------------------------------------
def _float(v):
    try:
        return None if v in ("", None) else float(v)
    except ValueError:
        return None


def read_tracks(path):
    """tracks.csv -> {track_id: [lignes triées par image]} (valeurs typées)."""
    tracks = {}
    if not path or not Path(path).exists():
        return tracks
    with open(path, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            row = {"frame": int(r["frame"]), "time_s": float(r["time_s"]),
                   "track_id": int(r["track_id"]), "class": r["class"],
                   "confidence": _float(r["confidence"]),
                   "bbox": [float(r[k]) for k in ("x1", "y1", "x2", "y2")],
                   "direction": r.get("direction") or None, "speed_kmh": _float(r.get("speed_kmh")),
                   "counted": r.get("counted") == "1", "light_state": r.get("light_state") or None,
                   "calibration_status": r.get("calibration_status") or None,
                   # colonne ajoutée avec le lissage (absente des anciennes analyses)
                   "speed_smoothed_kmh": _float(r.get("speed_smoothed_kmh"))}
            tracks.setdefault(row["track_id"], []).append(row)
    for rows in tracks.values():
        rows.sort(key=lambda x: x["frame"])
    return tracks


def rows_at(tracks, frame):
    return [r for rows in tracks.values() for r in rows if r["frame"] == frame]


def row_of(tracks, track_id, frame):
    """(ligne à l'image, ligne précédente du même ID) ou (None, None)."""
    rows = tracks.get(track_id) or []
    for i, r in enumerate(rows):
        if r["frame"] == frame:
            return r, (rows[i - 1] if i else None)
    return None, None


def ground_point(bbox):
    x1, _, x2, y2 = bbox
    return ((x1 + x2) / 2.0, y2)


def analysis_config(analysis):
    try:
        return json.loads((analysis or {}).get("config_json") or "{}") or {}
    except ValueError:
        return {}


def speed_mode_of(analysis):
    from .main import SPEED_MODE_MASKED, SPEED_MODE_VERIFIED, speed_display_mode
    cfg = analysis_config(analysis)
    if cfg:
        return speed_display_mode(cfg)
    return (SPEED_MODE_VERIFIED if (analysis or {}).get("calibration_status") == "verified"
            else SPEED_MODE_MASKED)


def fmt_kmh(value, mode):
    """Même règle d'affichage que le reste de l'application (règle 7.1)."""
    if value is None:
        return NOT_RECORDED
    if mode == "masked":
        return "masquée (calibration non validée ; valeur brute dans tracks.csv et les exports)"
    if mode == "unverified":
        return f"{value:.1f}* km/h (* = estimation non validée)"
    return f"{value:.1f} km/h"


def _fmt_box(b):
    return "({:.0f}, {:.0f}) → ({:.0f}, {:.0f}) px".format(*b)


# ----------------------------------------------------------------------
# Détections et suivis
# ----------------------------------------------------------------------
def explain_detection(row, previous=None, speed_mode="masked"):
    """Explication d'une détection (une ligne de tracks.csv)."""
    e = Explanation(f"Détection — véhicule ID {row['track_id']}, image {row['frame']} "
                    f"(t = {row['time_s']:.2f} s)")
    src = "tracks.csv"
    e.add("Classe détectée", row["class"], OBSERVED, "YOLO best.pt")
    e.add("Confiance du modèle", None if row["confidence"] is None else f"{row['confidence']:.3f}",
          OBSERVED, "YOLO best.pt")
    e.add("Boîte englobante", _fmt_box(row["bbox"]), OBSERVED, "YOLO best.pt")
    e.add("Identifiant de suivi", row["track_id"], OBSERVED, "ByteTrack")
    gx, gy = ground_point(row["bbox"])
    x1, y1, x2, y2 = row["bbox"]
    e.add("Centre de la boîte", f"({(x1 + x2) / 2:.0f}, {(y1 + y2) / 2:.0f}) px", CALCULATED, src)
    e.add("Point de contact au sol (milieu du bas)", f"({gx:.0f}, {gy:.0f}) px", CALCULATED, src)
    e.add("Sens selon le suivi (centre de la boîte)",
          DIRECTION_FR.get(row["direction"], NOT_RECORDED if row["direction"] is None else row["direction"]),
          CALCULATED, "VehicleTrackerCounter (membre 2)")
    if previous is not None:
        px, py = ground_point(previous["bbox"])
        e.add(f"Déplacement du point au sol depuis l'image {previous['frame']}",
              f"dx = {gx - px:+.0f} px, dy = {gy - py:+.0f} px", CALCULATED, src)
    e.add("Vitesse estimée", fmt_kmh(row["speed_kmh"], speed_mode), CALCULATED,
          "SpeedEstimator (membre 3)")
    e.add("Statut de calibration", row["calibration_status"], ASSUMED if
          row["calibration_status"] != "verified" else PARAMETER, src)
    e.limits.append(CONFIDENCE_LIMIT)
    e.data_sources.append(src)
    return e


def speed_unavailable_reason(rows, cfg):
    """Pourquoi aucune vitesse n'a été obtenue pour ce suivi (d'après la
    configuration de l'analyse et les positions enregistrées)."""
    if cfg is None:
        return "configuration de l'analyse non enregistrée : raison inconnue"
    calib = cfg.get("calibration")
    if not calib:
        return "scène NON calibrée : aucune vitesse n'est calculée (rien n'est estimé sans calibration)"
    quad = np.array(calib["image_points"], np.float32)
    inside = [r for r in rows if cv2.pointPolygonTest(quad, ground_point(r["bbox"]), False) >= 0]
    if not inside:
        return "le point au sol du véhicule n'est jamais entré dans la zone de mesure de vitesse"
    span = inside[-1]["time_s"] - inside[0]["time_s"]
    if span < 0.5:
        return (f"présent seulement {span:.2f} s dans la zone de mesure : il faut au moins 0,5 s de "
                "suivi pour estimer une vitesse")
    return "aucune valeur fournie par l'estimateur (positions trop instables ou suivi interrompu)"


def two_wheeler_info(analysis, track_id):
    """Avis du modèle externe sur un deux-roues (two_wheelers.json), ou None."""
    from config import resolve_path
    tracks = (analysis or {}).get("tracks_csv")
    if not tracks:
        return None
    try:
        data = json.loads((resolve_path(tracks).parent / "two_wheelers.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return (data.get("tracks") or {}).get(str(track_id))


def suppressed_count_info(analysis, track_id):
    """Décision de la garde de comptage (quality.json) pour cet ID, ou None :
    franchissement écarté comme double (R1-R3), ou comptage ajouté par la règle
    E1 « entrée tardive » (dict avec ``"kind": "E1"``)."""
    from config import resolve_path
    tracks = (analysis or {}).get("tracks_csv")
    if not tracks:
        return None
    try:
        data = json.loads((resolve_path(tracks).parent / "quality.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    info = (data.get("suppressed_double_counts") or {}).get(str(track_id))
    if info:
        return info
    late = (data.get("late_entry_counts") or {}).get(str(track_id))
    return {**late, "kind": "E1"} if late else None


def track_summary(rows, speed_mode="masked", cfg=None, two_wheeler=None, suppressed=None):
    """Synthèse d'un suivi complet (toutes les lignes d'un ID). ``cfg`` :
    configuration de l'analyse, pour expliquer une vitesse indisponible ;
    ``two_wheeler`` : avis du modèle externe (``two_wheeler_info``) ;
    ``suppressed`` : franchissement écarté comme double (``suppressed_count_info``)."""
    if not rows:
        return None
    tid = rows[0]["track_id"]
    e = Explanation(f"Suivi du véhicule ID {tid}")
    confs = [r["confidence"] for r in rows if r["confidence"] is not None]
    classes = {}
    for r in rows:
        classes[r["class"]] = classes.get(r["class"], 0) + 1
    dirs = {}
    for r in rows:
        if r["direction"]:
            dirs[r["direction"]] = dirs.get(r["direction"], 0) + 1
    e.add("Images où le véhicule est suivi", f"{len(rows)} (images {rows[0]['frame']} à "
          f"{rows[-1]['frame']}, {rows[0]['time_s']:.2f} s → {rows[-1]['time_s']:.2f} s)",
          OBSERVED, "ByteTrack")
    e.add("Classes données par YOLO (nombre d'images)",
          ", ".join(f"{k} : {v}" for k, v in sorted(classes.items(), key=lambda kv: -kv[1])),
          OBSERVED, "YOLO best.pt")
    if confs:
        e.add("Confiance YOLO (min / moyenne / max)",
              f"{min(confs):.2f} / {sum(confs) / len(confs):.2f} / {max(confs):.2f}", OBSERVED, "YOLO best.pt")
    (gx0, gy0), (gx1, gy1) = ground_point(rows[0]["bbox"]), ground_point(rows[-1]["bbox"])
    e.add("Déplacement total du point au sol", f"dx = {gx1 - gx0:+.0f} px, dy = {gy1 - gy0:+.0f} px",
          CALCULATED, "tracks.csv")
    e.add("Sens selon le suivi (nombre d'images)",
          ", ".join(f"{DIRECTION_FR.get(k, k)} : {v}" for k, v in dirs.items()) or NOT_RECORDED,
          CALCULATED, "VehicleTrackerCounter (membre 2)")
    counted = [r for r in rows if r["counted"]]
    if counted and suppressed and suppressed.get("kind") == "E1":
        e.add("Comptage", f"compté à l'image {counted[0]['frame']} (t = {counted[0]['time_s']:.2f} s) par la "
              f"règle E1 : apparu à l'image {suppressed['first_frame']} juste après la ligne "
              f"({suppressed['first_offset_px']} px), puis éloigné de {suppressed['moved_px']} px",
              CALCULATED, "règle E1 « entrée tardive » (membre 4, src/count_guard.py)")
    elif counted:
        c = counted[0]
        line = (f"la ligne de comptage y = {int(cfg['line_y'])} px" if cfg and cfg.get("line_y") is not None
                else "la ligne de comptage")
        e.add("Comptage", f"compté à l'image {c['frame']} (t = {c['time_s']:.2f} s), classe {c['class']}, "
              f"sens {DIRECTION_FR.get(c['direction'], c['direction'] or 'inconnu')} : règle « le centre "
              f"de la boîte franchit {line} »", CALCULATED, "VehicleTrackerCounter (membre 2)")
    elif suppressed and suppressed.get("kind") != "E1":
        e.add("Comptage", f"NON compté : franchissement à l'image {suppressed['frame']} écarté comme double "
              f"de l'ID {suppressed['duplicate_of']} ({suppressed['rule']})",
              CALCULATED, "garde anti-double comptage (membre 4, src/count_guard.py)")
    else:
        e.add("Comptage", "non compté (ligne de comptage non franchie par cet ID)",
              CALCULATED, "VehicleTrackerCounter (membre 2)")
    speeds = sorted(r["speed_kmh"] for r in rows if r["speed_kmh"] is not None)
    if speeds:
        e.add("Vitesse estimée (médiane)", fmt_kmh(speeds[len(speeds) // 2], speed_mode),
              CALCULATED, f"SpeedEstimator (membre 3), {len(speeds)} mesures")
    else:
        e.add("Vitesse", "non disponible — " + speed_unavailable_reason(rows, cfg), CALCULATED,
              "configuration de l'analyse + tracks.csv")
    if two_wheeler:
        from .two_wheelers import LABELS_FR, SOURCE
        checks = ", ".join(c["observation"] for c in two_wheeler.get("checks", []))
        verdict = two_wheeler.get("verdict")
        e.add("Avis du modèle externe sur ce deux-roues",
              f"{LABELS_FR.get(verdict, 'moins de 2 vérifications')} (vérifications : {checks or 'aucune'})",
              OBSERVED, SOURCE)
        e.limits.append("L'avis du modèle externe COCO n'est pas une vérité terrain ; il ne modifie ni "
                        "la classe donnée par best.pt, ni le comptage.")
    if len(classes) > 1:
        e.limits.append("La classe change pendant le suivi : le modèle hésite entre plusieurs "
                        "catégories pour ce véhicule (incertitude). Le comptage retient la classe de "
                        "l'image du franchissement de la ligne.")
    e.limits.append(MODEL_CLASSES_LIMIT)
    e.limits.append(CONFIDENCE_LIMIT)
    e.limits.append("Un changement d'ID par le suivi coupe la trajectoire en deux suivis distincts.")
    e.limits.append(SYSTEM_RULES_LIMIT)
    e.data_sources.append("tracks.csv")
    return e


ANALYSIS_TOPICS = ("comptage", "categories", "sens", "alertes", "vitesse", "calibration")


def _json_dict(text):
    try:
        value = json.loads(text or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _fmt_counts(d):
    return ", ".join(f"{k} : {v}" for k, v in sorted(d.items(), key=lambda kv: (-kv[1], str(kv[0])))) or "aucun"


def explain_analysis(analysis, events, vehicles, topics=ANALYSIS_TOPICS, controlled_videos=()):
    """Réponse factuelle sur une analyse enregistrée (tables analyses, vehicles,
    events), pour les questions « combien… », « quelles catégories… »,
    « quelles alertes… ». Rien n'est estimé : une valeur absente est signalée."""
    from .scenes import NATURE_SIMULATION, event_nature
    topics = set(topics) or set(ANALYSIS_TOPICS)
    status_fr = {"completed": "terminée", "stopped": "arrêtée avant la fin", "error": "en erreur",
                 "running": "en cours"}
    db = "historique SQLite (analyses)"
    e = Explanation(f"Analyse n° {analysis['id']} — {Path(analysis['video_path']).name}")
    frames = analysis.get("frames_processed")
    total_frames = analysis.get("frame_count")
    status_text = status_fr.get(analysis.get("status"), analysis.get("status"))
    if str(analysis.get("error_message") or "").startswith("Analyse interrompue"):
        status_text = "interrompue (processus arrêté sans clôture ; historique conservé)"
    e.add("Statut", status_text, OBSERVED, db)
    e.add("Images traitées", f"{frames} / {total_frames}" if total_frames else frames, OBSERVED, db)
    if analysis.get("status") in ("stopped", "running", "error"):
        e.limits.append("L'analyse n'a pas traité toute la vidéo : les chiffres ne portent que sur "
                        "la partie analysée.")
    counter = "VehicleTrackerCounter (membre 2) — historique SQLite"
    if "comptage" in topics:
        e.add("Véhicules comptés (ligne de comptage)", analysis.get("total_count", 0), CALCULATED, counter)
    if "comptage" in topics or "categories" in topics:
        by_class = _json_dict(analysis.get("by_class_json"))
        e.add("Comptés par catégorie", _fmt_counts(by_class), CALCULATED, counter)
        if "bicycle" in by_class and BICYCLE_MODE_LIMIT not in e.limits:
            e.limits.append(BICYCLE_MODE_LIMIT)
        e.limits.append(CATEGORY_RULE)
    if "comptage" in topics or "sens" in topics:
        dirs = {DIRECTION_FR.get(k, k): v for k, v in _json_dict(analysis.get("by_direction_json")).items() if v}
        e.add("Comptés par sens", _fmt_counts(dirs), CALCULATED, counter)
    if "categories" in topics:
        tracked = {}
        for v in vehicles:
            tracked[v["vehicle_class"]] = tracked.get(v["vehicle_class"], 0) + 1
        source = "YOLO best.pt + ByteTrack — table vehicles"
        if "bicycle" in tracked:
            source += " ; « bicycle » : avis du modèle EXTERNE (mode vélo)"
            if BICYCLE_MODE_LIMIT not in e.limits:
                e.limits.append(BICYCLE_MODE_LIMIT)
        e.add("Véhicules suivis par catégorie (comptés ou non)", f"{_fmt_counts(tracked)} "
              f"({len(vehicles)} identifiants)", OBSERVED, source)
        e.limits.append(MODEL_CLASSES_LIMIT)
        e.limits.append("Un même véhicule peut recevoir plusieurs identifiants (suivi coupé) : le "
                        "nombre d'identifiants dépasse le nombre réel de véhicules.")
    if "comptage" in topics:
        e.limits.append(COUNTING_RULE)
    if "alertes" in topics:
        by_type, natures = {}, {}
        for ev in events:
            label = EVENT_LABELS_FR.get(ev["event_type"], ev["event_type"])
            by_type[label] = by_type.get(label, 0) + 1
            n = event_nature(ev, analysis, controlled_videos)
            natures[n] = natures.get(n, 0) + 1
        e.add("Alertes enregistrées", f"{len(events)} ({_fmt_counts(by_type)})" if events else
              "aucune alerte n'a été enregistrée pour cette analyse", CALCULATED,
              "règles du système (violations.py) — table events")
        if events:
            e.add("Nature des alertes", _fmt_counts(natures), CALCULATED, "event_nature (scenes.py)")
            for ev in events[:10]:
                kmh = f", {ev['speed_kmh']:.0f} km/h" if ev.get("speed_kmh") is not None else ""
                e.add(f"Alerte n° {ev['id']}", f"{EVENT_LABELS_FR.get(ev['event_type'], ev['event_type'])} — "
                      f"ID {ev['track_id']} {ev.get('vehicle_class') or ''}, t = {ev['video_time_s']:.1f} s"
                      f"{kmh} — {ev.get('review_status', 'à vérifier')}", OBSERVED, "table events")
            if len(events) > 10:
                e.add("Autres alertes", f"{len(events) - 10} (voir la page Infractions et événements)",
                      OBSERVED, "table events")
            if natures.get(NATURE_SIMULATION):
                e.limits.append("Les alertes « Simulation » viennent d'un feu SIMULÉ : elles illustrent la "
                                "règle et ne décrivent pas la vidéo.")
        e.limits.append("Une alerte est une alerte POTENTIELLE, à vérifier par un humain, jamais une "
                        "infraction constatée.")
    if "vitesse" in topics or "calibration" in topics:
        calib = analysis.get("calibration_status")
        cal_fr = {"verified": "vérifiée (km/h calibrés)",
                  "unverified": "approximative, NON vérifiée (km/h = estimations)"}.get(
            calib, "absente : aucune vitesse en km/h")
        e.add("Calibration de la scène", cal_fr, PARAMETER if calib == "verified" else ASSUMED,
              "configuration de l'analyse")
    if "vitesse" in topics:
        measured = [v for v in vehicles if v.get("median_speed_kmh") is not None]
        if measured:
            med = sorted(v["median_speed_kmh"] for v in measured)
            mode = speed_mode_of(analysis)
            e.add("Véhicules avec une vitesse", f"{len(measured)} sur {len(vehicles)}", CALCULATED,
                  "SpeedEstimator (membre 3) — table vehicles")
            e.add("Vitesse médiane des véhicules (min → max)",
                  f"{fmt_kmh(med[len(med) // 2], mode)} ({fmt_kmh(med[0], mode)} → {fmt_kmh(med[-1], mode)})",
                  CALCULATED, "table vehicles")
        else:
            e.add("Véhicules avec une vitesse", "aucun (scène non calibrée, ou aucun véhicule mesuré dans "
                  "la zone de mesure)", CALCULATED, "table vehicles")
    light = analysis.get("light_mode")
    if "alertes" in topics and light:
        e.add("Feu de circulation", {"off": "non configuré", "hsv": "couleur lue dans la vidéo (HSV)",
                                     "schedule": "SIMULÉ (cycle programmé)",
                                     "manual": "saisi manuellement"}.get(light, light), PARAMETER,
              "configuration de l'analyse")
    e.data_sources.append(f"historique SQLite : analyse n° {analysis['id']} (tables analyses, vehicles, events)")
    return e


# ----------------------------------------------------------------------
# Événements
# ----------------------------------------------------------------------
def _common(e, event, analysis, tracks):
    e.add("Type d'événement", EVENT_LABELS_FR.get(event["event_type"], event["event_type"]),
          CALCULATED, "events")
    e.add("Analyse", f"n° {event['analysis_id']} — {Path((analysis or {}).get('video_path') or '?').name}",
          OBSERVED, "analyses")
    e.add("Moment", f"image {event.get('frame_index')}, t = {event['video_time_s']:.2f} s",
          OBSERVED, "events")
    if event.get("track_id") is not None:
        e.add("Véhicule (ID de suivi)", event["track_id"], OBSERVED, "ByteTrack")
        e.add("Catégorie", event.get("vehicle_class"), OBSERVED, "YOLO best.pt")
        row, prev = row_of(tracks, event["track_id"], event.get("frame_index"))
        if row is not None:
            e.add("Confiance YOLO à cette image", f"{row['confidence']:.3f}" if row["confidence"]
                  is not None else None, OBSERVED, "tracks.csv")
            e.add("Boîte englobante à cette image", _fmt_box(row["bbox"]), OBSERVED, "tracks.csv")
        else:
            e.add("Détection à cette image", "non retrouvée (tracks.csv absent ou incomplet)",
                  OBSERVED, "tracks.csv")
        return row, prev
    return None, None


def explain_speed_event(event, analysis, tracks=None, details=None):
    cfg = analysis_config(analysis)
    details = details or {}
    mode = speed_mode_of(analysis)
    calib = (details.get("calibration_status") or (analysis or {}).get("calibration_status"))
    indicative = event["event_type"] == SPEEDING_INDICATIVE
    legacy_unverified = event["event_type"] == SPEEDING and calib != "verified"
    title = ("Vitesse indicative" if indicative or legacy_unverified else "Excès de vitesse potentiel")
    e = Explanation(f"{title} — véhicule ID {event.get('track_id')}")
    row, _ = _common(e, event, analysis, tracks or {})
    retained = fmt_kmh(event.get("speed_kmh"), mode)
    if details.get("consecutive") and mode != "masked":
        # SpeedLimitChecker enregistre la MÉDIANE des mesures consécutives au-dessus du
        # seuil, pas la valeur de la seule image de déclenchement
        retained += f" — médiane des {details['consecutive']} mesures consécutives au-dessus du seuil"
    e.add("Vitesse estimée au déclenchement", retained, CALCULATED,
          "SpeedLimitChecker (membre 3)")
    if row is not None and row.get("speed_smoothed_kmh") is not None:
        e.add("Vitesse stabilisée à l'image de l'alerte", fmt_kmh(row["speed_smoothed_kmh"], mode),
              CALCULATED, "tracks.csv (speed_smoothed_kmh)")
    e.add("Vitesse estimée maximale", fmt_kmh(details.get("max_speed_kmh"), mode), CALCULATED,
          "SpeedLimitChecker (membre 3)")
    e.add("Mesures consécutives au-dessus du seuil", details.get("consecutive"), CALCULATED,
          "SpeedLimitChecker (membre 3)")
    limit, margin = event.get("speed_limit_kmh"), details.get("margin_kmh")
    e.add("Limite configurée", None if limit is None else f"{limit:g} km/h", PARAMETER, "config")
    e.add("Marge de tolérance", None if margin is None else f"{margin:g} km/h", PARAMETER, "config")
    if details.get("demo_limit"):
        e.add("Nature de la limite", "limite de DÉMONSTRATION (speed.demo_limit), pas une limite "
              "réglementaire vérifiée de la scène", PARAMETER, "speed.demo_limit")
    n_min = (cfg.get("speed") or {}).get("min_consecutive")
    e.add("Mesures consécutives exigées", n_min, PARAMETER, "config")
    window = details.get("smoothing_window")
    if window is not None:
        e.add("Stabilisation temporelle", f"médiane glissante des {window} dernières estimations "
              "brutes du véhicule" if window > 1 else "aucune (estimations brutes)", PARAMETER,
              "speed.smoothing_window")
        raw = details.get("raw_speeds_window_kmh") or []
        if mode == "masked":
            raw_txt = f"{len(raw)} valeurs, " + fmt_kmh(0.0, mode) if raw else None
        else:
            star = "*" if mode == "unverified" else ""
            raw_txt = (", ".join(f"{v:g}{star}" for v in raw) + " km/h") if raw else None
        e.add("Estimations brutes dans la fenêtre au déclenchement", raw_txt, CALCULATED,
              "SpeedEstimator (membre 3)")
    calib_txt = {"verified": "déclarée vérifiée (statut déclaratif, non contrôlé par le logiciel)",
                 "unverified": "NON validée (homographie approximative)",
                 "absente": "absente"}.get(calib, calib)
    e.add("Statut de calibration", calib_txt, PARAMETER if calib == "verified" else ASSUMED, "analyses")
    e.add("Sol plan (hypothèse de l'homographie)", "supposé", ASSUMED, "SpeedEstimator (membre 3)")
    seuil = f"{limit + margin:g} km/h" if limit is not None and margin is not None else NOT_RECORDED
    smoothed = window is not None and window > 1
    e.rule = (f"Vitesse estimée{' STABILISÉE (médiane glissante)' if smoothed else ''} > limite + marge "
              f"(= {seuil}) pendant au moins {n_min or '?'} mesures consécutives ; une mesure "
              "indisponible remet le compteur à zéro (SpeedLimitChecker, membre 3).")
    if smoothed:
        e.rule += (f" La médiane de {window} valeurs n'est calculée qu'à partir de {window // 2 + 1} "
                   "estimations : une mesure aberrante isolée ne peut pas déclencher l'alerte.")
    if indicative:
        e.conclusion = ("Alerte INDICATIVE : l'estimation dépasse le seuil, mais la calibration n'est "
                        "pas validée. Ce n'est PAS une infraction confirmée ni un excès de vitesse constaté.")
    elif legacy_unverified:
        e.conclusion = ("Alerte enregistrée en « excès de vitesse » alors que la calibration n'était "
                        "pas validée (analyse antérieure à la séparation des alertes indicatives) : "
                        "à considérer comme INDICATIVE, pas comme une infraction.")
    else:
        e.conclusion = ("Excès de vitesse POTENTIEL, à vérifier par un humain. Ce n'est pas un "
                        "constat officiel d'infraction.")
    if details.get("demo_limit"):
        e.limits.append("La limite utilisée est un réglage de démonstration : le dépassement est "
                        "relatif à ce réglage, pas à la signalisation réelle de la scène.")
    e.limits += ["La précision des km/h n'a pas été mesurée contre une référence (radar, GPS).",
                 "La vitesse dépend du point au sol : une boîte qui tremble ou change de taille "
                 "fausse l'estimation.",
                 "Un changement d'ID par le suivi remet la mesure à zéro."]
    e.data_sources += ["events (SQLite)", "analyses.config_json", "tracks.csv"]
    return e


def explain_red_light_event(event, analysis, tracks=None, details=None):
    cfg = analysis_config(analysis)
    details = details or {}
    tracks = tracks or {}
    e = Explanation(f"Passage potentiel au feu rouge — véhicule ID {event.get('track_id')}")
    row, prev = _common(e, event, analysis, tracks)
    source = details.get("light_source")
    e.add("État du feu au franchissement", "rouge (état stabilisé)" if event.get("light_state") == "red"
          else event.get("light_state"), OBSERVED if source == "hsv" else ASSUMED, "traffic_light")
    e.add("Origine de l'état du feu", LIGHT_SOURCE_FR.get(source, source),
          OBSERVED if source == "hsv" else ASSUMED, "events.details_json")
    e.add("Rouge depuis", None if details.get("red_duration_s") is None
          else f"{details['red_duration_s']:.2f} s", CALCULATED, "stabilisation du feu")
    if details.get("direction") is not None or "direction_source" in details:
        src_fr = {"ground_point": "point au sol au franchissement",
                  "tracker": "sens du suivi (repli)"}.get(details.get("direction_source"),
                                                          details.get("direction_source"))
        e.add("Direction calculée", f"{DIRECTION_FR.get(details.get('direction'), details.get('direction'))}"
              f" — d'après : {src_fr}", CALCULATED, "RedLightViolationDetector")
        if "direction_tracker" in details:
            e.add("Sens selon le suivi (centre de la boîte)",
                  DIRECTION_FR.get(details["direction_tracker"], details["direction_tracker"]),
                  CALCULATED, "VehicleTrackerCounter (membre 2)")
    else:
        e.add("Direction calculée", None, CALCULATED, "events.details_json")
    e.add("Confirmation", f"toujours au-delà de la ligne à l'image {details.get('confirmed_frame')}"
          if details.get("confirmed_frame") is not None else None, CALCULATED, "RedLightViolationDetector")
    stop = cfg.get("stop_line")
    if stop:
        e.add("Ligne d'arrêt", f"{stop['points'][0]} → {stop['points'][1]} px, côté franchi : "
              f"{stop.get('crossing_direction') or ('point ' + str(stop.get('after_point')))}",
              PARAMETER, "config")
        if row is not None:
            line = StopLine(stop["points"], stop.get("crossing_direction", "down"), stop.get("after_point"))
            side_fr = {-1: "côté d'approche", 0: "sur la ligne", 1: "côté franchi"}
            g = ground_point(row["bbox"])
            # référence : dernière position NON située sur la ligne (même règle que le détecteur)
            earlier = [r for r in tracks.get(event["track_id"], []) if r["frame"] < row["frame"]]
            prev = next((r for r in reversed(earlier) if line.side(ground_point(r["bbox"])) != 0), prev)
            if prev is not None:
                gp = ground_point(prev["bbox"])
                e.add("Position du point au sol",
                      f"image {prev['frame']} : ({gp[0]:.0f}, {gp[1]:.0f}) px, {side_fr[line.side(gp)]} ; "
                      f"image {row['frame']} : ({g[0]:.0f}, {g[1]:.0f}) px, {side_fr[line.side(g)]}",
                      CALCULATED, "tracks.csv + ligne d'arrêt")
            else:
                e.add("Position du point au sol", f"image {row['frame']} : ({g[0]:.0f}, {g[1]:.0f}) px, "
                      f"{side_fr[line.side(g)]}", CALCULATED, "tracks.csv + ligne d'arrêt")
    else:
        e.add("Ligne d'arrêt", None, PARAMETER, "config")
    viol = cfg.get("violations") or {}
    e.add("Durée minimale de rouge", f"{viol.get('min_red_duration_s')} s"
          if viol.get("min_red_duration_s") is not None else None, PARAMETER, "config")
    e.add("Images de confirmation", viol.get("confirm_frames"), PARAMETER, "config")
    e.add("Sens soumis à la règle", "tous" if not viol.get("allowed_directions")
          else ", ".join(viol["allowed_directions"]), PARAMETER, "config")
    e.rule = ("Le véhicule a été vu du côté d'approche, son point au sol a traversé le segment de la "
              "ligne d'arrêt, le feu stabilisé était rouge depuis au moins la durée minimale, le sens "
              "est autorisé, et le véhicule est resté au-delà de la ligne pendant les images de "
              "confirmation (RedLightViolationDetector).")
    e.conclusion = ("Passage POTENTIEL au feu rouge, à vérifier par un humain. Ce n'est pas une "
                    "infraction constatée.")
    if source == "simulé":
        e.conclusion += (" Le feu est SIMULÉ : l'événement illustre la règle, il ne décrit pas l'état "
                         "d'un vrai feu.")
    elif source == "manuel":
        e.conclusion += " L'état du feu a été saisi à la main par l'opérateur."
    e.limits += ["La détection HSV du feu est expérimentale (jamais validée sur une vraie scène).",
                 "La stabilisation retarde l'état rouge de quelques images.",
                 "Un changement d'ID au moment du franchissement empêche l'alerte (faux négatif).",
                 "Le point au sol dépend de la boîte : une boîte imprécise déplace le franchissement."]
    e.data_sources += ["events (SQLite)", "analyses.config_json", "tracks.csv"]
    return e


def explain_wrong_way_event(event, analysis, tracks=None, details=None):
    cfg = analysis_config(analysis)
    details = details or {}
    tracks = tracks or {}
    e = Explanation(f"Circulation potentielle à contresens — véhicule ID {event.get('track_id')}")
    row, _ = _common(e, event, analysis, tracks)
    lane = details.get("lane")
    lanes = {(ln.get("name") or f"voie {i + 1}"): ln
             for i, ln in enumerate((cfg.get("wrong_way") or {}).get("lanes") or [])}
    lane_cfg = lanes.get(lane) or {}
    e.add("Voie", lane, CALCULATED, "WrongWayDetector (zone contenant le point au sol)")
    e.add("Sens autorisé de la voie",
          f"{DIRECTION_FR.get(details.get('expected_direction'), details.get('expected_direction'))}"
          f" (vecteur {details.get('expected_vector')})", PARAMETER, "config wrong_way.lanes")
    e.add("Zone de la voie", "toute l'image" if lane_cfg and lane_cfg.get("zone") is None
          else (str(lane_cfg["zone"]) + " px") if lane_cfg else None, PARAMETER, "config wrong_way.lanes")
    e.add("Sens observé (point au sol)",
          DIRECTION_FR.get(details.get("observed_direction"), details.get("observed_direction")),
          CALCULATED, "WrongWayDetector")
    vec = details.get("observed_vector_px")
    e.add(f"Déplacement du point au sol (image {details.get('displacement_from_frame')} → "
          f"{event.get('frame_index')})",
          None if vec is None else f"dx = {vec[0]:+.0f} px, dy = {vec[1]:+.0f} px, "
          f"soit {details.get('displacement_px')} px", CALCULATED, "WrongWayDetector")
    e.add("Écart angulaire avec le sens interdit", None if details.get("angle_to_forbidden_deg") is None
          else f"{details['angle_to_forbidden_deg']}°", CALCULATED, "WrongWayDetector")
    e.add("Observations consécutives à contresens", details.get("consecutive_observations"),
          CALCULATED, "WrongWayDetector")
    if details.get("first_against_frame") is not None:
        t = details.get("first_against_timestamp")
        e.add("Première observation à contresens", f"image {details['first_against_frame']}"
              + ("" if t is None else f" (t = {t:.2f} s)"), CALCULATED, "WrongWayDetector")
    # recalcul indépendant à partir de tracks.csv (contrôle de cohérence)
    start = next((r for r in tracks.get(event.get("track_id"), [])
                  if r["frame"] == details.get("displacement_from_frame")), None)
    if row is not None and start is not None:
        (x0, y0), (x1, y1) = ground_point(start["bbox"]), ground_point(row["bbox"])
        e.add("Contrôle à partir de tracks.csv", f"dx = {x1 - x0:+.0f} px, dy = {y1 - y0:+.0f} px "
              "(boîtes arrondies au pixel)", CALCULATED, "tracks.csv")
    e.add("Sens selon le suivi (centre de la boîte)",
          DIRECTION_FR.get(details.get("tracker_direction"), details.get("tracker_direction")),
          CALCULATED, "VehicleTrackerCounter (membre 2) — information, non utilisée par la règle")
    for label, key, unit in (("Écart entre positions comparées", "window_frames", " observations"),
                             ("Déplacement minimal", "min_displacement_px", " px"),
                             ("Observations consécutives exigées", "min_observations", ""),
                             ("Écart angulaire maximal", "max_angle_deg", "°")):
        e.add(label, None if details.get(key) is None else f"{details[key]:g}{unit}", PARAMETER,
              "config wrong_way")
    e.add("Sens autorisé conforme à la réalité de la voie", "supposé (saisi par l'opérateur)",
          ASSUMED, "config wrong_way.lanes")
    e.rule = ("Dans la voie, on compare la position du point au sol à celle mémorisée « window » observations "
              "plus tôt (même ID). Si le déplacement dépasse min_displacement_px et fait un angle d'au plus "
              "max_angle_deg avec le sens OPPOSÉ au sens autorisé de la voie, l'observation est « à "
              "contresens » ; un déplacement trop faible ou dans un autre sens remet la confirmation à "
              "zéro. Alerte après min_observations observations consécutives ; un seul événement par "
              "ID (WrongWayDetector).")
    e.conclusion = ("Circulation POTENTIELLE à contresens, à vérifier par un humain. Ce n'est pas un "
                    "constat d'infraction : la conclusion dépend entièrement du sens autorisé configuré "
                    "pour la voie ; « vers le haut » ou « vers le bas » n'est pas en soi un contresens.")
    e.limits += ["Le sens autorisé et les zones de voie sont saisis à la main : une erreur de "
                 "configuration produit de fausses alertes.",
                 "Le déplacement est mesuré en pixels (perspective non corrigée) : un véhicule lointain "
                 "ou lent peut rester sous le seuil (faux négatif).",
                 "Une marche arrière ou une manœuvre (stationnement) dans la voie est indiscernable "
                 "d'un contresens.",
                 "Un changement d'ID ou une absence de plus de max_gap_frames images remet la "
                 "confirmation à zéro.",
                 "Un véhicule détecté deux fois (deux boîtes presque identiques) ne produit qu'une "
                 "alerte si les boîtes se recouvrent à au moins wrong_way.duplicate_iou ; en deçà, "
                 "deux alertes restent possibles pour le même véhicule."]
    e.data_sources += ["events (SQLite)", "analyses.config_json", "tracks.csv"]
    return e


def explain_congestion_event(event, analysis, tracks=None, details=None):
    cfg = analysis_config(analysis)
    details = details or {}
    mode = speed_mode_of(analysis)
    cong = cfg.get("congestion") or {}
    e = Explanation("Congestion prolongée")
    _common(e, event, analysis, tracks or {})
    e.add("Début de la congestion", None if details.get("start_s") is None
          else f"{details['start_s']:.2f} s", CALCULATED, "CongestionMonitor (membre 2)")
    e.add("Durée", None if details.get("duration_s") is None else f"{details['duration_s']:.2f} s",
          CALCULATED, "CongestionMonitor (membre 2)")
    e.add("Véhicules dans la zone", details.get("vehicle_count"), OBSERVED, "YOLO + suivi")
    e.add("Vitesse moyenne", fmt_kmh(event.get("speed_kmh"), mode) if details.get("speed_available")
          else "indisponible (densité seule)", CALCULATED, "SpeedEstimator (membre 3)")
    e.add("Seuil « dense »", cong.get("high_threshold"), PARAMETER, "config")
    e.add("Vitesse lente", None if cong.get("slow_speed_kmh") is None else f"{cong['slow_speed_kmh']} km/h",
          PARAMETER, "config")
    e.add("Durée minimale", None if cong.get("min_duration_s") is None else f"{cong['min_duration_s']} s",
          PARAMETER, "config")
    e.add("Zone surveillée", "toute l'image" if not cong.get("zone") else str(cong["zone"]),
          PARAMETER, "config")
    e.rule = ("Niveau « dense » (au moins high_threshold véhicules) et vitesse moyenne inférieure à "
              "slow_speed_kmh pendant au moins min_duration_s ; sans vitesse, densité seule.")
    e.conclusion = "Événement de trafic (pas une infraction), à interpréter par un opérateur."
    e.limits.append("Seuils jamais évalués sur une vidéo dense.")
    e.data_sources += ["events (SQLite)", "analyses.config_json"]
    return e


def explain_event(event, analysis, tracks=None):
    """Explication structurée d'un événement enregistré (ligne de ``events``)."""
    e = _explain_event(event, analysis, tracks)
    if SYSTEM_RULES_LIMIT not in e.limits:
        e.limits.append(SYSTEM_RULES_LIMIT)
    return e


def _explain_event(event, analysis, tracks=None):
    try:
        details = json.loads(event.get("details_json") or "{}") or {}
    except ValueError:
        details = {}
    kind = event["event_type"]
    if kind in (SPEEDING, SPEEDING_INDICATIVE):
        return explain_speed_event(event, analysis, tracks, details)
    if kind == RED_LIGHT:
        return explain_red_light_event(event, analysis, tracks, details)
    if kind == CONGESTION:
        return explain_congestion_event(event, analysis, tracks, details)
    if kind == WRONG_WAY:
        return explain_wrong_way_event(event, analysis, tracks, details)
    e = Explanation(f"Événement « {kind} »")
    _common(e, event, analysis, tracks or {})
    e.conclusion = "Type d'événement inconnu de ce module : seules les données brutes sont affichées."
    return e


# ----------------------------------------------------------------------
# Visualisation
# ----------------------------------------------------------------------
def read_video_frame(video_path, frame_index):
    if not video_path or frame_index is None or not Path(video_path).exists():
        return None
    cap = cv2.VideoCapture(str(video_path))
    try:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(frame_index))
        ok, frame = cap.read()
        return frame if ok else None
    finally:
        cap.release()


def _load_image(path):
    if not path or not Path(path).exists():
        return None
    return cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)


def _draw_wrong_way(img, event, cfg):
    """Zones de voie, sens autorisé (cyan) et déplacement observé (rouge)."""
    try:
        d = json.loads(event.get("details_json") or "{}") or {}
    except ValueError:
        d = {}
    for i, lane in enumerate((cfg.get("wrong_way") or {}).get("lanes") or []):
        if lane.get("zone"):
            pts = np.array(lane["zone"], dtype=np.int32).reshape(-1, 1, 2)
            thick = 2 if (lane.get("name") or f"voie {i + 1}") == d.get("lane") else 1
            cv2.polylines(img, [pts], True, (255, 255, 0), thick)
    g, vec, ev = d.get("ground_point"), d.get("observed_vector_px"), d.get("expected_vector")
    if g and vec:
        cv2.arrowedLine(img, (int(g[0] - vec[0]), int(g[1] - vec[1])), (int(g[0]), int(g[1])),
                        (0, 0, 255), 2, tipLength=0.25)
    if g and ev:
        cv2.arrowedLine(img, (int(g[0]), int(g[1])), (int(g[0] + 40 * ev[0]), int(g[1] + 40 * ev[1])),
                        (255, 255, 0), 2, tipLength=0.3)


def render_event_image(event, analysis, tracks=None, video_path=None, snapshot_path=None, trail=20):
    """Image explicative. Retourne (image BGR ou None, origine de l'image).

    Fond : image BRUTE de la vidéo à l'image de l'événement si la vidéo est
    disponible, sinon la capture enregistrée (qui porte déjà une légende)."""
    tracks = tracks or {}
    frame_index = event.get("frame_index")
    img = read_video_frame(video_path, frame_index)
    origin = "image brute de la vidéo"
    if img is None:
        img = _load_image(snapshot_path)
        origin = "capture enregistrée (déjà annotée)"
    if img is None:
        return None, "aucune image disponible (vidéo et capture absentes)"
    img = img.copy()
    cfg = analysis_config(analysis)
    h, w = img.shape[:2]
    if cfg.get("line_y") is not None:
        y = int(cfg["line_y"])
        cv2.line(img, (0, y), (w, y), (255, 160, 0), 1)
        _put(img, "comptage", (4, max(14, y - 6)), (255, 160, 0), 0.45)
    stop = cfg.get("stop_line")
    if stop:
        (ax, ay), (bx, by) = stop["points"]
        cv2.line(img, (int(ax), int(ay)), (int(bx), int(by)), (0, 0, 255), 2)
        _put(img, "ligne d'arrêt", (int(ax) + 4, max(14, int(ay) - 6)), (80, 80, 255), 0.45)
    if event.get("event_type") == WRONG_WAY:
        _draw_wrong_way(img, event, cfg)
    target = event.get("track_id")
    for r in rows_at(tracks, frame_index):
        x1, y1, x2, y2 = (int(v) for v in r["bbox"])
        is_target = r["track_id"] == target
        color = (0, 165, 255) if is_target else (200, 200, 200)
        cv2.rectangle(img, (x1, y1), (x2, y2), color, 3 if is_target else 1)
        label = f"#{r['track_id']} {r['class']} {r['confidence']:.2f}" if r["confidence"] is not None \
            else f"#{r['track_id']} {r['class']}"
        _put(img, label, (max(2, x1), max(16, y1 - 6)), color, 0.5)
    if target is not None:
        rows = [r for r in tracks.get(target, []) if r["frame"] <= (frame_index or 0)][-trail:]
        pts = [tuple(int(v) for v in ground_point(r["bbox"])) for r in rows]
        for a, b in zip(pts, pts[1:]):
            cv2.line(img, a, b, (255, 0, 255), 2)
        if pts:
            cv2.circle(img, pts[-1], 6, (255, 0, 255), -1)
    legend = ["orange : véhicule concerné (boîte YOLO, ID ByteTrack, confiance) — observé",
              "violet : trajectoire du point au sol — calculé", f"fond : {origin}"]
    if event.get("event_type") == WRONG_WAY:
        legend.insert(2, "rouge : déplacement observé — cyan : sens autorisé de la voie (config)")
    for i, text in enumerate(legend):
        _put(img, text, (6, h - 10 - 20 * (len(legend) - 1 - i)), (255, 255, 255), 0.45)
    return img, origin


# ----------------------------------------------------------------------
# Carte d'occlusion (expérimental)
# ----------------------------------------------------------------------
_MODELS = {}


def _yolo(model_path):
    key = str(model_path)
    if key not in _MODELS:
        from ultralytics import YOLO
        _MODELS[key] = YOLO(key)
    return _MODELS[key]


def _iou(a, b):
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def matched_confidence(results, bbox, class_index, iou_min=0.5):
    """Confiance de la détection correspondante (même classe, IoU >= iou_min)
    pour chaque résultat ultralytics ; 0 si la détection a disparu."""
    out = []
    for r in results:
        best = 0.0
        if r.boxes is not None:
            for b, c, k in zip(r.boxes.xyxy.cpu().numpy(), r.boxes.conf.cpu().numpy(),
                               r.boxes.cls.cpu().numpy()):
                if int(k) == class_index and _iou(b, bbox) >= iou_min:
                    best = max(best, float(c))
        out.append(best)
    return out


def occlusion_map(model_path, frame, bbox, class_name, grid=6, iou_min=0.5, fill=114,
                  predictor=None):
    """Sensibilité à l'occlusion d'UNE détection.

    Chaque case d'une grille ``grid`` x ``grid`` posée sur la boîte est masquée
    (gris uniforme) ; on relance le modèle et on mesure la confiance de la même
    détection (même classe, IoU >= ``iou_min``). Retourne un dict :
    ``base`` (confiance sans masque), ``drops`` (baisse par case, grid x grid),
    ``lost`` (cases dont le masque fait disparaître la détection), ``overlay``
    (image BGR). ``predictor(images) -> [confiances]`` permet de remplacer le
    modèle (tests).
    """
    x1, y1, x2, y2 = (int(round(v)) for v in bbox)
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = max(0, x1), max(0, y1), min(w, x2), min(h, y2)
    if x2 - x1 < grid or y2 - y1 < grid:
        raise ValueError("Boîte trop petite pour une carte d'occlusion.")
    if predictor is None:
        model = _yolo(model_path)
        names = {v: k for k, v in model.names.items()}
        if class_name not in names:
            raise ValueError(f"Classe « {class_name} » inconnue du modèle.")
        cls_idx = names[class_name]

        def predictor(images):
            return matched_confidence(model.predict(images, conf=0.01, verbose=False),
                                      [x1, y1, x2, y2], cls_idx, iou_min)
    xs = np.linspace(x1, x2, grid + 1).astype(int)
    ys = np.linspace(y1, y2, grid + 1).astype(int)
    images = [frame]
    for gy in range(grid):
        for gx in range(grid):
            im = frame.copy()
            im[ys[gy]:ys[gy + 1], xs[gx]:xs[gx + 1]] = fill
            images.append(im)
    confs = predictor(images)
    base = confs[0]
    drops = (base - np.asarray(confs[1:], dtype=np.float32)).reshape(grid, grid)
    lost = (np.asarray(confs[1:]) == 0).reshape(grid, grid)
    heat = np.clip(drops, 0, None)
    heat = heat / heat.max() if heat.max() > 0 else heat
    overlay = frame.copy()
    for gy in range(grid):
        for gx in range(grid):
            cell = overlay[ys[gy]:ys[gy + 1], xs[gx]:xs[gx + 1]]
            color = cv2.applyColorMap(np.uint8([[int(heat[gy, gx] * 255)]]), cv2.COLORMAP_JET)[0, 0]
            cell[:] = (0.5 * cell + 0.5 * color).astype(np.uint8)
            if lost[gy, gx]:
                cv2.line(overlay, (xs[gx], ys[gy]), (xs[gx + 1], ys[gy + 1]), (255, 255, 255), 1)
    cv2.rectangle(overlay, (x1, y1), (x2, y2), (255, 255, 255), 2)
    return {"base": base, "drops": drops, "lost": lost, "overlay": overlay, "grid": grid,
            "iou_min": iou_min}


def occlusion_summary(result):
    d = result["drops"]
    gy, gx = np.unravel_index(int(np.argmax(d)), d.shape)
    return (f"Confiance sans masque : {result['base']:.3f}. Plus forte baisse en masquant la case "
            f"(ligne {gy + 1}, colonne {gx + 1}) : -{max(0.0, float(d.max())):.3f}. Cases faisant "
            f"disparaître la détection : {int(result['lost'].sum())}/{d.size}. "
            "Lecture : les zones chaudes sont celles dont le masquage fait le plus baisser la "
            "confiance pour CETTE détection. Une baisse peut aussi venir d'un changement de forme "
            f"de la boîte (IoU < {result['iou_min']}) ; ce n'est pas une explication du "
            "raisonnement interne du réseau.")
