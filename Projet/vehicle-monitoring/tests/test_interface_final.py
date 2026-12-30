"""Version finale de l'interface (membre 4) : navigation, pause/reprise,
relecture vidéo, nature des événements, préférences, scènes locales,
paramètres validés, rapport PDF, diagnostic de qualité."""
import json
import time

import pytest

from src import app_settings, scenes
from src.interface import (NATURE_CALIBRATED, NATURE_CONTROLLED, NATURE_DETECTION, NATURE_ESTIMATE,
                           NATURE_SIMULATION, AnalysisController, analysis_quality, event_nature)
from src.main import AnalysisSession
from src.ui_settings import apply_form, format_points, parse_points, slugify
from tests.synthetic import FakeDetector, make_video, scene_config
from tests.test_interface import SlowSession, _collect_tk_garbage, _pump, _wait


# ====================================================================
# Fonctions sans affichage
# ====================================================================
def test_nature_des_evenements_jamais_surestimee():
    verified = {"calibration_status": "verified", "light_mode": "hsv", "video_path": "a.mp4"}
    unverified = {"calibration_status": "unverified", "light_mode": "schedule", "video_path": "b.mp4"}
    assert event_nature({"event_type": "speeding"}, verified) == NATURE_CALIBRATED
    # ancien « excès » enregistré avec une calibration non vérifiée : estimation
    assert event_nature({"event_type": "speeding"}, unverified) == NATURE_ESTIMATE
    assert event_nature({"event_type": "speeding_indicative"}, verified) == NATURE_ESTIMATE
    assert event_nature({"event_type": "red_light"}, unverified) == NATURE_SIMULATION
    assert event_nature({"event_type": "red_light"}, verified) == NATURE_DETECTION
    assert event_nature({"event_type": "wrong_way"}, verified, ["a.mp4"]) == NATURE_CONTROLLED
    assert event_nature({"event_type": "congestion"}, None) == NATURE_DETECTION


def test_qualite_lue_depuis_quality_json(tmp_path):
    out = tmp_path / "analysis_0001"
    out.mkdir()
    (out / "quality.json").write_text(json.dumps({"duplicate_pairs": [{"ids": [1, 2]}]}),
                                      encoding="utf-8")
    assert analysis_quality({"tracks_csv": str(out / "tracks.csv")})["duplicate_pairs"]
    assert analysis_quality({"tracks_csv": str(tmp_path / "x" / "tracks.csv")}) == {}
    assert analysis_quality({}) == {}


def test_preferences_persistees_et_vitesses_estimees():
    # défaut affiché depuis le 30/12/2026 (masqué du 26 au 29/12) : km/h estimés marqués « * »
    assert app_settings.load()["show_estimated_speeds"] is True
    app_settings.save({"show_estimated_speeds": False, "layers": {"zones": False}, "x": 1})
    loaded = app_settings.load()
    assert loaded["show_estimated_speeds"] is False and loaded["layers"]["zones"] is False
    assert "x" not in loaded and loaded["layers"]["boxes"] is True
    cfg = {"calibration": {"image_points": []}, "speed": {"calibration_status": "unverified",
                                                          "show_unverified_kmh": False}}
    shown = app_settings.session_config(cfg, {"show_estimated_speeds": True})
    assert shown["speed"]["show_unverified_kmh"] is True
    assert cfg["speed"]["show_unverified_kmh"] is False                    # copie
    assert app_settings.session_config(cfg, {"show_estimated_speeds": False}) == cfg
    no_calib = {"calibration": None, "speed": {"calibration_status": "unverified"}}
    assert "show_unverified_kmh" not in app_settings.session_config(no_calib, {"show_estimated_speeds": True})["speed"]


def test_preferences_illisibles_valeurs_par_defaut():
    app_settings.SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    app_settings.SETTINGS_PATH.write_text("{pas du json", encoding="utf-8")
    assert app_settings.load() == app_settings.DEFAULTS


def test_scene_locale_enregistree_et_listee(tmp_path):
    video, cfg = tmp_path / "v.mp4", tmp_path / "c.json"
    video.write_bytes(b"x")
    cfg.write_text("{}", encoding="utf-8")
    scene = scenes.register_local_scene("local_test", "Test", video, cfg, "usage")
    assert scene.id == "local_test" and scene.video_exists
    assert "local_test" in [s.id for s in scenes.load_scenes()]
    scenes.register_local_scene("local_test", "Test 2", video, cfg)        # remplacement
    assert [s.title for s in scenes.load_scenes() if s.id == "local_test"] == ["Test 2"]


