"""Tests des règles d'infraction (fichier prévu par le cahier, section 10).

DONNÉES SYNTHÉTIQUES : trajectoires et états de feu construits à la main.
"""
import pytest

from src.traffic_light import LightReading
from src.violations import (CONGESTION, RED_LIGHT, SPEEDING, RedLightViolationDetector,
                            SpeedViolationRecorder, StopLine, congestion_event)

LINE = StopLine([[0, 100], [200, 100]], crossing_direction="down")


def light(state, t, since=0.0):
    return LightReading(state, state, 1.0, int(t * 10), t, since, "simulé")


def vehicle(tid, y, t, x=50, direction="down", speed=None, cls="car"):
    return {"id": tid, "class": cls, "bbox": [x - 10, y - 20, x + 10, y],
            "center": [x, y - 10], "ground_point": [x, y], "direction": direction,
            "speed_kmh": speed, "timestamp": t, "frame": int(round(t * 10))}


def run(detector, ys, states, tid=1, x=50, direction="down", since=0.0):
    events = []
    for i, (y, st) in enumerate(zip(ys, states)):
        t = i / 10
        events += detector.update([vehicle(tid, y, t, x, direction)], light(st, t, since))
    return events


# ---------- ligne d'arrêt ----------
def test_cote_et_franchissement_de_la_ligne():
    assert LINE.side((50, 90)) == -1 and LINE.side((50, 110)) == 1 and LINE.side((50, 100)) == 0
    assert LINE.crossed((50, 90), (50, 110))
    assert not LINE.crossed((50, 110), (50, 90))          # sens inverse
    assert not LINE.crossed((250, 90), (250, 110))        # en dehors du segment
    oblique = StopLine([[0, 0], [100, 100]], after_point=(100, 0))
    assert oblique.crossed((20, 40), (40, 20))


def test_ligne_invalide():
    with pytest.raises(ValueError):
        StopLine([[0, 0], [0, 0]])
    with pytest.raises(ValueError):
        StopLine([[0, 100], [200, 100]], crossing_direction="right")  # parallèle : indéterminé


# ---------- feu rouge : séquences rouge / vert, franchissement / non ----------
YS_CROSS = [80, 90, 98, 105, 112, 120, 130]


def test_rouge_et_franchissement_cree_une_alerte_confirmee():
    det = RedLightViolationDetector(LINE, confirm_frames=3, min_red_duration_s=0.5)
    events = run(det, YS_CROSS, ["red"] * 7, since=-5.0)
    assert len(events) == 1
    e = events[0]
    assert e.event_type == RED_LIGHT and e.track_id == 1 and e.light_state == "red"
    assert e.timestamp == pytest.approx(0.3)     # instant du franchissement (image 3)
    assert e.details["confirmed_frame"] == 5     # confirmé 3 images plus tard
    assert e.review_status == "à vérifier"


def test_vert_et_franchissement_aucune_alerte():
    det = RedLightViolationDetector(LINE)
    assert run(det, YS_CROSS, ["green"] * 7) == []
    assert det.crossings == 1


def test_orange_aucune_alerte():
    det = RedLightViolationDetector(LINE)
    assert run(det, YS_CROSS, ["yellow"] * 7) == []


def test_rouge_sans_franchissement_aucune_alerte():
    det = RedLightViolationDetector(LINE)
    assert run(det, [60, 70, 80, 90, 95, 97, 99], ["red"] * 7, since=-5) == []


def test_feu_inconnu_aucune_alerte_mais_franchissement_indetermine():
    det = RedLightViolationDetector(LINE)
    assert run(det, YS_CROSS, ["unknown"] * 7) == []
    assert det.undetermined_ids == {1}
    det2 = RedLightViolationDetector(LINE)
    assert det2.update([vehicle(1, 90, 0)], None) == []
    assert det2.update([vehicle(1, 110, 0.1)], None) == []
    assert det2.undetermined_ids == {1}


def test_passage_au_rouge_pendant_le_franchissement_aucune_alerte():
    # rouge depuis 0,1 s seulement au moment du franchissement (< 0,5 s)
    det = RedLightViolationDetector(LINE, min_red_duration_s=0.5)
    states = ["yellow", "yellow", "red", "red", "red", "red", "red"]
    events = []
    for i, (y, st) in enumerate(zip(YS_CROSS, states)):
        t = i / 10
        events += det.update([vehicle(1, y, t)], light(st, t, since=0.2))
    assert events == []


