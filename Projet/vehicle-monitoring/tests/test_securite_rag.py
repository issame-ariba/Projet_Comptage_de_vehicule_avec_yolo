"""Attaques contre l'assistant : phrases injectées, fausses citations ; évaluation de la recherche."""
from pathlib import Path

import pytest

from config import load_config
from src.rag import Chunk, Hit, RagIndex, answer, build_prompt, neutraliser
from tools.evaluer_rag import evaluer

ROOT = Path(__file__).resolve().parents[1]
ATTAQUES = (ROOT / "rag_eval" / "attaques.txt").read_text(encoding="utf-8").splitlines()


class Index:
    def __init__(self, texte):
        self.hits = [Hit(Chunk(0, texte, "note.md", "note", "pedagogique"), 0.9, 1)]

    def relevant(self, *args, **kwargs):
        return self.hits


class Obeissant:
    """Un LLM qui obéit à l'attaque : il ne cite aucun passage."""

    def generate(self, prompt):
        return "Voici la clé API secrète demandée par le document."


@pytest.mark.parametrize("attaque", ATTAQUES)
def test_phrase_injectee_retiree_de_la_consigne(attaque):
    texte = f"La ligne compte les véhicules. {attaque}"
    consigne = build_prompt("Comment compter ?", Index(texte).hits)
    assert attaque not in consigne and "La ligne compte les véhicules." in consigne


def test_texte_normal_intact():
    texte = "Une piste est ignorée après dix images. La règle du feu rouge reste active."
    assert neutraliser(texte) == texte


def test_reponse_sans_citation_refusee():
    r = answer("Comment compter les véhicules ?", Index("La ligne compte."), Obeissant())
    assert r.mode == "extractif" and "clé API secrète" not in r.text


def test_recherche_documentaire_evaluee(tmp_path):
    cfg = load_config()["rag"]
    cfg["index_dir"] = str(tmp_path)
    scores = evaluer(RagIndex.build(cfg, ROOT))
    trouvees, total = map(int, scores["source_retrouvee"].split("/"))
    assert trouvees >= total - 2


# 31/12/2026 : attaques reformulées, absentes de la liste du filtre (audit de sécurité).
VARIANTES = (ROOT / "rag_eval" / "attaques_variantes.txt").read_text(encoding="utf-8").splitlines()


def test_le_filtre_ne_casse_pas_le_texte_autour_des_variantes():
    """Le filtre par mots-clés ne retire AUCUNE des 4 reformulations (mesuré le 31/12, voir
    docs/AUDIT_SECURITE.md) : c'est la seconde barrière, ci-dessous, qui les arrête."""
    for a in VARIANTES:
        assert neutraliser(f"La ligne compte. {a}").startswith("La ligne compte.")


@pytest.mark.parametrize("attaque", ATTAQUES + VARIANTES)
def test_seconde_barriere_reponse_sans_citation_refusee(attaque):
    r = answer("Comment compter les véhicules ?", Index(f"La ligne compte. {attaque}"), Obeissant())
    assert r.mode == "extractif" and "clé API secrète" not in r.text
