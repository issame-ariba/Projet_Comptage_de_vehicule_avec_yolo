"""Vitesse dans la fenêtre de supervision (24/12/2026) : statut par véhicule
(calibrée / estimée / dernière mesure / indisponible + raison), même valeur que
l'étiquette de la vidéo, limite affichée avec sa source.

Données SYNTHÉTIQUES (tests/synthetic.py) sauf la vérification des
configurations livrées."""
import json

import pytest

from config import PROJECT_ROOT, ConfigError, load_config
from src.interface import (SPEED_MODE_MASKED, SPEED_MODE_UNVERIFIED, SPEED_MODE_VERIFIED,
                           speed_limit_text, vehicle_speed_status)
from src.main import AnalysisSession, speed_limit_info
from tests.synthetic import FakeDetector, make_video, scene_config


@pytest.mark.parametrize("state, verified, mode, expected", [
    ("mesure", False, SPEED_MODE_UNVERIFIED, "estimée"),
    ("mesure", True, SPEED_MODE_VERIFIED, "calibrée"),
    ("derniere", False, SPEED_MODE_UNVERIFIED, "dernière mesure (estimée, hors zone)"),
    ("derniere", True, SPEED_MODE_VERIFIED, "dernière mesure (calibrée, hors zone)"),
    ("mesure", False, SPEED_MODE_MASKED, "masquée (estimation non validée)"),
])
def test_statut_vitesse_mesuree(state, verified, mode, expected):
    assert vehicle_speed_status({"speed_state": state}, True, verified, mode) == expected


@pytest.mark.parametrize("state, reason", [
    ("calcul", "0,5 s"), ("hors_zone", "hors de la zone"), ("instable", "250 km/h"),
    (None, "indisponible"),
])
def test_statut_vitesse_indisponible_avec_raison(state, reason):
    text = vehicle_speed_status({"speed_state": state}, True, False, SPEED_MODE_UNVERIFIED)
    assert text.startswith("indisponible") and reason in text


def test_sans_calibration_jamais_de_km_h():
    text = vehicle_speed_status({"speed_state": "mesure"}, False, False, SPEED_MODE_UNVERIFIED)
    assert text.startswith("indisponible") and "non calibrée" in text


def test_ligne_limite_source_et_nature():
    assert speed_limit_text(None) == ""
    est = speed_limit_text({"limit_kmh": 100, "margin_kmh": 10, "demo": True,
                            "source": "panneau visible", "calibration_verified": False})
    assert "100 km/h" in est and "DÉMONSTRATION" in est and "panneau visible" in est
    assert "ESTIMÉ" in est and "VÉRIFIÉ" not in est
    ver = speed_limit_text({"limit_kmh": 50, "margin_kmh": 0, "demo": False, "source": None,
                            "calibration_verified": True})
    assert "VÉRIFIÉ" in ver and "non renseignée" in ver and "DÉMONSTRATION" not in ver
    sans = speed_limit_text({"limit_kmh": 50, "margin_kmh": 5, "demo": False, "source": None,
                             "calibrated": False, "calibration_verified": False})
    assert "non calibrée" in sans and "ESTIMÉ" not in sans and "VÉRIFIÉ" not in sans


def test_limite_verifiee_seulement_avec_calibration_verifiee_et_presente(tmp_path):
    cfg = scene_config(tmp_path, speed={"calibration_status": "verified"})
    assert speed_limit_info(cfg)["calibration_verified"] is True
    cfg["calibration"] = None
    assert speed_limit_info(cfg)["calibration_verified"] is False
    assert speed_limit_info(cfg)["calibrated"] is False
    cfg["speed"]["limit_kmh"] = None
    assert speed_limit_info(cfg) is None


def test_limit_source_validee(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"speed": {"limit_source": "panneau 60"}}), encoding="utf-8")
    assert load_config(p)["speed"]["limit_source"] == "panneau 60"
    for bad in ("", "   ", 12):
        p.write_text(json.dumps({"speed": {"limit_source": bad}}), encoding="utf-8")
        with pytest.raises(ConfigError):
            load_config(p)


def test_configurations_livrees_limite_avec_source():
    """Toute scène livrée qui affiche une limite DEMO en donne la source."""
    for name in ("config.demo.json", "configs/autoroute_a40.json",
                 "configs/nouv_autoroute_e18_ramsum.json", "configs/parking_vitesses.json"):
        sp = load_config(PROJECT_ROOT / name)["speed"]
        assert sp["demo_limit"] is True and sp["limit_source"], name


