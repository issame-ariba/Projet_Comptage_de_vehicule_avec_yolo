"""Non-régression de l'audit du 25/12/2026 (défaut D2) : la règle de comptage doit être
retrouvée dans la documentation réelle du projet.

Avant correction, « Comment le système décide-t-il qu'un véhicule a franchi la ligne de
comptage ? » répondait « Je n'ai pas trouvé d'information suffisante… Sources : aucune »
(meilleur score 0,067 < seuil 0,08) : aucun passage du README n'énonçait la règle.
L'index est construit dans un dossier temporaire à partir du vrai README ; l'index du
projet (results/rag_index) n'est pas touché.
"""
import json
from pathlib import Path

import pytest

from config import DEFAULT_CONFIG
from src import rag

ROOT = Path(__file__).resolve().parents[1]
QUESTION = "Comment le système décide-t-il qu'un véhicule a franchi la ligne de comptage ?"


@pytest.fixture(scope="module")
def readme_index(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("rag_readme")
    (tmp / "sources.json").write_text(json.dumps({"sources": [
        {"path": str(ROOT / "README.md"), "category": "technique", "title": "README du projet"}]}),
        encoding="utf-8")
    cfg = dict(DEFAULT_CONFIG["rag"], manifest=str(tmp / "sources.json"), index_dir=str(tmp / "index"))
    return rag.RagIndex.build(cfg, tmp)


def test_regle_de_comptage_retrouvee_dans_le_readme(readme_index):
    hits = readme_index.relevant(QUESTION)
    assert hits, "aucun passage au-dessus du seuil"
    best = hits[0].chunk.text
    assert "centre de sa boîte" in best and "une seule fois" in best


def test_reponse_rag_cite_le_readme(readme_index):
    reply = rag.answer(QUESTION, readme_index)
    text = reply.render()
    assert "pas trouvé d'information suffisante" not in text
    assert "README" in text
