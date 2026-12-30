"""Intégration finale (membre 4).

Coordonne, pour chaque image de la vidéo :
lecture (video_loader) -> détection + ByteTrack (membre 1, detection.py)
-> suivi, comptage, sens (membre 2, tracking_count.py)
-> vitesse et alertes de vitesse (membre 3, speed_estimation.py)
-> état du feu (traffic_light.py) -> règles d'infraction (violations.py)
-> congestion (membre 2, congestion.py) -> historique SQLite (database.py)
-> statistiques (statistics.py) -> interface (interface.py) / exports.

Le pipeline historique (src/pipeline.py + main.py à la racine) n'est pas
modifié et reste utilisable ; ce module reproduit les mêmes appels en y
ajoutant les étapes du membre 4.

Lancement (depuis la racine du projet) :
    python -m src.main                                   # interface graphique
    python -m src.main --video videos/input/demo.mp4 --headless [--config config.json]
"""
import argparse
import gc
import logging
import os
import sys
import threading
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
# Les réglages d'Ultralytics restent dans le dossier du projet (pas dans %APPDATA%).
os.environ.setdefault("YOLO_CONFIG_DIR", str(PROJECT_ROOT / ".ultralytics"))
if str(PROJECT_ROOT) not in sys.path:       # pour « import config »
    sys.path.insert(0, str(PROJECT_ROOT))

import cv2  # noqa: E402

from config import ConfigError, load_config, resolve_path  # noqa: E402

from .categories import counted_by_class, resolve_category  # noqa: E402
from .congestion import CongestionEstimator, CongestionMonitor, CongestionZone  # noqa: E402
from .count_guard import GuardedTrackerCounter  # noqa: E402
from .database import Database  # noqa: E402
from .pipeline import FIELDS as PIPELINE_FIELDS  # noqa: E402
from .speed_estimation import SpeedEstimator, SpeedLimitChecker  # noqa: E402
from .statistics import VehicleAggregator  # noqa: E402
from .traffic_light import STATE_COLORS, STATE_LABELS_FR, build_traffic_light  # noqa: E402
from .video_loader import read_frames, video_info  # noqa: E402
from .violations import (CONGESTION, EVENT_LABELS_FR, RED_LIGHT,  # noqa: E402
                         SPEEDING, SPEEDING_INDICATIVE, WRONG_WAY,
                         RedLightViolationDetector, SpeedSmoother, SpeedViolationRecorder,
                         StopLine, WrongWayDetector, box_iou, congestion_event)

# calibration_status : "verified", "unverified" ou "absente" (qualifie speed_kmh)
# speed_kmh : valeur BRUTE du membre 3 ; speed_smoothed_kmh : médiane glissante
# (membre 4, speed.smoothing_window) utilisée pour la limite et l'affichage.
# mentions de la vérification des deux-roues (modèle externe) dans la vidéo
TWO_WHEELER_TAGS = {"velo probable": "velo?", "moto confirmee": "moto ok"}
TRACKS_FIELDS = PIPELINE_FIELDS + ["light_state", "calibration_status", "speed_smoothed_kmh"]
DISCLAIMER = "Alertes potentielles - verification humaine requise"


SPEED_MASKED_TEXT = "vitesse masquee : calibration non validee"
SPEEDING_UNVERIFIED_TEXT = "exces fonde sur une estimation NON validee (calibration non verifiee)"
SPEED_UNVERIFIED_TEXT = "*vitesse estimee NON validee (calibration non verifiee)"
SPEEDING_INDICATIVE_TEXT = "VITESSE INDICATIVE : calibration non verifiee, PAS une infraction"
WRONG_WAY_BANNER = "VEHICULE A CONTRESENS"
SPEEDING_BANNER = "EXCES DE VITESSE"
WRONG_WAY_COLOR = (0, 0, 255)          # rouge
SPEEDING_COLOR = (255, 0, 200)         # magenta : distinct du contresens et du feu
INDICATIVE_COLOR = (0, 165, 255)       # orange : indication, pas une infraction
LANE_COLOR = (255, 255, 0)
# Modes d'affichage des km/h (règle unique pour vidéo, captures, console, interface)
SPEED_MODE_MASKED, SPEED_MODE_UNVERIFIED, SPEED_MODE_VERIFIED = "masked", "unverified", "verified"


class AnalysisError(RuntimeError):
    """Erreur expliquée à l'utilisateur (vidéo illisible, modèle absent...)."""


def speed_display_mode(cfg):
    """Mode d'affichage des km/h, sans changer aucun calcul (règle 7.1) :

    - ``"verified"``   : calibration présente et déclarée ``verified`` -> km/h normaux ;
    - ``"unverified"`` : calibration non vérifiée MAIS ``speed.show_unverified_kmh``
      -> chaque km/h affiché porte un astérisque « * = estimation non validée » ;
    - ``"masked"``     : tous les autres cas (défaut) -> km/h masqués.
    """
    if not cfg or not cfg.get("calibration"):
        return SPEED_MODE_MASKED
    speed = cfg.get("speed") or {}
    if speed.get("calibration_status") == "verified":
        return SPEED_MODE_VERIFIED
    return SPEED_MODE_UNVERIFIED if speed.get("show_unverified_kmh") else SPEED_MODE_MASKED


# Politique des alertes de vitesse
SPEED_ALERTS_VERIFIED, SPEED_ALERTS_INDICATIVE = "verified", "indicative"
SPEED_ALERTS_OFF, SPEED_ALERTS_NONE = "off", "none"


def speed_alert_mode(cfg):
    """Politique des alertes de vitesse (I2), sans toucher à SpeedLimitChecker :

    - ``"none"``       : pas de calibration ou pas de limite -> aucune alerte ;
    - ``"verified"``   : calibration vérifiée -> événements ``speeding`` ;
    - ``"indicative"`` : calibration non vérifiée, ``speed.unverified_alerts``
      = "indicative" (défaut) -> événements ``speeding_indicative`` ;
    - ``"off"``        : calibration non vérifiée, ``unverified_alerts`` = "off"
      -> aucune alerte (les estimations restent enregistrées).
    """
    speed = (cfg or {}).get("speed") or {}
    if not (cfg or {}).get("calibration") or not speed.get("limit_kmh"):
        return SPEED_ALERTS_NONE
    if speed.get("calibration_status") == "verified":
        return SPEED_ALERTS_VERIFIED
    return SPEED_ALERTS_OFF if speed.get("unverified_alerts") == "off" else SPEED_ALERTS_INDICATIVE


def speed_display_allowed(cfg):
    """True si les km/h peuvent être affichés (vérifiés, ou estimations marquées *)."""
    return speed_display_mode(cfg) != SPEED_MODE_MASKED


def console_speed_text(event, mode):
    """Vitesse d'un événement pour la sortie console, selon le mode d'affichage."""
    kmh = event.get("speed_kmh")
    if kmh is None:
        text = "—"
    elif mode == SPEED_MODE_MASKED:
        text = "masquée (calibration non validée)"
    elif mode == SPEED_MODE_UNVERIFIED:
        text = f"{kmh}* (estimation non validée)"
    else:
        text = str(kmh)
    if event.get("event_type") == SPEEDING_INDICATIVE:
        text += " ; vitesse indicative (calibration non validée), pas une infraction"
    elif event.get("event_type") == SPEEDING and mode != SPEED_MODE_VERIFIED:
        text += " ; excès fondé sur une estimation non validée"
    return text