def test_formulaire_parametres_valide_et_refuse():
    form = {"limit_kmh": "50", "margin_kmh": "5", "min_consecutive": "3", "smoothing_window": "5",
            "line_y": "120", "width_m": "3.5", "length_m": "20",
            "points": "10,10; 100,10; 120,200; 0,200", "calibration_status": "unverified",
            "demo_limit": False, "show_unverified_kmh": True}
    raw, full = apply_form({"line_y": 1}, form)
    assert raw["calibration"]["image_points"][2] == [120.0, 200.0]
    assert full["speed"]["limit_kmh"] == 50 and full["line_y"] == 120
    with pytest.raises(Exception, match="4 points"):
        apply_form({}, {**form, "points": "1,1; 2,2"})
    with pytest.raises(Exception, match="nombre attendu"):
        apply_form({}, {**form, "margin_kmh": "abc"})
    raw, full = apply_form({}, {**form, "points": "", "limit_kmh": ""})
    assert full["calibration"] is None and full["speed"]["limit_kmh"] is None
    assert parse_points(format_points([[1, 2], [3, 4], [5, 6], [7, 8]])) == [[1, 2], [3, 4], [5, 6], [7, 8]]
    assert slugify("Rue d'Été n°2") == "rue_d_ete_n2"


def test_controleur_pause_et_reprise():
    c = AnalysisController(session_factory=SlowSession)
    c.start("v.mp4", {})
    assert _wait(lambda: c.take_latest() is not None)
    c.pause()
    assert c.paused
    time.sleep(0.15)
    c.take_latest()
    time.sleep(0.2)
    assert c.take_latest() is None                 # plus aucune image en pause
    c.resume()
    assert _wait(lambda: c.take_latest() is not None)
    c.pause()
    c.stop()                                       # l'arrêt reste immédiat en pause
    c.join(5)
    assert not c.is_running()


def test_rapport_pdf(tmp_path):
    from src import statistics as stats
    analysis = {"id": 3, "video_path": "v.mp4"}
    vehicles = [{"vehicle_class": "car", "counted": 1, "first_time_s": 1.0, "median_speed_kmh": 40.0,
                 "direction": "down"}]
    events = [{"id": 1, "event_type": "speeding_indicative", "video_time_s": 2.0, "track_id": 4,
               "vehicle_class": "car", "speed_kmh": 55.0, "review_status": "à vérifier"}]
    path = stats.export_report_pdf(tmp_path / "r.pdf", analysis, vehicles, events, 60, "unverified",
                                   natures={1: "Estimation"}, report_text="Analyse n°3")
    data = path.read_bytes()
    assert data.startswith(b"%PDF") and data.count(b"/Type /Page") >= 3   # 2 pages + arbre


def test_lecteur_video(tmp_path):
    tk = pytest.importorskip("tkinter")
    from src.ui_player import VideoPlayer
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"Pas d'affichage disponible : {exc}")
    root.withdraw()
    shown, updates = [], []
    player = VideoPlayer(root, shown.append, lambda *a: updates.append(a))
    try:
        assert not player.open(tmp_path / "absente.mp4")
        assert player.open(make_video(tmp_path / "v.mp4", n=20), start_s=0.2, autoplay=False)
        assert shown and player.index == int(round(0.2 * player.fps)) + 1
        player.play()
        assert _pump(root, lambda: not player.playing, 10)        # lecture jusqu'à la fin
        assert player.index >= 19
        player.stop()
        assert player.index == 1 and not player.playing
    finally:
        player.close()
        root.destroy()
        _collect_tk_garbage()


# ====================================================================
# Application complète (fenêtre masquée)
# ====================================================================
@pytest.fixture
def app(tmp_path):
    tk = pytest.importorskip("tkinter")
    from src.interface import TrafficApp
    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text(json.dumps(scene_config(tmp_path)), encoding="utf-8")
    try:
        application = TrafficApp(config_path=cfg_path, video_path=make_video(tmp_path / "scene.mp4"))
    except tk.TclError as exc:
        pytest.skip(f"Pas d'affichage disponible : {exc}")
    application.withdraw()
    application.controller.session_factory = (
        lambda video, c: AnalysisSession(video, c, detector=FakeDetector()))
    yield application
    application.controller.stop()
    application.controller.join(5)
    application.update_idletasks()
    application.destroy()
    _collect_tk_garbage()


def _done(app):
    return not app.controller.is_running() and "terminée" in app.status_var.get()


