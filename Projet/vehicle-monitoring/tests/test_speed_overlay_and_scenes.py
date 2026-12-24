"""Régressions de la phase « vitesse par véhicule, scènes réelles, sélection
vidéo + configuration » (section 12 de RAPPORT_CORRECTIONS.md).

- statut et étiquette de vitesse par véhicule (aucune valeur inventée) ;
- bandeau « Limite DEMO » et 2e ligne d'étiquette dans la vidéo annotée ;
- ``speed.demo_limit`` : validation, recopie dans l'événement, capture et explication ;
- contresens : un saut isolé de boîte ne déclenche pas d'alerte si
  ``min_observations > window`` ;
- les configurations de ``configs/`` et le catalogue ``configs/scenes.json`` ;
- l'interface : choix d'une scène, fichiers manquants, configuration non
  prévue pour la vidéo, paramètres réellement transmis au pipeline.
Données synthétiques ou fichiers de configuration du projet : aucune vidéo
réelle n'est nécessaire.
"""
import json
import time
from pathlib import Path

import numpy as np
import pytest

from config import DEFAULT_CONFIG, PROJECT_ROOT, ConfigError, _deep_merge, load_config, validate_config
from src import explainability as xai
from src.main import annotate, capture_image, speed_label, speed_limit_text, speed_status
from src.scenes import Scene, SceneCatalogError, config_warning, load_scenes, scenes_for_video
from src.tracking_count import VehicleTrackerCounter
from src.violations import (SPEEDING, SPEEDING_INDICATIVE, SpeedSmoother, SpeedViolationRecorder,
                            ViolationEvent, WrongWayDetector)

CONFIGS = PROJECT_ROOT / "configs"
SCENE_CONFIGS = sorted(p for p in CONFIGS.glob("*.json") if p.name != "scenes.json")


# ====================================================================
# 1. Statut et étiquette de vitesse par véhicule
# ====================================================================
@pytest.mark.parametrize("kmh, verified, expected", [
    (None, False, None),            # pas de mesure : pas de statut inventé
    (95.0, False, "normale"),
    (110.0, False, "normale"),      # limite 100 + marge 10 : égalité = normale
    (110.1, False, "indicative"),   # au-dessus, calibration NON vérifiée
    (110.1, True, "depassement"),   # au-dessus, calibration vérifiée : potentiel
])
def test_statut_de_vitesse(kmh, verified, expected):
    assert speed_status(kmh, 100.0, 10.0, verified) == expected


def test_statut_sans_limite():
    assert speed_status(150.0, None, None, True) is None


def test_etiquette_vitesse_ne_fabrique_aucune_valeur():
    v = {"speed_kmh": None}
    assert speed_label(v, False, True, False) is None                       # pas de calibration
    # pas encore de mesure : « calcul en cours », jamais une valeur inventée
    assert speed_label(v, True, True, False, 100, 10) == ("calcul en cours...", "n/d")
    # le lissage n'a pas encore 3 valeurs : la valeur affichée est la valeur lissée (None)
    assert speed_label({"speed_kmh": 80.0, "speed_smoothed_kmh": None}, True, True, False,
                       100, 10) == ("calcul en cours...", "n/d")
    assert speed_label({"speed_kmh": 80.0}, True, False, False, 100, 10) == ("vitesse masquee", "n/d")
    # état fourni par SpeedDisplay : hors du quadrilatère calibré
    assert speed_label({"speed_kmh": None, "speed_display": ("hors_zone", None)}, True, True,
                       False) == ("hors zone de mesure", "n/d")


def test_etiquette_vitesse_asterisque_et_statut():
    # « ~ … est. » : estimation (calibration non vérifiée), distincte d'une mesure calibrée
    assert speed_label({"speed_kmh": 103.4}, True, True, False, 100, 10) == (
        "~103 km/h est.", "normale")
    assert speed_label({"speed_kmh": 120.0}, True, True, False, 100, 10) == (
        "~120 km/h est. > seuil", "indicative")
    assert speed_label({"speed_kmh": 120.0}, True, True, True, 100, 10) == (
        "120 km/h > seuil", "depassement")
    assert speed_label({"speed_kmh": 42.0}, True, True, True) == ("42 km/h", "normale")


def _frame():
    return np.zeros((240, 320, 3), np.uint8)