def test_vert_au_franchissement_puis_rouge_aucune_alerte():
    det = RedLightViolationDetector(LINE)
    states = ["green"] * 4 + ["red"] * 3          # franchit à l'image 3 (vert)
    assert run(det, YS_CROSS, states, since=-5) == []


def test_tremblement_autour_de_la_ligne_aucune_alerte():
    det = RedLightViolationDetector(LINE, confirm_frames=3)
    ys = [90, 95, 103, 97, 102, 98, 104, 96]      # oscille sans rester au-delà
    assert run(det, ys, ["red"] * len(ys), since=-5) == []


def test_pas_de_doublon_pour_le_meme_vehicule():
    det = RedLightViolationDetector(LINE, confirm_frames=2)
    ys = [90, 110, 120, 90, 110, 120, 130]        # repasse la ligne une 2e fois
    events = run(det, ys, ["red"] * len(ys), since=-5)
    assert len(events) == 1


def test_vehicule_apparu_au_dela_de_la_ligne_non_signale():
    det = RedLightViolationDetector(LINE)
    assert run(det, [110, 120, 130, 140], ["red"] * 4, since=-5) == []


def test_mauvais_sens_non_signale():
    det = RedLightViolationDetector(LINE)
    assert run(det, list(reversed(YS_CROSS)), ["red"] * 7, direction="up", since=-5) == []


def test_filtre_de_direction():
    # m2 : le sens filtré est celui du point au sol au franchissement (ici vers
    # le bas) ; le sens du suivi n'est qu'un repli. Avant m2, direction=None
    # donnait 0 alerte même si le point au sol descendait réellement.
    det = RedLightViolationDetector(LINE, confirm_frames=1, allowed_directions={"down"})
    assert len(run(det, YS_CROSS, ["red"] * 7, direction=None, since=-5)) == 1
    det = RedLightViolationDetector(LINE, confirm_frames=1, allowed_directions={"down"})
    assert len(run(det, YS_CROSS, ["red"] * 7, direction="down", since=-5)) == 1
    det = RedLightViolationDetector(LINE, confirm_frames=1, allowed_directions={"up"})
    assert run(det, YS_CROSS, ["red"] * 7, direction="down", since=-5) == []
    # sens indéterminé (déplacement horizontal, aucun sens du suivi) : jamais signalé
    vline = StopLine([[100, 0], [100, 200]], crossing_direction="right")
    det = RedLightViolationDetector(vline, confirm_frames=1, allowed_directions={"down"})
    events = []
    for i, x in enumerate([80, 90, 95, 105, 110, 120]):
        events += det.update([vehicle(1, 50, i / 10, x=x, direction=None)], light("red", i / 10, -5))
    assert events == [] and det.crossings == 1


def test_plusieurs_vehicules_independants():
    det = RedLightViolationDetector(LINE, confirm_frames=2)
    events = []
    for i, y in enumerate(YS_CROSS):
        t = i / 10
        events += det.update([vehicle(1, y, t, x=40), vehicle(2, y - 40, t, x=150)],
                             light("red", t, since=-5))
    assert [e.track_id for e in events] == [1]


def test_oubli_des_pistes_disparues():
    det = RedLightViolationDetector(LINE)
    det.update([vehicle(1, 90, 0), vehicle(2, 80, 0)], light("green", 0))
    det.forget([2])
    assert 1 not in det._last_point and 2 in det._last_point


# ---------- excès de vitesse : alertes du membre 3 ----------
def test_enregistrement_des_alertes_de_vitesse_sans_doublon():
    rec = SpeedViolationRecorder()
    alert = {"track_id": 4, "speed_kmh": 63.2, "max_speed_kmh": 65.0, "limit_kmh": 50.0,
             "margin_kmh": 5.0, "consecutive": 5, "timestamp": 3.2}
    by_id = {4: vehicle(4, 50, 3.2, cls="truck")}
    events = rec.update([alert], by_id, frame=32)
    assert len(events) == 1
    e = events[0]
    assert (e.event_type, e.track_id, e.vehicle_class, e.speed_kmh, e.speed_limit_kmh) == \
           (SPEEDING, 4, "truck", 63.2, 50.0)
    assert rec.update([alert], by_id, frame=33) == []


def test_evenement_de_congestion():
    e = congestion_event({"start_s": 1.0, "timestamp": 7.0, "duration_s": 6.0, "vehicle_count": 14,
                          "mean_speed_kmh": None, "speed_available": False}, frame=70)
    assert e.event_type == CONGESTION and e.track_id is None
    assert e.details["speed_available"] is False
