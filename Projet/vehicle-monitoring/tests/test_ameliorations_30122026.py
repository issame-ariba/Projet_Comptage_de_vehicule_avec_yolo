"""Améliorations du 30/12/2026 (membre 4) : alertes par type expliquées dans le
tableau de bord, fiche du véhicule d'une alerte, préchauffage de la détection,
mise en forme des réponses de l'assistant."""
import json

import pytest

from src import statistics as stats


# ---------------------------------------------------------------- règles actives par scène
def test_alertes_impossibles_sans_ligne_d_arret_ni_calibration():
    cfg = {"stop_line": None, "traffic_light": {"mode": "hsv"}, "calibration": None,
           "wrong_way": None, "congestion": {"low_threshold": 4}}
    av = stats.alert_availability(cfg)
    assert set(av) == set(stats.ALERT_TYPES_ORDER)
    assert "ligne d'arrêt" in av["red_light"]
    assert "sens" in av["wrong_way"]
    assert "non calibrée" in av["speeding"] and "non calibrée" in av["speeding_indicative"]
    assert av["congestion"] is None


def test_alertes_actives_scene_complete():
    cfg = {"stop_line": {"points": [[0, 1], [5, 1]]}, "traffic_light": {"mode": "schedule"},
           "calibration": {"points": []}, "speed": {"calibration_status": "unverified"},
           "wrong_way": {"lanes": [{"name": "v"}]}, "congestion": {}}
    av = stats.alert_availability(cfg)
    assert av["red_light"] is None and av["wrong_way"] is None and av["speeding_indicative"] is None
    assert "non vérifiée" in av["speeding"]
    assert "désactivée" in av["congestion"]                    # dict vide = pas de surveillance
    cfg["speed"] = {"calibration_status": "verified"}
    cfg["traffic_light"] = {"mode": "off"}
    av = stats.alert_availability(cfg)
    assert av["speeding"] is None and "vérifiée" in av["speeding_indicative"]
    assert "aucun feu" in av["red_light"]


def test_configuration_inconnue_ne_pretend_rien():
    assert stats.alert_availability(None) == {k: None for k in stats.ALERT_TYPES_ORDER}


# ---------------------------------------------------------------- fiche du véhicule
RED = {"analysis_id": 6, "event_type": "red_light", "track_id": 17, "vehicle_class": "car",
       "video_time_s": 26.4, "frame_index": 330, "speed_kmh": 15.9, "light_state": "red",
       "details_json": json.dumps({"light_source": "simulé", "red_duration_s": 3.4,
                                   "confirmed_frame": 332, "direction": "down"}),
       "review_status": "à vérifier", "snapshot_path": "results/analysis_0006/captures/x.jpg"}


def test_fiche_vehicule_feu_rouge():
    from src.interface import SPEED_MODE_MASKED, SPEED_MODE_UNVERIFIED, event_vehicle_card
    card = event_vehicle_card(RED, SPEED_MODE_UNVERIFIED, nature="simulation")
    for expected in ("FEU ROUGE", "ID 17", "catégorie car", "image 330", "confirmé image 332",
                     "vers le bas", "15.9*", "depuis 3.4 s", "SIMULÉ", "à vérifier",
                     "nature : simulation", "captures/x.jpg"):
        assert expected in card, expected
    masked = event_vehicle_card(RED, SPEED_MODE_MASKED)
    assert "15.9" not in masked and "masquée" in masked           # km/h non validés masqués


def test_fiche_vehicule_contresens_sans_feu():
    from src.interface import event_vehicle_card
    ww = {"analysis_id": 1, "event_type": "wrong_way", "track_id": 4, "vehicle_class": "truck",
          "video_time_s": 3.0, "frame_index": None, "speed_kmh": None, "light_state": None,
          "details_json": json.dumps({"observed_direction": "right", "expected_direction": "left",
                                      "lane": "voie 1"}), "review_status": "à vérifier"}
    card = event_vehicle_card(ww)
    assert "ID 4" in card and "vers la droite" in card and "Détail" in card
    assert "Feu" not in card and "Vitesse" not in card and "Capture" not in card