def test_annotation_limite_demo_et_seconde_ligne():
    v = {"id": 7, "class": "car", "bbox": [100, 150, 160, 200], "speed_kmh": 120.0}

    def draw(**kw):
        return annotate(_frame(), [dict(v)], VehicleTrackerCounter(line_y=235), None, None, None,
                        {"level": "fluide"}, set(), False, 0, 0.0, show_kmh=True, **kw)

    plain = draw()
    with_line = draw(speed_enabled=True)
    with_limit = draw(speed_enabled=True, speed_limit=(100.0, 10.0, False))
    with_demo = draw(speed_enabled=True, speed_limit=(100.0, 10.0, True))
    # la ligne de vitesse est AU-DESSUS de la boîte (juste sous l'étiquette #id classe) :
    # l'étiquette est plus haute avec speed_enabled, et rien n'est dessiné sous la boîte
    def drawn_rows(img):
        return int(img[90:148, 100:220].any(axis=(1, 2)).sum())
    assert drawn_rows(with_line) > drawn_rows(plain) > 0
    assert not with_line[203:225, 100:220].any()
    # bandeau du haut : limite affichée, et « DEMO » change le texte
    assert not np.array_equal(with_line[:24], with_limit[:24])
    assert not np.array_equal(with_limit[:24], with_demo[:24])


def test_annotation_seconde_ligne_reste_dans_l_image():
    v = {"id": 1, "class": "car", "bbox": [100, 200, 160, 238], "speed_kmh": None}
    out = annotate(_frame(), [v], VehicleTrackerCounter(line_y=100), None, None, None,
                   {"level": "fluide"}, set(), False, 0, 0.0, speed_enabled=True)
    assert out.shape == (240, 320, 3) and out[200:238, 100:160].any()


# ====================================================================
# 2. Limite de démonstration (speed.demo_limit)
# ====================================================================
def test_demo_limit_defaut_et_validation():
    assert DEFAULT_CONFIG["speed"]["demo_limit"] is False
    assert validate_config(_deep_merge(DEFAULT_CONFIG, {"speed": {"demo_limit": True}}))
    for bad in ("oui", 1, None):
        with pytest.raises(ConfigError, match="demo_limit"):
            validate_config(_deep_merge(DEFAULT_CONFIG, {"speed": {"demo_limit": bad}}))


def _speed_event(demo):
    smoother = SpeedSmoother(5)
    for kmh in (113.9, 110.7, 111.9, 111.9, 114.0):
        smoother.update(42, kmh)
    rec = SpeedViolationRecorder(SPEEDING_INDICATIVE, "unverified", smoother=smoother, demo_limit=demo)
    alert = {"track_id": 42, "speed_kmh": 113.9, "max_speed_kmh": 114.1, "limit_kmh": 100.0,
             "margin_kmh": 10.0, "consecutive": 5, "timestamp": 8.93}
    vehicles = {42: {"class": "car", "bbox": [684, 515, 755, 558], "speed_kmh": 114.0}}
    (event,) = rec.update([alert], vehicles, 268)
    assert rec.update([alert], vehicles, 269) == []          # une seule alerte par ID
    return event


def test_demo_limit_recopie_dans_l_evenement():
    assert _speed_event(True).details["demo_limit"] is True
    assert "demo_limit" not in _speed_event(False).details


def test_capture_affiche_limite_marge_et_demo():
    event = _speed_event(True)
    assert speed_limit_text(event) == ("Limite DEMO 100 km/h + marge 10 = seuil 110 km/h ; "
                                       "5 mesures consecutives au-dessus")
    assert speed_limit_text(_speed_event(False)).startswith("Limite 100 km/h")
    raw = np.zeros((720, 1280, 3), np.uint8)
    with_line = capture_image(raw, event, show_kmh=True, calibration_verified=False)
    assert with_line[78:96, 8:400].any()                      # ligne « limite + marge »
    other = ViolationEvent("red_light", 3, "car", 10, 1.0)
    assert speed_limit_text(other) is None


