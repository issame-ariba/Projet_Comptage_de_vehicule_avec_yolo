"""Non-régression : « RuntimeError: main thread is not in main loop ».

Cause reproduite (24/12/2026) : un graphique matplotlib remplacé reste dans un
cycle de références ; le ramasse-miettes le détruit plus tard dans le thread
d'analyse ; si le thread principal n'est pas dans mainloop() à ce moment
(boîte modale, join() bloquant à la fermeture), Tkinter lève l'erreur dans
Image.__del__. Correctif : release_tk_garbage() dans le thread principal aux
points où ces objets deviennent inutiles, et fermeture sans join() bloquant.
"""
import gc
import json
import sys
import threading
import time

import pytest

from src.main import AnalysisSession
from tests.synthetic import FakeDetector, make_video, scene_config


def _gc_in_worker_while_main_blocked():
    """GC déclenché dans un thread pendant que le principal attend (join)."""
    errors = []
    old = sys.unraisablehook
    sys.unraisablehook = lambda u: errors.append(f"{u.exc_type.__name__}: {u.exc_value}")
    try:
        t = threading.Thread(target=gc.collect)
        t.start()
        t.join()
    finally:
        sys.unraisablehook = old
    return errors


def _discarded_canvas(root):
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    from matplotlib.figure import Figure
    canvas = None
    for _ in range(2):
        if canvas:
            canvas.get_tk_widget().destroy()
        fig = Figure()
        fig.add_subplot().plot([1, 2])
        canvas = FigureCanvasTkAgg(fig, master=root)
        canvas.draw()
        root.update()
    return canvas


@pytest.fixture
def tk_root():
    tk = pytest.importorskip("tkinter")
    pytest.importorskip("matplotlib")
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"Pas d'affichage disponible : {exc}")
    root.withdraw()
    gc.collect()
    gc.disable()          # le test choisit le thread où le GC s'exécute
    yield root
    gc.enable()
    gc.collect()
    root.destroy()
    gc.collect()


def test_cause_reproduite_gc_dans_le_thread_d_analyse(tk_root):
    """Sans libération préalable, l'erreur apparaît (constat de la cause)."""
    keep = _discarded_canvas(tk_root)
    errors = _gc_in_worker_while_main_blocked()
    assert any("main thread is not in main loop" in e for e in errors), errors
    del keep


def test_release_tk_garbage_supprime_l_erreur(tk_root):
    from src.interface import release_tk_garbage
    keep = _discarded_canvas(tk_root)
    release_tk_garbage()
    assert _gc_in_worker_while_main_blocked() == []
    del keep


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
    try:
        application.destroy()
    except tk.TclError:
        pass                      # déjà détruite par le test de fermeture
    gc.collect()


def _pump(app, cond, timeout=20.0):
    end = time.time() + timeout
    while time.time() < end:
        app.update()
        if cond():
            return True
        time.sleep(0.01)
    return False


def test_graphiques_redessines_sans_dechet_tk(app):
    """Après refresh_stats répétés, plus aucun objet Tk à détruire ailleurs."""
    app.start_analysis()
    assert _pump(app, lambda: not app.controller.is_running() and "terminée" in app.status_var.get())
    gc.collect()
    gc.disable()
    try:
        app.refresh_stats(interactive=False)
        app.refresh_stats(interactive=False)          # remplace le graphique
        assert app._canvas is not None
        assert _gc_in_worker_while_main_blocked() == []
    finally:
        gc.enable()


def test_fermeture_pendant_analyse_sans_join_bloquant(app, monkeypatch):
    """_on_close arrête l'analyse et attend via after(), sans quitter la boucle Tk."""
    from src import interface

    class SlowSession:
        traffic_light = None
        display_layers = {}

        def __init__(self, *a, **k):
            pass

        def run(self, on_frame=None, stop_event=None):
            while not stop_event.is_set():
                time.sleep(0.01)
            time.sleep(END_S)                 # fin d'analyse lente (écriture des résultats)
            return {"status": "stopped", "analysis_id": None}

    END_S = 2.0
    app.controller.session_factory = SlowSession
    app.start_analysis()
    assert app.controller.is_running()
    monkeypatch.setattr(interface.messagebox, "askyesno", lambda *a, **k: True)
    monkeypatch.setattr(app.controller, "join",
                        lambda *a, **k: pytest.fail("join() bloquant appelé depuis l'interface"))
    destroyed = []
    real_destroy = app.destroy
    monkeypatch.setattr(app, "destroy", lambda: (destroyed.append(app.controller.is_running()),
                                                 real_destroy()))
    try:
        t0 = time.monotonic()
        app._on_close()
        # rend la main bien avant la fin du thread (END_S) : seul le gc.collect()
        # du thread principal (release_tk_garbage) prend un peu de temps
        assert time.monotonic() - t0 < END_S / 2
        assert app.controller.stop_event.is_set()
        assert destroyed == []                       # pas encore fermée
        assert _pump(app, lambda: destroyed, timeout=END_S + 5)
        assert destroyed == [False]                  # fermée APRÈS la fin du thread
    finally:
        monkeypatch.undo()                           # join() réel pour le nettoyage


def test_worker_rag_libere_les_dechets_tk_dans_le_thread_principal(tk_root):
    """Constaté le 29/12/2026 : après déconnexion puis reconnexion, la reconstruction de
    l'index (thread de travail) déclenchait le ramasse-miettes sur des objets Tk d'une
    fenêtre précédente -> « main thread is not in main loop » puis arrêt de Tcl.
    _Worker.start libère ces objets dans le thread principal avant de démarrer."""
    from src.interface_xai import _Worker
    keep = _discarded_canvas(tk_root)
    tk_root.after = lambda ms, f: None                 # pas de suivi du résultat dans ce test
    worker = _Worker(tk_root)
    worker.start(lambda: None, lambda r, e: None)
    worker.thread.join(5)
    assert _gc_in_worker_while_main_blocked() == []
    del keep
