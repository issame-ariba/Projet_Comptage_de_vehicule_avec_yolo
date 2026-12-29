"""Tests avec le VRAI modèle models/best.pt (membre 1) et le vrai ByteTrack.

- images : dataset/test (images réelles annotées, Roboflow CC BY 4.0) ;
- vidéo : videos/input/car-detection.mp4 (Intel sample-videos, CC BY 4.0),
  ignoré si la vidéo n'a pas été téléchargée (voir README).
"""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "models" / "best.pt"
TEST_IMAGES = sorted((ROOT / "dataset" / "test" / "images").glob("*.jpg"))
DEMO_VIDEO = ROOT / "videos" / "input" / "car-detection.mp4"

pytest.importorskip("ultralytics")
pytestmark = pytest.mark.skipif(not MODEL.exists(), reason="models/best.pt absent")


@pytest.fixture(scope="module")
def detector():
    from src.detection import VehicleDetector
    return VehicleDetector(MODEL)


def test_classes_reelles_du_modele(detector):
    # Le modèle a 4 classes (pas 6) : on le constate sans le modifier.
    assert detector.model.names == {0: "bus", 1: "car", 2: "motorbike", 3: "truck"}


def test_detection_sur_images_reelles_du_jeu_de_test(detector):
    assert len(TEST_IMAGES) >= 20
    names = set(detector.model.names.values())
    with_detections = 0
    for img in TEST_IMAGES[:20]:
        dets = detector.detect_image(img)
        for d in dets:
            assert d["class"] in names and 0 <= d["confidence"] <= 1
            x1, y1, x2, y2 = d["bbox"]
            assert x2 > x1 and y2 > y1
        with_detections += bool(dets)
    # toutes les images du jeu de test contiennent au moins un véhicule annoté
    assert with_detections >= 18


@pytest.mark.skipif(not DEMO_VIDEO.exists(), reason="vidéo de démonstration absente")
def test_tracking_reel_ids_et_comptage():
    import cv2
    from src.detection import VehicleDetector
    from src.tracking_count import VehicleTrackerCounter
    det = VehicleDetector(MODEL)                   # détecteur neuf : ByteTrack réinitialisé
    tracker = VehicleTrackerCounter(line_y=216)
    cap = cv2.VideoCapture(str(DEMO_VIDEO))
    frames_per_id = {}
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        for v in tracker.update(det.track_frame(frame)):
            frames_per_id[v["id"]] = frames_per_id.get(v["id"], 0) + 1
    cap.release()
    summary = tracker.get_summary()
    # Référence vérifiée visuellement (planche d'une image sur huit avec la
    # ligne y=216 tracée) : 4 voitures franchissent la ligne, 2 dans chaque sens.
    # Limite constatée : 6 IDs pour 4 voitures (2 changements d'ID à l'entrée
    # du champ, avant la ligne : le comptage n'est pas affecté).
    assert summary["total"] == 4
    assert summary["by_direction"] == {"down": 2, "up": 2}
    # IDs stables : chaque voiture comptée est suivie sur de nombreuses images
    long_tracks = [i for i, n in frames_per_id.items() if n >= 20]
    assert len(long_tracks) >= 4