def to_common_format(vehicle, speed_kmh, timestamp, frame_index):
    """Format commun (annexe du cahier des charges) construit à partir de la
    sortie du membre 2 et de la vitesse du membre 3, sans modifier leurs modules.

    Le point de contact au sol (milieu du bas de la boîte) est celui utilisé par
    le pipeline du membre 3 pour la vitesse ; il sert aussi pour la ligne d'arrêt.
    """
    x1, y1, x2, y2 = vehicle["bbox"]
    cx, cy = vehicle["centroid"]
    return {"id": vehicle["id"], "class": vehicle["class"],
            "confidence": vehicle["confidence"], "bbox": [x1, y1, x2, y2],
            "center": [cx, cy], "ground_point": [(x1 + x2) / 2.0, y2],
            "direction": vehicle["direction"], "speed_kmh": speed_kmh,
            "timestamp": timestamp, "frame": frame_index}


def project_relative(path):
    """Chemin relatif à la racine du projet s'il s'y trouve (portabilité de la base)."""
    if path is None:
        return None
    path = Path(path).resolve()
    try:
        return str(path.relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path)


def save_image(path, image):
    """cv2.imwrite échoue sur les chemins non ASCII sous Windows : imencode + tofile."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(path.suffix or ".jpg", image)
    if not ok:
        raise IOError(f"Impossible d'encoder l'image {path}")
    buf.tofile(str(path))
    return path


class DuplicateMonitor:
    """Diagnostic des DOUBLES DÉTECTIONS (membre 4), sans rien corriger.

    Deux IDs présents à la même image avec des boîtes presque identiques
    (IoU >= ``iou``, 0,6 par défaut) pendant au moins ``min_frames`` images sont très
    probablement le même véhicule détecté deux fois (souvent « car » et
    « truck » sur un même camion). Les comptages ne sont PAS modifiés : la
    paire est seulement signalée (``quality.json``, historique), pour que
    l'utilisateur sache qu'un véhicule a pu être compté deux fois."""

    def __init__(self, iou=0.6, min_frames=3):
        self.iou, self.min_frames = float(iou), int(min_frames)
        self._pairs = {}                    # (a, b) -> [images, IoU max, 1re image]

    def update(self, vehicles, frame):
        for i, a in enumerate(vehicles):
            for b in vehicles[i + 1:]:
                v = box_iou(a["bbox"], b["bbox"])
                if v >= self.iou:
                    key = tuple(sorted((a["id"], b["id"])))
                    rec = self._pairs.setdefault(key, [0, 0.0, frame])
                    rec[0] += 1
                    rec[1] = max(rec[1], v)

    def report(self, counted_ids=()):
        counted = set(counted_ids)
        pairs = [{"ids": list(k), "frames": n, "max_iou": round(m, 3), "first_frame": f0,
                  "both_counted": k[0] in counted and k[1] in counted}
                 for k, (n, m, f0) in sorted(self._pairs.items()) if n >= self.min_frames]
        return {"duplicate_pairs": pairs,
                "possible_double_counts": sum(p["both_counted"] for p in pairs),
                "iou_threshold": self.iou, "min_frames": self.min_frames}


class AnalysisSession:
    """Une analyse de vidéo. ``run`` est bloquant : l'interface l'exécute dans
    un thread secondaire et reçoit les images via ``on_frame``.

    ``display_layers`` : calques de l'IMAGE ENVOYÉE À ``on_frame`` (aperçu de
    l'interface) ; la vidéo enregistrée garde toujours toutes les annotations.
    Peut être modifié pendant l'analyse (lu à chaque image)."""

    def __init__(self, video_path, config, detector=None, db_path=None, output_dir=None,
                 two_wheeler_check=None):
        self.video_path = Path(video_path)
        # vérification des deux-roues par un modèle externe (src/two_wheelers.py) ;
        # None : construite d'après config["two_wheeler_check"] (tests : objet injecté)
        self.two_wheeler_check = two_wheeler_check
        self.two_wheeler_status = None
        self.cfg = config
        self.detector = detector
        self.db_path = db_path or resolve_path(config["output"]["db_path"])
        self.output_root = Path(output_dir) if output_dir else resolve_path(config["output"]["dir"])
        self.traffic_light = build_traffic_light(config["traffic_light"])
        self.analysis_id = None
        self.status = "idle"
        self.summary = None
        self.display_layers = dict(ALL_LAYERS)
        self.quality = None

    # ------------------------------------------------------------------
    def _build_detector(self):
        if self.detector is not None:
            return self.detector
        model_path = resolve_path(self.cfg["model_path"])
        if not model_path.exists():
            raise AnalysisError(f"Modèle YOLO absent : {model_path}")
        WARMUP.wait(WARMUP_TIMEOUT_S)          # préchauffage en cours : on ne charge pas torch deux fois
        from .detection import VehicleDetector   # import tardif (charge torch)
        # Un détecteur neuf par analyse : ByteTrack (persist=True) garde sinon
        # les pistes de la vidéo précédente.
        return VehicleDetector(model_path)

    def _check_geometry(self, width, height):
        light = self.cfg["traffic_light"]
        if light["mode"] == "hsv":
            x1, y1, x2, y2 = light["roi"]
            if x1 < 0 or y1 < 0 or x2 > width or y2 > height:
                raise AnalysisError(f"La ROI du feu {light['roi']} dépasse l'image ({width}x{height}).")
        if not 0 <= self.cfg["line_y"] < height:
            raise AnalysisError(f"line_y={self.cfg['line_y']} est hors de l'image (hauteur {height}).")
        zone = self.cfg["congestion"].get("zone")
        if zone and any(not (0 <= x <= width and 0 <= y <= height) for x, y in zone):
            raise AnalysisError(f"La zone de congestion {zone} dépasse l'image ({width}x{height}).")
        for lane in (self.cfg.get("wrong_way") or {}).get("lanes", []):
            pts = lane.get("zone")
            if pts and any(not (0 <= x <= width and 0 <= y <= height) for x, y in pts):
                raise AnalysisError(f"La zone de la voie {lane.get('name')!r} {pts} dépasse "
                                    f"l'image ({width}x{height}).")

    # ------------------------------------------------------------------
    def run(self, on_frame=None, stop_event=None, max_frames=None):
        cfg = self.cfg
        try:
            info = video_info(self.video_path)
        except (FileNotFoundError, ValueError) as exc:
            raise AnalysisError(f"Vidéo illisible : {self.video_path} ({exc})") from exc
        cap = cv2.VideoCapture(str(self.video_path))
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or None
        cap.release()
        self._check_geometry(info["width"], info["height"])
        detector = self._build_detector()
        model_classes = getattr(getattr(detector, "model", None), "names", None)

        calib = cfg.get("calibration")
        speed = SpeedEstimator(**calib) if calib else None
        calib_verified = bool(calib) and cfg["speed"]["calibration_status"] == "verified"
        speed_mode = speed_display_mode(cfg)
        show_kmh = speed_mode != SPEED_MODE_MASKED
        limit = cfg["speed"]["limit_kmh"]
        # limite affichée dans la vidéo (statut de vitesse par véhicule)
        speed_limit_pair = ((limit, cfg["speed"]["margin_kmh"], cfg["speed"]["demo_limit"])
                            if speed and limit else None)
        calib_status ="verified" if calib_verified else ("unverified" if calib else "absente")
        alert_mode = speed_alert_mode(cfg)
        # SpeedLimitChecker (membre 3) inchangé : seule sa création dépend de la politique
        checker = (SpeedLimitChecker(limit, cfg["speed"]["margin_kmh"],
                                     cfg["speed"]["min_consecutive"])
                   if speed and alert_mode in (SPEED_ALERTS_VERIFIED, SPEED_ALERTS_INDICATIVE)
                   else None)
        # compteur du membre 2 (inchangé) + garde anti-double comptage (src/count_guard.py)
        tracker = GuardedTrackerCounter(line_y=int(cfg["line_y"]))
        stop_line = None
        if cfg.get("stop_line"):
            s = cfg["stop_line"]
            stop_line = StopLine(s["points"], s.get("crossing_direction", "down"),
                                 s.get("after_point"))
        red = (RedLightViolationDetector(stop_line, cfg["violations"]["confirm_frames"],
                                         cfg["violations"]["min_red_duration_s"],
                                         cfg["violations"].get("allowed_directions"))
               if stop_line and self.traffic_light else None)
        # Stabilisation (membre 4) entre SpeedEstimator et SpeedLimitChecker, inchangés
        smoother = SpeedSmoother(int(cfg["speed"]["smoothing_window"])) if speed else None
        # valeur affichée (rafraîchie toutes les 0,5 s de vidéo, état « calcul en cours »)
        shown_speed = SpeedDisplay(calib["image_points"]) if speed else None
        duplicates = DuplicateMonitor()
        speed_recorder = SpeedViolationRecorder(
            SPEEDING if alert_mode == SPEED_ALERTS_VERIFIED else SPEEDING_INDICATIVE, calib_status,
            smoother=smoother, demo_limit=cfg["speed"]["demo_limit"])
        ww_cfg = cfg.get("wrong_way")
        wrong_way = (WrongWayDetector(ww_cfg["lanes"], ww_cfg["min_displacement_px"],
                                      ww_cfg["min_observations"], ww_cfg["window"],
                                      ww_cfg["max_angle_deg"], ww_cfg["max_gap_frames"],
                                      ww_cfg["duplicate_iou"])
                     if ww_cfg else None)
        cong_cfg = cfg["congestion"]
        congestion = CongestionMonitor(
            CongestionEstimator(cong_cfg["low_threshold"], cong_cfg["high_threshold"]),
            cong_cfg["slow_speed_kmh"], cong_cfg["min_duration_s"])
        zone = CongestionZone(cong_cfg["zone"]) if cong_cfg.get("zone") else None
        aggregator = VehicleAggregator()
        two_wheelers = self.two_wheeler_check
        if two_wheelers is None:
            from .two_wheelers import build_check
            two_wheelers, self.two_wheeler_status = build_check(cfg.get("two_wheeler_check"), PROJECT_ROOT)
        else:
            self.two_wheeler_status = "active (vérification fournie)"
        # mode explicite « vélos comptés à part » : seulement si le modèle externe tourne
        bicycle_mode = bool((cfg.get("two_wheeler_check") or {}).get("count_bicycles_separately")) \
            and two_wheelers is not None
        self.bicycle_mode = bicycle_mode

        shown_category = {}

        def category_of(track_id):
            row = aggregator.get(track_id)
            base = row["vehicle_class"] if row else None
            if row and not row["counted"]:
                # avant le comptage : classe la plus fréquente, avec hystérésis (en cas
                # d'égalité, la catégorie déjà affichée est gardée : pas de scintillement)
                counts, cur = aggregator.class_counts(track_id), shown_category.get(track_id)
                if cur in counts and counts[cur] >= counts.get(base, 0):
                    base = cur
                shown_category[track_id] = base
            verdict = two_wheelers.verdict(track_id) if two_wheelers is not None else None
            return resolve_category(base, verdict, bicycle_mode)

        def final_summary():
            summary = tracker.get_summary()
            if bicycle_mode:
                summary = {**summary, "by_class": counted_by_class(
                    summary["by_class"], {t: category_of(t) for t in tracker.counted_ids})}
            return summary

        db = Database(self.db_path)
        self.analysis_id = db.create_analysis(
            self.video_path, info["fps"], frame_count, info["width"], info["height"],
            cfg["model_path"], model_classes, cfg, calib_status,
            cfg["traffic_light"]["mode"])
        out_dir = self.output_root / f"analysis_{self.analysis_id:04d}"
        out_dir.mkdir(parents=True, exist_ok=True)
        video_out = out_dir / "annotated.mp4" if cfg["output"]["save_video"] else None
        tracks_csv = out_dir / "tracks.csv"
        writer = None
        if video_out:
            writer = cv2.VideoWriter(str(video_out), cv2.VideoWriter_fourcc(*"mp4v"),
                                     info["fps"], (info["width"], info["height"]))
            if not writer.isOpened():
                db.finish_analysis(self.analysis_id, "error",
                                   error_message="Création de la vidéo de sortie impossible")
                db.close()
                raise AnalysisError(f"Impossible de créer la vidéo de sortie {video_out}")

        import csv
        from collections import deque
        recent_frames = deque(maxlen=max(10, cfg["violations"]["confirm_frames"] + 2))
        self.status, index, error, processed = "running", -1, None, 0
        t_start = time.perf_counter()
        csv_file = open(tracks_csv, "w", newline="", encoding="utf-8")
        try:
            rows = csv.DictWriter(csv_file, fieldnames=TRACKS_FIELDS)
            rows.writeheader()
            for index, time_s, frame in read_frames(self.video_path):
                if stop_event is not None and stop_event.is_set():
                    self.status = "stopped"
                    break
                if max_frames is not None and index >= max_frames:
                    self.status = "stopped"
                    break
                raw = frame.copy()
                recent_frames.append((index, raw))
                already = set(tracker.counted_ids)
                detections = detector.track_frame(frame, confidence=cfg["detection"]["confidence"])
                tracked = tracker.update(detections)
                counted_now = tracker.counted_ids - already

                vehicles, speed_alerts = [], []
                for v in tracked:
                    x1, y1, x2, y2 = v["bbox"]
                    kmh = speed.update(v["id"], ((x1 + x2) / 2, y2), time_s) if speed else None
                    smooth = smoother.update(v["id"], kmh) if smoother else None
                    common = to_common_format(v, kmh, time_s, index)
                    vehicles.append({**common, "speed_smoothed_kmh": smooth,
                                     "speed_display": shown_speed.update(
                                         v["id"], smooth, common["ground_point"], time_s)
                                     if shown_speed else None})
                    if checker:
                        # valeur stabilisée : une mesure aberrante isolée ne déclenche rien
                        alert = checker.update(v["id"], smooth, time_s)
                        if alert:
                            speed_alerts.append(alert)
                if two_wheelers is not None:
                    # mention du modèle externe ; la classe de best.pt n'est pas modifiée
                    two_wheelers.update(vehicles, raw, index)
                    for v in vehicles:
                        v["two_wheeler"] = two_wheelers.verdict(v["id"])
                # catégorie unique (src/categories.py) : celle du comptage, figée, ou
                # la plus fréquente avant le comptage ; la classe brute de l'image
                # reste dans tracks.csv. Alertes, vidéo, tableau et base l'utilisent.
                aggregator.update(vehicles, counted_now)
                for v in vehicles:
                    v["detected_class"] = v["class"]
                    v["class"] = category_of(v["id"])
                by_id = {v["id"]: v for v in vehicles}
                light = self.traffic_light.update(raw, index, time_s) if self.traffic_light else None

                events = []
                if red:
                    events += red.update(vehicles, light)
                    if index % 30 == 0:
                        red.forget(tracker.tracks.keys())
                if smoother and index % 30 == 0:
                    smoother.forget(v["id"] for v in vehicles)
                    shown_speed.forget(v["id"] for v in vehicles)
                duplicates.update(vehicles, index)
                events += speed_recorder.update(speed_alerts, by_id, index)
                if wrong_way:
                    events += wrong_way.update(vehicles, index)
                # congestion : véhicules de la zone configurée (toute l'image sinon)
                in_zone = zone.select(vehicles) if zone else vehicles
                speeds = [v["speed_kmh"] for v in in_zone if v["speed_kmh"] is not None]
                cong = congestion.update(len(in_zone), sum(speeds) / len(speeds) if speeds else None,
                                         time_s)
                if cong["event"]:
                    events.append(congestion_event(cong["event"], index))

                indicative = (speed_recorder.recorded_ids
                              if speed_recorder.event_type == SPEEDING_INDICATIVE else set())
                speeding_ids = speed_recorder.recorded_ids - indicative
                wrong_ids = wrong_way.flagged_ids if wrong_way else set()
                flagged = (red.flagged_ids if red else set()) | speeding_ids | wrong_ids
                draw_args = (vehicles, tracker, stop_line, light, self.traffic_light, cong,
                             flagged, calib_verified, index, time_s)
                draw_kwargs = dict(show_kmh=show_kmh, congestion_zone=zone,
                                   indicative_ids=indicative - flagged,
                                   wrong_way=wrong_way, wrong_way_ids=wrong_ids,
                                   speeding_ids=speeding_ids, speed_enabled=speed is not None,
                                   speed_limit=speed_limit_pair,
                                   speed_zone=calib["image_points"] if speed else None)
                annotated = annotate(frame, *draw_args, **draw_kwargs)
                layers = dict(self.display_layers)
                preview = (annotated if all(layers.get(k, True) for k in ALL_LAYERS)
                           else annotate(raw.copy(), *draw_args, layers=layers, **draw_kwargs))
                new_events = []
                for ev in events:
                    ev_dict = ev.to_dict()
                    snap = None
                    if cfg["output"]["save_captures"]:
                        # image du moment de l'événement (ex. franchissement), pas
                        # celle de la confirmation quelques images plus tard
                        source = next((img for i, img in recent_frames if i == ev.frame), raw)
                        snap = save_image(out_dir / "captures" /
                                          f"{ev.event_type}_{ev.track_id or 'na'}_{ev.frame:06d}.jpg",
                                          capture_image(source, ev, show_kmh=show_kmh,
                                                        calibration_verified=calib_verified))
                    ev_dict["id"] = db.insert_event(self.analysis_id, ev_dict, project_relative(snap))
                    ev_dict["snapshot_path"] = project_relative(snap)
                    new_events.append(ev_dict)

                for v in vehicles:
                    x1, y1, x2, y2 = (int(n) for n in v["bbox"])
                    rows.writerow(dict(zip(TRACKS_FIELDS, [
                        index, round(time_s, 3), v["id"], v["detected_class"], v["confidence"],
                        x1, y1, x2, y2, v["direction"] or "",
                        "" if v["speed_kmh"] is None else round(v["speed_kmh"], 1),
                        int(v["id"] in counted_now), light.state if light else "",
                        calib_status,
                        "" if v["speed_smoothed_kmh"] is None else round(v["speed_smoothed_kmh"], 1)])))
                if writer:
                    writer.write(annotated)
                if index % 50 == 0:
                    db.update_progress(self.analysis_id, index + 1)
                processed += 1
                if on_frame:
                    elapsed = time.perf_counter() - t_start
                    summary = final_summary()
                    on_frame(preview, {
                        "analysis_id": self.analysis_id, "frame": index, "time_s": time_s,
                        "frame_count": frame_count,
                        "progress": processed / frame_count if frame_count else None,
                        "processing_fps": processed / elapsed if elapsed > 0 else None,
                        **summary, "light": light.to_dict() if light else None,
                        "congestion": {k: cong[k] for k in ("level", "vehicle_count", "congested")},
                        "vehicles": [{**aggregator.get(v["id"]), "vehicle_class": v["class"],
                                      "detected_class": v["detected_class"], "current_speed_kmh":
                                      None if v["speed_kmh"] is None else round(v["speed_kmh"], 1),
                                      "smoothed_speed_kmh": None if v["speed_smoothed_kmh"] is None
                                      else round(v["speed_smoothed_kmh"], 1),
                                      "speed_state": (v["speed_display"] or (None,))[0],
                                      # valeur AFFICHÉE sur la vidéo (lissée, tenue 0,5 s,
                                      # dernière mesure) : le tableau montre la même
                                      "displayed_speed_kmh": None
                                      if (v["speed_display"] or (None, None))[1] is None
                                      else round((v["speed_display"])[1], 1),
                                      "two_wheeler": v.get("two_wheeler")}
                                     for v in vehicles],
                        "video_fps": info["fps"],
                        "new_events": new_events, "calibration_verified": calib_verified,
                        "speed_available": speed is not None, "show_kmh": show_kmh,
                        "speed_mode": speed_mode, "speed_alert_mode": alert_mode,
                        "congestion_zone": zone is not None,
                        "undetermined_crossings": len(red.undetermined_ids) if red else 0,
                        "wrong_way_enabled": wrong_way is not None,
                        "two_wheeler_status": self.two_wheeler_status,
                        "bicycle_mode": bicycle_mode,
                        "speed_smoothing_window": smoother.window if smoother else None,
                        "speed_limit": speed_limit_info(cfg),
                        "active_alerts": active_alerts(vehicles, wrong_ids, speeding_ids,
                                                       indicative - flagged),
                    })
            else:
                self.status = "completed"
        except KeyboardInterrupt:
            self.status = "stopped"
            raise
        except Exception as exc:  # erreur expliquée puis propagée
            self.status, error = "error", f"{type(exc).__name__}: {exc}"
            raise
        finally:
            # disque plein ou fichier inaccessible : la fermeture peut échouer à son
            # tour ; l'analyse doit quand même être close dans l'historique (sinon
            # elle resterait « running » indéfiniment).
            try:
                csv_file.close()
            except OSError as exc:
                self.status = "error"
                error = error or f"{type(exc).__name__}: {exc}"
            if writer:
                writer.release()
            self.summary = final_summary()
            # qualité : doubles détections suspectées et alertes de contresens écartées
            # comme doublons (ce qui relie le nombre brut d'alertes au nombre enregistré)
            self.quality = {**duplicates.report(tracker.counted_ids),
                            # franchissements NON comptés car doubles d'un véhicule déjà compté
                            "suppressed_double_counts": tracker.guard.report(),
                            # comptages AJOUTÉS par la règle E1 (entrée tardive juste après la ligne)
                            "late_entry_counts": {str(k): v for k, v in tracker.late_entries.items()},
                            "late_entries_refused": {str(k): v for k, v in
                                                     tracker.late_entries_refused.items()},
                            "wrong_way_duplicates_suppressed":
                                {str(k): v for k, v in (wrong_way.duplicates if wrong_way else {}).items()},
                            "video_fps": info["fps"], "frames_processed": processed,
                            "time_basis": "temps video = index image / fps (pas le temps de traitement)",
                            "two_wheeler_check": self.two_wheeler_status,
                            "bicycle_mode": bicycle_mode,
                            "category_rule": "categorie du comptage (figee) ou la plus frequente "
                                             "avant le comptage ; classe brute par image dans tracks.csv"}
            two_report = two_wheelers.report(tracker.counted_ids) if two_wheelers is not None else None
            try:
                import json
                (out_dir / "quality.json").write_text(json.dumps(self.quality, indent=1),
                                                      encoding="utf-8")
                if two_report is not None:
                    (out_dir / "two_wheelers.json").write_text(
                        json.dumps({"status": self.two_wheeler_status, **two_report}, indent=1,
                                   ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
            try:
                rows_out = aggregator.rows()
                for r in rows_out:          # même catégorie que la vidéo et les alertes
                    r["vehicle_class"] = category_of(r["track_id"])
                db.save_vehicles(self.analysis_id, rows_out)
            except Exception as exc:  # noqa: BLE001 - la clôture doit être tentée
                self.status = "error"
                error = error or f"{type(exc).__name__}: {exc}"
            db.finish_analysis(self.analysis_id, self.status if self.status != "running" else "error",
                               self.summary, frames_processed=processed,
                               error_message=error, output_video=project_relative(video_out),
                               tracks_csv=project_relative(tracks_csv))
            db.close()
        return {"analysis_id": self.analysis_id, "status": self.status,
                "frames_processed": processed, **self.summary, "quality": self.quality,
                "two_wheelers": two_report,
                "output_dir": str(out_dir), "output_video": str(video_out) if video_out else None,
                "tracks_csv": str(tracks_csv)}


# ----------------------------------------------------------------------
# Annotation
# ----------------------------------------------------------------------
def _put(img, text, org, color, scale=0.5, thickness=1):
    """Texte lisible : fond sombre semi-opaque puis texte (pas d'ombre décalée)."""
    (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thickness)
    x, y = int(org[0]), int(org[1])
    x0, y0 = max(0, x - 2), max(0, y - th - 3)
    x1, y1 = min(img.shape[1], x + tw + 2), min(img.shape[0], y + base + 1)
    if x1 > x0 and y1 > y0:
        roi = img[y0:y1, x0:x1]
        roi[:] = (roi * 0.35).astype(roi.dtype)
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, scale, color, thickness, cv2.LINE_AA)


def active_alerts(vehicles, wrong_way_ids, speeding_ids, indicative_ids):
    """Alertes des véhicules PRÉSENTS dans l'image (bandeaux vidéo/interface)."""
    present = [v["id"] for v in vehicles]
    return {"wrong_way": [t for t in present if t in wrong_way_ids],
            "speeding": [t for t in present if t in speeding_ids],
            "speeding_indicative": [t for t in present if t in indicative_ids]}


def displayed_speed(v):
    """Vitesse affichée : valeur stabilisée si le lissage est actif, sinon brute."""
    return v["speed_smoothed_kmh"] if "speed_smoothed_kmh" in v else v["speed_kmh"]


SPEED_STATUS_COLORS = {"normale": (230, 230, 230), "indicative": INDICATIVE_COLOR,
                       "depassement": SPEEDING_COLOR, "n/d": (170, 170, 170)}


def speed_status(kmh, limit_kmh, margin_kmh, calib_verified):
    """Statut de vitesse d'un véhicule à l'image courante (affichage seulement).

    - None : pas de limite configurée, ou vitesse indisponible ;
    - "normale" : vitesse stabilisée <= limite + marge ;
    - "indicative" : au-dessus du seuil mais calibration NON vérifiée
      (jamais un excès confirmé) ;
    - "depassement" : au-dessus du seuil avec une calibration vérifiée
      (dépassement POTENTIEL, à vérifier).
    L'alerte enregistrée reste décidée par SpeedLimitChecker (mesures
    consécutives) ; ce statut ne crée aucun événement."""
    if kmh is None or limit_kmh is None:
        return None
    if kmh <= limit_kmh + (margin_kmh or 0.0):
        return "normale"
    return "depassement" if calib_verified else "indicative"


SPEED_STATUS_TEXT = {"normale": "vitesse normale", "indicative": "vitesse indicative",
                     "depassement": "depassement potentiel"}

# États d'affichage de la vitesse d'un véhicule (affichage seulement, aucun calcul)
SPEED_STATE_MEASURED = "mesure"        # valeur stabilisée disponible
SPEED_STATE_WARMUP = "calcul"          # dans la zone calibrée, pas encore assez de recul
SPEED_STATE_OUTSIDE = "hors_zone"      # hors du quadrilatère de calibration : jamais de mesure
SPEED_STATE_UNSTABLE = "instable"      # valeur non plausible : non affichée
SPEED_STATE_LAST = "derniere"          # sorti de la zone APRÈS une mesure : dernière valeur lissée
SPEED_STATE_TEXT = {SPEED_STATE_WARMUP: "calcul en cours...",
                    SPEED_STATE_OUTSIDE: "hors zone de mesure",
                    SPEED_STATE_UNSTABLE: "mesure instable"}
MAX_PLAUSIBLE_KMH = 250.0              # au-delà : saut de boîte ou d'ID, pas une vitesse


class SpeedDisplay:
    """Valeur de vitesse AFFICHÉE par véhicule (membre 4, affichage seulement).

    - la valeur vient du lissage (médiane glissante) ; elle n'est rafraîchie
      à l'écran qu'au plus toutes les ``refresh_s`` secondes de temps vidéo,
      pour que les chiffres restent lisibles (pas de clignotement) ;
    - un véhicule dont le point au sol est hors du quadrilatère de calibration
      est « hors zone de mesure » (SpeedEstimator n'y mesure jamais) ; dans la
      zone, sans valeur encore : « calcul en cours » ;
    - une valeur > ``max_kmh`` n'est jamais affichée (« mesure instable ») ;
    - un véhicule MESURÉ dans la zone qui en sort garde sa dernière valeur
      lissée, marquée « dernière mesure » (le détecteur ne voit souvent les
      véhicules lointains qu'en bas de l'image, hors zone) ; un véhicule jamais
      mesuré reste « hors zone de mesure ».
    Les valeurs enregistrées (tracks.csv, base, alertes) ne changent pas."""

    def __init__(self, zone_points=None, refresh_s=0.5, max_kmh=MAX_PLAUSIBLE_KMH):
        import numpy as np
        self.zone = (np.array(zone_points, dtype=np.float32).reshape(-1, 1, 2)
                     if zone_points else None)
        self.refresh_s = float(refresh_s)
        self.max_kmh = float(max_kmh)
        self._shown = {}               # tid -> (valeur affichée, temps vidéo)
        self._last = {}                # tid -> dernière valeur lissée mesurée dans la zone

    def in_zone(self, point):
        if self.zone is None:
            return True
        return cv2.pointPolygonTest(self.zone, (float(point[0]), float(point[1])), False) >= 0

    def update(self, track_id, kmh, ground_point, time_s):
        """(état, valeur affichée ou None)."""
        if kmh is None:
            self._shown.pop(track_id, None)
            if self.in_zone(ground_point):
                self._last.pop(track_id, None)       # mesure perdue dans la zone : on repart
                return SPEED_STATE_WARMUP, None
            if track_id in self._last:
                return SPEED_STATE_LAST, self._last[track_id]
            return SPEED_STATE_OUTSIDE, None
        if kmh > self.max_kmh:
            return SPEED_STATE_UNSTABLE, None
        self._last[track_id] = float(kmh)
        last = self._shown.get(track_id)
        if last is None or time_s - last[1] >= self.refresh_s - 1e-9 or time_s < last[1]:
            last = (float(kmh), time_s)
            self._shown[track_id] = last
        return SPEED_STATE_MEASURED, last[0]

    def forget(self, present_ids):
        keep = set(present_ids)
        for tid in [t for t in self._shown if t not in keep]:
            del self._shown[tid]
        for tid in [t for t in self._last if t not in keep]:
            del self._last[tid]


def speed_limit_info(cfg):
    """Limite de vitesse de la scène, avec sa nature et sa source (affichage).
    None si aucune limite n'est configurée."""
    sp = cfg.get("speed") or {}
    if sp.get("limit_kmh") is None:
        return None
    return {"limit_kmh": sp["limit_kmh"], "margin_kmh": sp.get("margin_kmh", 0),
            "calibrated": cfg.get("calibration") is not None,
            "demo": bool(sp.get("demo_limit")), "source": sp.get("limit_source"),
            "calibration_verified": sp.get("calibration_status") == "verified"
            and cfg.get("calibration") is not None}


def speed_label(v, speed_enabled, show_kmh, calib_verified, limit_kmh=None, margin_kmh=None):
    """Ligne de vitesse d'un véhicule : (texte, statut) ou None (pas de calibration).

    Aucune valeur n'est inventée :
    - « calcul en cours... » : dans la zone calibrée, moins de 3 estimations ;
    - « hors zone de mesure » : hors du quadrilatère de calibration ;
    - « mesure instable » : valeur non plausible (> 250 km/h) ;
    - « vitesse masquee » : km/h non affichés (calibration non validée et
      affichage des estimations désactivé).
    Calibration vérifiée : « 87 km/h ». Non vérifiée : « ~87 km/h est. »
    (ESTIMATION). Au-dessus de limite + marge : « > seuil ». Véhicule sorti de
    la zone après une mesure : même texte suivi de « (derniere mesure) »."""
    if not speed_enabled:
        return None
    state, kmh = v.get("speed_display") or (None, displayed_speed(v))
    if state is None:
        state = SPEED_STATE_MEASURED if kmh is not None else SPEED_STATE_WARMUP
    if state not in (SPEED_STATE_MEASURED, SPEED_STATE_LAST) or kmh is None:
        return SPEED_STATE_TEXT.get(state, SPEED_STATE_TEXT[SPEED_STATE_WARMUP]), "n/d"
    if not show_kmh:
        return "vitesse masquee", "n/d"
    status = speed_status(kmh, limit_kmh, margin_kmh, calib_verified) or "normale"
    text = f"{kmh:.0f} km/h" if calib_verified else f"~{kmh:.0f} km/h est."
    if status in ("indicative", "depassement"):
        text += " > seuil"
    if state == SPEED_STATE_LAST:
        text += " (derniere mesure)"
    return text, status


def text_scale(height):
    """Taille du texte proportionnelle à la hauteur de l'image : l'étiquette
    garde à peu près la même taille une fois l'image réduite à l'écran."""
    scale = max(0.5, min(1.4, 0.85 * height / 720.0))
    return scale, (2 if scale >= 0.75 else 1)


def _label_box(img, lines, x, y_bottom, scale, thick):
    """Taille (w, h) d'un bloc de lignes de texte."""
    w = h = 0
    for text, *_ in lines:
        (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thick)
        w, h = max(w, tw + 8), h + th + base + 6
    return w, h


def _draw_label(img, lines, x, y_top, scale, thick):
    """Bloc d'étiquette : chaque ligne sur fond plein (couleur de fond, couleur du texte)."""
    H, W = img.shape[:2]
    y = y_top
    for text, fg, bg in lines:
        (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thick)
        x0, x1 = max(0, x), min(W - 1, x + tw + 8)
        y0, y1 = max(0, y), min(H - 1, y + th + base + 6)
        if x1 > x0 and y1 > y0:
            if bg is None:
                roi = img[y0:y1, x0:x1]
                roi[:] = (roi * 0.25).astype(roi.dtype)
            else:
                cv2.rectangle(img, (x0, y0), (x1, y1), bg, -1)
        cv2.putText(img, text, (x0 + 4, y + th + 3), cv2.FONT_HERSHEY_SIMPLEX, scale, fg,
                    thick, cv2.LINE_AA)
        y += th + base + 6


def _draw_lanes(frame, wrong_way):
    import numpy as np
    h, w = frame.shape[:2]
    for lane in wrong_way.lanes:
        if lane.zone is not None:
            pts = lane.zone.as_int_points()
            cv2.polylines(frame, [np.array(pts, dtype=np.int32).reshape(-1, 1, 2)], True,
                          LANE_COLOR, 1)
            cx = sum(p[0] for p in pts) / len(pts)
            cy = sum(p[1] for p in pts) / len(pts)
        else:
            cx, cy = w / 2, h / 2
        ux, uy = lane.unit
        a = (int(cx - 25 * ux), int(cy - 25 * uy))
        b = (int(cx + 25 * ux), int(cy + 25 * uy))
        cv2.arrowedLine(frame, a, b, LANE_COLOR, 2, tipLength=0.35)
        _put(frame, f"{lane.name}: sens autorise", (int(cx) - 40, int(cy) + 40), LANE_COLOR, 0.4)


ALL_LAYERS = {"boxes": True, "labels": True, "zones": True}


def _dashed_polygon(frame, points, color, dash=14, thickness=2):
    import numpy as np
    pts = [np.array(p, dtype=float) for p in points]
    for a, b in zip(pts, pts[1:] + pts[:1]):
        length = float(np.linalg.norm(b - a))
        for start in np.arange(0, length, dash * 2):
            p = a + (b - a) * (start / length)
            q = a + (b - a) * (min(start + dash, length) / length)
            cv2.line(frame, tuple(int(v) for v in p), tuple(int(v) for v in q), color, thickness,
                     cv2.LINE_AA)


def annotate(frame, vehicles, tracker, stop_line, light, light_source, congestion,
             flagged_ids, calib_verified, index, time_s, show_kmh=True, congestion_zone=None,
             indicative_ids=(), wrong_way=None, wrong_way_ids=(), speeding_ids=(),
             speed_enabled=False, speed_limit=None, layers=None, speed_zone=None):
    """Image annotée.

    ``show_kmh=False`` : les km/h ne sont pas écrits (calibration non validée).
    ``speed_enabled`` : une calibration existe ; chaque véhicule reçoit alors,
    AU-DESSUS de sa boîte, son ID, sa catégorie et une ligne de vitesse
    (valeur stabilisée + statut, « calcul en cours... », « hors zone de mesure »).
    ``speed_limit`` : (limite, marge[, démo]) en km/h, affichées dans le bandeau
    (« Limite DEMO » si la limite est un réglage de démonstration).
    ``congestion_zone`` : CongestionZone dessinée si fournie.
    ``speed_zone`` : quadrilatère de calibration (zone où les vitesses sont
    mesurées), dessiné en pointillés cyan.
    ``wrong_way`` : WrongWayDetector (voies et sens autorisés dessinés) ;
    ``wrong_way_ids`` / ``speeding_ids`` : bandeaux et étiquettes distincts.
    ``layers`` : calques affichés {"boxes", "labels", "zones"} (tous par défaut) ;
    les bandeaux d'information et d'alerte restent toujours visibles."""
    import numpy as np
    layers = {**ALL_LAYERS, **(layers or {})}
    h, w = frame.shape[:2]
    scale, thick = text_scale(h)
    small = max(0.4, scale * 0.8)
    if layers["zones"]:
        if wrong_way is not None:
            _draw_lanes(frame, wrong_way)
        same_zone = False
        if congestion_zone is not None:
            zone_pts = congestion_zone.as_int_points()
            same_zone = speed_zone is not None and [list(map(int, p)) for p in speed_zone] == \
                [list(p) for p in zone_pts]
            pts = np.array(zone_pts, dtype=np.int32).reshape(-1, 1, 2)
            cv2.polylines(frame, [pts], True, (200, 120, 255), 2)
            x0, y0 = zone_pts[0]
            _put(frame, "zone congestion + mesure vitesse" if same_zone else "zone congestion",
                 (x0 + 4, max(40, y0 + 16)), (200, 120, 255), small)
        if speed_zone is not None and not same_zone:
            _dashed_polygon(frame, speed_zone, (230, 210, 40))
            x0, y0 = (int(v) for v in speed_zone[0])
            _put(frame, "zone de mesure de vitesse", (x0 + 4, max(40, y0 + 16)), (230, 210, 40), small)
        # ligne de comptage (membre 2)
        cv2.line(frame, (0, tracker.line_y), (w, tracker.line_y), (255, 160, 0), 2)
        _put(frame, "comptage", (5, max(12, tracker.line_y - 6)), (255, 160, 0), small)
        # ligne d'arrêt, colorée selon l'état du feu
        if stop_line:
            color = STATE_COLORS.get(light.state if light else "unknown")
            a, b = stop_line.as_int_points()
            cv2.line(frame, a, b, color, 3)
            _put(frame, "ligne d'arret", (a[0], max(12, a[1] - 6)), color, small)
        # ROI du feu
        roi = getattr(light_source, "roi", None)
        if roi and light:
            x1, y1, x2, y2 = (int(v) for v in roi)
            cv2.rectangle(frame, (x1, y1), (x2, y2), STATE_COLORS[light.state], 2)
    present = [v["id"] for v in vehicles]
    banners = [(ids, banner, color) for ids, banner, color in (
        ([t for t in present if t in wrong_way_ids], WRONG_WAY_BANNER, WRONG_WAY_COLOR),
        ([t for t in present if t in speeding_ids], SPEEDING_BANNER, SPEEDING_COLOR)) if ids]
    # bandeau d'information (une ou deux lignes selon la largeur)
    parts = [f"t={time_s:6.1f}s", f"Total:{tracker.total_count}"]
    if light:
        parts.append(f"Feu:{STATE_LABELS_FR[light.state]}"
                     + (f"({light.source})" if light.source != "hsv" else ""))
    parts.append(f"Trafic:{congestion['level']}" + ("(zone)" if congestion_zone is not None else ""))
    if speed_enabled and speed_limit and speed_limit[0] is not None:
        demo = len(speed_limit) > 2 and speed_limit[2]
        parts.append(f"Limite{' DEMO' if demo else ''}:{speed_limit[0]:.0f}km/h"
                     f"(+{speed_limit[1] or 0:.0f})")
    if speed_enabled:
        parts.append("Vitesses calibrees" if calib_verified else
                     ("Vitesses estimees (~ est. : calibration non verifiee)" if show_kmh
                      else "Vitesses masquees (calibration non validee)"))
    else:
        parts.append("Vitesse : scene non calibree")
    lines, cur = [], ""
    for part in parts:
        cand = (cur + "  " + part).strip()
        if cur and cv2.getTextSize(cand, cv2.FONT_HERSHEY_SIMPLEX, small, 1)[0][0] > w - 12:
            lines.append(cur)
            cur = part
        else:
            cur = cand
    lines.append(cur)
    line_h = cv2.getTextSize("Ag", cv2.FONT_HERSHEY_SIMPLEX, small, 1)[0][1] + 10
    head_h = line_h * len(lines) + 4
    top = head_h + 22 * len(banners)       # hauteur du bandeau et des alertes
    placed = []                            # rectangles d'étiquettes déjà posés
    for v in vehicles:
        x1, y1, x2, y2 = (int(n) for n in v["bbox"])
        # rouge : alerte (contresens, feu) ; magenta : excès de vitesse (calibration
        # vérifiée) ; orange : vitesse indicative (calibration non validée)
        tid = v["id"]
        color = (WRONG_WAY_COLOR if tid in wrong_way_ids
                 else SPEEDING_COLOR if tid in speeding_ids
                 else (0, 0, 255) if tid in flagged_ids
                 else INDICATIVE_COLOR if tid in indicative_ids else (0, 220, 0))
        if layers["boxes"]:
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 3 if tid in wrong_way_ids else 2)
        if not layers["labels"]:
            continue
        label = f"#{tid} {v['class']}"
        if v["class"] in ("motorbike", "bicycle") and v.get("two_wheeler") in TWO_WHEELER_TAGS:
            # mention du modèle EXTERNE (« ext. »), distincte de la classe de best.pt ;
            # seulement sur une catégorie « motorbike » (ou « bicycle » en mode vélo,
            # qui en vient) : sur « car », elle serait trompeuse
            label += f" ({TWO_WHEELER_TAGS[v['two_wheeler']]} ext.)"
        limit, margin = speed_limit[:2] if speed_limit else (None, None)
        second = speed_label(v, speed_enabled, show_kmh, calib_verified, limit, margin)
        if second is None:                 # pas de calibration : comportement d'origine
            kmh = displayed_speed(v)
            if kmh is not None and show_kmh:
                label += f" {kmh:.0f}km/h" + ("" if calib_verified else "*")
        tags = (["CONTRESENS"] if tid in wrong_way_ids else []) + \
               (["EXCES"] if tid in speeding_ids else []) + \
               (["indicatif"] if tid in indicative_ids else [])
        if tags:
            label += " " + " ".join(tags)
        block = [(label, (0, 0, 0) if color == (0, 220, 0) else (255, 255, 255), color)]
        if second is not None:
            text, status = second
            block.append((text, SPEED_STATUS_COLORS.get(status, (230, 230, 230)), None))
        bw, bh = _label_box(frame, block, x1, y1, scale, thick)
        # AU-DESSUS de la boîte ; décalé vers le haut si une autre étiquette est là ;
        # dans le haut de la boîte s'il n'y a pas la place sous les bandeaux
        bx = min(max(0, x1), max(0, w - bw))
        by = y1 - bh - 2
        for _ in range(3):
            if by >= top and not any(bx < px + pw and px < bx + bw and by < py + ph and py < by + bh
                                     for px, py, pw, ph in placed):
                break
            by -= bh // 2 + 2
        if by < top:
            by = max(top, y1) + 2
        placed.append((bx, by, bw, bh))
        _draw_label(frame, block, bx, by, scale, thick)
    cv2.rectangle(frame, (0, 0), (w, head_h), (30, 30, 30), -1)
    for i, text in enumerate(lines):
        cv2.putText(frame, text, (6, 4 + line_h * (i + 1) - 6), cv2.FONT_HERSHEY_SIMPLEX, small,
                    (255, 255, 255), 1, cv2.LINE_AA)
    y = head_h
    for ids, banner, color in banners:
        cv2.rectangle(frame, (0, y), (w, y + 22), color, -1)
        cv2.putText(frame, f"{banner} (potentiel) : " + ", ".join(f"#{t}" for t in ids),
                    (6, y + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
        y += 22
    footer = DISCLAIMER
    if any(v["speed_kmh"] is not None for v in vehicles) and not calib_verified:
        footer += (" | *vitesse non validee (calibration non verifiee)" if show_kmh
                   else " | " + SPEED_MASKED_TEXT)
    _put(frame, footer, (6, h - 8), (0, 255, 255), min(small, 0.42 * w / 640))
    return frame


def capture_image(raw_frame, event, show_kmh=True, calibration_verified=True):
    """Capture associée à un événement : image brute + boîte et légende.
    ``show_kmh=False`` : la vitesse est remplacée par la mention de calibration.
    ``calibration_verified=False`` : un excès de vitesse est signalé comme fondé
    sur une estimation non validée."""
    img = raw_frame.copy()
    indicative = event.event_type == SPEEDING_INDICATIVE
    color = (0, 165, 255) if indicative else (0, 0, 255)   # orange : indication, pas une alerte
    if event.event_type == WRONG_WAY:
        return _wrong_way_capture(img, event)
    if event.bbox:
        x1, y1, x2, y2 = (int(n) for n in event.bbox)
        cv2.rectangle(img, (x1, y1), (x2, y2), color, 3)
    text = f"{EVENT_LABELS_FR.get(event.event_type, event.event_type)} t={event.timestamp:.1f}s"
    if event.track_id is not None:
        text += f" #{event.track_id} {event.vehicle_class}"
    has_speed = event.speed_kmh is not None and event.event_type != CONGESTION
    if has_speed and show_kmh:
        text += f" {event.speed_kmh:.0f}{'' if calibration_verified else '*'} km/h"
    if event.event_type == RED_LIGHT:
        text += " feu rouge"
    _put(img, text, (8, 22), color, 0.6, 2)
    if has_speed and not show_kmh:
        _put(img, SPEED_MASKED_TEXT, (8, 46), (0, 255, 255), 0.5)
    elif has_speed and not calibration_verified:
        _put(img, SPEED_UNVERIFIED_TEXT, (8, 46), (0, 255, 255), 0.5)
    if indicative:
        _put(img, SPEEDING_INDICATIVE_TEXT, (8, 68), (0, 255, 255), 0.5)
    elif event.event_type == SPEEDING and not calibration_verified:
        _put(img, SPEEDING_UNVERIFIED_TEXT, (8, 68), (0, 255, 255), 0.5)
    limit_line = speed_limit_text(event)
    if limit_line:
        _put(img, limit_line, (8, 90), (0, 255, 255), 0.5)
    _put(img, DISCLAIMER, (8, img.shape[0] - 10), (0, 255, 255), 0.5)
    return img


def speed_limit_text(event):
    """Ligne « limite + marge = seuil » d'une capture de vitesse (None sinon).
    « Limite DEMO » si la limite est un réglage de démonstration."""
    if event.event_type not in (SPEEDING, SPEEDING_INDICATIVE) or event.speed_limit_kmh is None:
        return None
    d = event.details or {}
    margin = d.get("margin_kmh") or 0.0
    demo = " DEMO" if d.get("demo_limit") else ""
    return (f"Limite{demo} {event.speed_limit_kmh:g} km/h + marge {margin:g} = seuil "
            f"{event.speed_limit_kmh + margin:g} km/h ; {d.get('consecutive', '?')} mesures "
            "consecutives au-dessus")


def _wrong_way_capture(img, event):
    d = event.details or {}
    if event.bbox:
        x1, y1, x2, y2 = (int(n) for n in event.bbox)
        cv2.rectangle(img, (x1, y1), (x2, y2), WRONG_WAY_COLOR, 3)
    g, vec = d.get("ground_point"), d.get("observed_vector_px")
    if g and vec:     # déplacement observé sur la fenêtre (flèche rouge)
        cv2.arrowedLine(img, (int(g[0] - vec[0]), int(g[1] - vec[1])), (int(g[0]), int(g[1])),
                        WRONG_WAY_COLOR, 2, tipLength=0.25)
    ev = d.get("expected_vector")
    if g and ev:      # sens autorisé de la voie (flèche cyan)
        cv2.arrowedLine(img, (int(g[0]), int(g[1])),
                        (int(g[0] + 40 * ev[0]), int(g[1] + 40 * ev[1])), LANE_COLOR, 2,
                        tipLength=0.3)
    text = f"{EVENT_LABELS_FR[WRONG_WAY]} t={event.timestamp:.1f}s"
    if event.track_id is not None:
        text += f" #{event.track_id} {event.vehicle_class}"
    _put(img, text, (8, 22), WRONG_WAY_COLOR, 0.6, 2)
    _put(img, f"sens observe : {d.get('observed_direction')}  /  sens autorise : "
              f"{d.get('expected_direction')} ({d.get('lane')})", (8, 46), (0, 255, 255), 0.5)
    _put(img, f"deplacement {d.get('displacement_px')} px sur {d.get('window_frames')} observations, "
              f"{d.get('consecutive_observations')} observations consecutives",
         (8, 68), (0, 255, 255), 0.5)
    _put(img, DISCLAIMER, (8, img.shape[0] - 10), (0, 255, 255), 0.5)
    return img


# ----------------------------------------------------------------------
# Préchauffage de la détection (30/12/2026).
# Mesuré sur ce PC : à froid, la première image d'une analyse attend ~16 s
# (import de torch ~7 s, puis initialisation de CUDA à la première inférence ~8,6 s).
# Ces coûts sont payés une fois par processus : après un préchauffage, un détecteur
# NEUF traite sa première image en ~0,26 s. L'interface lance donc ce préchauffage
# en arrière-plan dès l'ouverture de la page de connexion. Chaque analyse garde son
# propre VehicleDetector (pistes ByteTrack remises à zéro).
WARMUP_TIMEOUT_S = 180


class DetectionWarmup:
    def __init__(self):
        self.done = threading.Event()
        self.thread = None
        self.model_path = None
        self.seconds = None
        self.error = None

    def start(self, model_path):
        """Lance le préchauffage (une seule fois). À appeler depuis le thread principal."""
        if self.thread is not None:
            return False
        path = resolve_path(model_path)
        self.model_path = path
        if not path.exists():
            self.error = f"modèle absent : {path}"
            self.done.set()
            return False
        gc.collect()        # déchets Tk libérés dans le thread principal, pas dans le préchauffage
        self.thread = threading.Thread(target=self._run, args=(path,), name="prechauffage", daemon=True)
        self.thread.start()
        return True

    def _run(self, path):
        # Pas de ramasse-miettes automatique pendant le préchauffage : il pourrait sinon
        # détruire des objets Tk dans ce thread (« main thread is not in main loop »).
        # Les gc.collect() explicites du thread principal fonctionnent toujours.
        start = time.perf_counter()
        was_enabled = gc.isenabled()
        gc.disable()
        try:
            import numpy as np
            from ultralytics import YOLO
            YOLO(str(path)).predict(np.zeros((720, 1280, 3), np.uint8), verbose=False)
        except Exception as exc:  # le préchauffage est facultatif : l'analyse chargera le modèle
            self.error = f"{type(exc).__name__}: {exc}"
        finally:
            self.seconds = time.perf_counter() - start
            if was_enabled:
                gc.enable()
            logging.getLogger("traffic_app").info(
                "Préchauffage de la détection : %.1f s%s", self.seconds,
                f" (échec : {self.error})" if self.error else "")
            self.done.set()

    def wait(self, timeout=None):
        """True si aucun préchauffage n'est en cours (ou s'il est fini)."""
        if self.thread is None:
            return True
        return self.done.wait(timeout)


WARMUP = DetectionWarmup()


def warmup_model_path(config_path):
    """Modèle que la prochaine analyse utilisera : choix de la page Paramètres, sinon
    celui de la configuration."""
    from . import app_settings
    chosen = app_settings.load().get("detection_model")
    if chosen and resolve_path(chosen).exists():
        return chosen
    try:
        return load_config(config_path)["model_path"]
    except ConfigError:
        return "models/best.pt"


# ----------------------------------------------------------------------
def main(argv=None):
    p = argparse.ArgumentParser(description="Surveillance du trafic : analyse intégrée.")
    p.add_argument("--video", help="Vidéo à analyser (sinon l'interface s'ouvre).")
    p.add_argument("--config", default=str(PROJECT_ROOT / "config.json"))
    p.add_argument("--headless", action="store_true", help="Analyse sans interface.")
    p.add_argument("--max-frames", type=int, default=None)
    p.add_argument("--show", action="store_true", help="Fenêtre OpenCV en mode headless.")
    args = p.parse_args(argv)

    if not args.headless:
        from .interface import launch
        WARMUP.start(warmup_model_path(args.config))   # pendant la saisie du mot de passe
        launch(config_path=args.config, video_path=args.video)
        return 0
    if not args.video:
        p.error("--headless nécessite --video")
    try:
        cfg = load_config(args.config)
    except ConfigError as exc:
        print(f"Erreur de configuration : {exc}", file=sys.stderr)
        return 2

    def show(frame, state):
        if state["new_events"]:
            for e in state["new_events"]:
                vitesse = console_speed_text(e, state.get("speed_mode", SPEED_MODE_MASKED))
                line = (f"  [ALERTE POTENTIELLE] {EVENT_LABELS_FR.get(e['event_type'])} "
                        f"t={e['timestamp']:.2f}s id={e['track_id']} classe={e['vehicle_class']} ")
                if e["event_type"] == WRONG_WAY:
                    d = e.get("details") or {}
                    line += (f"sens observé={d.get('observed_direction')} "
                             f"sens autorisé={d.get('expected_direction')} voie={d.get('lane')}")
                else:
                    line += f"vitesse={vitesse} feu={e['light_state']}"
                print(line)
        if args.show:
            cv2.imshow("Analyse (q pour quitter)", frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                raise KeyboardInterrupt

    session = AnalysisSession(args.video, cfg)
    try:
        result = session.run(on_frame=show, max_frames=args.max_frames)
    except AnalysisError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Analyse interrompue.")
        return 130
    finally:
        if args.show:
            cv2.destroyAllWindows()
    print("Résultat :", result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
