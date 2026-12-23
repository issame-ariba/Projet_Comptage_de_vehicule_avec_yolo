"""Scène SYNTHÉTIQUE partagée par les tests d'intégration et d'interface.

Vidéo 320x240 à 10 img/s, 60 images :
- un feu dessiné dans la ROI (40..80, 10..70) : vert images 0-29, rouge 30-59 ;
- véhicule 1 : descend de 2 px/image (y2 = 100 + 2i), franchit la ligne
  d'arrêt y=150 à l'image 25-26 (feu VERT) -> pas d'alerte feu rouge ;
  2 px/image = 2 m/s = 7,2 km/h (< limite 10 km/h) -> pas d'alerte vitesse ;
- véhicule 2 : apparaît à l'image 30 et descend de 5 px/image
  (y2 = 60 + 5(i-30)), franchit y=150 à l'image 48-49 (feu ROUGE) ;
  5 px/image = 5 m/s = 18 km/h (> 10 km/h) -> alerte vitesse.
Calibration : 10 px = 1 m (rectangle 320x240 px = 32 x 24 m).

Ce ne sont pas des données réelles : elles vérifient la logique d'intégration.
"""
import cv2
import numpy as np

FPS, W, H, N = 10, 320, 240, 60
LIGHT_ROI = [40, 10, 80, 70]


def light_color(i):
    return "green" if i < 30 else "red"


def make_video(path, n=N):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    for i in range(n):
        img = np.full((H, W, 3), 40, np.uint8)
        color = (0, 200, 0) if light_color(i) == "green" else (0, 0, 255)
        cv2.circle(img, (60, 40), 16, color, -1)
        writer.write(img)
    writer.release()
    return path


class FakeDetector:
    """Remplace YOLO + ByteTrack : renvoie les boîtes de la scène, avec IDs."""

    class model:  # noqa: N801 (imite VehicleDetector.model.names)
        names = {0: "bus", 1: "car", 2: "motorbike", 3: "truck"}

    def __init__(self):
        self.i = -1

    def track_frame(self, frame, confidence=None):
        self.i += 1
        i, out = self.i, []
        y2 = 100 + 2 * i
        out.append({"id": 1, "class": "car", "confidence": 0.9, "bbox": [140, y2 - 30, 170, y2]})
        if i >= 30:
            y2 = 60 + 5 * (i - 30)
            out.append({"id": 2, "class": "truck", "confidence": 0.8, "bbox": [220, y2 - 40, 260, y2]})
        return out


def scene_config(tmp_path, **overrides):
    """Configuration complète de la scène (dict déjà validé)."""
    from config import _deep_merge, validate_config, DEFAULT_CONFIG
    cfg = _deep_merge(DEFAULT_CONFIG, {
        "line_y": 120,
        "calibration": {"image_points": [[0, 0], [320, 0], [320, 240], [0, 240]],
                        "width_m": 32, "length_m": 24},
        "speed": {"calibration_status": "unverified", "limit_kmh": 10, "margin_kmh": 0,
                  "min_consecutive": 3},
        "traffic_light": {"mode": "hsv", "roi": LIGHT_ROI},
        "stop_line": {"points": [[0, 150], [320, 150]], "crossing_direction": "down"},
        "violations": {"confirm_frames": 3, "min_red_duration_s": 0.5},
        "output": {"dir": str(tmp_path / "results"), "db_path": str(tmp_path / "hist.db")},
    })
    return validate_config(_deep_merge(cfg, overrides))
