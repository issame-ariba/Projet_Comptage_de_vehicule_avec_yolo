"""Nouvelles vidéos réelles : catalogue, configurations, fiche de sélection et
aperçu avant lancement (page Supervision vidéo), outil de test des scènes.

Les tests de l'interface utilisent des vidéos SYNTHÉTIQUES (tests/synthetic.py,
320x240, 10 img/s). Les vidéos réelles (videos/input/nouvelles/, non versionnées)
ne servent qu'au contrôle de résolution, ignoré si la vidéo est absente.
"""
import csv
import json
import sys
from pathlib import Path

import numpy as np
import pytest

from config import PROJECT_ROOT, load_config
from src.scenes import (CALIBRATION_NONE, CALIBRATION_UNVERIFIED, CALIBRATION_VERIFIED, Scene,
                        calibration_state, describe_selection, draw_preview_overlay, format_duration,
                        load_scenes, video_info)
from tests.synthetic import FPS, H, W, make_video

CONFIGS = PROJECT_ROOT / "configs"
NEW = ["nouv_autoroute_e18_ramsum", "nouv_autoroute_e63_tampere", "nouv_feux_gaithersburg_md355",
       "nouv_intersection_montreal_pie_ix", "nouv_intersection_tioumen", "nouv_rond_point_la_crosse",
       "nouv_trafic_dense_e18_lysaker", "nouv_multi_categories_san_francisco"]
# caractéristiques mesurées avec OpenCV après conversion (docs/NOUVELLES_VIDEOS.md)
MEASURED = {"nouv_autoroute_e18_ramsum": (1920, 1080, 30.0, 1453),
            "nouv_autoroute_e63_tampere": (1920, 1080, 25.0, 550),
            "nouv_feux_gaithersburg_md355": (1920, 1080, 29.97, 1974),
            "nouv_intersection_montreal_pie_ix": (1920, 1080, 29.97, 1816),
            "nouv_intersection_tioumen": (1920, 1080, 30.0, 913),
            "nouv_rond_point_la_crosse": (1920, 1080, 23.976, 872),
            "nouv_trafic_dense_e18_lysaker": (1280, 720, 30.0, 912),
            "nouv_multi_categories_san_francisco": (1920, 1080, 30.0, 1050)}


# ====================================================================
# 1. Catalogue et configurations des nouvelles scènes
# ====================================================================
def test_huit_nouvelles_scenes_au_catalogue_avec_categories():
    scenes = {s.id: s for s in load_scenes()}
    assert set(NEW) <= set(scenes)
    cats = {scenes[i].category for i in NEW}
    # catégories demandées : autoroute x2, intersection x2, feux, rond-point, dense, multi
    assert cats == {"Autoroute", "Intersection urbaine", "Feux de circulation", "Rond-point",
                    "Trafic dense", "Multi-categories"}
    assert sum(scenes[i].category == "Autoroute" for i in NEW) == 2
    assert sum(scenes[i].category == "Intersection urbaine" for i in NEW) == 2
    for i in NEW:
        s = scenes[i]
        assert s.video.parent == PROJECT_ROOT / "videos" / "input" / "nouvelles"
        assert s.video.suffix == ".mp4" and s.config == CONFIGS / f"{i}.json"
        assert not s.controlled


@pytest.mark.parametrize("scene_id", NEW)
def test_configuration_nouvelle_scene_prudente(scene_id):
    cfg = load_config(CONFIGS / f"{scene_id}.json")
    assert cfg["speed"]["calibration_status"] == "unverified"        # aucune mesure terrain
    if scene_id == "nouv_autoroute_e18_ramsum":
        # calibration propre à la scène (pas celle de l'A40 ni du parking), km/h ESTIMÉS
        a40 = load_config(CONFIGS / "autoroute_a40.json")["calibration"]
        park = load_config(PROJECT_ROOT / "config.demo.json")["calibration"]
        assert cfg["calibration"] not in (a40, park)
        assert cfg["speed"]["show_unverified_kmh"] is True and cfg["speed"]["demo_limit"] is True
        assert cfg["speed"]["unverified_alerts"] == "indicative"
    else:
        assert cfg["calibration"] is None                             # pas de km/h inventés
    assert cfg.get("stop_line") is None                               # aucune alerte feu rouge
    if scene_id == "nouv_feux_gaithersburg_md355":
        assert cfg["traffic_light"]["mode"] == "hsv"
    else:
        assert cfg["traffic_light"]["mode"] == "off"


