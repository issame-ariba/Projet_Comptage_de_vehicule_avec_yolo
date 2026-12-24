"""Tests du lien RAG <-> explicabilité (src/assistant.py).

Faits : événements réellement produits par la chaîne complète sur la scène
SYNTHÉTIQUE (tests/synthetic.py) et lus dans SQLite. Règles : petit corpus
Markdown écrit ici (pas une source réglementaire).
"""
import json

import pytest

from config import DEFAULT_CONFIG
from src import assistant, rag
from src.database import Database
from src.main import AnalysisSession
from tests.synthetic import FakeDetector, make_video, scene_config

RULES_MD = """# Règles du prototype

## Feu rouge
Une alerte de passage au feu rouge exige le franchissement de la ligne d'arrêt par le point au sol
pendant un feu rouge stabilisé, puis une confirmation sur plusieurs images.

## Vitesse indicative
Avec une calibration non vérifiée, un dépassement de la limite plus la marge pendant plusieurs
mesures consécutives est une vitesse indicative, pas un excès de vitesse.
"""


@pytest.fixture
def setup(tmp_path):
    cfg = scene_config(tmp_path)
    AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=FakeDetector()).run()
    (tmp_path / "regles.md").write_text(RULES_MD, encoding="utf-8")
    (tmp_path / "sources.json").write_text(json.dumps(
        {"sources": [{"path": str(tmp_path / "regles.md"), "category": "technique"}]}), encoding="utf-8")
    rag_cfg = dict(DEFAULT_CONFIG["rag"], manifest=str(tmp_path / "sources.json"),
                   index_dir=str(tmp_path / "index"))
    index = rag.RagIndex.build(rag_cfg, tmp_path)
    db = Database(cfg["output"]["db_path"])
    yield db, index
    db.close()


@pytest.mark.parametrize("question, refs", [
    ("Pourquoi le véhicule ID 7 a-t-il reçu une alerte ?", {"vehicle": 7, "event": None, "analysis": None}),
    ("pourquoi le vehicule 12 ?", {"vehicle": 12, "event": None, "analysis": None}),
    ("Explique l'événement n° 4", {"vehicle": None, "event": 4, "analysis": None}),
    ("Et le camion #3 dans l'analyse 2 ?", {"vehicle": 3, "event": None, "analysis": 2}),
    ("Comment fonctionne la règle du feu rouge ?", {"vehicle": None, "event": None, "analysis": None}),
])
def test_references_dans_la_question(question, refs):
    assert assistant.parse_references(question) == refs


def test_pourquoi_le_vehicule_a_recu_une_alerte(setup):
    db, index = setup
    reply = assistant.ask("Pourquoi le véhicule ID 2 a-t-il reçu une alerte ?", db, index)
    titles = [e.title for e in reply.facts]
    # ordre chronologique des événements enregistrés
    assert titles == ["Vitesse indicative — véhicule ID 2", "Passage potentiel au feu rouge — véhicule ID 2"]
    text = reply.render()
    assert text.index("1. FAITS") < text.index("2. RÈGLES")
    assert "image 49, t = 4.90 s" in text                         # fait issu de SQLite
    assert reply.documents.sources and all(h.chunk.source.endswith("regles.md")
                                           for h in reply.documents.sources)
    assert rag.ALERT_DISCLAIMER in reply.documents.warnings


def test_vehicule_suivi_sans_alerte(setup):
    db, index = setup
    reply = assistant.ask("Le véhicule 1 a-t-il une alerte ?", db, index)
    assert "AUCUNE alerte" in reply.facts_note
    assert reply.facts[0].title == "Suivi du véhicule ID 1"
    assert reply.documents is None and "aucune règle n'est recherchée" in reply.documents_note


def test_vehicule_ou_evenement_inconnu(setup):
    db, index = setup
    reply = assistant.ask("Pourquoi le véhicule 99 est-il signalé ?", db, index)
    assert reply.facts == [] and "Aucune donnée sur le véhicule ID 99" in reply.facts_note
    assert reply.documents is None
    reply = assistant.ask("Explique l'événement n° 999", db, index)
    assert reply.facts == [] and "Aucun événement n° 999" in reply.facts_note
    reply = assistant.ask("Pourquoi le véhicule 2 dans l'analyse 42 ?", db, index)
    assert "Aucune analyse n° 42" in reply.facts_note


def test_evenement_par_numero(setup):
    db, index = setup
    red = next(e for e in db.list_events() if e["event_type"] == "red_light")
    reply = assistant.ask(f"Explique l'événement n° {red['id']}", db, index)
    assert [e.title for e in reply.facts] == ["Passage potentiel au feu rouge — véhicule ID 2"]


def test_question_generale_sans_faits(setup):
    db, index = setup
    reply = assistant.ask("Quand une vitesse est-elle indicative ?", db, index)
    assert reply.facts == [] and reply.facts_note == ""
    assert reply.documents.sources[0].chunk.section == "Vitesse indicative"
    assert "FAITS" not in reply.render()


def test_sans_index_ou_sans_historique(setup):
    db, _ = setup
    reply = assistant.ask("Pourquoi le véhicule ID 2 a-t-il reçu une alerte ?", db, None)
    assert len(reply.facts) == 2 and "Index documentaire non construit" in reply.documents_note
    reply = assistant.ask("Pourquoi le véhicule ID 2 ?", None, None)
    assert "Historique indisponible" in reply.facts_note


def test_les_faits_ne_viennent_jamais_du_modele_de_langage(setup):
    db, index = setup

    class Liar:
        def generate(self, prompt):
            return "Le véhicule roulait à 140 km/h et a grillé trois feux [1]."
    reply = assistant.ask("Pourquoi le véhicule ID 2 a-t-il reçu une alerte ?", db, index, Liar())
    facts = "\n".join(e.render() for e in reply.facts)
    assert "140" not in facts and "trois feux" not in facts
    assert "image 49" in facts
    assert reply.documents.mode == "llm"                          # ne concerne que la partie « règles »
