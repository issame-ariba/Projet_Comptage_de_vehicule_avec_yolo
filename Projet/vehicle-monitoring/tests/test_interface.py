"""Tests de l'interface (interface.py).

- AnalysisController : sans affichage.
- TrafficApp : lancement réel de la fenêtre Tk, analyse d'une vidéo
  SYNTHÉTIQUE (tests/synthetic.py), arrêt, historique, statistiques.
  Ignoré si aucun affichage n'est disponible.
"""
import gc
import json
import time

import pytest

from src.interface import AnalysisController
from src.main import AnalysisError, AnalysisSession
from tests.synthetic import FakeDetector, make_video, scene_config


class SlowSession:
    """Session factice : 1000 images, vérifie l'arrêt."""

    def __init__(self, video, cfg):
        self.traffic_light = None

    def run(self, on_frame=None, stop_event=None):
        for i in range(1000):
            if stop_event.is_set():
                return {"status": "stopped", "frames_processed": i}
            on_frame(None, {"frame": i, "new_events": [{"id": i}] if i == 2 else []})
            time.sleep(0.002)
        return {"status": "completed", "frames_processed": 1000}


def _wait(cond, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_controleur_lancement_et_arret():
    c = AnalysisController(session_factory=SlowSession)
    c.start("v.mp4", {})
    assert c.is_running()
    with pytest.raises(RuntimeError):
        c.start("v.mp4", {})                     # une seule analyse à la fois
    # attendre que l'image 2 (celle qui émet l'événement) soit passée avant
    # d'arrêter : sinon course entre l'arrêt et l'émission (test instable)
    assert _wait(lambda: (c.take_latest() or (None, {"frame": -1}))[1]["frame"] >= 3)
    c.stop()
    c.join(5)
    assert not c.is_running()
    msgs = c.drain()
    assert ("events", [{"id": 2}]) in msgs
    done = [p for k, p in msgs if k == "done"]
    assert done and done[0]["status"] == "stopped"


def test_controleur_remonte_les_erreurs():
    class Failing:
        def __init__(self, *a):
            self.traffic_light = None

        def run(self, **kw):
            raise AnalysisError("Vidéo illisible : x.mp4")

    c = AnalysisController(session_factory=Failing)
    c.start("x.mp4", {})
    c.join(5)
    assert c.drain() == [("error", "Vidéo illisible : x.mp4")]


def _collect_tk_garbage():
    """Libère dans le thread PRINCIPAL les objets Tk des fenêtres détruites.

    Sinon le ramasse-miettes peut les détruire plus tard dans le thread
    d'analyse du test suivant : hors mainloop(), Tkinter y attend ~1 s par
    objet (« main thread is not in main loop ») et l'analyse dépasse le délai
    du test. Artefact des tests (update() au lieu de mainloop()).
    """
    gc.collect()


@pytest.fixture
def app(tmp_path):
    tk = pytest.importorskip("tkinter")
    from src.interface import TrafficApp
    cfg = scene_config(tmp_path)
    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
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
    application.destroy()
    _collect_tk_garbage()


def _pump(app, cond, timeout=20.0):
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_interface_lancer_consulter_historique_statistiques(app):
    """Critère du cahier : lancer une vidéo, consulter les statistiques."""
    app.start_analysis()
    assert app.controller.is_running() or app.controller.drain() is not None
    assert _pump(app, lambda: not app.controller.is_running() and "terminée" in app.status_var.get())
    assert app.kpi_total.get() == "2"
    alerts = [app.alert_tree.item(i, "values") for i in app.alert_tree.get_children()]
    # calibration « unverified » (scène synthétique) : dépassement = vitesse indicative (I2)
    assert {a[1] for a in alerts} == {"Feu rouge", "Vitesse indicative"}
    assert len(app.vehicle_tree.get_children()) == 2
    # historique
    assert len(app.analysis_tree.get_children()) == 1
    app.analysis_tree.selection_set(app.analysis_tree.get_children()[0])
    app.refresh_events()
    assert len(app.event_tree.get_children()) == 2
    app.event_tree.selection_set(app.event_tree.get_children()[0])
    app.show_capture()
    assert app._capture_photo is not None          # capture affichée
    # statistiques + graphiques
    app.refresh_stats()
    assert "comptés (ligne) : 2" in app.stats_text.get()
    assert app._canvas is not None


def test_interface_arreter_l_analyse(app):
    app.start_analysis()
    assert _pump(app, lambda: app.kpi_total.get() not in ("—",))
    app.stop_analysis()
    assert _pump(app, lambda: not app.controller.is_running() and "arrêtée" in app.status_var.get())
    assert app.start_btn.instate(["!disabled"]) and app.stop_btn.instate(["disabled"])


def test_interface_feu_manuel(tmp_path):
    """Mode « manual » : les boutons de l'opérateur fixent l'état du feu."""
    tk = pytest.importorskip("tkinter")
    from src.interface import TrafficApp
    cfg = scene_config(tmp_path, traffic_light={"mode": "manual"})
    cfg_path = tmp_path / "manual.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    try:
        app = TrafficApp(config_path=cfg_path, video_path=make_video(tmp_path / "scene.mp4"))
    except tk.TclError as exc:
        pytest.skip(f"Pas d'affichage disponible : {exc}")
    app.withdraw()
    app.controller.session_factory = lambda video, c: AnalysisSession(video, c, detector=FakeDetector())
    try:
        app.start_analysis()
        assert app.manual_frame.winfo_manager() == "pack"      # boutons affichés
        assert _pump(app, lambda: app.kpi_light.get() == "INCONNU")
        app.set_manual_light("red")
        assert _pump(app, lambda: app.kpi_light.get() == "ROUGE")
    finally:
        app.controller.stop()
        app.controller.join(5)
        app.destroy()
        _collect_tk_garbage()


def test_statistiques_suivent_la_nouvelle_analyse(app):
    """Régression (AUDIT_FINAL.md, m1) : après une 2e analyse, l'onglet
    Statistiques doit afficher l'analyse n°2, pas rester sur la n°1."""
    for expected in (1, 2):
        app.start_analysis()
        assert _pump(app, lambda: not app.controller.is_running()
                     and f"n°{expected} terminée" in app.status_var.get())
        value = app.stats_analysis.get()
        assert value.startswith(f"{expected} ") and value in app.stats_analysis["values"]
        assert "(completed)" in value                      # libellé à jour, pas « running »
        assert app.stats_text.get().startswith(f"Analyse n°{expected} ")
    # un rafraîchissement simple conserve le choix de l'utilisateur
    app.stats_analysis.current(1)                           # analyse n°1 (liste décroissante)
    app.refresh_history()
    assert app.stats_analysis.get().startswith("1 ")


def test_km_h_masques_si_calibration_non_validee(app):
    """Scène synthétique avec calibration « unverified » : aucun km/h affiché
    quand la préférence « Afficher les vitesses estimées » de l'interface est
    désactivée (elle est active par défaut depuis la version finale)."""
    app.settings["show_estimated_speeds"] = False
    app.start_analysis()
    assert _pump(app, lambda: not app.controller.is_running() and "terminée" in app.status_var.get())
    rows = [app.vehicle_tree.item(i, "values") for i in app.vehicle_tree.get_children()]
    assert rows and all(r[4] in ("masquée", "—") and r[5] in ("masquée", "—") for r in rows)
    assert "masquées" in app.speed_note.get()
    assert "PAS des excès de vitesse" in app.alert_note.get()  # dépassements non présentés comme infractions (I2)
    speeding = [app.alert_tree.item(i, "values") for i in app.alert_tree.get_children()
                if app.alert_tree.item(i, "values")[1] == "Vitesse indicative"]
    assert speeding and speeding[0][4] == "masquée"
    app.analysis_tree.selection_set(app.analysis_tree.get_children()[0])
    app.refresh_events()
    events = [app.event_tree.item(i, "values") for i in app.event_tree.get_children()]
    assert any(e[5] == "masquée" for e in events)
    assert "Vitesses : masquées" in app.stats_text.get()


def test_boutons_export_csv_avec_statut_de_calibration(app, tmp_path, monkeypatch):
    """Boutons réels d'export (boîte de dialogue remplacée par un chemin fixe)."""
    import csv
    from tkinter import messagebox
    monkeypatch.setattr(messagebox, "showinfo", lambda *a, **k: None)
    app.start_analysis()
    assert _pump(app, lambda: not app.controller.is_running() and "terminée" in app.status_var.get())
    app.analysis_tree.selection_set(app.analysis_tree.get_children()[0])
    app.refresh_events()
    outputs = {}
    for name, action in (("e", app.export_events), ("v", app.export_vehicles), ("s", app.export_stats)):
        path = tmp_path / f"{name}.csv"
        monkeypatch.setattr(app, "_ask_csv", lambda default, p=path: str(p))
        action()
        with open(path, encoding="utf-8-sig") as f:
            outputs[name] = list(csv.DictReader(f))
    assert outputs["e"] and {r["calibration_status"] for r in outputs["e"]} == {"unverified"}
    assert any(r["speed_kmh"] for r in outputs["e"])               # valeur brute conservée
    assert outputs["v"] and {r["calibration_status"] for r in outputs["v"]} == {"unverified"}
    assert {"vitesse", "calibration_status", "unverified"} <= {
        v for r in outputs["s"] if r["key"] == "calibration_status" for v in (r["dimension"], r["key"], r["value"])}



def _app_with(tmp_path, **overrides):
    import tkinter as tk
    from src.interface import TrafficApp
    cfg = scene_config(tmp_path, **overrides)
    cfg_path = tmp_path / "cfg_mode.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    try:
        app = TrafficApp(config_path=cfg_path, video_path=make_video(tmp_path / "scene.mp4"))
    except tk.TclError as exc:
        pytest.skip(f"Pas d'affichage disponible : {exc}")
    app.withdraw()
    app.controller.session_factory = lambda video, c: AnalysisSession(video, c, detector=FakeDetector())
    return app


@pytest.mark.parametrize("speed, star", [
    ({"calibration_status": "unverified", "show_unverified_kmh": True}, True),
    ({"calibration_status": "verified"}, False),
])
def test_km_h_affiches_marques_selon_la_calibration(tmp_path, speed, star):
    """m1 : en mode « estimations affichées », CHAQUE km/h porte « * » (alertes,
    véhicules, historique, statistiques) ; en mode vérifié, aucun « * »."""
    pytest.importorskip("tkinter")
    app = _app_with(tmp_path, speed=speed)
    # depuis le 29/12/2026, l'interface n'affiche les estimations que si l'utilisateur coche
    # « Afficher les vitesses estimées » (le seul show_unverified_kmh de la scène ne suffit plus)
    app.settings["show_estimated_speeds"] = bool(speed.get("show_unverified_kmh"))
    try:
        app.start_analysis()
        assert _pump(app, lambda: not app.controller.is_running() and "terminée" in app.status_var.get())
        alerts = [app.alert_tree.item(i, "values")[4] for i in app.alert_tree.get_children()]
        vehicles = [v for i in app.vehicle_tree.get_children()
                    for v in app.vehicle_tree.item(i, "values")[4:7] if v != "—"]
        app.analysis_tree.selection_set(app.analysis_tree.get_children()[0])
        app.refresh_events()
        history = [app.event_tree.item(i, "values")[5] for i in app.event_tree.get_children()]
        shown = alerts + vehicles + history
        assert shown and "masquée" not in shown
        assert all(v.endswith("*") for v in shown) is star
        assert any(v.endswith("*") for v in shown) is star
        stats_line = app.stats_text.get().splitlines()[-1]
        assert ("NON VALIDÉES" in stats_line and "*" in stats_line) is star
        assert ("*" in app.speed_note.get()) is star
    finally:
        app.destroy()
        _collect_tk_garbage()


def test_revue_conserve_la_selection_pour_expliquer(app):
    """Stabilisation : après « Marquer confirmé », l'événement reste sélectionné ;
    « Expliquer cet événement » fonctionne sans resélection (constaté en
    session réelle : la liste rechargée perdait la sélection)."""
    from tkinter import messagebox
    shown = []
    original = messagebox.showinfo
    messagebox.showinfo = lambda *a, **k: shown.append(a)
    try:
        app.start_analysis()
        assert _pump(app, lambda: not app.controller.is_running() and "terminée" in app.status_var.get())
        app.analysis_tree.selection_set(app.analysis_tree.get_children()[0])
        app.refresh_events()
        first = app.event_tree.get_children()[0]
        app.event_tree.selection_set(first)
        app.set_review("confirmé")
        assert app.event_tree.selection() == (first,)
        assert app.event_tree.item(first, "values")[8] == "confirmé"
        app.set_review("rejeté")                     # 2e revue sans resélection
        assert app.event_tree.item(first, "values")[8] == "rejeté"
        app.explain_selected_event()
        assert shown == []                           # pas de « Sélectionnez d'abord… »
        assert "Conclusion" in app.explain_tab.text.get("1.0", "end")
    finally:
        messagebox.showinfo = original
