"""Excès de vitesse (stabilisation temporelle) et circulation à contresens.

DONNÉES SYNTHÉTIQUES uniquement (trajectoires construites à la main et scène
de tests/synthetic.py) : ces tests vérifient la logique des règles, pas leur
fiabilité sur une vraie scène de circulation.
"""
import csv
import json
import random

import numpy as np
import pytest

from config import DEFAULT_CONFIG, ConfigError, _deep_merge, validate_config
from src import explainability as xai
from src.database import Database
from src.main import AnalysisSession, TRACKS_FIELDS, annotate, capture_image
from src.speed_estimation import SpeedLimitChecker
from src.statistics import alert_counts, export_events_csv, summary_rows
from src.tracking_count import VehicleTrackerCounter
from src.violations import (EVENT_LABELS_FR, RED_LIGHT, SPEEDING, SPEEDING_INDICATIVE, WRONG_WAY,
                            Lane, SpeedSmoother, SpeedViolationRecorder, ViolationEvent,
                            WrongWayDetector, direction_name, direction_vector)
from tests.synthetic import FakeDetector, make_video, scene_config


# ====================================================================
# A. Stabilisation temporelle des vitesses (SpeedLimitChecker inchangé)
# ====================================================================
def _alerts(values, smoother=None, limit=10, margin=0, n=1):
    checker = SpeedLimitChecker(limit, margin, n)
    out = []
    for i, raw in enumerate(values):
        kmh = smoother.update(1, raw) if smoother else raw
        alert = checker.update(1, kmh, i * 0.1)
        if alert:
            out.append((i, alert))
    return out


@pytest.mark.parametrize("values", [
    [8, 8, 8, 40, 8, 8, 8, 8],          # pic isolé au milieu
    [40, 8, 8, 8, 8],                   # pic sur la PREMIÈRE mesure
    [8, 40, 8, 8, 40, 8, 8, 40, 8],     # pics isolés répétés
])
def test_une_mesure_aberrante_isolee_ne_declenche_pas(values):
    # sans stabilisation (même SpeedLimitChecker, min_consecutive = 1) : fausse alerte
    assert _alerts(values) != []
    # médiane glissante sur 5 : le pic reste minoritaire -> aucune alerte
    assert _alerts(values, SpeedSmoother(5)) == []


def test_depassement_durable_detecte_avec_retard_connu():
    raw = [18.0] * 10
    plain = _alerts(raw, n=3)
    smooth = _alerts(raw, SpeedSmoother(5), n=3)
    assert plain[0][0] == 2                     # 3 mesures consécutives
    assert smooth[0][0] == 4                    # + 2 mesures (médiane dès 3 valeurs)
    assert smooth[0][1]["speed_kmh"] == 18.0


def test_lissage_none_remet_a_zero_et_fenetre_1_inchangee():
    s = SpeedSmoother(5)
    assert [s.update(1, v) for v in (10, 12)] == [None, None]
    assert s.update(1, 14) == 12
    assert s.update(1, None) is None            # hors zone calibrée : historique vidé
    assert s.update(1, 30) is None and s.values(1) == [30.0]
    s1 = SpeedSmoother(1)
    assert [s1.update(7, v) for v in (5.5, 40.0, None, 6.0)] == [5.5, 40.0, None, 6.0]
    for bad in (0, -1, 2.5, True, "5"):
        with pytest.raises(ValueError):
            SpeedSmoother(bad)


def test_lissage_independant_par_vehicule_et_oubli():
    s = SpeedSmoother(3)
    for v in (10, 10, 10):
        s.update(1, v)
        s.update(2, 50)
    assert s.update(1, 10) == 10 and s.update(2, 50) == 50
    s.forget([2])
    assert s.values(1) == [] and s.values(2) == [50.0, 50.0, 50.0]


def test_enregistreur_trace_le_lissage():
    smoother = SpeedSmoother(5)
    for v in (17.6, 18.0, 18.4):
        smoother.update(2, v)
    rec = SpeedViolationRecorder(SPEEDING, "verified", smoother=smoother)
    alert = {"track_id": 2, "timestamp": 3.0, "speed_kmh": 18.0, "limit_kmh": 10,
             "margin_kmh": 0, "max_speed_kmh": 18.4, "consecutive": 3}
    (ev,) = rec.update([alert], {2: {"class": "truck", "bbox": [0, 0, 1, 1], "speed_kmh": 18.4}}, 30)
    assert ev.details["smoothing_window"] == 5 and ev.details["speed_basis"] == "mediane_glissante"
    assert ev.details["raw_speeds_window_kmh"] == [17.6, 18.0, 18.4]
    assert ev.details["raw_speed_kmh"] == 18.4


