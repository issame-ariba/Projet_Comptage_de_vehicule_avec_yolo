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
import os
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
# Les réglages d'Ultralytics restent dans le dossier du projet (pas dans %APPDATA%).
os.environ.setdefault("YOLO_CONFIG_DIR", str(PROJECT_ROOT / ".ultralytics"))
if str(PROJECT_ROOT) not in sys.path:       # pour « import config »
    sys.path.insert(0, str(PROJECT_ROOT))

import cv2  # noqa: E402

from config import ConfigError, load_config, resolve_path  # noqa: E402

from .congestion import CongestionEstimator, CongestionMonitor, CongestionZone  # noqa: E402
from .database import Database  # noqa: E402
from .pipeline import FIELDS as PIPELINE_FIELDS  # noqa: E402
from .speed_estimation import SpeedEstimator, SpeedLimitChecker  # noqa: E402
from .statistics import VehicleAggregator  # noqa: E402
from .tracking_count import VehicleTrackerCounter  # noqa: E402
from .traffic_light import STATE_COLORS, STATE_LABELS_FR, build_traffic_light  # noqa: E402
from .video_loader import read_frames, video_info  # noqa: E402
from .violations import (CONGESTION, EVENT_LABELS_FR, RED_LIGHT, SPEEDING,  # noqa: E402
                         RedLightViolationDetector, SpeedViolationRecorder, StopLine,
                         congestion_event)

# calibration_status : "verified", "unverified" ou "absente" (qualifie speed_kmh)
TRACKS_FIELDS = PIPELINE_FIELDS + ["light_state", "calibration_status"]
DISCLAIMER = "Alertes potentielles - verification humaine requise"


SPEED_MASKED_TEXT = "vitesse masquee : calibration non validee"
SPEEDING_UNVERIFIED_TEXT = "exces fonde sur une estimation NON validee (calibration non verifiee)"


class AnalysisError(RuntimeError):
    """Erreur expliquée à l'utilisateur (vidéo illisible, modèle absent...)."""


def speed_display_allowed(cfg):
    """True si les km/h peuvent être affichés à l'écran.

    Règle 7.1 du cahier : la vitesse réelle n'est affichée que si la caméra est
    correctement calibrée (``speed.calibration_status == "verified"``). Une
    calibration non vérifiée n'est affichée (avec astérisque) que sur demande
    explicite (``speed.show_unverified_kmh: true``). Ne change aucun calcul.
    """
    if not cfg or not cfg.get("calibration"):
        return False
    speed = cfg.get("speed") or {}
    return speed.get("calibration_status") == "verified" or bool(speed.get("show_unverified_kmh"))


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


