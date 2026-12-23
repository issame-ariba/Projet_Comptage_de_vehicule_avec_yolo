"""Tests de l'interface (interface.py).

- AnalysisController : sans affichage.
- TrafficApp : lancement réel de la fenêtre Tk, analyse d'une vidéo
  SYNTHÉTIQUE (tests/synthetic.py), arrêt, historique, statistiques.
  Ignoré si aucun affichage n'est disponible.
"""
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
    assert _wait(lambda: c.take_latest() is not None)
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
    assert {a[1] for a in alerts} == {"Feu rouge", "Excès de vitesse"}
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