@pytest.mark.parametrize("bad", [0, -2, 1.5, True, None, "5"])
def test_config_smoothing_window_validee(bad):
    with pytest.raises(ConfigError, match="smoothing_window"):
        validate_config(_deep_merge(DEFAULT_CONFIG, {"speed": {"smoothing_window": bad}}))


def test_config_smoothing_window_defaut():
    assert DEFAULT_CONFIG["speed"]["smoothing_window"] == 5
    assert validate_config(_deep_merge(DEFAULT_CONFIG, {"speed": {"smoothing_window": 1}}))


# ====================================================================
# B. Contresens : règle unitaire
# ====================================================================
def veh(tid, frame, x, y, cls="car", direction=None):
    """Véhicule au format commun ; (x, y) = point au sol."""
    return {"id": tid, "class": cls, "confidence": 0.9, "bbox": [x - 15, y - 30, x + 15, y],
            "center": [x, y - 15], "ground_point": [x, y], "direction": direction,
            "speed_kmh": None, "timestamp": frame / 10, "frame": frame}


def feed(det, tracks, frames):
    """tracks : {tid: fonction(frame) -> (x, y) ou None (absent)}."""
    events = []
    for f in range(frames):
        vehicles = [veh(tid, f, *pos) for tid, path in tracks.items() if (pos := path(f)) is not None]
        events += det.update(vehicles, f)
    return events


def detector(direction="down", zone=None, **kw):
    params = dict(min_displacement_px=20, min_observations=3, window=5, max_angle_deg=45,
                  max_gap_frames=5)
    params.update(kw)
    return WrongWayDetector([{"name": "voie A", "zone": zone, "allowed_direction": direction}], **params)


def test_sens_normal_aucune_alerte():
    det = detector("down")
    assert feed(det, {1: lambda f: (100, 50 + 6 * f)}, 40) == []
    assert det.observations > 0                 # la règle a bien observé le véhicule


def test_sens_inverse_une_seule_alerte_detaillee():
    det = detector("down")
    events = feed(det, {1: lambda f: (100, 400 - 6 * f)}, 40)
    assert [(e.event_type, e.track_id, e.frame) for e in events] == [(WRONG_WAY, 1, 7)]
    d = events[0].details
    assert d["observed_direction"] == "up" and d["expected_direction"] == "down"
    assert d["lane"] == "voie A" and d["consecutive_observations"] == 3
    assert d["observed_vector_px"] == [0.0, -30.0] and d["displacement_px"] == 30.0
    assert d["first_against_frame"] == 5 and d["displacement_from_frame"] == 2
    assert d["angle_to_forbidden_deg"] == 0.0
    assert events[0].bbox and events[0].review_status == "à vérifier"
    assert det.flagged_ids == {1}


def test_up_n_est_pas_un_contresens_en_soi():
    """Même mouvement « up » : normal dans une voie montante, contresens dans une voie descendante."""
    up = {1: lambda f: (100, 400 - 6 * f)}
    assert feed(detector("up"), up, 40) == []
    assert len(feed(detector("down"), up, 40)) == 1
    down = {1: lambda f: (100, 50 + 6 * f)}
    assert len(feed(detector("up"), down, 40)) == 1
    assert feed(detector([0, 1]), down, 40) == []           # sens donné par un vecteur


def test_sens_du_suivi_ignore():
    """Le sens « up/down » du membre 2 n'intervient pas : seul compte le point au sol."""
    det = detector("down")
    events = []
    for f in range(30):     # suivi annonçant « up » alors que le point au sol descend
        events += det.update([veh(1, f, 100, 50 + 6 * f, direction="up")], f)
    assert events == []


def test_bruit_de_detection_vehicule_arrete():
    rng = random.Random(0)
    det = detector("down")
    events = feed(det, {1: lambda f: (200 + rng.uniform(-4, 4), 300 + rng.uniform(-4, 4))}, 200)
    assert events == [] and det.observations == 0           # tremblement < seuil


