"""Onglets « Assistant RAG » et « Explicabilité » dans la vraie fenêtre Tk.

Scène SYNTHÉTIQUE (tests/synthetic.py) et petit corpus Markdown écrit ici ;
l'index documentaire et la base sont dans un dossier temporaire.
"""
import json

import numpy as np
import pytest

from src.main import AnalysisSession
from tests.synthetic import FakeDetector, make_video, scene_config
from tests.test_interface import _collect_tk_garbage, _pump

RULES_MD = """# Règles

## Feu rouge
Le passage au feu rouge exige le franchissement de la ligne d'arrêt pendant un feu rouge stabilisé.

## Vitesse indicative
Une vitesse indicative est un dépassement estimé avec une calibration non vérifiée.
"""


@pytest.fixture
def app(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    from src.interface import TrafficApp
    (tmp_path / "regles.md").write_text(RULES_MD, encoding="utf-8")
    (tmp_path / "sources.json").write_text(json.dumps({"sources": [
        {"path": str(tmp_path / "regles.md"), "category": "technique"},
        {"path": str(tmp_path / "absent"), "category": "reglementaire"}]}), encoding="utf-8")
    cfg = scene_config(tmp_path, rag={"manifest": str(tmp_path / "sources.json"),
                                      "index_dir": str(tmp_path / "index")})
    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    infos = []
    monkeypatch.setattr("src.interface_xai.messagebox.showinfo", lambda *a: infos.append(a))
    try:
        application = TrafficApp(config_path=cfg_path, video_path=make_video(tmp_path / "scene.mp4"))
    except tk.TclError as exc:
        pytest.skip(f"Pas d'affichage disponible : {exc}")
    application.withdraw()
    application.controller.session_factory = (
        lambda video, c: AnalysisSession(video, c, detector=FakeDetector()))
    application.infos = infos
    yield application
    application.controller.stop()
    application.controller.join(5)
    application.update_idletasks()   # ttk::ThemeChanged en attente : sinon exécuté
    application.destroy()            # au test suivant sur une fenêtre détruite
    _collect_tk_garbage()


def _analyse(app):
    app.start_analysis()
    assert _pump(app, lambda: not app.controller.is_running() and "terminée" in app.status_var.get())


def test_onglets_presents_sans_regression(app):
    # navigation latérale (refonte finale) : « Véhicules & vitesses » est un volet de
    # « Supervision vidéo » et « Statistiques » est devenu le « Tableau de bord »
    tabs = [app.notebook.tab(t, "text").strip() for t in app.notebook.tabs()]
    assert tabs == ["Tableau de bord", "Supervision vidéo", "Infractions et événements",
                    "Historique", "Assistant RAG", "Explicabilité", "Paramètres", "Indexation RAG"]
    assert "absent" in app.index_page.index_var.get()              # index pas encore construit
    assert "indisponible" in app.assistant_tab.kb_var.get() and "Indexation RAG" in app.assistant_tab.kb_var.get()
    assert "recherche documentaire" in app.assistant_tab.mode_var.get()


def test_assistant_construire_index_et_question(app):
    tab = app.assistant_tab
    tab.build_index()
    tab.question_var.set("feu rouge")
    tab.ask()                                                      # occupé : refus explicite
    assert "Assistant occupé" in app.status_var.get()
    assert _pump(app, lambda: not tab.worker.busy() and tab.index is not None)
    page = app.index_page                                          # page « Indexation RAG »
    rows = {page.sources_tree.item(i, "values")[0].split("\\")[-1].split("/")[-1]:
            page.sources_tree.item(i, "values") for i in page.sources_tree.get_children()}
    assert rows["regles.md"][1:] == ("Technique", "indexé", "2")
    assert rows["absent"][2] == "absent"
    assert "Aucun document réglementaire indexé" in page.index_var.get()
    assert page.kb_counts["technique"].get() == "2" and page.build_button.instate(["!disabled"])
    assert "2 passages indexés" in tab.kb_var.get()                # état lu dans l'assistant

    tab.question_var.set("Qu'est-ce qu'une vitesse indicative ?")
    tab.ask()
    assert _pump(app, lambda: not tab.worker.busy() and hasattr(tab, "last_reply"))
    text = tab.answer_text.get("1.0", "end")
    assert "Mode recherche documentaire" in text and "regles.md" in text and "Vitesse indicative" in text

    _analyse(app)                                                  # faits disponibles
    del tab.last_reply
    tab.question_var.set("Pourquoi le véhicule ID 2 a-t-il reçu une alerte ?")
    tab.ask()
    assert _pump(app, lambda: not tab.worker.busy() and hasattr(tab, "last_reply"))
    text = tab.answer_text.get("1.0", "end")
    assert "1. FAITS" in text and "Passage potentiel au feu rouge — véhicule ID 2" in text
    assert "2. RÈGLES" in text

    del tab.last_reply
    tab.category.set("Réglementaire")                              # aucun document de ce type
    tab.question_var.set("Qu'est-ce qu'une vitesse indicative ?")
    tab.ask()
    assert _pump(app, lambda: not tab.worker.busy() and hasattr(tab, "last_reply"))
    assert "pas trouvé d'information suffisante" in tab.answer_text.get("1.0", "end")


def test_explicabilite_depuis_l_historique(app):
    _analyse(app)
    app.refresh_history()
    app.analysis_tree.selection_set(app.analysis_tree.get_children()[0])
    app.update()                     # traite <<TreeviewSelect>> (recharge les événements)
    red = next(i for i in app.event_tree.get_children()
               if app.event_tree.item(i, "values")[2] == "Feu rouge (potentiel)")
    app.event_tree.selection_set(red)
    app.update()
    app.explain_selected_event()
    assert app.infos == []           # pas de message « sélectionnez d'abord un événement »
    tab = app.explain_tab
    assert app.notebook.select() == str(tab.frame)
    text = tab.text.get("1.0", "end")
    assert "Passage potentiel au feu rouge — véhicule ID 2" in text and "Règle déclenchée" in text
    assert "côté d'approche" in text and "côté franchi" in text
    assert tab._image is not None and "image brute de la vidéo" in tab.image_note.get()
    assert str(tab.image_label.cget("image"))                        # image affichée

    tab.track.set("1")
    tab.explain_track()
    text = tab.text.get("1.0", "end")
    assert "Suivi du véhicule ID 1" in text and "Confiance du modèle" in text


def test_carte_d_occlusion_dans_l_interface(app, tmp_path, monkeypatch):
    _analyse(app)
    app.refresh_history()
    tab = app.explain_tab
    tab.occlusion()                                                 # rien de sélectionné
    assert app.infos and "Sélectionnez" in app.infos[-1][1]
    dummy = tmp_path / "modele.pt"
    dummy.write_bytes(b"x")
    db = app._db()
    with db:
        db.conn.execute("UPDATE analyses SET model_path=?", (str(dummy),))
        db.conn.commit()
    tab.refresh_events()
    first = tab.event_tree.get_children()[0]
    tab.event_tree.selection_set(first)
    tab.explain_selected()
    calls = []

    def fake_map(model, frame, bbox, cls, **kw):
        calls.append((str(model), list(bbox), cls))
        return {"base": 0.8, "drops": np.full((6, 6), 0.1, np.float32), "lost": np.zeros((6, 6), bool),
                "overlay": frame, "grid": 6, "iou_min": 0.5}
    monkeypatch.setattr("src.explainability.occlusion_map", fake_map)
    tab.occlusion()
    assert _pump(app, lambda: not tab.worker.busy() and hasattr(tab, "last_occlusion"))
    assert calls and calls[0][0] == str(dummy) and calls[0][2] == "truck"
    assert "Confiance sans masque : 0.800" in tab.image_note.get()