def test_calibration_e18_rectangle_coherent():
    """Les 4 coins forment un trapèze de perspective (haut plus étroit que le bas)."""
    cal = load_config(CONFIGS / "nouv_autoroute_e18_ramsum.json")["calibration"]
    (tl, tr, br, bl) = cal["image_points"]
    assert tl[1] == tr[1] < br[1] == bl[1]
    assert (tr[0] - tl[0]) < (br[0] - bl[0])
    assert cal["width_m"] == 7.0 and 40 < cal["length_m"] < 48     # 380 -> 820 px : 44,5 m estimés


@pytest.mark.parametrize("scene_id", NEW)
def test_video_reelle_lisible_et_caracteristiques(scene_id):
    scene = next(s for s in load_scenes() if s.id == scene_id)
    if not scene.video_exists:
        pytest.skip(f"vidéo non téléchargée (voir docs/NOUVELLES_VIDEOS.md) : {scene.video.name}")
    info = video_info(scene.video)
    w, h, fps, frames = MEASURED[scene_id]
    assert (info["width"], info["height"], info["frames"]) == (w, h, frames)
    assert info["fps"] == pytest.approx(fps, abs=0.01)
    cfg = load_config(scene.config)
    assert 0 <= cfg["line_y"] < h


# ====================================================================
# 2. Fiche de la sélection et aperçu avant lancement (fonctions pures)
# ====================================================================
def test_etat_de_calibration():
    assert calibration_state(None)[0] == CALIBRATION_NONE
    assert calibration_state({"calibration": None})[0] == CALIBRATION_NONE
    cal = {"image_points": [[0, 0], [1, 0], [1, 1], [0, 1]], "width_m": 1, "length_m": 1}
    state, text = calibration_state({"calibration": cal, "speed": {"calibration_status": "unverified"}})
    assert state == CALIBRATION_UNVERIFIED and "estimés" in text
    state, text = calibration_state({"calibration": cal, "speed": {"calibration_status": "verified"}})
    assert state == CALIBRATION_VERIFIED and "mesurés" in text


def test_video_info_synthetique_et_fichiers_invalides(tmp_path):
    path = make_video(tmp_path / "v.mp4", n=25)
    info = video_info(path)
    assert (info["width"], info["height"], info["frames"]) == (W, H, 25)
    assert info["fps"] == pytest.approx(FPS) and info["duration_s"] == pytest.approx(2.5)
    assert video_info(tmp_path / "absente.mp4") is None
    bad = tmp_path / "pas_une_video.mp4"
    bad.write_bytes(b"texte")
    assert video_info(bad) is None


def test_duree_formatee():
    assert format_duration(None) == "durée inconnue"
    assert format_duration(36.4) == "36 s" and format_duration(65.87) == "1 min 06 s"


def test_fiche_de_selection(tmp_path):
    path = make_video(tmp_path / "v.mp4", n=30)
    scene = Scene("x", "X", path, tmp_path / "c.json", category="Rond-point")
    text = describe_selection(str(path), {"calibration": None}, scene)
    for part in ("Catégorie : Rond-point", f"{W}×{H}", "10 img/s", "3 s (30 images)", "Calibration : absente"):
        assert part in text, (part, text)
    assert "illisible" in describe_selection(str(tmp_path / "x.mp4"), None)


