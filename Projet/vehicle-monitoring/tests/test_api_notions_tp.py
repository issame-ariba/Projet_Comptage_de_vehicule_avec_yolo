"""API : notions TP ajoutées le 31/12/2026 — CORS (TP2), route /incident (TP9),
route d'explication d'une alerte (TP10). Sans YOLO ni Ollama : base SQLite temporaire."""
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from api.main import app, get_config, get_llm, get_session_factory  # noqa: E402
from config import load_config  # noqa: E402
from src.database import Database  # noqa: E402

CLE = {"X-API-Key": "cle-operateur-test"}


@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.setenv("VEHICULES_API_KEY", CLE["X-API-Key"])
    monkeypatch.setenv("VEHICULES_ADMIN_KEY", "cle-admin-test")
    cfg = load_config()
    cfg["output"]["db_path"] = str(tmp_path / "h.db")
    with Database(tmp_path / "h.db") as db:
        aid = db.create_analysis("rue.mp4", fps=25, config={"speed_limit_kmh": 50})
        eid = db.insert_event(aid, {"event_type": "wrong_way", "track_id": 7,
                                    "vehicle_class": "car", "timestamp": 3.2, "frame": 80,
                                    "details": {"direction": "up", "expected": "down"}})
        db.finish_analysis(aid, "completed", {"total": 1, "by_class": {"car": 1}})
    app.dependency_overrides[get_config] = lambda: cfg
    app.dependency_overrides[get_session_factory] = lambda: None
    yield TestClient(app), aid, eid
    app.dependency_overrides.clear()


def test_cors_autorise_l_interface_streamlit_et_refuse_les_autres(base):
    client = base[0]
    pre = {"Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "X-API-Key"}
    ok = client.options("/v1/analyses", headers={"Origin": "http://localhost:8501", **pre})
    assert ok.headers["access-control-allow-origin"] == "http://localhost:8501"
    non = client.options("/v1/analyses", headers={"Origin": "http://pirate.example", **pre})
    assert "access-control-allow-origin" not in non.headers


def test_incident_est_le_meme_traitement_que_signalement(base):
    client = base[0]
    app.dependency_overrides[get_llm] = lambda: lambda consigne: (
        '{"evenement": "feu_rouge", "vehicule": "car", "urgence": 2}')
    r = client.post("/v1/incident", json={"message": "voiture au feu rouge"}, headers=CLE)
    assert r.status_code == 200 and r.json()["evenement"] == "feu_rouge"
    assert client.post("/v1/incident", json={"message": "x"}, headers=CLE).status_code == 422
    assert client.post("/v1/incident", json={"message": "voiture au feu"}).status_code == 401


def test_explication_d_une_alerte(base):
    client, aid, eid = base
    r = client.get(f"/v1/analyses/{aid}/events/{eid}/explication", headers=CLE)
    assert r.status_code == 200
    e = r.json()
    assert "contresens" in e["title"].lower() and e["conclusion"] and e["limits"]
    assert {i["kind"] for i in e["items"]} and all(i["label"] for i in e["items"])
    assert "events (SQLite)" in e["data_sources"]


def test_explication_erreurs(base):
    client, aid, eid = base
    assert client.get(f"/v1/analyses/{aid}/events/{eid}/explication").status_code == 401
    assert client.get(f"/v1/analyses/{aid}/events/999/explication", headers=CLE).status_code == 404
    assert client.get(f"/v1/analyses/999/events/{eid}/explication", headers=CLE).status_code == 404


def test_routes_documentees_dans_openapi(base):
    chemins = base[0].get("/openapi.json").json()["paths"]
    assert {"/v1/incident", "/v1/signalement", "/v1/question",
            "/v1/analyses/{analysis_id}/events/{event_id}/explication"} <= set(chemins)