# ---------------------------------------------------------------- préchauffage
def test_prechauffage_modele_absent_sans_erreur(tmp_path):
    from src.main import DetectionWarmup
    w = DetectionWarmup()
    assert w.wait(0) is True                                       # rien en cours
    assert w.start(tmp_path / "absent.pt") is False
    assert w.done.is_set() and "absent" in w.error and w.thread is None
    assert w.start(tmp_path / "absent.pt") is False                # une seule tentative


def test_prechauffage_echec_ne_bloque_pas(tmp_path, monkeypatch):
    """Modèle illisible : le préchauffage se termine avec une erreur notée, sans exception,
    et le ramasse-miettes est réactivé."""
    import gc

    from src.main import DetectionWarmup
    bad = tmp_path / "faux.pt"
    bad.write_bytes(b"pas un modele")
    w = DetectionWarmup()
    assert w.start(bad) is True
    assert w.wait(120) is True
    assert w.error and w.seconds is not None
    assert gc.isenabled()


def test_analyse_attend_la_fin_du_prechauffage(monkeypatch):
    from src import main
    calls = []
    monkeypatch.setattr(main.WARMUP, "wait", lambda timeout=None: calls.append(timeout) or True)
    session = main.AnalysisSession.__new__(main.AnalysisSession)
    session.detector = None
    session.cfg = {"model_path": "models/inexistant_pour_le_test.pt"}
    with pytest.raises(main.AnalysisError):
        session._build_detector()                                  # modèle absent : refus avant
    assert calls == []
    session.cfg = {"model_path": "models/best.pt"}
    if not main.resolve_path("models/best.pt").exists():
        pytest.skip("models/best.pt absent")
    monkeypatch.setattr("src.detection.VehicleDetector", lambda path: ("détecteur", path))
    assert session._build_detector()[0] == "détecteur"
    assert calls == [main.WARMUP_TIMEOUT_S]


def test_modele_du_prechauffage_suit_les_parametres(tmp_path, monkeypatch):
    from src import app_settings, main
    cfg = tmp_path / "c.json"
    cfg.write_text(json.dumps({"line_y": 10, "model_path": "models/best.pt"}), encoding="utf-8")
    assert main.warmup_model_path(cfg) == "models/best.pt"
    app_settings.save({**app_settings.load(), "detection_model": "models/best.pt"})
    assert main.warmup_model_path(cfg) == "models/best.pt"
    assert main.warmup_model_path(tmp_path / "absent.json") == "models/best.pt"


# ---------------------------------------------------------------- assistant
def test_mise_en_forme_des_reponses(tmp_path):
    tk = pytest.importorskip("tkinter")
    from src import interface_xai, ui_theme
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"Pas d'affichage : {exc}")
    root.withdraw()
    try:
        fonts = ui_theme.Fonts(root)
        text = tk.Text(root)
        interface_xai._configure_chat_tags(text, fonts)
        reply = ("1. FAITS — données\n\nAnalyse n° 6\n=====\n\nInformations observées :\n"
                 "  • Statut : terminée  [historique SQLite]\n  - limite connue\n"
                 "Données utilisées : base\n\n2. RÈGLES — doc\n**gras** et `code`")
        interface_xai._insert_reply(text, reply)
        content = text.get("1.0", "end")
        assert "=====" not in content and "**" not in content and "`" not in content
        assert "Statut : terminée" in content and "[historique SQLite]" in content
        def tags_at(s):
            return text.tag_names(text.search(s, "1.0"))
        assert "section" in tags_at("1. FAITS") and "section" in tags_at("2. RÈGLES")
        assert "title" in tags_at("Analyse n° 6")
        assert "sub" in tags_at("Informations observées")
        assert "source" in tags_at("[historique")
        assert "limit" in tags_at("- limite")
    finally:
        root.destroy()