def test_bruit_de_detection_en_mouvement():
    rng = random.Random(1)
    normal = feed(detector("down"), {1: lambda f: (200 + rng.uniform(-5, 5), 50 + 6 * f + rng.uniform(-5, 5))}, 60)
    assert normal == []
    rng = random.Random(2)
    inverse = feed(detector("down"), {1: lambda f: (200 + rng.uniform(-5, 5), 420 - 6 * f + rng.uniform(-5, 5))}, 60)
    assert [e.track_id for e in inverse] == [1]


def test_vehicule_lent_ou_changement_de_file_non_signale():
    # 3 px/image -> 15 px sur la fenêtre < 20 px : aucune conclusion
    assert feed(detector("down"), {1: lambda f: (100, 400 - 3 * f)}, 60) == []
    # déplacement latéral (changement de file) dans une voie descendante
    assert feed(detector("down"), {1: lambda f: (50 + 6 * f, 200)}, 60) == []
    # diagonal à 60° du sens interdit : hors de max_angle_deg = 45
    assert feed(detector("down"), {1: lambda f: (50 + 6 * f, 400 - 3.46 * f)}, 60) == []


def test_un_seul_mouvement_inverse_bref_ne_suffit_pas():
    """Une marche arrière brève (2 observations à contresens) suivie du sens normal :
    pas d'alerte ; la même marche arrière prolongée est signalée."""
    def path(f, turn):
        return (100, 300 - 8 * f) if f <= turn else (100, 300 - 8 * turn + 8 * (f - turn))
    det = detector("down", min_observations=3)
    assert feed(det, {1: lambda f: path(f, 5)}, 40) == []
    assert det.observations > 2
    assert [e.frame for e in feed(detector("down", min_observations=3), {1: lambda f: path(f, 9)}, 40)] == [7]


def test_id_qui_change_historiques_separes():
    det = detector("down")
    path = lambda f: (100, 400 - 6 * f)                      # noqa: E731
    events = feed(det, {1: lambda f: path(f) if f <= 5 else None,
                        2: lambda f: path(f) if f >= 6 else None}, 40)
    # l'ID 1 n'a eu qu'une observation ; l'ID 2 repart de zéro (aucun mélange)
    assert [(e.track_id, e.frame) for e in events] == [(2, 13)]


def test_disparait_puis_reapparait():
    path = lambda f: (100, 400 - 6 * f)                      # noqa: E731
    # absence de 8 images > max_gap_frames = 5 : historique remis à zéro
    long_gap = feed(detector("down"), {1: lambda f: None if 5 <= f <= 12 else path(f)}, 40)
    assert [(e.track_id, e.frame) for e in long_gap] == [(1, 20)]
    # absence courte (2 images) : l'historique est conservé
    short_gap = feed(detector("down"), {1: lambda f: None if 5 <= f <= 6 else path(f)}, 40)
    assert [(e.track_id, e.frame) for e in short_gap] == [(1, 9)]
    # réapparition à une position antérieure après un long trou : pas de faux déplacement
    det = detector("down")
    jump = feed(det, {1: lambda f: (100, 50 + 6 * f) if f < 10 else
                      (None if f < 20 else (100, 50 + 6 * (f - 20)))}, 40)
    assert jump == []


def test_plusieurs_vehicules_et_voies():
    lanes = [{"name": "gauche", "zone": [[0, 0], [200, 0], [200, 480], [0, 480]],
              "allowed_direction": "up"},
             {"name": "droite", "zone": [[200, 0], [400, 0], [400, 480], [200, 480]],
              "allowed_direction": "down"}]
    det = WrongWayDetector(lanes, min_displacement_px=20, min_observations=3, window=5)
    events = feed(det, {
        1: lambda f: (100, 450 - 6 * f),         # gauche, monte : normal
        2: lambda f: (300, 20 + 6 * f),          # droite, descend : normal
        3: lambda f: (350, 450 - 6 * f),         # droite, monte : CONTRESENS
        4: lambda f: (60, 20 + 7 * f),           # gauche, descend : CONTRESENS
        5: lambda f: (500, 450 - 6 * f),         # hors de toute voie : ignoré
    }, 50)
    assert sorted((e.track_id, e.details["lane"]) for e in events) == [(3, "droite"), (4, "gauche")]
    assert {e.details["expected_direction"] for e in events} == {"up", "down"}


