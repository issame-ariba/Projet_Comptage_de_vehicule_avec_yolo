"""Tests I2 (politique des alertes de vitesse selon la calibration) et m2 (sens
du franchissement de la ligne d'arrêt mesuré sur le point au sol).

DONNÉES SYNTHÉTIQUES uniquement (scène de tests/synthetic.py et trajectoires
construites à la main) : elles vérifient la logique, pas une validation réelle
de la détection de feu rouge ni de la précision des vitesses.
"""
import csv
import json

import numpy as np
import pytest

from config import ConfigError
from src.database import Database
from src.main import (SPEED_ALERTS_INDICATIVE, SPEED_ALERTS_NONE, SPEED_ALERTS_OFF,
                      SPEED_ALERTS_VERIFIED, SPEED_MODE_MASKED, SPEED_MODE_UNVERIFIED,
                      SPEED_MODE_VERIFIED, AnalysisSession, capture_image, console_speed_text,
                      speed_alert_mode)
from src.statistics import export_events_csv
from src.traffic_light import LightReading
from src.violations import (EVENT_LABELS_FR, RED_LIGHT, SPEEDING, SPEEDING_INDICATIVE,
                            RedLightViolationDetector, SpeedViolationRecorder, StopLine,
                            ViolationEvent, crossing_direction)
from tests.synthetic import FakeDetector, make_video, scene_config

CALIB = {"image_points": [[0, 0], [1, 0], [1, 1], [0, 1]], "width_m": 1, "length_m": 1}
ALERT = {"track_id": 2, "timestamp": 4.0, "speed_kmh": 18.0, "limit_kmh": 10,
         "margin_kmh": 0, "max_speed_kmh": 18.0, "consecutive": 3}


# ====================================================================
# I2 : politique des alertes de vitesse
# ====================================================================
@pytest.mark.parametrize("cfg, mode", [
    ({"calibration": None, "speed": {"limit_kmh": 10, "calibration_status": "verified"}},
     SPEED_ALERTS_NONE),
    ({"calibration": CALIB, "speed": {"limit_kmh": None, "calibration_status": "verified"}},
     SPEED_ALERTS_NONE),
    ({"calibration": CALIB, "speed": {"limit_kmh": 10, "calibration_status": "verified",
                                      "unverified_alerts": "off"}}, SPEED_ALERTS_VERIFIED),
    ({"calibration": CALIB, "speed": {"limit_kmh": 10, "calibration_status": "unverified"}},
     SPEED_ALERTS_INDICATIVE),
    ({"calibration": CALIB, "speed": {"limit_kmh": 10, "calibration_status": "unverified",
                                      "unverified_alerts": "indicative"}}, SPEED_ALERTS_INDICATIVE),
    ({"calibration": CALIB, "speed": {"limit_kmh": 10, "calibration_status": "unverified",
                                      "unverified_alerts": "off"}}, SPEED_ALERTS_OFF),
])
def test_politique_des_alertes_de_vitesse(cfg, mode):
    assert speed_alert_mode(cfg) == mode


def test_valeur_par_defaut_prudente_et_validation():
    from config import DEFAULT_CONFIG, _deep_merge, validate_config
    assert DEFAULT_CONFIG["speed"]["unverified_alerts"] == "indicative"
    for bad in ("on", "", None, True, 1, "INDICATIVE"):
        cfg = _deep_merge(DEFAULT_CONFIG, {"speed": {"unverified_alerts": bad}})
        with pytest.raises(ConfigError, match="unverified_alerts"):
            validate_config(cfg)
    for ok in ("indicative", "off"):
        validate_config(_deep_merge(DEFAULT_CONFIG, {"speed": {"unverified_alerts": ok}}))