def test_explication_signale_limite_demo_et_vitesse_retenue():
    event = _speed_event(True)
    row = {"id": 1, "analysis_id": 1, "event_type": SPEEDING_INDICATIVE, "track_id": 42,
           "vehicle_class": "car", "video_time_s": 8.93, "frame_index": 268,
           "speed_kmh": 113.9, "speed_limit_kmh": 100.0,
           "details_json": json.dumps(event.details)}
    analysis = {"video_path": "a40.webm", "calibration_status": "unverified",
                "config_json": json.dumps({"speed": {"calibration_status": "unverified",
                                                     "show_unverified_kmh": True,
                                                     "min_consecutive": 5},
                                           "calibration": {"image_points": [[0, 0]]}})}
    tracks = {42: [{"frame": 268, "time_s": 8.93, "track_id": 42, "class": "car", "confidence": 0.45,
                    "bbox": [684, 515, 755, 558], "direction": None, "speed_kmh": 114.0,
                    "counted": False, "light_state": None, "calibration_status": "unverified",
                    "speed_smoothed_kmh": 111.9}]}
    exp = xai.explain_event(row, analysis, tracks)
    items = {i.label: i.value for i in exp.items}
    assert "DÉMONSTRATION" in items["Nature de la limite"]
    assert "médiane des 5 mesures consécutives" in items["Vitesse estimée au déclenchement"]
    assert items["Vitesse stabilisée à l'image de l'alerte"].startswith("111.9*")
    assert any("démonstration" in lim for lim in exp.limits)


# ====================================================================
# 3. Contresens : saut isolé de boîte (occultation, boîte qui change de véhicule)
# ====================================================================
def _jump_track(det, jump_frame=20, frames=40):
    """Véhicule qui descend (sens autorisé) à 6 px/image ; à ``jump_frame`` la
    boîte saute de 60 px vers le haut puis le véhicule continue de descendre."""
    events = []
    for f in range(frames):
        y = 50 + 6 * f - (60 if f >= jump_frame else 0)
        v = {"id": 1, "class": "car", "confidence": 0.9, "bbox": [85, y - 30, 115, y],
             "center": [100, y - 15], "ground_point": [100, y], "direction": None,
             "speed_kmh": None, "timestamp": f / 30, "frame": f}
        events += det.update([v], f)
    return events


def _ww(min_obs, window=5):
    return WrongWayDetector([{"name": "voie", "zone": None, "allowed_direction": "down"}],
                            min_displacement_px=15, min_observations=min_obs, window=window)


def test_saut_isole_declenche_si_min_obs_egal_window():
    """Un saut touche exactement ``window`` comparaisons : avec 5/5 il suffit
    (c'est la fausse alerte observée sur la vraie vidéo A40, ID 83)."""
    assert len(_jump_track(_ww(5))) == 1


@pytest.mark.parametrize("min_obs", [6, 8])
def test_saut_isole_ignore_si_min_obs_superieur_a_window(min_obs):
    assert _jump_track(_ww(min_obs)) == []


def test_vrai_contresens_detecte_avec_min_obs_superieur_a_window():
    det = _ww(8)
    events = []
    for f in range(40):
        y = 400 - 6 * f
        events += det.update([{"id": 2, "class": "car", "confidence": 0.9,
                               "bbox": [85, y - 30, 115, y], "center": [100, y - 15],
                               "ground_point": [100, y], "direction": None, "speed_kmh": None,
                               "timestamp": f / 30, "frame": f}], f)
    assert [(e.track_id, e.frame) for e in events] == [(2, 12)]   # 5 de recul + 8 observations


# ====================================================================
# 4. Configurations de scène et catalogue
# ====================================================================
# configurations des 8 nouvelles vidéos réelles (docs/NOUVELLES_VIDEOS.md)
NEW_SCENES = {"nouv_autoroute_e18_ramsum", "nouv_autoroute_e63_tampere", "nouv_feux_gaithersburg_md355",
              "nouv_intersection_montreal_pie_ix", "nouv_intersection_tioumen", "nouv_rond_point_la_crosse",
              "nouv_trafic_dense_e18_lysaker", "nouv_multi_categories_san_francisco"}


def test_configurations_de_scene_presentes():
    # 6 scènes de la section 12 + 8 nouvelles vidéos + 2 scènes réelles de recherche
    # d'infractions du 24/12/2026 (aucune supprimée) + 1 configuration de TEST du
    # comptage vélo (ligne déplacée à y=740, hors catalogue de démonstration)
    assert {p.stem for p in SCENE_CONFIGS} == {
        "autoroute_a40", "feu_gau_bischofsheim", "feu_shanghai", "parking_vitesses",
        "rue_munich_sendling", "trafic_dense_cuttack"} | NEW_SCENES | {
        "infra_contresens_jiangsu_s238", "infra_feu_chantier_ottawa",
        "test_velo_tioumen_ligne740"}


