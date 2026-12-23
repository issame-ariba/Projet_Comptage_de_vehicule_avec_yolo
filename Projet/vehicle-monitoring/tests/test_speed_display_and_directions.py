"""Affichage des vitesses selon la calibration, et sens soumis au feu rouge.

Scène SYNTHÉTIQUE (tests/synthetic.py) : les véhicules descendent ("down") ;
le véhicule 2 franchit la ligne d'arrêt au rouge. Calibration « unverified ».
"""
import numpy as np
import pytest

from src.database import Database
from src.main import AnalysisSession, capture_image, speed_display_allowed
from src.violations import ViolationEvent
from tests.synthetic import FakeDetector, make_video, scene_config

CALIB = {"image_points": [[0, 0], [1, 0], [1, 1], [0, 1]], "width_m": 1, "length_m": 1}


@pytest.mark.parametrize("cfg, expected", [
    ({"calibration": None, "speed": {"calibration_status": "verified"}}, False),
    ({"calibration": CALIB, "speed": {"calibration_status": "unverified"}}, False),
    ({"calibration": CALIB, "speed": {"calibration_status": "unverified",
                                      "show_unverified_kmh": True}}, True),
    ({"calibration": CALIB, "speed": {"calibration_status": "verified"}}, True),
])
def test_regle_d_affichage_des_km_h(cfg, expected):
    assert speed_display_allowed(cfg) is expected


def _run(tmp_path, **overrides):
    cfg = scene_config(tmp_path, **overrides)
    states = []
    session = AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=FakeDetector())
    result = session.run(on_frame=lambda f, s: states.append(s))
    with Database(cfg["output"]["db_path"]) as db:
        events = db.list_events(analysis_id=result["analysis_id"])
    return states, events


def test_calibration_non_validee_km_h_masques_mais_calculs_conserves(tmp_path):
    states, events = _run(tmp_path)
    assert states[-1]["show_kmh"] is False
    # calcul du membre 3 inchangé : les valeurs brutes sont toujours enregistrées
    speeding = next(e for e in events if e["event_type"] == "speeding")
    assert speeding["speed_kmh"] == pytest.approx(18, abs=0.5)


def test_affichage_explicite_des_estimations(tmp_path):
    states, _ = _run(tmp_path, speed={"show_unverified_kmh": True})
    assert states[-1]["show_kmh"] is True


def test_capture_sans_km_h_quand_masque():
    """La légende masquée diffère de la légende avec km/h (texte non lisible
    directement : on compare les pixels de la zone de légende)."""
    frame = np.zeros((120, 400, 3), np.uint8)
    ev = ViolationEvent(event_type="speeding", track_id=2, vehicle_class="truck",
                        frame=1, timestamp=1.0, speed_kmh=18.0, bbox=[10, 60, 40, 100])
    shown = capture_image(frame, ev, show_kmh=True)
    masked = capture_image(frame, ev, show_kmh=False)
    assert not np.array_equal(shown, masked)
    assert masked[34:50].any() and not shown[34:50, 200:].any()   # 2e ligne : mention de masquage


@pytest.mark.parametrize("directions, expected", [
    (None, True), (["down"], True), (["up"], False), (["up", "down"], True)])
def test_allowed_directions_depuis_la_configuration(tmp_path, directions, expected):
    _, events = _run(tmp_path, violations={"allowed_directions": directions})
    assert any(e["event_type"] == "red_light" for e in events) is expected


def test_tracks_csv_indique_le_statut_de_calibration(tmp_path):
    import csv
    cfg = scene_config(tmp_path)
    result = AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=FakeDetector()).run()
    with open(result["tracks_csv"], encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert {r["calibration_status"] for r in rows} == {"unverified"}
    assert any(r["speed_kmh"] for r in rows)          # vitesses brutes conservées


def test_capture_exces_signale_estimation_non_validee():
    frame = np.zeros((120, 600, 3), np.uint8)
    ev = ViolationEvent(event_type="speeding", track_id=2, vehicle_class="truck",
                        frame=1, timestamp=1.0, speed_kmh=18.0)
    verified = capture_image(frame, ev, show_kmh=True, calibration_verified=True)
    unverified = capture_image(frame, ev, show_kmh=True, calibration_verified=False)
    assert unverified[56:74].any() and not verified[56:74].any()   # 3e ligne : avertissement