def test_apercu_dessine_lignes_et_zones_sur_une_copie():
    frame = np.zeros((240, 320, 3), np.uint8)
    cfg = {"line_y": 150, "calibration": {"image_points": [[100, 60], [220, 60], [300, 200], [20, 200]],
                                          "width_m": 7, "length_m": 30},
           "congestion": {"zone": None}, "stop_line": None}
    out = draw_preview_overlay(frame, cfg)
    assert not frame.any()                                   # l'image source est intacte
    assert out[150, 160].any() and out[150, 300].any()       # ligne de comptage sur toute la largeur
    edge = [out[60, x].any() for x in range(110, 210)]       # bord haut de la zone : pointillés
    assert any(edge) and not all(edge)
    assert np.array_equal(draw_preview_overlay(frame, None), frame)


def test_categorie_lue_dans_le_catalogue(tmp_path):
    cat = tmp_path / "scenes.json"
    cat.write_text(json.dumps({"scenes": [
        {"id": "a", "titre": "A", "video": "v.mp4", "config": "c.json", "categorie": "Autoroute"},
        {"id": "b", "titre": "B", "video": "v.mp4", "config": "c.json"}]}), encoding="utf-8")
    a, b = load_scenes(cat)
    assert (a.category, b.category) == ("Autoroute", "")


# ====================================================================
# 3. Outil tools/tester_nouvelles_videos.py : indicateurs de suivi
# ====================================================================
def test_indicateurs_de_suivi_depuis_tracks_csv(tmp_path):
    sys.path.insert(0, str(PROJECT_ROOT / "tools"))
    try:
        import tester_nouvelles_videos as tool
    finally:
        sys.path.remove(str(PROJECT_ROOT / "tools"))
    path = tmp_path / "tracks.csv"
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["frame", "time_s", "track_id", "class", "confidence", "x1", "y1", "x2", "y2",
                    "direction", "speed_kmh", "counted", "light_state"])
        for fr in range(20):                                   # ID 1 : 2 s, change de classe
            w.writerow([fr, fr / 10, 1, "car" if fr < 15 else "truck", 0.9, 0, 0, 1, 1, "down",
                        50 if fr > 5 else "", 0, ""])
        for fr in range(5):                                    # ID 2 : 0,5 s
            w.writerow([fr, fr / 10, 2, "bus", 0.8, 0, 0, 1, 1, "up", "", 0, ""])
    m = tool.track_metrics(path, fps=10)
    assert m["ids_distincts"] == 2 and m["ids_moins_de_1s"] == 1
    assert m["ids_avec_changement_de_classe"] == 1
    assert m["classe_majoritaire_par_id"] == {"car": 1, "bus": 1}
    assert m["detections_par_image_max"] == 2 and m["lignes_avec_vitesse_brute"] == 14
    assert m["images_avec_detection"] == 20


def test_outil_refuse_une_scene_inconnue():
    """Un identifiant mal saisi était ignoré sans message (aucune analyse lancée)."""
    sys.path.insert(0, str(PROJECT_ROOT / "tools"))
    try:
        import tester_nouvelles_videos as tool
    finally:
        sys.path.remove(str(PROJECT_ROOT / "tools"))
    with pytest.raises(SystemExit) as exc:
        tool.main(["scene_qui_n_existe_pas"])
    assert "scene_qui_n_existe_pas" in str(exc.value) and "inconnue" in str(exc.value)