def test_navigation_laterale(app):
    for key, frame in app.pages.items():
        app.show_page(key)
        assert app.notebook.select() == str(frame) and app._current_page() == key
    app.notebook.select(app.explain_tab.frame)                # sélection directe : menu suivi
    app.update()
    assert app._current_page() == "explain"


def test_vitesses_masquees_si_option_decochee(app):
    """Option « Afficher les vitesses estimées » décochée (défaut du 26 au 29/12/2026) :
    tant que la calibration n'est pas validée, les km/h sont masqués."""
    app.settings_page.show_est.set(False)
    app.settings_page.save_display()
    app.start_analysis()
    assert _pump(app, lambda: _done(app))
    speeds = [v for i in app.vehicle_tree.get_children()
              for v in app.vehicle_tree.item(i, "values")[4:7] if v != "—"]
    assert speeds and all(v == "masquée" for v in speeds)
    assert "non validée" in app.speed_note.get() and "masquées" in app.speed_note.get()


def test_vitesses_estimees_affichees_par_defaut(app):
    """Défaut depuis le 30/12/2026 : estimations affichées, toujours marquées « * »,
    jamais présentées comme calibrées."""
    assert app.settings_page.show_est.get() is True
    app.start_analysis()
    assert _pump(app, lambda: _done(app))
    speeds = [v for i in app.vehicle_tree.get_children()
              for v in app.vehicle_tree.item(i, "values")[4:7] if v != "—"]
    assert speeds and all(v.endswith("*") for v in speeds)
    assert "NON vérifiée" in app.speed_note.get()


def test_pause_reprise_et_qualite_dans_l_historique(app):
    app.start_analysis()
    assert _pump(app, lambda: app.kpi_total.get() != "—")
    app.toggle_pause()
    assert app.controller.paused and "pause" in app.status_var.get()
    app.toggle_pause()
    assert not app.controller.paused
    assert _pump(app, lambda: _done(app))
    assert app.pause_btn.instate(["disabled"]) and app.replay_btn.instate(["!disabled"])
    first = app.analysis_tree.get_children()[0]
    app.analysis_tree.selection_set(first)
    app.update()
    details = app.history_details.get("1.0", "end")
    assert "Qualité : 0 paire(s)" in details and "Comptés : 2" in details
    assert app.analysis_tree.item(first, "values")[9] == "0 paire(s)"
    app.show_page("dashboard")
    assert app.dash_quality[0].get() == "0"


def test_relecture_et_sequence_d_evenement(app):
    app.start_analysis()
    assert _pump(app, lambda: _done(app))
    assert app.replay_analysis()
    assert app._mode == "replay" and app.player.is_open and app.stop_btn.instate(["!disabled"])
    app.toggle_pause()
    assert not app.player.playing
    app.stop_current()
    assert app._mode == "idle" and not app.player.is_open
    app.analysis_tree.selection_set(app.analysis_tree.get_children()[0])
    app.refresh_events()
    app.event_tree.selection_set(app.event_tree.get_children()[0])
    app.play_event_sequence()
    assert app._mode == "replay" and app._current_page() == "supervision"
    app.stop_current()


def test_page_evenements_nature_et_filtre(app):
    app.start_analysis()
    assert _pump(app, lambda: _done(app))
    app.refresh_events()
    natures = {app.event_tree.item(i, "values")[10] for i in app.event_tree.get_children()}
    # scène synthétique : feu lu en HSV (détection) et calibration non vérifiée
    assert natures == {NATURE_DETECTION, NATURE_ESTIMATE}
    app.filter_nature.set(NATURE_ESTIMATE)
    app.refresh_events()
    rows = [app.event_tree.item(i, "values") for i in app.event_tree.get_children()]
    assert rows and all(r[10] == NATURE_ESTIMATE for r in rows)
    # le filtre « Analyse » de la page suit l'historique
    app.event_analysis.current(1)
    app._event_analysis_changed()
    assert app._selected_analysis() == 1


def test_calques_transmis_a_la_session(app):
    app.layer_vars["labels"].set(False)
    app._layers_changed()
    assert app_settings.load()["layers"]["labels"] is False
    app.start_analysis()
    assert app.controller.session.display_layers["labels"] is False
    assert _pump(app, lambda: _done(app))


