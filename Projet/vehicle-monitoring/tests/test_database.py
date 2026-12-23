"""Tests de l'historique SQLite (database.py).

DONNÉES SYNTHÉTIQUES : événements construits pour le test.
"""
import pytest

from src.database import Database
from src.violations import RED_LIGHT, SPEEDING, ViolationEvent


def red_event(tid=3, t=12.4):
    return ViolationEvent(RED_LIGHT, tid, "car", 124, t, speed_kmh=48.5, light_state="red",
                          confidence=0.9, details={"light_source": "hsv"}).to_dict()


def test_alerte_declenchee_puis_champs_relus(tmp_path):
    """Critère du cahier : déclencher une alerte et vérifier les champs enregistrés."""
    path = tmp_path / "hist.db"
    with Database(path) as db:
        aid = db.create_analysis("video.mp4", fps=25, frame_count=500, model_path="models/best.pt",
                                 model_classes={0: "bus"}, config={"line_y": 1},
                                 calibration_status="unverified", light_mode="hsv")
        eid = db.insert_event(aid, red_event(), snapshot_path=tmp_path / "cap.jpg")
        assert eid is not None
    with Database(path) as db:                       # persiste après fermeture
        (e,) = db.list_events(analysis_id=aid)
        assert e["event_type"] == RED_LIGHT
        assert e["video_time_s"] == 12.4 and e["frame_index"] == 124
        assert e["track_id"] == 3 and e["vehicle_class"] == "car"
        assert e["speed_kmh"] == 48.5 and e["light_state"] == "red"
        assert e["snapshot_path"].endswith("cap.jpg")
        assert e["review_status"] == "à vérifier"
        assert '"light_source": "hsv"' in e["details_json"]
        assert db.get_analysis(aid)["status"] == "running"


def test_pas_de_doublon_meme_vehicule_meme_type():
    with Database(":memory:") as db:
        aid = db.create_analysis("v.mp4")
        assert db.insert_event(aid, red_event()) is not None
        assert db.insert_event(aid, red_event()) is None           # doublon ignoré
        speed = ViolationEvent(SPEEDING, 3, "car", 130, 13.0, speed_kmh=70).to_dict()
        assert db.insert_event(aid, speed) is not None             # autre type : accepté
        cong = ViolationEvent("congestion", None, None, 10, 1.0).to_dict()
        assert db.insert_event(aid, cong) and db.insert_event(aid, cong)  # sans véhicule
        assert len(db.list_events(analysis_id=aid)) == 4


def test_filtres_de_consultation():
    with Database(":memory:") as db:
        a1, a2 = db.create_analysis("a.mp4"), db.create_analysis("b.mp4")
        db.insert_event(a1, red_event(1, 5.0))
        db.insert_event(a1, ViolationEvent(SPEEDING, 2, "truck", 80, 8.0, speed_kmh=90).to_dict())
        db.insert_event(a2, red_event(1, 61.0))
        assert len(db.list_events()) == 3
        assert len(db.list_events(analysis_id=a1)) == 2
        assert len(db.list_events(event_type=SPEEDING)) == 1
        assert len(db.list_events(vehicle_class="car")) == 2
        assert len(db.list_events(t_min=60)) == 1
        assert [a["id"] for a in db.list_analyses()] == [a2, a1]


def test_statut_de_verification():
    with Database(":memory:") as db:
        aid = db.create_analysis("v.mp4")
        eid = db.insert_event(aid, red_event())
        db.set_review_status(eid, "confirmé")
        assert db.list_events(review_status="confirmé")[0]["id"] == eid
        with pytest.raises(ValueError):
            db.set_review_status(eid, "amende")


def test_fin_d_analyse_et_vehicules():
    with Database(":memory:") as db:
        aid = db.create_analysis("v.mp4")
        db.save_vehicles(aid, [{"track_id": 1, "vehicle_class": "car", "first_time_s": 0.0,
                                "last_time_s": 2.0, "direction": "down", "counted": True,
                                "counted_time_s": 1.0, "last_speed_kmh": None, "max_speed_kmh": None,
                                "median_speed_kmh": None, "n_speed_samples": 0}])
        db.finish_analysis(aid, "stopped", {"total": 1, "by_class": {"car": 1}, "by_direction": {"down": 1}},
                           frames_processed=42)
        a = db.get_analysis(aid)
        assert a["status"] == "stopped" and a["frames_processed"] == 42 and a["total_count"] == 1
        assert db.list_vehicles(aid)[0]["counted"] == 1
        with pytest.raises(ValueError):
            db.finish_analysis(aid, "running")
