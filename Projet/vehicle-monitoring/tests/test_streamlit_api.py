"""Interface Streamlit cliente de l'API (TP3) : onglets Données et Prédiction, question et
signalement. L'API tourne en mémoire (TestClient) : ni réseau, ni YOLO, ni Ollama."""
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
pytest.importorskip("streamlit")

from fastapi.testclient import TestClient  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from api.main import app as api, get_config, get_llm, get_session_factory  # noqa: E402
from config import load_config  # noqa: E402
from src.database import Database  # noqa: E402
from ui.client import ApiClient, ApiError  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CLE = "cle-operateur-test"


class FausseSession:
    """Remplace AnalysisSession : rend un résultat fixe sans lancer YOLO."""

    def __init__(self, video, cfg):
        self.cfg = cfg

    def run(self, max_frames=None):
        return {"analysis_id": 42, "status": "completed", "frames_processed": max_frames,
                "total": 3, "by_class": {"car": 2, "truck": 1}}


class SansDelai:
    """TestClient (httpx) refuse « timeout » : ce délai ne sert qu'au vrai réseau."""

    def __init__(self, http):
        self.http = http

    def request(self, *args, timeout=None, **kwargs):
        return self.http.request(*args, **kwargs)


@pytest.fixture
def serveur(tmp_path, monkeypatch):
    monkeypatch.setenv("VEHICULES_API_KEY", CLE)
    monkeypatch.setenv("VEHICULES_ADMIN_KEY", "cle-admin-test")
    cfg = load_config()
    cfg["output"]["db_path"] = str(tmp_path / "h.db")
    cfg["rag"]["index_dir"] = str(tmp_path / "index")
    with Database(tmp_path / "h.db") as db:
        aid = db.create_analysis("rue.mp4", fps=25, config={})
        db.insert_event(aid, {"event_type": "wrong_way", "track_id": 7, "vehicle_class": "car",
                              "timestamp": 3.2, "frame": 80, "details": {}})
        db.finish_analysis(aid, "completed", {"total": 1, "by_class": {"car": 1}})
    api.dependency_overrides[get_config] = lambda: cfg
    api.dependency_overrides[get_session_factory] = lambda: FausseSession
    api.dependency_overrides[get_llm] = lambda: lambda consigne: (
        '{"evenement": "contresens", "vehicule": "truck", "urgence": 3}')
    http = SansDelai(TestClient(api))
    yield http, aid
    api.dependency_overrides.clear()


def test_client_appelle_chaque_route(serveur):
    http, aid = serveur
    c = ApiClient("http://testserver", CLE, session=http)
    assert c.sante()["status"] == "ok"
    assert [a["id"] for a in c.analyses()] == [aid]
    ev = c.evenements(aid)
    assert ev[0]["event_type"] == "wrong_way"
    assert c.explication(aid, ev[0]["id"])["conclusion"]
    assert c.question("Comment un véhicule est-il compté sur la ligne ?")["sources"]
    assert c.incident("un camion roule à contresens")["evenement"] == "contresens"
    assert c.stats()["requests"] >= 6


def test_client_rend_les_erreurs_lisibles(serveur):
    http, aid = serveur
    with pytest.raises(ApiError) as exc:
        ApiClient("http://testserver", "fausse-cle", session=http).analyses()
    assert exc.value.status == 401
    with pytest.raises(ApiError) as exc:
        ApiClient("http://testserver", CLE, session=http).evenements(999)
    assert exc.value.status == 404
    with pytest.raises(ApiError, match="injoignable"):
        ApiClient("http://127.0.0.1:9", CLE, timeout=2).sante()


def test_client_analyse_une_video_par_l_api(serveur, monkeypatch):
    http, _ = serveur
    monkeypatch.setattr("api.main.video_info", lambda chemin: {"height": 720})
    r = ApiClient("http://testserver", CLE, session=http).analyser("a.mp4", b"x", ligne=50,
                                                                    max_frames=10)
    assert r["analysis_id"] == 42 and r["by_class"] == {"car": 2, "truck": 1}


@pytest.fixture
def page(serveur, monkeypatch):
    """La page Streamlit, branchée sur l'API en mémoire."""
    http, aid = serveur
    monkeypatch.setattr("ui.client.requests.Session", lambda: http)
    monkeypatch.setenv("VEHICULES_API_URL", "http://testserver")
    at = AppTest.from_file(str(ROOT / "ui" / "app.py"), default_timeout=120)
    at.run()
    at.sidebar.text_input[1].set_value(CLE).run()
    assert not at.exception
    return at, aid


def test_page_a_les_onglets_du_tp3(page):
    at, _ = page
    assert [t.label for t in at.tabs] == ["Prédiction", "Données", "Assistant", "Signalement"]
    assert "API joignable" in at.sidebar.success[0].value


def test_onglet_donnees_lit_historique_alertes_et_explication(page):
    at, aid = page
    donnees = at.tabs[1]
    assert list(donnees.dataframe[0].value["id"]) == [aid]
    assert "1 alerte(s)" in " ".join(m.value for m in donnees.markdown)
    assert list(donnees.dataframe[1].value["event_type"]) == ["contresens"]
    assert any("contresens" in h.value.lower() for h in donnees.subheader)


def test_onglet_assistant_et_signalement(page):
    at, _ = page
    at.tabs[2].text_area[0].set_value("Comment un véhicule est-il compté sur la ligne ?")
    at.tabs[2].button[0].click().run()
    assert not at.exception
    assert any(c.value.startswith("Source : ") for c in at.tabs[2].caption)
    at.tabs[3].text_area[0].set_value("un camion roule à contresens")
    at.tabs[3].button[0].click().run()
    assert not at.exception and at.tabs[3].json[0].value