def test_parametres_enregistrent_une_scene_locale(app):
    page = app.settings_page
    page.load_current()
    page.points_var.set("0,0; 320,0; 320,240; 0,240")
    page.vars["width_m"].set("10")
    page.vars["length_m"].set("8")
    page.vars["limit_kmh"].set("abc")
    assert page.save_scene() is None and "refusée" in page.message.get()
    page.vars["limit_kmh"].set("30")
    page.name_var.set("Scène de test")
    path = page.save_scene()
    assert path is not None and path.parent == scenes.LOCAL_DIR
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["speed"]["limit_kmh"] == 30 and saved["calibration"]["width_m"] == 10
    assert app.scene_var.get().startswith("Scène de test")
    assert path.name in app.config_var.get()


def test_tableau_de_bord_kpis(app):
    app.start_analysis()
    assert _pump(app, lambda: _done(app))
    app.show_page("dashboard")
    assert app.dash_counted[0].get() == "2"
    assert app.dash_alerts[0].get() != "—"
    assert app.dash_speed_mean[0].get().startswith("~")           # estimation (non validée)
    assert len(app.recent_tree.get_children()) == 1


def test_note_des_classes_du_modele_visible_dans_l_onglet_categories(app):
    """Constaté au parcours réel du 24/12/2026 : la note « Classes du modèle de
    l'équipe… » était coupée sous le tableau des catégories. Elle doit rester
    entièrement visible dans l'onglet, même avec une fenêtre de hauteur moyenne."""
    from src.interface import MODEL_CLASSES_NOTE
    note = app.model_note
    assert note.cget("text") == MODEL_CLASSES_NOTE
    tab = note.master
    slaves = tab.pack_slaves()
    assert slaves.index(note) < slaves.index(app.class_tree.master)   # réservée avant le tableau
    assert note.pack_info()["side"] == "bottom"
    app.deiconify()
    app.geometry("1600x860+0+0")
    app.show_page("supervision")
    app.side_tabs.select(tab)
    for _ in range(20):
        app.update()
    assert note.winfo_ismapped()
    assert note.winfo_y() + note.winfo_height() <= tab.winfo_height()


def test_tableau_des_vehicules_reste_visible_avec_les_notes_de_vitesse(app):
    """Constaté au parcours réel du 24/12/2026 (E18, fenêtre 1920x1010) : la
    ligne « Limite » et une note des colonnes occupaient 228 px des 259 px de
    l'onglet « Véhicules et vitesses » : le tableau n'était plus visible.
    Les notes (limite DEMO + source longue réelle de l'E18) doivent laisser au
    tableau au moins 120 px de ces 259 px (hauteur mesurée en usage réel ; la
    fenêtre masquée des tests a un panneau plus petit, d'où la mesure des
    hauteurs demandées plutôt que de la position)."""
    from src.interface import speed_limit_text
    app.deiconify()
    app.show_page("supervision")
    app.speed_note.set("Calibration NON vérifiée : valeurs marquées * (et « ~ … est. » sur la vidéo) "
                       "= estimations NON validées, pas des vitesses mesurées.")
    app.limit_note.set(speed_limit_text({
        "limit_kmh": 110, "margin_kmh": 10, "demo": True, "calibrated": True,
        "source": "valeur usuelle des autoroutes norvegiennes ; aucun panneau visible dans la video",
        "calibration_verified": False}))
    tab = app.vehicle_tree.master.master
    app.side_tabs.select(tab)
    for _ in range(20):
        app.update()
    slaves = tab.pack_slaves()
    notes = slaves[:slaves.index(app.vehicle_tree.master)]
    assert len(notes) == 2                                  # note vitesse + ligne limite
    used = sum(w.winfo_reqheight() for w in notes) + 8      # + marge intérieure
    assert 259 - used >= 120, used


def test_km_h_non_valides_masques_meme_si_la_scene_les_autorise():
    """Vérification finale du 29/12/2026 : sur l'A40 (show_unverified_kmh = true dans la
    configuration de la scène), l'interface affichait « 48.2* » alors que la préférence
    était décochée. Exigence : masqués tant que la calibration n'est pas validée, sauf
    choix explicite de l'utilisateur."""
    scene = {"calibration": {"image_points": []},
             "speed": {"calibration_status": "unverified", "show_unverified_kmh": True}}
    assert app_settings.session_config(scene, {"show_estimated_speeds": False})["speed"]["show_unverified_kmh"] is False
    assert app_settings.session_config(scene, {"show_estimated_speeds": True})["speed"]["show_unverified_kmh"] is True
    assert scene["speed"]["show_unverified_kmh"] is True                     # fichier de la scène inchangé
    verified = {"calibration": {"image_points": []},
                "speed": {"calibration_status": "verified", "show_unverified_kmh": True}}
    assert app_settings.session_config(verified, {"show_estimated_speeds": False}) == verified