class AnalysisSession:
    """Une analyse de vidéo. ``run`` est bloquant : l'interface l'exécute dans
    un thread secondaire et reçoit les images via ``on_frame``."""

    def __init__(self, video_path, config, detector=None, db_path=None, output_dir=None):
        self.video_path = Path(video_path)
        self.cfg = config
        self.detector = detector
        self.db_path = db_path or resolve_path(config["output"]["db_path"])
        self.output_root = Path(output_dir) if output_dir else resolve_path(config["output"]["dir"])
        self.traffic_light = build_traffic_light(config["traffic_light"])
        self.analysis_id = None
        self.status = "idle"
        self.summary = None

    # ------------------------------------------------------------------
    def _build_detector(self):
        if self.detector is not None:
            return self.detector
        model_path = resolve_path(self.cfg["model_path"])
        if not model_path.exists():
            raise AnalysisError(f"Modèle YOLO absent : {model_path}")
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
        show_kmh = speed_display_allowed(cfg)
        limit = cfg["speed"]["limit_kmh"]
        checker = (SpeedLimitChecker(limit, cfg["speed"]["margin_kmh"],
                                     cfg["speed"]["min_consecutive"])
                   if speed and limit else None)
        tracker = VehicleTrackerCounter(line_y=int(cfg["line_y"]))
        stop_line = None
        if cfg.get("stop_line"):
            s = cfg["stop_line"]
            stop_line = StopLine(s["points"], s.get("crossing_direction", "down"),
                                 s.get("after_point"))
        red = (RedLightViolationDetector(stop_line, cfg["violations"]["confirm_frames"],
                                         cfg["violations"]["min_red_duration_s"],
                                         cfg["violations"].get("allowed_directions"))
               if stop_line and self.traffic_light else None)
        speed_recorder = SpeedViolationRecorder()
        cong_cfg = cfg["congestion"]
        congestion = CongestionMonitor(
            CongestionEstimator(cong_cfg["low_threshold"], cong_cfg["high_threshold"]),
            cong_cfg["slow_speed_kmh"], cong_cfg["min_duration_s"])
        zone = CongestionZone(cong_cfg["zone"]) if cong_cfg.get("zone") else None
        aggregator = VehicleAggregator()

        calib_status = "verified" if calib_verified else ("unverified" if calib else "absente")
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
                    vehicles.append(to_common_format(v, kmh, time_s, index))
                    if checker:
                        alert = checker.update(v["id"], kmh, time_s)
                        if alert:
                            speed_alerts.append(alert)
                by_id = {v["id"]: v for v in vehicles}
                light = self.traffic_light.update(raw, index, time_s) if self.traffic_light else None

                events = []
                if red:
                    events += red.update(vehicles, light)
                    if index % 30 == 0:
                        red.forget(tracker.tracks.keys())
                events += speed_recorder.update(speed_alerts, by_id, index)
                # congestion : véhicules de la zone configurée (toute l'image sinon)
                in_zone = zone.select(vehicles) if zone else vehicles
                speeds = [v["speed_kmh"] for v in in_zone if v["speed_kmh"] is not None]
                cong = congestion.update(len(in_zone), sum(speeds) / len(speeds) if speeds else None,
                                         time_s)
                if cong["event"]:
                    events.append(congestion_event(cong["event"], index))
                aggregator.update(vehicles, counted_now)

                flagged = (red.flagged_ids if red else set()) | speed_recorder.recorded_ids
                annotated = annotate(frame, vehicles, tracker, stop_line, light,
                                     self.traffic_light, cong, flagged, calib_verified,
                                     index, time_s, show_kmh=show_kmh, congestion_zone=zone)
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
                        index, round(time_s, 3), v["id"], v["class"], v["confidence"],
                        x1, y1, x2, y2, v["direction"] or "",
                        "" if v["speed_kmh"] is None else round(v["speed_kmh"], 1),
                        int(v["id"] in counted_now), light.state if light else "",
                        calib_status])))
                if writer:
                    writer.write(annotated)
                if index % 50 == 0:
                    db.update_progress(self.analysis_id, index + 1)
                processed += 1
                if on_frame:
                    elapsed = time.perf_counter() - t_start
                    summary = tracker.get_summary()
                    on_frame(annotated, {
                        "analysis_id": self.analysis_id, "frame": index, "time_s": time_s,
                        "frame_count": frame_count,
                        "progress": processed / frame_count if frame_count else None,
                        "processing_fps": processed / elapsed if elapsed > 0 else None,
                        **summary, "light": light.to_dict() if light else None,
                        "congestion": {k: cong[k] for k in ("level", "vehicle_count", "congested")},
                        "vehicles": [{**aggregator.get(v["id"]), "current_speed_kmh":
                                      None if v["speed_kmh"] is None else round(v["speed_kmh"], 1)}
                                     for v in vehicles],
                        "new_events": new_events, "calibration_verified": calib_verified,
                        "speed_available": speed is not None, "show_kmh": show_kmh,
                        "congestion_zone": zone is not None,
                        "undetermined_crossings": len(red.undetermined_ids) if red else 0,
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
            csv_file.close()
            if writer:
                writer.release()
            self.summary = tracker.get_summary()
            db.save_vehicles(self.analysis_id, aggregator.rows())
            db.finish_analysis(self.analysis_id, self.status if self.status != "running" else "error",
                               self.summary, frames_processed=processed,
                               error_message=error, output_video=project_relative(video_out),
                               tracks_csv=project_relative(tracks_csv))
            db.close()
        return {"analysis_id": self.analysis_id, "status": self.status,
                "frames_processed": processed, **self.summary,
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


def annotate(frame, vehicles, tracker, stop_line, light, light_source, congestion,
             flagged_ids, calib_verified, index, time_s, show_kmh=True, congestion_zone=None):
    """``show_kmh=False`` : les km/h ne sont pas écrits (calibration non validée).
    ``congestion_zone`` : CongestionZone dessinée si fournie."""
    h, w = frame.shape[:2]
    if congestion_zone is not None:
        import numpy as np
        pts = np.array(congestion_zone.as_int_points(), dtype=np.int32).reshape(-1, 1, 2)
        cv2.polylines(frame, [pts], True, (200, 120, 255), 2)
        x0, y0 = congestion_zone.as_int_points()[0]
        _put(frame, "zone congestion", (x0 + 4, max(40, y0 + 16)), (200, 120, 255), 0.45)
    # ligne de comptage (membre 2)
    cv2.line(frame, (0, tracker.line_y), (w, tracker.line_y), (255, 160, 0), 2)
    _put(frame, "comptage", (5, max(12, tracker.line_y - 6)), (255, 160, 0), 0.45)
    # ligne d'arrêt, colorée selon l'état du feu
    if stop_line:
        color = STATE_COLORS.get(light.state if light else "unknown")
        a, b = stop_line.as_int_points()
        cv2.line(frame, a, b, color, 3)
        _put(frame, "ligne d'arret", (a[0], max(12, a[1] - 6)), color, 0.45)
    # ROI du feu
    roi = getattr(light_source, "roi", None)
    if roi and light:
        x1, y1, x2, y2 = (int(v) for v in roi)
        cv2.rectangle(frame, (x1, y1), (x2, y2), STATE_COLORS[light.state], 2)
    for v in vehicles:
        x1, y1, x2, y2 = (int(n) for n in v["bbox"])
        color = (0, 0, 255) if v["id"] in flagged_ids else (0, 220, 0)
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
        label = f"#{v['id']} {v['class']}"
        if v["speed_kmh"] is not None and show_kmh:
            label += f" {v['speed_kmh']:.0f}km/h" + ("" if calib_verified else "*")
        _put(frame, label, (x1, max(14, y1 - 5)), color, 0.45)
    # bandeau d'information
    cv2.rectangle(frame, (0, 0), (w, 26), (30, 30, 30), -1)
    text = f"t={time_s:6.1f}s  Total:{tracker.total_count}"
    if light:
        text += f"  Feu:{STATE_LABELS_FR[light.state]}"
        if light.source != "hsv":
            text += f"({light.source})"
    text += f"  Trafic:{congestion['level']}" + ("(zone)" if congestion_zone is not None else "")
    _put(frame, text, (6, 18), (255, 255, 255), 0.5)
    footer = DISCLAIMER
    if any(v["speed_kmh"] is not None for v in vehicles) and not calib_verified:
        footer += (" | *vitesse non validee (calibration non verifiee)" if show_kmh
                   else " | " + SPEED_MASKED_TEXT)
    _put(frame, footer, (6, h - 8), (0, 255, 255), 0.42)
    return frame


def capture_image(raw_frame, event, show_kmh=True, calibration_verified=True):
    """Capture associée à un événement : image brute + boîte et légende.
    ``show_kmh=False`` : la vitesse est remplacée par la mention de calibration.
    ``calibration_verified=False`` : un excès de vitesse est signalé comme fondé
    sur une estimation non validée."""
    img = raw_frame.copy()
    if event.bbox:
        x1, y1, x2, y2 = (int(n) for n in event.bbox)
        cv2.rectangle(img, (x1, y1), (x2, y2), (0, 0, 255), 3)
    text = f"{EVENT_LABELS_FR.get(event.event_type, event.event_type)} t={event.timestamp:.1f}s"
    if event.track_id is not None:
        text += f" #{event.track_id} {event.vehicle_class}"
    if event.speed_kmh is not None and event.event_type != CONGESTION and show_kmh:
        text += f" {event.speed_kmh:.0f} km/h"
    if event.event_type == RED_LIGHT:
        text += " feu rouge"
    _put(img, text, (8, 22), (0, 0, 255), 0.6, 2)
    if event.speed_kmh is not None and event.event_type != CONGESTION and not show_kmh:
        _put(img, SPEED_MASKED_TEXT, (8, 46), (0, 255, 255), 0.5)
    if event.event_type == SPEEDING and not calibration_verified:
        _put(img, SPEEDING_UNVERIFIED_TEXT, (8, 68), (0, 255, 255), 0.5)
    _put(img, DISCLAIMER, (8, img.shape[0] - 10), (0, 255, 255), 0.5)
    return img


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
                vitesse = (e["speed_kmh"] if state.get("show_kmh") or e["speed_kmh"] is None
                           else "masquée (calibration non validée)")
                if e["event_type"] == SPEEDING and not state.get("calibration_verified"):
                    vitesse = f"{vitesse} ; excès fondé sur une estimation non validée"
                print(f"  [ALERTE POTENTIELLE] {EVENT_LABELS_FR.get(e['event_type'])} "
                      f"t={e['timestamp']:.2f}s id={e['track_id']} classe={e['vehicle_class']} "
                      f"vitesse={vitesse} feu={e['light_state']}")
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
