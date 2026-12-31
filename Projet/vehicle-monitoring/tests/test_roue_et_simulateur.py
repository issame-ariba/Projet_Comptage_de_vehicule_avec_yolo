"""TP4 : la roue (wheel) se construit, contient le code et la commande, et s'installe.
TP7 : le simulateur de requêtes. TP8 : hit@1 et hit@3 de la recherche documentaire."""
import importlib.util
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from config import load_config
from src.rag import Chunk, Hit, RagIndex
from tools.evaluer_rag import evaluer, rang

ROOT = Path(__file__).resolve().parents[1]
CLE = "cle-operateur-test"


# ---------------------------------------------------------------- TP4 : wheel
@pytest.fixture(scope="module")
def roue(tmp_path_factory):
    dossier = tmp_path_factory.mktemp("roue")
    # setuptools déjà là (cas du .venv) : construction hors ligne ; sinon pip le télécharge
    isolation = [] if importlib.util.find_spec("setuptools") is None else ["--no-build-isolation"]
    subprocess.run([sys.executable, "-m", "pip", "wheel", str(ROOT), "--no-deps", *isolation,
                    "-q", "-w", str(dossier)], check=True, capture_output=True, cwd=ROOT)
    roues = list(dossier.glob("comptage_vehicules-*-py3-none-any.whl"))
    assert len(roues) == 1
    return roues[0]


def test_roue_contient_le_code_et_la_commande(roue):
    from src import __version__
    assert roue.name == f"comptage_vehicules-{__version__}-py3-none-any.whl"
    noms = set(zipfile.ZipFile(roue).namelist())
    assert {"config.py", "src/main.py", "src/detection.py", "api/main.py", "ui/client.py"} <= noms
    assert not any(n.startswith(("tests/", "models/", "videos/", "results/")) for n in noms)
    points = next(n for n in noms if n.endswith("entry_points.txt"))
    assert "comptage-vehicules = src.main:main" in zipfile.ZipFile(roue).read(points).decode()


def test_roue_installee_ailleurs_lance_la_commande(roue, tmp_path):
    cible = tmp_path / "site"
    subprocess.run([sys.executable, "-m", "pip", "install", "--no-deps", "-q", "--target",
                    str(cible), str(roue)], check=True, capture_output=True)
    # -I : ni le dossier courant ni PYTHONPATH ; seul le code installé est importé
    code = ("import sys; sys.path.insert(0, sys.argv[1]); sys.argv = ['comptage-vehicules', '--help'];"
            "import config; assert config.__file__.startswith(sys.path[0]), config.__file__;"
            "from src.main import main; main()")
    r = subprocess.run([sys.executable, "-I", "-c", code, str(cible)], cwd=tmp_path,
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env={**{k: v for k, v in os.environ.items() if k != "PYTHONPATH"},
                            "CUDA_VISIBLE_DEVICES": "-1"})
    assert r.returncode == 0, r.stderr[-2000:]
    assert "usage: comptage-vehicules" in r.stdout


# ---------------------------------------------------------------- TP7 : simulateur
class SansDelai:
    """TestClient (httpx) refuse « timeout » : ce délai ne sert qu'au vrai réseau."""

    def __init__(self, http):
        self.http = http

    def request(self, *args, timeout=None, **kwargs):
        return self.http.request(*args, **kwargs)


def test_simulateur_envoie_un_trafic_mele_et_stats_le_compte(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from api.main import app, get_config
    from tools.simulateur_requetes import simuler
    from ui.client import ApiClient
    monkeypatch.setenv("VEHICULES_API_KEY", CLE)
    cfg = load_config()
    cfg["output"]["db_path"] = str(tmp_path / "h.db")
    cfg["rag"]["index_dir"] = str(tmp_path / "index")
    app.dependency_overrides[get_config] = lambda: cfg
    try:
        client = ApiClient("http://testserver", CLE, session=SansDelai(TestClient(app)))
        avant = client.stats()
        rapport = simuler(client, n=40, graine=1)
    finally:
        app.dependency_overrides.clear()
    types = rapport["par_type"]
    assert sum(t["envoyees"] for t in types.values()) == 40
    assert types["sante"]["codes"] == {200: types["sante"]["envoyees"]}
    assert types["cle_fausse"]["codes"] == {401: types["cle_fausse"]["envoyees"]}
    assert types["question_invalide"]["codes"] == {422: types["question_invalide"]["envoyees"]}
    apres = rapport["stats_api"]
    assert apres["requests"] - avant["requests"] >= 41          # 40 + l'appel à /stats d'avant
    assert apres["by_status"].get("401", 0) >= types["cle_fausse"]["envoyees"]


# ---------------------------------------------------------------- TP8 : hit@k
def test_rang_du_bon_document():
    passages = [Hit(Chunk(i, "t", src, "t", "projet"), 1.0, i + 1)
                for i, src in enumerate(["a.md", "b.md", "docs\\c.md"])]
    assert rang("a.md", passages) == 1 and rang("docs/c.md", passages) == 3
    assert rang("z.md", passages) is None


def test_hit_at_1_et_3(tmp_path):
    cfg = load_config()["rag"]
    cfg["index_dir"] = str(tmp_path)
    scores = evaluer(RagIndex.build(cfg, ROOT))
    h1, n = map(int, scores["hit@1"].split("/"))
    h3, _ = map(int, scores["hit@3"].split("/"))
    assert h1 <= h3 <= n and h3 >= n - 1, scores
