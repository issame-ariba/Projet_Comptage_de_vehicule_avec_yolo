"""Chaîne des classes : best.pt -> détection -> suivi/comptage -> étiquette affichée.

Diagnostic « vélo affiché comme moto » (24/12/2026) : l'erreur vient du MODÈLE
(aucune classe vélo dans best.pt ; un vélo reçoit le score « motorbike »), pas
d'une correspondance ou d'un affichage. Ces tests garantissent que le code ne
renomme ni ne regroupe aucune classe : le nom affiché est exactement celui du
modèle, image par image (un renommage global « motorbike -> vélo » serait faux
pour toutes les vraies motos)."""

import numpy as np
import pytest
import yaml

from config import PROJECT_ROOT
from src.detection import VehicleDetector
from src.main import annotate
from src.tracking_count import VehicleTrackerCounter

CLASSES = ["bus", "car", "motorbike", "truck"]


def test_classes_du_dataset_sans_velo():
    data = yaml.safe_load((PROJECT_ROOT / "dataset" / "data.yaml").read_text(encoding="utf-8"))
    assert data["nc"] == 4 and data["names"] == CLASSES
    assert not {"bicycle", "velo", "vélo"} & set(data["names"])


def test_classes_declarees_dans_best_pt():
    weights = PROJECT_ROOT / "models" / "best.pt"
    if not weights.is_file():
        pytest.skip("models/best.pt absent (poids non versionnés)")
    from ultralytics import YOLO
    assert YOLO(str(weights)).names == dict(enumerate(CLASSES))


class _Box:
    def __init__(self, cls, conf, xyxy):
        self.cls, self.conf = [cls], [conf]
        self.xyxy = [np.array(xyxy, float)]


def test_detection_transmet_le_nom_du_modele_sans_correspondance():
    det = VehicleDetector.__new__(VehicleDetector)        # sans charger de poids
    det.model = type("M", (), {"names": dict(enumerate(CLASSES))})()
    for idx, name in enumerate(CLASSES):
        d = det._to_dict(_Box(idx, 0.68, [866, 842, 1071, 1080]))
        assert d["class"] == name and d["confidence"] == 0.68


def test_suivi_garde_la_classe_de_chaque_image_et_compte_celle_du_franchissement():
    """Le suivi ne lisse pas la classe : un changement « car -> motorbike » sur un
    même ID est visible tel quel, et le comptage retient la classe de l'image du
    franchissement (comportement du module du membre 2, documenté ici)."""
    t = VehicleTrackerCounter(line_y=100)
    seq = [("car", 80), ("car", 90), ("motorbike", 105), ("car", 115)]
    shown = []
    for cls, y in seq:
        v = t.update([{"id": 7, "class": cls, "confidence": 0.5, "bbox": [0, y - 10, 20, y + 10]}])
        shown.append(v[0]["class"])
    assert shown == [c for c, _ in seq]
    assert t.counts_by_class == {"motorbike": 1} and t.total_count == 1


def test_etiquette_affichee_est_la_classe_du_modele(monkeypatch):
    from src import main
    labels = []
    real = main.cv2.putText
    monkeypatch.setattr(main.cv2, "putText", lambda img, text, *a, **k: labels.append(text) or real(img, text, *a, **k))
    frame = np.zeros((300, 400, 3), np.uint8)
    v = {"id": 354, "class": "motorbike", "confidence": 0.68, "bbox": [100, 100, 200, 250],
         "centroid": (150, 175), "direction": None, "speed_kmh": None, "speed_smoothed_kmh": None}
    tracker = VehicleTrackerCounter(line_y=50)
    annotate(frame, [v], tracker, None, None, "off", {"level": "fluide", "congested": False,
                                                       "count_in_zone": 0}, set(), False, 0, 0.0)
    assert any(text.startswith("#354 motorbike") for text in labels), labels