def test_enregistreur_type_et_details():
    rec = SpeedViolationRecorder(SPEEDING_INDICATIVE, "unverified")
    [ev] = rec.update([ALERT, ALERT], {2: {"class": "truck", "bbox": [0, 0, 1, 1]}}, 40)
    assert ev.event_type == SPEEDING_INDICATIVE and ev.speed_kmh == 18.0
    assert ev.details["calibration_status"] == "unverified"
    assert ev.details["alert_basis"] == "estimation_non_validee"
    [ev] = SpeedViolationRecorder(SPEEDING, "verified").update([ALERT], {}, 40)
    assert ev.event_type == SPEEDING and ev.details["alert_basis"] == "calibration_verifiee"
    # compatibilité : appel historique sans argument -> SPEEDING
    assert SpeedViolationRecorder().event_type == SPEEDING
    with pytest.raises(ValueError):
        SpeedViolationRecorder(RED_LIGHT)
    assert "indicative" in EVENT_LABELS_FR[SPEEDING_INDICATIVE].lower()
    assert EVENT_LABELS_FR[SPEEDING_INDICATIVE] != EVENT_LABELS_FR[SPEEDING]


def _run(tmp_path, **overrides):
    cfg = scene_config(tmp_path, **overrides)
    states = []
    session = AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=FakeDetector())
    result = session.run(on_frame=lambda f, s: states.append(s))
    with Database(cfg["output"]["db_path"]) as db:
        events = db.list_events(analysis_id=result["analysis_id"])
        vehicles = db.list_vehicles(result["analysis_id"])
        analysis = db.get_analysis(result["analysis_id"])
    return result, states, events, vehicles, analysis