@pytest.mark.parametrize("path", SCENE_CONFIGS, ids=lambda p: p.stem)
def test_configuration_de_scene_valide_et_prudente(path):
    cfg = load_config(path)
    assert cfg["speed"]["calibration_status"] != "verified"   # aucune calibration forcée
    ww = cfg.get("wrong_way")
    if ww:
        assert ww["min_observations"] > ww["window"]          # saut isolé sans effet
    if cfg["speed"]["limit_kmh"] is not None and cfg["calibration"]:
        assert cfg["speed"]["demo_limit"] is True             # limite non vérifiée = DEMO
    if cfg["calibration"] is None:
        assert cfg["speed"]["unverified_alerts"] in ("indicative", "off")


# résolution réelle des vidéos (vérifiée avec OpenCV, voir docs/VIDEOS_TEST.md)
RESOLUTIONS = {"autoroute_a40": (1280, 720), "feu_gau_bischofsheim": (1920, 1080),
               "feu_shanghai": (1280, 720), "parking_vitesses": (768, 432),
               "rue_munich_sendling": (1920, 1080), "trafic_dense_cuttack": (1080, 606),
               # nouvelles vidéos (MP4 convertis, mesurés avec OpenCV)
               "nouv_autoroute_e18_ramsum": (1920, 1080), "nouv_autoroute_e63_tampere": (1920, 1080),
               "nouv_feux_gaithersburg_md355": (1920, 1080), "nouv_intersection_montreal_pie_ix": (1920, 1080),
               "nouv_intersection_tioumen": (1920, 1080), "nouv_rond_point_la_crosse": (1920, 1080),
               "nouv_trafic_dense_e18_lysaker": (1280, 720), "nouv_multi_categories_san_francisco": (1920, 1080),
               # recherche de vraies infractions (24/12/2026, mesurés avec OpenCV)
               "infra_contresens_jiangsu_s238": (1280, 960), "infra_feu_chantier_ottawa": (1920, 1080),
               # test du comptage vélo : même vidéo que nouv_intersection_tioumen
               "test_velo_tioumen_ligne740": (1920, 1080)}


def _points(cfg):
    pts = [(0, cfg["line_y"])]
    if cfg["calibration"]:
        pts += cfg["calibration"]["image_points"]
    light = cfg["traffic_light"]
    if light.get("roi"):
        pts += [light["roi"][:2], light["roi"][2:]]
    if cfg.get("stop_line"):
        pts += cfg["stop_line"]["points"]
    pts += cfg["congestion"].get("zone") or []
    for lane in (cfg.get("wrong_way") or {}).get("lanes") or []:
        pts += lane.get("zone") or []
    return pts


@pytest.mark.parametrize("path", SCENE_CONFIGS, ids=lambda p: p.stem)
def test_geometrie_dans_l_image_de_la_video(path):
    w, h = RESOLUTIONS[path.stem]
    for x, y in _points(load_config(path)):
        assert 0 <= x <= w and 0 <= y <= h, (path.stem, x, y)


def test_parametres_importants_des_scenes():
    a40 = load_config(CONFIGS / "autoroute_a40.json")
    assert (a40["speed"]["limit_kmh"], a40["speed"]["margin_kmh"]) == (100, 10)
    assert a40["speed"]["show_unverified_kmh"] is True and a40["speed"]["unverified_alerts"] == "indicative"
    assert {ln["name"] for ln in a40["wrong_way"]["lanes"]} == {"chaussee_gauche", "chaussee_droite"}
    gau = load_config(CONFIGS / "feu_gau_bischofsheim.json")
    assert gau["traffic_light"]["mode"] == "hsv" and gau["stop_line"] is not None
    sha = load_config(CONFIGS / "feu_shanghai.json")
    assert sha["traffic_light"]["mode"] == "hsv" and sha["stop_line"] is None
    park = load_config(CONFIGS / "parking_vitesses.json")
    demo = load_config(PROJECT_ROOT / "config.demo.json")
    assert park["calibration"] == demo["calibration"] and park["line_y"] == demo["line_y"]
    assert demo["speed"]["show_unverified_kmh"] is False      # démo initiale inchangée
    for name in ("rue_munich_sendling", "trafic_dense_cuttack", "feu_shanghai", "feu_gau_bischofsheim"):
        assert load_config(CONFIGS / f"{name}.json")["calibration"] is None   # pas de km/h inventés


