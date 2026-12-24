"""Vérification des deux-roues par un modèle EXTERNE (src/two_wheelers.py).

Garanties testées : la classe de best.pt n'est jamais remplacée (ni dans
tracks.csv, ni dans le comptage), l'avis du modèle externe est une mention
séparée, un modèle absent désactive la vérification avec un statut explicite.
Le modèle externe est remplacé ici par un prédicteur simulé (scène synthétique).
"""
import csv
import json

import numpy as np
import pytest

from config import ConfigError, load_config
from src.main import AnalysisSession, annotate
from src.tracking_count import VehicleTrackerCounter
from src.two_wheelers import (BICYCLE, MOTORCYCLE, UNCONFIRMED, TwoWheelerCheck, build_check,
                              crop_with_margin, verdict_of)
from tests.synthetic import FakeDetector, make_video, scene_config


@pytest.mark.parametrize("obs, verdict", [
    (["bicycle"], None),                                   # une seule vérification : pas d'avis
    (["bicycle", "bicycle", "person"], BICYCLE),
    (["motorcycle", "motorcycle", "bicycle"], MOTORCYCLE),
    (["bicycle", "motorcycle"], UNCONFIRMED),
    (["person", "person", "rien"], UNCONFIRMED),            # piéton pris pour une moto ?
])
def test_verdict(obs, verdict):
    assert verdict_of(obs) == verdict


def test_recadrage_avec_marge_dans_l_image():
    frame = np.zeros((100, 200, 3), np.uint8)
    assert crop_with_margin(frame, [50, 20, 100, 70]).shape == (90, 90, 3)
    assert crop_with_margin(frame, [180, 80, 200, 100]).shape == (28, 28, 3)


class _Predictor:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), 0

    def __call__(self, crop):
        self.calls += 1
        return self.answers[min(self.calls - 1, len(self.answers) - 1)]


def test_seuls_les_motorbike_sont_verifies_et_au_plus_max_checks():
    pred = _Predictor([{"bicycle": 0.8, "person": 0.9}])
    check = TwoWheelerCheck(pred, max_checks=3, every_n_frames=5)
    frame = np.zeros((100, 100, 3), np.uint8)
    for i in range(40):
        check.update([{"id": 1, "class": "motorbike", "bbox": [10, 10, 40, 40]},
                      {"id": 2, "class": "car", "bbox": [50, 50, 90, 90]}], frame, i)
    assert pred.calls == 3                                  # images 0, 5, 10 ; jamais la voiture
    assert check.verdict(1) == BICYCLE and check.verdict(2) is None
    rep = check.report(counted_ids={1})
    assert rep["team_model_unchanged"] and rep["counted_bicycles_probable"] == [1]
    assert [c["image"] for c in rep["tracks"]["1"]["checks"]] == [0, 5, 10]


def test_modele_absent_ou_desactive(tmp_path):
    assert build_check({"enabled": False}, tmp_path) == (None, "désactivée")
    check, status = build_check({"enabled": True, "model_path": "absent.pt"}, tmp_path)
    assert check is None and "modèle externe absent" in status


def test_configuration_validee(tmp_path):
    assert load_config()["two_wheeler_check"]["enabled"] is False
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"two_wheeler_check": {"enabled": True, "max_checks": 1}}), encoding="utf-8")
    with pytest.raises(ConfigError, match="max_checks"):
        load_config(p)


class _TruckIsMotorbike(FakeDetector):
    """Scène synthétique où le 2e véhicule est classé « motorbike » par le « modèle de l'équipe »."""

    def track_frame(self, frame, confidence=0.1):
        return [{**d, "class": "motorbike"} if d["id"] == 2 else d
                for d in super().track_frame(frame, confidence)]


def test_analyse_complete_la_classe_de_best_pt_reste_inchangee(tmp_path):
    cfg = scene_config(tmp_path)
    pred = _Predictor([{"bicycle": 0.7}])
    session = AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=_TruckIsMotorbike(),
                              two_wheeler_check=TwoWheelerCheck(pred, max_checks=4, every_n_frames=3))
    result = session.run()
    with open(result["tracks_csv"], encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert {r["class"] for r in rows if r["track_id"] == "2"} == {"motorbike"}   # pas « bicycle »
    assert set(result["by_class"]) <= {"car", "motorbike"}                       # comptage best.pt
    assert result["two_wheelers"]["tracks"]["2"]["verdict"] == BICYCLE
    saved = json.loads((tmp_path / "results" / f"analysis_{result['analysis_id']:04d}"
                        / "two_wheelers.json").read_text(encoding="utf-8"))
    assert saved["tracks"]["2"]["verdict"] == BICYCLE and "pas le modèle de l'équipe" in saved["source"]
    assert pred.calls == 4


def test_mention_externe_dans_l_etiquette(monkeypatch):
    from src import main
    labels = []
    real = main.cv2.putText
    monkeypatch.setattr(main.cv2, "putText", lambda img, t, *a, **k: labels.append(t) or real(img, t, *a, **k))
    v = {"id": 9, "class": "motorbike", "confidence": 0.6, "bbox": [100, 100, 160, 200],
         "centroid": (130, 150), "direction": None, "speed_kmh": None, "speed_smoothed_kmh": None,
         "two_wheeler": BICYCLE}
    annotate(np.zeros((300, 300, 3), np.uint8), [v], VehicleTrackerCounter(line_y=20), None, None, "off",
             {"level": "fluide", "congested": False, "count_in_zone": 0}, set(), False, 0, 0.0)
    assert any(t.startswith("#9 motorbike (velo? ext.)") for t in labels), labels


def test_pas_de_mention_externe_sur_une_boite_car(monkeypatch):
    """Constaté sur Lysaker (ID 341) : un ID classé « motorbike » puis « car »
    portait l'avis externe sur sa boîte « car ». L'avis ne s'affiche que sur une
    boîte « motorbike » (il reste dans l'explication du suivi)."""
    from src import main
    labels = []
    real = main.cv2.putText
    monkeypatch.setattr(main.cv2, "putText", lambda img, t, *a, **k: labels.append(t) or real(img, t, *a, **k))
    v = {"id": 341, "class": "car", "confidence": 0.6, "bbox": [100, 100, 160, 200],
         "centroid": (130, 150), "direction": None, "speed_kmh": None, "speed_smoothed_kmh": None,
         "two_wheeler": BICYCLE}
    annotate(np.zeros((300, 300, 3), np.uint8), [v], VehicleTrackerCounter(line_y=20), None, None, "off",
             {"level": "fluide", "congested": False, "count_in_zone": 0}, set(), False, 0, 0.0)
    assert any(t.startswith("#341 car") for t in labels), labels
    assert not any("ext." in t for t in labels), labels