@pytest.mark.parametrize("speed, expected_type, alert_mode, status", [
    ({"calibration_status": "verified"}, SPEEDING, SPEED_ALERTS_VERIFIED, "verified"),
    ({"calibration_status": "unverified"}, SPEEDING_INDICATIVE, SPEED_ALERTS_INDICATIVE, "unverified"),
    ({"calibration_status": "unverified", "unverified_alerts": "off"}, None, SPEED_ALERTS_OFF,
     "unverified"),
])
def test_chaine_complete_selon_la_politique(tmp_path, speed, expected_type, alert_mode, status):
    """Base SQLite, export CSV des événements, tracks.csv et état transmis à
    l'interface restent cohérents pour chaque politique."""
    result, states, events, vehicles, analysis = _run(tmp_path, speed=speed)
    assert states[-1]["speed_alert_mode"] == alert_mode
    assert analysis["calibration_status"] == status
    speed_events = [e for e in events if e["event_type"] in (SPEEDING, SPEEDING_INDICATIVE)]
    if expected_type is None:
        assert speed_events == []                         # alertes désactivées
    else:
        assert [(e["event_type"], e["track_id"]) for e in speed_events] == [(expected_type, 2)]
        details = json.loads(speed_events[0]["details_json"])
        assert details["calibration_status"] == status
        assert speed_events[0]["speed_kmh"] == pytest.approx(18, abs=0.5)
    # le feu rouge est indépendant de la politique de vitesse
    assert [e["track_id"] for e in events if e["event_type"] == RED_LIGHT] == [2]
    # estimations TOUJOURS conservées (table vehicles et tracks.csv), même en « off »
    v2 = next(v for v in vehicles if v["track_id"] == 2)
    assert v2["median_speed_kmh"] == pytest.approx(18, abs=0.5)
    with open(result["tracks_csv"], encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert any(r["speed_kmh"] for r in rows) and {r["calibration_status"] for r in rows} == {status}
    # export CSV des événements : type distinct + statut de calibration
    out = export_events_csv(events, tmp_path / "events.csv", calibration_status=status)
    with open(out, encoding="utf-8-sig") as f:
        exported = list(csv.DictReader(f))
    assert sorted(r["event_type"] for r in exported) == sorted(e["event_type"] for e in events)
    assert {r["calibration_status"] for r in exported} == {status}


def test_vitesse_indicative_jamais_au_type_speeding(tmp_path):
    """Calibration non vérifiée : aucun événement « speeding » n'est produit,
    quel que soit le mode d'affichage des km/h."""
    for show in (False, True):
        sub = tmp_path / f"show_{show}"
        sub.mkdir()
        _, _, events, _, _ = _run(sub, speed={"calibration_status": "unverified",
                                               "show_unverified_kmh": show})
        assert SPEEDING not in {e["event_type"] for e in events}
        assert SPEEDING_INDICATIVE in {e["event_type"] for e in events}


@pytest.mark.parametrize("mode, event_type, expected", [
    (SPEED_MODE_MASKED, SPEEDING_INDICATIVE,
     "masquée (calibration non validée) ; vitesse indicative (calibration non validée), pas une infraction"),
    (SPEED_MODE_UNVERIFIED, SPEEDING_INDICATIVE,
     "18.0* (estimation non validée) ; vitesse indicative (calibration non validée), pas une infraction"),
    (SPEED_MODE_VERIFIED, SPEEDING, "18.0"),
])
def test_console_vitesse_indicative(mode, event_type, expected):
    assert console_speed_text({"speed_kmh": 18.0, "event_type": event_type}, mode) == expected


def test_capture_vitesse_indicative_distincte():
    """La capture d'une vitesse indicative porte un cadre orange et une 3e ligne
    de mention ; celle d'un excès vérifié a un cadre rouge et pas de mention."""
    frame = np.zeros((140, 520, 3), np.uint8)
    kw = dict(track_id=2, vehicle_class="truck", frame=1, timestamp=1.0, speed_kmh=18.0,
              bbox=[10, 100, 40, 130])
    indicative = capture_image(frame, ViolationEvent(event_type=SPEEDING_INDICATIVE, **kw),
                               show_kmh=False, calibration_verified=False)
    verified = capture_image(frame, ViolationEvent(event_type=SPEEDING, **kw),
                             show_kmh=True, calibration_verified=True)
    assert tuple(indicative[100, 25]) == (0, 165, 255)       # cadre orange
    assert tuple(verified[100, 25]) == (0, 0, 255)           # cadre rouge
    assert indicative[56:72].any() and not verified[56:72].any()


def test_interface_libelles_et_avertissements():
    from src.interface import (SHORT_LABELS, SPEED_ALERTS_OFF_NOTE, SPEEDING_INDICATIVE_NOTE,
                               SPEEDING_UNVERIFIED_NOTE, speed_alert_note)
    assert SHORT_LABELS[SPEEDING_INDICATIVE] == "Vitesse indicative"
    assert SHORT_LABELS[SPEEDING] == "Excès de vitesse"
    assert speed_alert_note({"speed_alert_mode": SPEED_ALERTS_INDICATIVE}) == SPEEDING_INDICATIVE_NOTE
    assert speed_alert_note({"speed_alert_mode": SPEED_ALERTS_OFF}) == SPEED_ALERTS_OFF_NOTE
    assert speed_alert_note({"speed_alert_mode": SPEED_ALERTS_VERIFIED,
                             "speed_available": True, "calibration_verified": True}) == ""
    assert speed_alert_note({"speed_alert_mode": SPEED_ALERTS_NONE}) == ""
    # état sans politique (compatibilité) : ancien avertissement conservé
    assert speed_alert_note({"speed_available": True,
                             "calibration_verified": False}) == SPEEDING_UNVERIFIED_NOTE


@pytest.mark.parametrize("speed, label, note", [
    ({"calibration_status": "unverified"}, "Vitesse indicative", "PAS des excès"),
    ({"calibration_status": "unverified", "unverified_alerts": "off"}, None, "désactivées"),
    ({"calibration_status": "verified"}, "Excès de vitesse", None),
])
def test_interface_selon_la_politique(tmp_path, speed, label, note):
    tk = pytest.importorskip("tkinter")
    from tests.test_interface import _collect_tk_garbage, _pump
    from src.interface import TrafficApp
    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text(json.dumps(scene_config(tmp_path, speed=speed)), encoding="utf-8")
    try:
        app = TrafficApp(config_path=cfg_path, video_path=make_video(tmp_path / "scene.mp4"))
    except tk.TclError as exc:
        pytest.skip(f"Pas d'affichage disponible : {exc}")
    app.withdraw()
    app.controller.session_factory = lambda video, c: AnalysisSession(video, c, detector=FakeDetector())
    try:
        app.start_analysis()
        assert _pump(app, lambda: not app.controller.is_running() and "terminée" in app.status_var.get())
        types = {app.alert_tree.item(i, "values")[1] for i in app.alert_tree.get_children()}
        expected = {"Feu rouge"} | ({label} if label else set())
        assert types == expected
        if note:
            assert note in app.alert_note.get()
        else:
            assert app.alert_note.get() == ""
        app.analysis_tree.selection_set(app.analysis_tree.get_children()[0])
        app.refresh_events()
        history = {app.event_tree.item(i, "values")[2] for i in app.event_tree.get_children()}
        if speed.get("calibration_status") == "unverified" and label:
            assert EVENT_LABELS_FR[SPEEDING_INDICATIVE] in history
            assert EVENT_LABELS_FR[SPEEDING] not in history
    finally:
        app.destroy()
        _collect_tk_garbage()


# ====================================================================
# m2 : sens du franchissement mesuré sur le point au sol
# ====================================================================
LINE = StopLine([[0, 100], [200, 100]], crossing_direction="down")


def red(t):
    return LightReading("red", "red", 1.0, int(t * 10), t, -5.0, "simulé")


def growing_box(tid, i, y2, height, x=100, tracker_direction="up"):
    """Boîte qui grandit vers le haut : le point au sol (bas de la boîte)
    descend alors que le centre de la boîte monte -> le suivi dit « up »."""
    y1 = y2 - height
    return {"id": tid, "class": "car", "bbox": [x - 15, y1, x + 15, y2],
            "center": [x, (y1 + y2) / 2], "ground_point": [x, y2],
            "direction": tracker_direction, "speed_kmh": None,
            "timestamp": i / 10, "frame": i}


def _feed(det, boxes):
    events = []
    for i, box in enumerate(boxes):
        events += det.update([box], red(i / 10))
    return events


# point au sol : 90 -> 112 (franchit y=100) ; hauteur 20 -> 80 (centre qui monte)
GROW = [(90 + 2 * k, 20 + 6 * k) for k in range(12)]


def test_sens_du_franchissement_unitaire():
    assert crossing_direction((50, 90), (50, 110), "up") == ("down", "ground_point")
    assert crossing_direction((50, 110), (50, 90), "down") == ("up", "ground_point")
    # déplacement surtout horizontal : repli sur le suivi
    assert crossing_direction((40, 50), (60, 52), "down") == ("down", "tracker")
    assert crossing_direction((40, 50), (60, 50), None) == (None, "tracker")
    assert crossing_direction(None, (60, 50), "up") == ("up", "tracker")


def test_boite_qui_grandit_alerte_dans_le_sens_autorise():
    """Cas P1 de l'audit : avant m2, allowed_directions=["down"] donnait 0 alerte."""
    det = RedLightViolationDetector(LINE, confirm_frames=3, allowed_directions={"down"})
    events = _feed(det, [growing_box(1, i, y2, h) for i, (y2, h) in enumerate(GROW)])
    assert [e.track_id for e in events] == [1]
    d = events[0].details
    assert (d["direction"], d["direction_source"]) == ("down", "ground_point")
    assert (d["direction_ground"], d["direction_tracker"]) == ("down", "up")


def test_boite_qui_grandit_filtree_dans_le_sens_oppose():
    """Pas de faux positif : le suivi dit « up » mais le véhicule descend."""
    det = RedLightViolationDetector(LINE, confirm_frames=3, allowed_directions={"up"})
    assert _feed(det, [growing_box(1, i, y2, h) for i, (y2, h) in enumerate(GROW)]) == []
    assert det.crossings == 1


def test_tremblement_sur_la_ligne_une_seule_alerte():
    """Point au sol qui oscille autour de la ligne puis la franchit : au plus un
    événement, et aucun pendant les retours en arrière."""
    ys = [90, 95, 98, 102, 97, 101, 99, 103, 106, 108, 110, 112, 111, 113]
    det = RedLightViolationDetector(LINE, confirm_frames=3, allowed_directions={"down"})
    events = _feed(det, [growing_box(1, i, y, 30 + i) for i, y in enumerate(ys)])
    assert [e.track_id for e in events] == [1]
    assert events[0].frame == 7          # franchissement 99 -> 103, confirmé ensuite


def test_boite_qui_bouge_peu_mais_point_au_sol_franchit():
    """Boîte presque immobile (centre +-1 px) dont seul le bas descend."""
    boxes = []
    for i, y2 in enumerate([94, 96, 98, 101, 103, 105, 107]):
        b = growing_box(1, i, y2, 2 * y2 - 160, tracker_direction=None)   # centre ~ constant
        boxes.append(b)
    det = RedLightViolationDetector(LINE, confirm_frames=3, allowed_directions={"down"})
    events = _feed(det, boxes)
    assert [e.details["direction_source"] for e in events] == ["ground_point"]


def test_ligne_verticale_repli_sur_le_suivi():
    vline = StopLine([[100, 0], [100, 200]], crossing_direction="right")
    xs = [80, 90, 95, 105, 110, 120]

    def boxes(direction):
        return [{"id": 1, "class": "car", "bbox": [x - 10, 30, x + 10, 50], "center": [x, 40],
                 "ground_point": [x, 50], "direction": direction, "speed_kmh": None,
                 "timestamp": i / 10, "frame": i} for i, x in enumerate(xs)]
    det = RedLightViolationDetector(vline, confirm_frames=1, allowed_directions={"down"})
    [ev] = _feed(det, boxes("down"))
    assert ev.details["direction_source"] == "tracker" and ev.details["direction"] == "down"
    det = RedLightViolationDetector(vline, confirm_frames=1, allowed_directions={"down"})
    assert _feed(det, boxes("up")) == []
    det = RedLightViolationDetector(vline, confirm_frames=1, allowed_directions={"down"})
    assert _feed(det, boxes(None)) == []            # sens indéterminé : prudence
    det = RedLightViolationDetector(vline, confirm_frames=1)     # sans filtre : signalé
    assert len(_feed(det, boxes(None))) == 1


def test_sans_filtre_comportement_inchange():
    det = RedLightViolationDetector(LINE, confirm_frames=3)
    events = _feed(det, [growing_box(1, i, y2, h) for i, (y2, h) in enumerate(GROW)])
    assert [e.track_id for e in events] == [1]


class GrowingDetector(FakeDetector):
    """Scène synthétique : un véhicule dont la boîte grandit vers le haut (il
    s'approche de la caméra) et dont le point au sol franchit la ligne y=150
    pendant le feu rouge (images >= 30)."""

    def track_frame(self, frame, confidence=None):
        self.i += 1
        if self.i < 30:
            return []
        k = self.i - 30
        y2, y1 = 120 + 2 * k, 110 - 3 * k         # bas qui descend, haut qui monte plus vite
        return [{"id": 5, "class": "car", "confidence": 0.9, "bbox": [140, max(y1, 0), 180, y2]}]


@pytest.mark.parametrize("directions, expected", [(["down"], [5]), (None, [5])])
def test_integration_boite_qui_grandit(tmp_path, directions, expected):
    cfg = scene_config(tmp_path, violations={"allowed_directions": directions})
    result = AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg,
                             detector=GrowingDetector()).run()
    with Database(cfg["output"]["db_path"]) as db:
        events = db.list_events(analysis_id=result["analysis_id"], event_type=RED_LIGHT)
    assert [e["track_id"] for e in events] == expected
    details = json.loads(events[0]["details_json"])
    assert details["direction"] == "down" and details["direction_source"] == "ground_point"
    assert details["direction_tracker"] == "up"        # le suivi (centre) dit « up »


def test_config_contradictoire_refusee():
    from config import DEFAULT_CONFIG, _deep_merge, validate_config
    base = {"stop_line": {"points": [[0, 150], [320, 150]], "crossing_direction": "down"}}
    with pytest.raises(ConfigError, match="contradictoire"):
        validate_config(_deep_merge(DEFAULT_CONFIG, {**base, "violations": {"allowed_directions": ["up"]}}))
    validate_config(_deep_merge(DEFAULT_CONFIG, {**base, "violations": {"allowed_directions": ["down"]}}))
    # ligne verticale ou after_point : pas de contradiction déductible -> accepté
    validate_config(_deep_merge(DEFAULT_CONFIG, {
        "stop_line": {"points": [[100, 0], [100, 200]], "crossing_direction": "right"},
        "violations": {"allowed_directions": ["up"]}}))
    validate_config(_deep_merge(DEFAULT_CONFIG, {
        "stop_line": {"points": [[0, 150], [320, 150]], "after_point": [10, 200]},
        "violations": {"allowed_directions": ["up"]}}))