# ====================================================================
# 4. Interface : fiche et aperçu dans la page Supervision vidéo (vraie fenêtre Tk)
# ====================================================================
@pytest.fixture
def gui(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    from src import interface
    video = make_video(tmp_path / "rond_point.mp4", n=20)
    configs = {}
    for name, line_y in (("a", 60), ("b", 180)):
        p = tmp_path / f"{name}.json"
        p.write_text(json.dumps({"line_y": line_y, "output": {"db_path": str(tmp_path / "h.db"),
                                                              "dir": str(tmp_path / "res")}}),
                     encoding="utf-8")
        configs[name] = p
    scenes = [Scene("rp", "Rond-point test", Path(video), configs["a"], "drone", category="Rond-point")]
    monkeypatch.setattr(interface, "load_scenes", lambda: scenes)
    for name in ("showerror", "showinfo", "showwarning"):
        monkeypatch.setattr(interface.messagebox, name, lambda *a, **k: None)
    monkeypatch.setattr(interface.messagebox, "askyesno", lambda *a, **k: False)
    try:
        app = interface.TrafficApp(config_path=configs["b"])
    except tk.TclError as exc:
        pytest.skip(f"Pas d'affichage disponible : {exc}")
    app.withdraw()
    app._test = {"video": video, "configs": configs}
    yield app
    app.update_idletasks()
    app.destroy()
    import gc
    gc.collect()


def test_gui_fiche_de_la_scene_avant_lancement(gui):
    assert gui.apply_scene(0)
    gui.update()
    info = gui.scene_info_var.get()
    for part in ("Catégorie : Rond-point", f"{W}×{H}", "10 img/s", "20 images", "Calibration : absente"):
        assert part in info, (part, info)
    assert gui.scene_info_label.winfo_manager() == "grid"          # réellement affichée


def test_gui_apercu_suit_la_configuration(gui):
    """L'aperçu montre la ligne de comptage de la configuration CHOISIE, et se met à
    jour quand la configuration change (sans relancer d'analyse)."""
    gui.apply_scene(0)
    gui.update()
    raw = gui._preview_raw[1]

    def changed(img, y):          # pixels modifiés par le tracé sur la ligne y
        return int((img[y] != raw[y]).any(axis=1).sum())
    shown_a = gui._last_video_frame
    assert changed(shown_a, 60) > W * 0.9 and changed(shown_a, 180) == 0
    gui.config_var.set(str(gui._test["configs"]["b"]))
    gui.update()
    shown_b = gui._last_video_frame
    assert changed(shown_b, 180) > W * 0.9                    # ligne de la nouvelle configuration
    assert changed(shown_b, 60) < W * 0.5                     # l'ancienne a disparu
    assert "Calibration : absente" in gui.scene_info_var.get()


def test_gui_apercu_sans_chiffres_d_une_autre_analyse(gui):
    """Défaut constaté en vrai (E18 puis rond-point) : après une analyse arrêtée,
    l'aperçu d'une autre scène s'affichait à côté des KPI, de la progression et du
    tableau des véhicules de l'analyse précédente."""
    gui.kpi_total.set("12")
    gui.kpi_active.set("1")
    gui.perf_var.set("Image 454/1453")
    gui.direction_var.set("Sens : vers le bas 9")
    gui.progress["value"] = 0.3
    gui.speed_note.set("Calibration NON vérifiée : …")
    gui.vehicle_tree.insert("", 0, values=(80, "car"))
    assert gui._mode == "idle"
    gui.apply_scene(0)
    gui.update()
    assert gui.kpi_total.get() == "—" and gui.kpi_active.get() == "—"
    assert gui.perf_var.get() == "" and gui.direction_var.get() == "Sens : —"
    assert float(gui.progress["value"]) == 0 and not gui.vehicle_tree.get_children()
    assert "pendant l'analyse" in gui.speed_note.get()


def test_gui_configuration_invalide_sans_boite(gui, tmp_path):
    gui.apply_scene(0)
    bad = tmp_path / "bad.json"
    bad.write_text("{pas du json", encoding="utf-8")
    gui.config_var.set(str(bad))
    gui.update()
    assert "configuration illisible" in gui.scene_info_var.get()
    assert np.array_equal(gui._last_video_frame, gui._preview_raw[1])   # aucun tracé inventé


def test_gui_vraies_nouvelles_scenes_dans_la_liste():
    """La liste « Scène » de l'interface lit le catalogue du projet : les 8 nouvelles
    vidéos y figurent avec leur titre (sans modification du code)."""
    titles = {s.id: s.label() for s in load_scenes()}
    for i in NEW:
        assert titles[i].startswith("Nouvelle - ")