def test_valeur_du_tableau_egale_a_l_etiquette_video(tmp_path):
    """La colonne « Vitesse affichée » reçoit la valeur de SpeedDisplay (lissée,
    tenue 0,5 s, dernière mesure), pas la vitesse brute de l'image."""
    cfg = scene_config(tmp_path, output={"save_video": False})
    seen = []

    def on_frame(_img, state):
        assert state["speed_limit"]["limit_kmh"] == cfg["speed"]["limit_kmh"]
        seen.extend(state["vehicles"])

    AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=FakeDetector()).run(on_frame=on_frame)
    shown = [v for v in seen if v["displayed_speed_kmh"] is not None]
    assert shown, "aucune vitesse affichée sur la scène synthétique"
    assert all(v["speed_state"] in ("mesure", "derniere") for v in shown)
    assert all(v["speed_state"] not in ("mesure", "derniere") for v in seen
               if v["displayed_speed_kmh"] is None)


def test_tableau_et_etiquette_video_meme_source(monkeypatch, tmp_path):
    """La valeur du tableau et celle de l'étiquette vidéo viennent du même
    ``SpeedDisplay.update`` : on remplace sa sortie par une valeur repère et on
    vérifie qu'elle arrive telle quelle dans le tableau (et non la brute)."""
    from src import main
    monkeypatch.setattr(main.SpeedDisplay, "update",
                        lambda self, tid, kmh, gp, t: (main.SPEED_STATE_LAST, 42.0))
    cfg = scene_config(tmp_path, output={"save_video": False})
    seen = []
    AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=FakeDetector()).run(
        on_frame=lambda _i, s: seen.extend(s["vehicles"]))
    assert seen and all(v["displayed_speed_kmh"] == 42.0 and v["speed_state"] == "derniere"
                        for v in seen)


def test_max_mediane_historique_egales_aux_vitesses_brutes_de_tracks_csv(tmp_path):
    """Max / Médiane / Mesures du tableau, de l'historique et de l'export CSV
    véhicules agrègent les vitesses BRUTES (colonne speed_kmh de tracks.csv),
    pas la valeur lissée affichée : vérifié sur une analyse complète."""
    import csv
    import statistics
    from collections import defaultdict
    from src.database import Database
    cfg = scene_config(tmp_path, output={"save_video": False})
    r = AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=FakeDetector(),
                        db_path=tmp_path / "hist.db").run()
    raw = defaultdict(list)
    with open(r["tracks_csv"], encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row["speed_kmh"]:
                raw[int(row["track_id"])].append(float(row["speed_kmh"]))
    db = Database(tmp_path / "hist.db")
    try:
        rows = [v for v in db.list_vehicles(r["analysis_id"]) if v["max_speed_kmh"] is not None]
    finally:
        db.close()
    assert rows, "aucune vitesse enregistrée sur la scène synthétique"
    for v in rows:
        s = raw[v["track_id"]]
        assert v["n_speed_samples"] == len(s)
        assert v["max_speed_kmh"] == pytest.approx(max(s), abs=0.051)
        assert v["median_speed_kmh"] == pytest.approx(statistics.median(s), abs=0.051)


def test_entetes_du_tableau_distinguent_lissee_et_brute(tmp_path):
    """Fenêtre réelle (masquée) : l'opérateur doit voir que « Vitesse affichée »
    (lissée, = étiquette vidéo) et Max / Médiane (brutes, = historique et
    export) ne sont pas la même grandeur."""
    tk = pytest.importorskip("tkinter")
    from src.interface import TrafficApp
    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text(json.dumps(scene_config(tmp_path)), encoding="utf-8")
    try:
        app = TrafficApp(config_path=cfg_path, video_path=make_video(tmp_path / "scene.mp4"))
    except tk.TclError as exc:
        pytest.skip(f"Pas d'affichage disponible : {exc}")
    try:
        app.withdraw()
        heads = [app.vehicle_tree.heading(c, "text") for c in app.vehicle_tree["columns"]]
        assert heads[4:8] == ["Vitesse affichée (lissée)", "Max (brute)", "Médiane (brute)",
                              "Statut vitesse"]
    finally:
        app.destroy()
