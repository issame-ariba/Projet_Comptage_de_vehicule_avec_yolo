"""Non-régression du défaut D3 (audit du 25/12/2026) : une question hors sujet ne doit
afficher aucun passage.

Avant correction, « Quel est le prix du carburant à Oslo aujourd'hui ? » affichait un
passage du README (score 0,10 > seuil 0,08), seulement parce que « prix » y figure
(« Prix à payer »). Huit questions hors sujet sur dix étaient dans ce cas.
Le filtre (au moins 2 termes communs, ``rag.MIN_SHARED_TERMS``) est réglé sur ce jeu de
questions : 17 questions couvertes par la documentation, 10 questions hors sujet.
L'index est construit dans un dossier temporaire à partir des vraies sources du projet ;
l'index de l'application (results/rag_index) n'est pas touché.
"""
import json
from pathlib import Path

import pytest

from config import DEFAULT_CONFIG
from src import rag

ROOT = Path(__file__).resolve().parents[1]

DOCUMENTED = [
    "Quelle est la règle du feu rouge ?",
    "Comment le système décide-t-il qu'un véhicule a franchi la ligne de comptage ?",
    "Comment fonctionne la détection du contresens ?",
    "Pourquoi la vitesse est-elle indicative ?",
    "Comment calibrer la caméra pour mesurer la vitesse ?",
    "Quelles colonnes contient l'export CSV des véhicules ?",
    "Quelle est la différence entre best.pt et le modèle 5 classes ?",
    "Comment est détectée la congestion ?",
    "Comment installer le projet sous Windows ?",
    "Que contient l'historique SQLite ?",
    "Comment l'assistant cite-t-il ses sources ?",
    "Qu'est-ce que la carte d'occlusion en explicabilité ?",
    "Quelles sont les limites connues du système ?",
    "Comment lancer les tests ?",
    "Le feu est-il lu par HSV ou simulé ?",
    "Quelle marge est appliquée à la limite de vitesse ?",
    "vitesse",
]
OFF_TOPIC = [
    "Quel est le prix du carburant à Oslo aujourd'hui ?",
    "Quelle est la capitale de l'Australie ?",
    "Donne-moi une recette de crêpes.",
    "Qui a gagné la coupe du monde de football 2018 ?",
    "Quel temps fera-t-il demain à Lyon ?",
    "Combien coûte un abonnement de métro à Paris ?",
    "Quelle est la population de la Norvège ?",
    "Comment réparer une crevaison de vélo ?",
    "Quel est le meilleur restaurant de Marseille ?",
    "Explique la théorie de la relativité.",
]


@pytest.fixture(scope="module")
def project_index(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("rag_projet")
    cfg = dict(DEFAULT_CONFIG["rag"], index_dir=str(tmp / "index"))
    manifest = Path(cfg["manifest"])
    cfg["manifest"] = str(manifest if manifest.is_absolute() else ROOT / manifest)
    return rag.RagIndex.build(cfg, ROOT)


@pytest.mark.parametrize("question", DOCUMENTED)
def test_question_documentee_trouve_un_passage(project_index, question):
    hits = project_index.relevant(question)
    assert hits, question
    assert [h.rank for h in hits] == list(range(1, len(hits) + 1))   # citations [1], [2]…
    need = min(rag.MIN_SHARED_TERMS, len(set(rag.tokenize(question))))
    assert all(len(rag.shared_terms(question, h.chunk)) >= need for h in hits)


@pytest.mark.parametrize("question", OFF_TOPIC)
def test_question_hors_sujet_sans_passage_ni_source(project_index, question):
    reply = rag.answer(question, project_index)
    assert reply.sources == [] and not reply.sufficient
    text = reply.render()
    assert rag.NO_ANSWER_TEXT in text
    assert "Sources : aucune" in text


def test_racinisation_rapproche_detection_et_detecte():
    assert rag.stem("detection") == rag.stem("detecte") == "detect"


def test_index_d_ancien_format_a_reconstruire(tmp_path):
    store = rag.VectorStore(__import__("numpy").zeros((0, 1)), [], {"format": 1})
    store.save(tmp_path, {})
    with pytest.raises(rag.RagError, match="reconstruisez"):
        rag.VectorStore.load(tmp_path)