def test_changement_de_voie_remet_a_zero():
    lanes = [{"name": "L1", "zone": [[0, 0], [200, 0], [200, 480], [0, 480]], "allowed_direction": "down"},
             {"name": "L2", "zone": [[200, 0], [400, 0], [400, 480], [200, 480]], "allowed_direction": "down"}]
    det = WrongWayDetector(lanes, min_displacement_px=20, min_observations=3, window=5)
    # monte dans L1 (4 obs. possibles) mais change de voie à l'image 6 : repart de zéro dans L2
    events = feed(det, {1: lambda f: (150 if f < 6 else 250, 400 - 6 * f)}, 40)
    assert [(e.frame, e.details["lane"]) for e in events] == [(13, "L2")]


def test_parametres_invalides_refuses():
    lane = [{"name": "v", "zone": None, "allowed_direction": "down"}]
    for kw in ({"min_displacement_px": 0}, {"min_observations": 0}, {"window": 0},
               {"max_angle_deg": 90}, {"max_angle_deg": 0}, {"max_gap_frames": 0}):
        with pytest.raises(ValueError):
            WrongWayDetector(lane, **kw)
    with pytest.raises(ValueError):
        WrongWayDetector([])
    with pytest.raises(ValueError):
        Lane("v", [0, 0])
    with pytest.raises(ValueError):
        Lane("v", "nord")
    assert direction_vector([3, 4]) == pytest.approx((0.6, 0.8))
    assert (direction_name(0, -3), direction_name(5, 1), direction_name(0, 0)) == ("up", "right", None)


# ---------- configuration ----------
def _cfg(ww):
    return validate_config(_deep_merge(DEFAULT_CONFIG, {"wrong_way": ww}))


def test_config_wrong_way_defauts_et_desactivation():
    assert DEFAULT_CONFIG["wrong_way"] is None
    assert _cfg(None)["wrong_way"] is None
    cfg = _cfg({"lanes": [{"name": "v", "zone": None, "allowed_direction": "up"}]})
    assert cfg["wrong_way"]["min_observations"] == 5 and cfg["wrong_way"]["window"] == 5
    assert cfg["wrong_way"]["min_displacement_px"] == 20.0
    assert _cfg({"lanes": [{"allowed_direction": [1, -2]}]})


@pytest.mark.parametrize("ww, match", [
    ({"lanes": []}, "lanes"),
    ({"lanes": [{"allowed_direction": "nord"}]}, "allowed_direction"),
    ({"lanes": [{"allowed_direction": [0, 0]}]}, "vecteur nul"),
    ({"lanes": [{"allowed_direction": [True, 1]}]}, "allowed_direction"),
    ({"lanes": [{"allowed_direction": "up", "zone": [[0, 0], [1, 1]]}]}, "zone"),
    ({"lanes": [{"allowed_direction": "up", "zone": [[0, 0], [10, 10], [10, 0], [0, 10]]}]}, "zone"),
    ({"lanes": [{"name": "a", "allowed_direction": "up"}, {"name": "a", "allowed_direction": "down"}]},
     "double"),
    ({"lanes": [{"allowed_direction": "up"}], "min_observations": 0}, "min_observations"),
    ({"lanes": [{"allowed_direction": "up"}], "window": 1.5}, "window"),
    ({"lanes": [{"allowed_direction": "up"}], "min_displacement_px": -1}, "min_displacement_px"),
    ({"lanes": [{"allowed_direction": "up"}], "max_angle_deg": 95}, "max_angle_deg"),
    ("oui", "wrong_way"),
])
def test_config_wrong_way_invalide(ww, match):
    with pytest.raises(ConfigError, match=match):
        _cfg(ww)


# ====================================================================
# Intégration : scène synthétique (FakeDetector, aucune donnée réelle)
# ====================================================================
# véhicule 1 : x = 155, descend de 2 px/image ; véhicule 2 : x = 240, descend de 5 px/image
LANES_VOIE2_MONTANTE = {"lanes": [
    {"name": "voie gauche", "zone": [[0, 0], [200, 0], [200, 240], [0, 240]], "allowed_direction": "down"},
    {"name": "voie droite", "zone": [[200, 0], [320, 0], [320, 240], [200, 240]], "allowed_direction": "up"}],
    "min_displacement_px": 20, "min_observations": 5, "window": 5}