def test_catalogue_des_scenes_coherent():
    scenes = load_scenes()
    assert len(scenes) == 18 and len({s.id for s in scenes}) == 18     # + 2 scènes infractions
    for s in scenes:
        assert s.config_exists, s.config                       # configs versionnées
        assert s.category, s.id                                # catégorie affichée dans l'interface
        expected_dir = ("nouvelles" if s.id in NEW_SCENES
                        else "infractions" if s.id.startswith("infra_") else "input")
        assert s.video.parent.name == expected_dir and s.video.is_relative_to(PROJECT_ROOT / "videos" / "input")
        load_config(s.config)
    assert NEW_SCENES <= {s.id for s in scenes}
    controlled = [s.id for s in scenes if s.controlled]
    assert controlled == ["autoroute_a40_inverse"]
    a40 = PROJECT_ROOT / "videos" / "input" / "autoroute_a40_dortmund.webm"
    assert config_warning(a40, PROJECT_ROOT / "config.demo.json", scenes)        # parking sur A40
    assert config_warning(a40, CONFIGS / "autoroute_a40.json", scenes) is None
    parking = PROJECT_ROOT / "videos" / "input" / "car-detection.mp4"
    assert [s.id for s in scenes_for_video(parking, scenes)] == ["parking_demo", "parking_vitesses"]
    assert config_warning(PROJECT_ROOT / "autre.mp4", CONFIGS / "autoroute_a40.json", scenes) is None


def test_catalogue_absent_ou_invalide(tmp_path):
    assert load_scenes(tmp_path / "absent.json") == []
    bad = tmp_path / "bad.json"
    bad.write_text('{"scenes": [{"id": "a"}]}', encoding="utf-8")
    with pytest.raises(SceneCatalogError):
        load_scenes(bad)
    dup = tmp_path / "dup.json"
    dup.write_text(json.dumps({"scenes": [{"id": "a", "video": "v", "config": "c"}] * 2}), encoding="utf-8")
    with pytest.raises(SceneCatalogError, match="double"):
        load_scenes(dup)


def test_scene_signale_les_fichiers_manquants(tmp_path):
    s = Scene("x", "X", tmp_path / "absente.mp4", tmp_path / "absente.json")
    assert len(s.missing()) == 2 and "[vidéo absente]" in s.label()


# ====================================================================
# 5. Interface : choix vidéo + configuration
# ====================================================================
class RecordingSession:
    """Session factice : enregistre la vidéo et la configuration reçues."""
    calls = []

    def __init__(self, video, cfg):
        self.traffic_light = None
        RecordingSession.calls.append((video, cfg))

    def run(self, on_frame=None, stop_event=None):
        for i in range(2000):
            if stop_event.is_set():
                return {"status": "stopped", "frames_processed": i, "analysis_id": None, "total": 0,
                        "output_dir": "-"}
            time.sleep(0.002)
        return {"status": "completed", "frames_processed": 2000, "analysis_id": None, "total": 0,
                "output_dir": "-"}


