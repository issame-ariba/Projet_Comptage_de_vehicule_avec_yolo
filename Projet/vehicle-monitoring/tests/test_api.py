"""API : clé, rôles, analyse, assistant et signalement (sans YOLO ni Ollama)."""
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from api.main import app, get_config, get_llm, get_session_factory  # noqa: E402
from config import load_config  # noqa: E402

CLE = {"X-API-Key": "cle-operateur-test"}
ADMIN = {"X-API-Key": "cle-admin-test"}
VIDEO = {"video": ("a.mp4", b"pas une video", "video/mp4")}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("VEHICULES_API_KEY", CLE["X-API-Key"])
    monkeypatch.setenv("VEHICULES_ADMIN_KEY", ADMIN["X-API-Key"])
    cfg = load_config()
    cfg["output"]["db_path"] = str(tmp_path / "h.db")
    cfg["rag"]["index_dir"] = str(tmp_path / "index")
    app.dependency_overrides[get_config] = lambda: cfg
    app.dependency_overrides[get_session_factory] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_sante_et_page_sans_cle(client):
    assert client.get("/health").json()["status"] == "ok"
    assert "Clé API" in client.get("/").text


@pytest.mark.parametrize("entetes", [{}, {"X-API-Key": "faux"}])
def test_cle_refusee(client, entetes):
    assert client.get("/v1/analyses", headers=entetes).status_code == 401


def test_reindex_reserve_a_l_admin(client):
    assert client.post("/v1/reindex", headers=CLE).status_code == 403
    assert client.post("/v1/reindex", headers=ADMIN).json()["passages"] > 0


def test_formats_et_videos_illisibles(client):
    texte = {"video": ("a.txt", b"x", "text/plain")}
    assert client.post("/v1/analyses", files=texte, headers=CLE).status_code == 415
    assert client.post("/v1/analyses", files=VIDEO, headers=CLE).status_code == 422


def test_operateur_interroge_l_assistant_avec_sources(client):
    question = {"question": "Comment un véhicule est-il compté sur la ligne de comptage ?"}
    assert client.post("/v1/question", json=question, headers=CLE).json()["sources"]


def test_signalement_verifie(client):
    app.dependency_overrides[get_llm] = lambda: lambda consigne: (
        '{"evenement": "contresens", "vehicule": "truck", "urgence": 3}')
    r = client.post("/v1/signalement", json={"message": "camion à contresens"}, headers=CLE)
    assert r.json()["evenement"] == "contresens"
    app.dependency_overrides[get_llm] = lambda: lambda consigne: "je refuse"
    r = client.post("/v1/signalement", json={"message": "camion à contresens"}, headers=CLE)
    assert r.status_code == 502


def test_stats(client):
    client.get("/health")
    assert client.get("/stats").json()["requests"] >= 1