def _run(tmp_path, **overrides):
    tmp_path.mkdir(parents=True, exist_ok=True)
    cfg = scene_config(tmp_path, **overrides)
    states = []
    session = AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=FakeDetector())
    result = session.run(on_frame=lambda f, s: states.append(s))
    with Database(cfg["output"]["db_path"]) as db:
        events = db.list_events(analysis_id=result["analysis_id"])
        analysis = db.get_analysis(result["analysis_id"])
    return result, states, events, analysis


def test_integration_contresens_evenement_capture_exports(tmp_path):
    result, states, events, analysis = _run(tmp_path, wrong_way=LANES_VOIE2_MONTANTE)
    ww = [e for e in events if e["event_type"] == WRONG_WAY]
    # seul le véhicule 2 (voie montante, descend) ; véhicule 1 dans le sens autorisé
    assert [(e["track_id"], e["vehicle_class"], e["frame_index"]) for e in ww] == [(2, "truck", 39)]
    d = json.loads(ww[0]["details_json"])
    assert (d["observed_direction"], d["expected_direction"], d["lane"]) == ("down", "up", "voie droite")
    assert d["observed_vector_px"] == [0.0, 25.0] and d["consecutive_observations"] == 5
    assert ww[0]["video_time_s"] == pytest.approx(3.9)
    assert ww[0]["review_status"] == "à vérifier"
    # capture enregistrée
    from config import resolve_path
    snap = resolve_path(ww[0]["snapshot_path"])
    assert snap.exists() and snap.name == "wrong_way_2_000039.jpg"
    # autres règles inchangées
    assert [e["track_id"] for e in events if e["event_type"] == RED_LIGHT] == [2]
    # état transmis à l'interface
    assert states[-1]["wrong_way_enabled"] is True
    assert any(s["active_alerts"]["wrong_way"] == [2] for s in states)
    assert all(s["active_alerts"]["wrong_way"] == [] for s in states if s["frame"] < 39)
    # export CSV des événements : détails (sens observé / attendu) conservés
    out = export_events_csv(events, tmp_path / "events.csv", calibration_status="unverified")
    with open(out, encoding="utf-8-sig") as f:
        row = next(r for r in csv.DictReader(f) if r["event_type"] == WRONG_WAY)
    exported = json.loads(row["details_json"])
    assert exported["observed_direction"] == "down" and exported["expected_direction"] == "up"
    # statistiques séparées
    counts = alert_counts(events)
    assert counts["contresens_potentiels"] == 1 and counts["feux_rouges_potentiels"] == 1
    assert counts["vitesses_indicatives_non_validées"] == 1
    assert counts["excès_de_vitesse_calibration_vérifiée"] == 0
    rows = {(r["dimension"], r["key"]): r["value"] for r in summary_rows(1, [], events, 60)}
    assert rows[("alertes", "contresens_potentiels")] == 1
    assert rows[("alertes", "excès_de_vitesse_calibration_vérifiée")] == 0


def test_integration_sens_autorises_aucun_contresens(tmp_path):
    lanes = json.loads(json.dumps(LANES_VOIE2_MONTANTE))
    lanes["lanes"][1]["allowed_direction"] = "down"
    _, states, events, _ = _run(tmp_path, wrong_way=lanes)
    assert [e for e in events if e["event_type"] == WRONG_WAY] == []
    _, states, events, _ = _run(tmp_path / "off")        # règle désactivée (défaut)
    assert states[-1]["wrong_way_enabled"] is False
    assert [e for e in events if e["event_type"] == WRONG_WAY] == []


def test_integration_zone_de_voie_hors_image_refusee(tmp_path):
    from src.main import AnalysisError
    lanes = {"lanes": [{"name": "trop grande", "zone": [[0, 0], [999, 0], [999, 240], [0, 240]],
                        "allowed_direction": "up"}]}
    cfg = scene_config(tmp_path, wrong_way=lanes)
    with pytest.raises(AnalysisError, match="voie"):
        AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=FakeDetector()).run()