def _pump(app, cond, timeout=15.0):
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if cond():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def gui(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    from src import interface
    from tests.synthetic import make_video
    videos = {n: make_video(tmp_path / f"{n}.mp4", n=5) for n in ("autoroute", "rue")}
    configs = {}
    for name, line_y in (("autoroute", 111), ("rue", 222), ("parking", 120)):
        p = tmp_path / f"{name}.json"
        p.write_text(json.dumps({"line_y": line_y, "output": {"db_path": str(tmp_path / "h.db"),
                                                              "dir": str(tmp_path / "res")}}),
                     encoding="utf-8")
        configs[name] = p
    scenes = [Scene("autoroute", "Autoroute", Path(videos["autoroute"]), configs["autoroute"], "vitesses"),
              Scene("rue", "Rue", Path(videos["rue"]), configs["rue"], "comptage"),
              Scene("absente", "Absente", tmp_path / "absente.webm", configs["rue"])]
    monkeypatch.setattr(interface, "load_scenes", lambda: scenes)
    errors, questions, infos = [], [], []
    monkeypatch.setattr(interface.messagebox, "showerror", lambda *a, **k: errors.append(a))
    # une vraie boîte modale bloquerait le test (fenêtre masquée) : on l'enregistre
    monkeypatch.setattr(interface.messagebox, "showinfo", lambda *a, **k: infos.append(a))
    monkeypatch.setattr(interface.messagebox, "askyesno", lambda *a, **k: questions.append(a) or False)
    try:
        app = interface.TrafficApp(config_path=configs["parking"])
    except tk.TclError as exc:
        pytest.skip(f"Pas d'affichage disponible : {exc}")
    app.withdraw()
    RecordingSession.calls = []
    app.controller.session_factory = RecordingSession
    app._test = {"videos": videos, "configs": configs, "errors": errors, "questions": questions,
                 "infos": infos}
    yield app
    app.controller.stop()
    app.controller.join(5)
    app.update_idletasks()          # ttk::ThemeChanged en attente (voir test_interface_xai.py)
    app.destroy()
    import gc
    gc.collect()


def test_gui_liste_des_scenes_et_fichiers_webm(gui):
    from src.interface import MANUAL_SCENE, VIDEO_FILETYPES
    assert "*.webm" in VIDEO_FILETYPES[0][1]                  # vidéos Commons visibles
    values = gui.scene_combo.cget("values")
    assert values[0] == MANUAL_SCENE and "Absente  [vidéo absente]" in values


def test_gui_scene_appliquee_et_affichee_avant_lancement(gui):
    assert gui.apply_scene(0)
    assert Path(gui.video_var.get()) == Path(gui._test["videos"]["autoroute"])
    assert Path(gui.config_var.get()) == gui._test["configs"]["autoroute"]
    gui.update()
    text = gui.selection_var.get()
    assert "Vidéo : autoroute.mp4" in text and "Configuration : autoroute.json" in text
    assert "⚠" not in text and gui.scene_usage_var.get() == "vitesses"


def test_gui_scene_avec_video_manquante(gui):
    gui.apply_scene(1)
    before = (gui.video_var.get(), gui.config_var.get())
    assert gui.apply_scene(2) is False
    assert gui._test["errors"] and "vidéo absente" in gui._test["errors"][-1][1]
    assert (gui.video_var.get(), gui.config_var.get()) == before   # rien de changé


def test_gui_video_manuelle_recoit_sa_configuration_visiblement(gui):
    gui.set_video(gui._test["videos"]["rue"])
    assert Path(gui.config_var.get()) == gui._test["configs"]["rue"]
    assert "rue.json" in gui.status_var.get()                  # pas silencieux


def test_gui_configuration_non_prevue_demande_confirmation(gui):
    gui.apply_scene(0)
    gui.config_var.set(str(gui._test["configs"]["parking"]))  # parking sur l'autoroute
    gui.update()
    assert "n'est pas celle prévue" in gui.selection_var.get()
    from src.interface import MANUAL_SCENE
    assert gui.scene_var.get() == MANUAL_SCENE
    gui.start_analysis()                                      # askyesno -> Non
    assert gui._test["questions"] and not gui.controller.is_running()
    assert RecordingSession.calls == []


def test_gui_lancement_arret_puis_autre_scene_parametres_transmis(gui):
    gui.apply_scene(0)
    gui.start_analysis()
    assert gui.controller.is_running()
    video, cfg = RecordingSession.calls[-1]
    assert Path(video) == Path(gui._test["videos"]["autoroute"]) and cfg["line_y"] == 111
    gui.stop_analysis()
    assert _pump(gui, lambda: not gui.controller.is_running() and gui.start_btn.instate(["!disabled"]))
    gui.apply_scene(1)
    gui.start_analysis()
    video, cfg = RecordingSession.calls[-1]
    assert Path(video) == Path(gui._test["videos"]["rue"]) and cfg["line_y"] == 222
    gui.stop_analysis()
    assert _pump(gui, lambda: not gui.controller.is_running())
    assert len(RecordingSession.calls) == 2 and gui._test["questions"] == []


def test_gui_fin_d_analyse_sans_boite_modale(gui):
    """Régression : à la fin d'une analyse, le rafraîchissement automatique des
    statistiques ouvrait « Aucune analyse enregistrée » (boîte MODALE) quand la
    base de la configuration courante ne contenait aucune analyse : la fin
    d'analyse restait bloquée (46 s à 10 min mesurées, fenêtre de test masquée)."""
    gui.apply_scene(0)
    gui.start_analysis()
    gui.stop_analysis()
    assert _pump(gui, lambda: not gui.controller.is_running() and gui.start_btn.instate(["!disabled"]))
    for _ in range(5):
        gui.update()
    assert gui._test["infos"] == []                          # aucune boîte bloquante
    assert "arrêtée" in gui.status_var.get()
    gui._finish({"analysis_id": None, "status": "completed", "frames_processed": 1, "total": 0,
                 "output_dir": "-"})
    assert gui._test["infos"] == []
    gui.refresh_stats(interactive=False)                     # automatique : texte seulement
    assert gui._test["infos"] == [] and "Aucune analyse" in gui.stats_text.get()
    gui.refresh_stats()                                      # bouton « Afficher » : information
    assert gui._test["infos"] == [("Statistiques", "Aucune analyse enregistrée.")]


# ====================================================================
# 6. Contresens : double détection du même véhicule (A40 inversée, IDs 5/19 et 78/94)
# ====================================================================
def _against(tid, f, x, y, w=300, h=200):
    return {"id": tid, "class": "truck", "confidence": 0.4, "bbox": [x - w / 2, y - h, x + w / 2, y],
            "center": [x, y - h / 2], "ground_point": [x, y], "direction": None,
            "speed_kmh": None, "timestamp": f / 30, "frame": f}


def _feed_pair(det, offset_px, start_second=6):
    """ID 5 remonte (sens interdit) ; ID 19 = même boîte décalée de ``offset_px``,
    apparue ``start_second`` images plus tard (comme sur la vraie vidéo)."""
    events = []
    for f in range(40):
        y = 600 - 6 * f
        vehicles = [_against(5, f, 200, y)]
        if f >= start_second:
            vehicles.append(_against(19, f, 200 + offset_px, y))
        events += det.update(vehicles, f)
    return events


def test_double_detection_une_seule_alerte():
    det = WrongWayDetector([{"name": "v", "zone": None, "allowed_direction": "down"}],
                           min_displacement_px=15, min_observations=8, window=5)
    events = _feed_pair(det, offset_px=3)                     # IoU ~ 0,98
    assert [e.track_id for e in events] == [5]
    assert det.duplicates == {19: 5}


def test_double_detection_controle_desactivable():
    det = WrongWayDetector([{"name": "v", "zone": None, "allowed_direction": "down"}],
                           min_displacement_px=15, min_observations=8, window=5, duplicate_iou=None)
    assert sorted(e.track_id for e in _feed_pair(det, offset_px=3)) == [5, 19]


def test_deux_vehicules_proches_gardent_deux_alertes():
    """Deux voitures l'une derrière l'autre (boîtes qui se chevauchent peu,
    cas des IDs 163/164 vérifié sur l'image) : deux alertes."""
    det = WrongWayDetector([{"name": "v", "zone": None, "allowed_direction": "down"}],
                           min_displacement_px=15, min_observations=8, window=5)
    assert sorted(e.track_id for e in _feed_pair(det, offset_px=150)) == [5, 19]
    assert det.duplicates == {}


def test_config_duplicate_iou():
    lanes = [{"allowed_direction": "up"}]
    cfg = validate_config(_deep_merge(DEFAULT_CONFIG, {"wrong_way": {"lanes": lanes}}))
    assert cfg["wrong_way"]["duplicate_iou"] == 0.8
    assert validate_config(_deep_merge(DEFAULT_CONFIG, {"wrong_way": {"lanes": lanes,
                                                                       "duplicate_iou": None}}))
    for bad in (0, 1.5, "oui", True):
        with pytest.raises(ConfigError, match="duplicate_iou"):
            validate_config(_deep_merge(DEFAULT_CONFIG, {"wrong_way": {"lanes": lanes,
                                                                        "duplicate_iou": bad}}))
    with pytest.raises(ValueError):
        WrongWayDetector(lanes, duplicate_iou=0)
