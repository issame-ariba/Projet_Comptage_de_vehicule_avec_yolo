"""Tests d'intégration de src/main.py (chaîne complète, faux détecteur).

DONNÉES SYNTHÉTIQUES : voir tests/synthetic.py.
"""
import csv
import threading

import pytest

from src.database import Database
from src.main import AnalysisError, AnalysisSession, TRACKS_FIELDS
from src.pipeline import FIELDS, process_video
from src.speed import SpeedEstimator
from src.tracking_count import VehicleTrackerCounter
from tests.synthetic import FakeDetector, make_video, scene_config


@pytest.fixture
def scene(tmp_path):
    return make_video(tmp_path / "scene.mp4"), scene_config(tmp_path)


def test_chaine_complete_evenements_historique_exports(scene, tmp_path):
    video, cfg = scene
    states = []
    session = AnalysisSession(video, cfg, detector=FakeDetector())
    result = session.run(on_frame=lambda frame, s: states.append(s))

    assert result["status"] == "completed" and result["frames_processed"] == 60
    assert result["by_class"] == {"car": 1, "truck": 1}      # 2 véhicules comptés (membre 2)
    # état du feu détecté par HSV dans la vidéo (compressée)
    assert states[20]["light"]["state"] == "green" and states[50]["light"]["state"] == "red"

    with Database(cfg["output"]["db_path"]) as db:
        events = db.list_events(analysis_id=result["analysis_id"])
        analysis = db.get_analysis(result["analysis_id"])
        vehicles = db.list_vehicles(result["analysis_id"])
    kinds = sorted((e["event_type"], e["track_id"]) for e in events)
    # véhicule 1 : franchit au vert, 7,2 km/h -> aucun événement
    # véhicule 2 : franchit au rouge -> feu rouge ; 18 km/h > 10 -> vitesse
    # calibration « unverified » : vitesse INDICATIVE, jamais « speeding » (I2)
    assert kinds == [("red_light", 2), ("speeding_indicative", 2)]
    red = next(e for e in events if e["event_type"] == "red_light")
    assert red["light_state"] == "red" and red["vehicle_class"] == "truck"
    assert red["frame_index"] == 49 and red["video_time_s"] == pytest.approx(4.9)
    speeding = next(e for e in events if e["event_type"] == "speeding_indicative")
    assert speeding["speed_kmh"] == pytest.approx(18, abs=0.5)
    for e in events:                                           # captures enregistrées
        assert e["snapshot_path"] and e["review_status"] == "à vérifier"
    assert analysis["status"] == "completed" and analysis["total_count"] == 2
    assert analysis["calibration_status"] == "unverified"
    v1 = next(v for v in vehicles if v["track_id"] == 1)
    assert v1["median_speed_kmh"] == pytest.approx(7.2, abs=0.3)

    with open(result["tracks_csv"], encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    assert reader.fieldnames == TRACKS_FIELDS
    assert sum(int(r["counted"]) for r in rows) == 2
    assert {r["light_state"] for r in rows} >= {"green", "red"}


def test_arret_de_l_analyse(scene):
    video, cfg = scene
    stop = threading.Event()

    def on_frame(frame, state):
        if state["frame"] == 9:
            stop.set()

    result = AnalysisSession(video, cfg, detector=FakeDetector()).run(on_frame, stop)
    assert result["status"] == "stopped" and result["frames_processed"] == 10
    with Database(cfg["output"]["db_path"]) as db:
        a = db.get_analysis(result["analysis_id"])
    assert a["status"] == "stopped" and a["frames_processed"] == 10


def test_sans_calibration_ni_feu(tmp_path):
    video = make_video(tmp_path / "v.mp4")
    cfg = scene_config(tmp_path, calibration=None, traffic_light={"mode": "off"})
    states = []
    result = AnalysisSession(video, cfg, detector=FakeDetector()).run(
        on_frame=lambda f, s: states.append(s))
    assert result["status"] == "completed"
    assert all(v["current_speed_kmh"] is None for s in states for v in s["vehicles"])
    assert states[-1]["light"] is None and states[-1]["speed_available"] is False
    with Database(cfg["output"]["db_path"]) as db:
        assert db.list_events(analysis_id=result["analysis_id"]) == []


def test_feu_inconnu_aucune_alerte_feu_rouge(tmp_path):
    video = make_video(tmp_path / "v.mp4")
    # ROI placée sur une zone grise sans feu : état toujours inconnu
    cfg = scene_config(tmp_path, traffic_light={"mode": "hsv", "roi": [200, 150, 240, 200]})
    states = []
    result = AnalysisSession(video, cfg, detector=FakeDetector()).run(
        on_frame=lambda f, s: states.append(s))
    with Database(cfg["output"]["db_path"]) as db:
        types = {e["event_type"] for e in db.list_events(analysis_id=result["analysis_id"])}
    assert "red_light" not in types
    assert states[-1]["undetermined_crossings"] == 2


def test_erreurs_expliquees(tmp_path):
    cfg = scene_config(tmp_path)
    with pytest.raises(AnalysisError, match="Vidéo illisible"):
        AnalysisSession(tmp_path / "absente.mp4", cfg, detector=FakeDetector()).run()
    video = make_video(tmp_path / "v.mp4", n=5)
    cfg_model = scene_config(tmp_path, model_path=str(tmp_path / "absent.pt"))
    with pytest.raises(AnalysisError, match="Modèle YOLO absent"):
        AnalysisSession(video, cfg_model).run()
    cfg_roi = scene_config(tmp_path, traffic_light={"mode": "hsv", "roi": [300, 10, 400, 50]})
    with pytest.raises(AnalysisError, match="ROI"):
        AnalysisSession(video, cfg_roi, detector=FakeDetector()).run()


def test_compatibilite_avec_le_pipeline_existant(scene, tmp_path):
    """Les colonnes communes de tracks.csv sont identiques à celles produites par
    process_video (pipeline du membre 3, non modifié)."""
    video, cfg = scene
    result = AnalysisSession(video, cfg, detector=FakeDetector()).run()
    calib = cfg["calibration"]
    ref_csv = tmp_path / "ref.csv"
    process_video(video, FakeDetector(), VehicleTrackerCounter(line_y=cfg["line_y"]),
                  SpeedEstimator(**calib), output_video=tmp_path / "ref.mp4", output_csv=ref_csv)
    with open(ref_csv, encoding="utf-8") as f:
        ref = [{k: r[k] for k in FIELDS} for r in csv.DictReader(f)]
    with open(result["tracks_csv"], encoding="utf-8") as f:
        new = [{k: r[k] for k in FIELDS} for r in csv.DictReader(f)]
    assert new == ref