@pytest.mark.parametrize("speed, expected", [
    ({"calibration_status": "verified"}, SPEEDING),
    ({"calibration_status": "unverified"}, SPEEDING_INDICATIVE),
    ({"calibration_status": "unverified", "unverified_alerts": "off"}, None),
])
def test_integration_vitesse_stabilisee(tmp_path, speed, expected):
    result, states, events, analysis = _run(tmp_path, speed=speed)
    speed_events = [e for e in events if e["event_type"] in (SPEEDING, SPEEDING_INDICATIVE)]
    with open(result["tracks_csv"], encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = [r for r in reader if r["track_id"] == "2"]
    assert reader.fieldnames == TRACKS_FIELDS and TRACKS_FIELDS[-1] == "speed_smoothed_kmh"
    raw = [r["speed_kmh"] for r in rows]
    smooth = [r["speed_smoothed_kmh"] for r in rows]
    # valeurs brutes du membre 3 conservées ; médiane dès la 3e estimation disponible
    first = next(i for i, v in enumerate(raw) if v)
    assert smooth[first] == smooth[first + 1] == "" and smooth[first + 2] != ""
    assert float(smooth[-1]) == pytest.approx(18, abs=0.5)
    if expected is None:
        assert speed_events == []
        return
    (ev,) = speed_events
    assert ev["event_type"] == expected and ev["track_id"] == 2
    d = json.loads(ev["details_json"])
    assert d["smoothing_window"] == 5 and len(d["raw_speeds_window_kmh"]) == 5
    assert d["calibration_status"] == speed["calibration_status"]
    assert ev["speed_kmh"] == pytest.approx(18, abs=0.5) and ev["speed_limit_kmh"] == 10
    assert ev["snapshot_path"]
    if expected == SPEEDING:
        assert any(s["active_alerts"]["speeding"] == [2] for s in states)
    else:
        assert all(s["active_alerts"]["speeding"] == [] for s in states)
        assert any(s["active_alerts"]["speeding_indicative"] == [2] for s in states)


def test_integration_lissage_retarde_de_deux_mesures(tmp_path):
    """Fenêtre 5 : la médiane exige 3 estimations -> alerte 2 mesures plus tard qu'en brut."""
    _, _, ev5, _ = _run(tmp_path / "w5", speed={"calibration_status": "verified"})
    _, _, ev1, _ = _run(tmp_path / "w1", speed={"calibration_status": "verified", "smoothing_window": 1})
    t5 = next(e["video_time_s"] for e in ev5 if e["event_type"] == SPEEDING)
    t1 = next(e["video_time_s"] for e in ev1 if e["event_type"] == SPEEDING)
    assert t5 == pytest.approx(t1 + 0.2)
    assert json.loads(next(e for e in ev1 if e["event_type"] == SPEEDING)["details_json"])[
        "speed_basis"] == "estimation_brute"


# ====================================================================
# C. Rendu visuel (vidéo annotée et captures)
# ====================================================================
def _vehicle(tid, x1=100):
    return {"id": tid, "class": "car", "bbox": [x1, 100, x1 + 40, 140], "speed_kmh": 30.0,
            "speed_smoothed_kmh": 31.0, "ground_point": [x1 + 20, 140], "direction": "down"}


def test_annotation_contresens_rouge_et_exces_distinct():
    frame = np.zeros((240, 320, 3), np.uint8)
    det = WrongWayDetector([{"name": "v", "zone": None, "allowed_direction": "down"}])
    out = annotate(frame, [_vehicle(1, 20), _vehicle(2, 200)], VehicleTrackerCounter(line_y=200),
                   None, None, None, {"level": "fluide"}, {1, 2}, True, 0, 0.0,
                   wrong_way=det, wrong_way_ids={1}, speeding_ids={2})
    assert tuple(out[120, 20]) == (0, 0, 255)               # contresens : cadre rouge
    assert tuple(out[120, 200]) == (255, 0, 200)            # excès : magenta, distinct
    # bandeaux sous l'en-tête (dont la hauteur dépend de la largeur de l'image) :
    # rouge « contresens » puis magenta « excès »
    col = [tuple(out[y, 300]) for y in range(0, 100)]
    assert (0, 0, 255) in col and (255, 0, 200) in col
    assert col.index((0, 0, 255)) < col.index((255, 0, 200))


def test_annotation_affiche_la_vitesse_stabilisee():
    from src.main import displayed_speed
    assert displayed_speed(_vehicle(1)) == 31.0
    assert displayed_speed({"speed_kmh": 30.0}) == 30.0     # sans lissage
    assert displayed_speed({"speed_kmh": 30.0, "speed_smoothed_kmh": None}) is None


def test_capture_contresens():
    ev = ViolationEvent(WRONG_WAY, 3, "car", 10, 1.0, bbox=[100, 100, 140, 140],
                        details={"observed_direction": "up", "expected_direction": "down",
                                 "lane": "v", "ground_point": [120, 140],
                                 "observed_vector_px": [0, -30], "expected_vector": [0, 1],
                                 "displacement_px": 30, "window_frames": 5,
                                 "consecutive_observations": 5})
    img = capture_image(np.zeros((240, 320, 3), np.uint8), ev)
    assert tuple(img[120, 100]) == (0, 0, 255)
    assert EVENT_LABELS_FR[WRONG_WAY] == "Contresens (potentiel)"


# ====================================================================
# D. Explicabilité
# ====================================================================
def test_explication_contresens(tmp_path):
    result, _, events, analysis = _run(tmp_path, wrong_way=LANES_VOIE2_MONTANTE)
    ev = next(e for e in events if e["event_type"] == WRONG_WAY)
    tracks = xai.read_tracks(result["tracks_csv"])
    e = xai.explain_event(ev, analysis, tracks)
    text = e.render()
    assert "contresens" in e.title.lower()
    params = {i.label: i.value for i in e.by_kind(xai.PARAMETER)}
    assert "vers le haut" in params["Sens autorisé de la voie"]
    calc = {i.label: i.value for i in e.by_kind(xai.CALCULATED)}
    assert calc["Sens observé (point au sol)"] == "vers le bas de l'image"
    assert calc["Contrôle à partir de tracks.csv"].startswith("dx = +0 px, dy = +25 px")
    assert calc["Observations consécutives à contresens"] == "5"
    assert any(i.kind == xai.ASSUMED for i in e.items)      # sens autorisé saisi à la main
    assert "POTENTIELLE" in e.conclusion and "n'est pas en soi un contresens" in e.conclusion
    assert e.rule and e.limits and "marche arrière" in text
    img, origin = xai.render_event_image(ev, analysis, tracks, video_path=analysis["video_path"])
    assert img is not None and origin == "image brute de la vidéo"


def test_explication_vitesse_stabilisee(tmp_path):
    result, _, events, analysis = _run(tmp_path, speed={"calibration_status": "verified"})
    ev = next(e for e in events if e["event_type"] == SPEEDING)
    e = xai.explain_event(ev, analysis, xai.read_tracks(result["tracks_csv"]))
    params = {i.label: i.value for i in e.by_kind(xai.PARAMETER)}
    assert "médiane glissante des 5" in params["Stabilisation temporelle"]
    calc = {i.label: i.value for i in e.by_kind(xai.CALCULATED)}
    assert calc["Estimations brutes dans la fenêtre au déclenchement"].endswith("km/h")
    assert "STABILISÉE" in e.rule and "aberrante" in e.rule
    # calibration non validée, km/h masqués : les valeurs brutes ne sont pas affichées
    result, _, events, analysis = _run(tmp_path / "u", speed={"calibration_status": "unverified"})
    ev = next(e for e in events if e["event_type"] == SPEEDING_INDICATIVE)
    e = xai.explain_event(ev, analysis, xai.read_tracks(result["tracks_csv"]))
    calc = {i.label: i.value for i in e.by_kind(xai.CALCULATED)}
    assert "masquée" in calc["Estimations brutes dans la fenêtre au déclenchement"]
    assert "PAS une infraction" in e.conclusion


def test_assistant_contresens_faits_sans_index(tmp_path):
    from src import assistant
    _, _, events, analysis = _run(tmp_path, wrong_way=LANES_VOIE2_MONTANTE)
    assert WRONG_WAY in assistant.RULE_QUERIES
    with Database(tmp_path / "hist.db") as db:
        reply = assistant.ask("Pourquoi le véhicule ID 2 a-t-il reçu une alerte ?", db, None, None,
                              analysis["id"])
    text = reply.render()
    assert "contresens" in text.lower() and "vers le haut" in text


# ====================================================================
# Interface
# ====================================================================
def test_interface_contresens_et_exces(tmp_path):
    tk = pytest.importorskip("tkinter")
    from tests.test_interface import _collect_tk_garbage, _pump
    from src.interface import TrafficApp
    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text(json.dumps(scene_config(tmp_path, wrong_way=LANES_VOIE2_MONTANTE,
                                                speed={"calibration_status": "verified"})),
                        encoding="utf-8")
    try:
        app = TrafficApp(config_path=cfg_path, video_path=make_video(tmp_path / "scene.mp4"))
    except tk.TclError as exc:
        pytest.skip(f"Pas d'affichage disponible : {exc}")
    app.withdraw()
    app.controller.session_factory = lambda video, c: AnalysisSession(video, c, detector=FakeDetector())
    try:
        app.start_analysis()
        assert _pump(app, lambda: not app.controller.is_running() and "terminée" in app.status_var.get())
        alerts = {app.alert_tree.item(i, "values")[1]: app.alert_tree.item(i)
                  for i in app.alert_tree.get_children()}
        assert set(alerts) == {"Feu rouge", "Excès de vitesse", "Contresens"}
        ww = alerts["Contresens"]
        assert ww["values"][4] == "—" and "autorisé vers le haut" in ww["values"][5]
        assert ww["tags"] == [WRONG_WAY]
        assert "seuil 10.0 km/h" in alerts["Excès de vitesse"]["values"][5]
        # bandeaux distincts
        assert app.wrong_way_banner.winfo_manager() and "#2" in app.wrong_way_banner.cget("text")
        assert "contresens" in app.wrong_way_banner.cget("text")
        assert app.speeding_banner.winfo_manager()
        assert app.wrong_way_banner.cget("bg") != app.speeding_banner.cget("bg")
        # historique + détail
        app.analysis_tree.selection_set(app.analysis_tree.get_children()[0])
        app.refresh_events()
        rows = [app.event_tree.item(i, "values") for i in app.event_tree.get_children()]
        ww_row = next(r for r in rows if r[2] == EVENT_LABELS_FR[WRONG_WAY])
        assert "observé vers le bas" in ww_row[9]
        app.filter_type.set(EVENT_LABELS_FR[WRONG_WAY])
        app.refresh_events()
        assert len(app.event_tree.get_children()) == 1
        # statistiques séparées
        app.refresh_stats()
        stats_text = app.stats_text.get()
        assert "excès de vitesse (calibration vérifiée) 1" in stats_text
        assert "vitesses indicatives (non validées, pas des infractions) 0" in stats_text
        assert "contresens 1" in stats_text
        # nouvelle analyse : les bandeaux sont effacés
        app._hide_banners()
        assert not app.wrong_way_banner.winfo_manager()
    finally:
        app.destroy()
        _collect_tk_garbage()


def test_interface_vitesse_indicative_sans_bandeau_exces(tmp_path):
    tk = pytest.importorskip("tkinter")
    from tests.test_interface import _collect_tk_garbage, _pump
    from src.interface import TrafficApp
    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text(json.dumps(scene_config(tmp_path)), encoding="utf-8")
    try:
        app = TrafficApp(config_path=cfg_path, video_path=make_video(tmp_path / "scene.mp4"))
    except tk.TclError as exc:
        pytest.skip(f"Pas d'affichage disponible : {exc}")
    app.withdraw()
    app.controller.session_factory = lambda video, c: AnalysisSession(video, c, detector=FakeDetector())
    # politique du fichier (km/h masqués) : préférence « vitesses estimées » désactivée
    app.settings["show_estimated_speeds"] = False
    try:
        app.start_analysis()
        assert _pump(app, lambda: not app.controller.is_running() and "terminée" in app.status_var.get())
        # une vitesse indicative n'est jamais présentée comme un excès confirmé
        assert not app.speeding_banner.winfo_manager()
        assert not app.wrong_way_banner.winfo_manager()
        detail = next(app.alert_tree.item(i, "values")[5] for i in app.alert_tree.get_children()
                      if app.alert_tree.item(i, "values")[1] == "Vitesse indicative")
        assert "masqués" in detail                     # km/h masqués (calibration non validée)
    finally:
        app.destroy()
        _collect_tk_garbage()
