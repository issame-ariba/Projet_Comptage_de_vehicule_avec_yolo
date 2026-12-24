"""Tests de l'assistant documentaire (RAG).

Les documents sont SYNTHÉTIQUES (PDF fabriqués par tests/pdf_factory.py,
Markdown écrits ici) : ils vérifient la chaîne d'ingestion, de recherche et de
citation. Ils ne constituent pas une source réglementaire. Un seul test lit
les vrais documents du projet (README.md) pour vérifier le manifeste livré.
"""
import json

import numpy as np
import pytest

from config import DEFAULT_CONFIG, PROJECT_ROOT, ConfigError, _deep_merge, validate_config
from src import rag
from tests.pdf_factory import make_pdf

REG_PAGES = [
    "1. Objet\nCe document décrit la procédure de contrôle des carrefours à feux.",
    "2. Feu rouge\nUn conducteur doit marquer l'arrêt devant la ligne d'arrêt lorsque le feu est rouge.\n"
    "Le franchissement de la ligne pendant le rouge est relevé par l'agent.",
    "3. Vitesse\nLa vitesse est mesurée par un cinémomètre homologué et vérifié chaque année.",
]
TECH_MD = """# Manuel technique

## Calibration
La calibration du sol utilise quatre points image et les dimensions réelles du rectangle.
Le statut calibration_status vaut verified ou unverified.

## Congestion
La congestion est signalée quand la densité est élevée et la vitesse moyenne faible
pendant une durée minimale.
"""


def rag_cfg(tmp_path, **over):
    cfg = dict(DEFAULT_CONFIG["rag"])
    cfg.update(manifest=str(tmp_path / "sources.json"), index_dir=str(tmp_path / "index"))
    cfg.update(over)
    return cfg


def make_corpus(tmp_path, regulatory=True, extra=None):
    docs = tmp_path / "docs"
    (docs / "reg").mkdir(parents=True)
    (docs / "tech").mkdir()
    (docs / "tech" / "manuel.md").write_text(TECH_MD, encoding="utf-8")
    (docs / "tech" / "_A_LIRE.txt").write_text("note ignorée feu rouge vitesse calibration", encoding="utf-8")
    (docs / "tech" / "image.png").write_bytes(b"\x89PNG")              # extension ignorée
    if regulatory:
        make_pdf(docs / "reg" / "procedure.pdf", REG_PAGES)
    sources = [{"path": str(docs / "tech"), "category": "technique"},
               {"path": str(docs / "reg"), "category": "reglementaire"}] + (extra or [])
    (tmp_path / "sources.json").write_text(json.dumps({"sources": sources}), encoding="utf-8")
    return docs


@pytest.fixture
def index(tmp_path):
    make_corpus(tmp_path)
    return rag.RagIndex.build(rag_cfg(tmp_path), tmp_path)


# ---------------------------------------------------------------- extraction
def test_extraction_pdf_pages_sections_et_accents(tmp_path):
    pdf = make_pdf(tmp_path / "a.pdf", REG_PAGES)
    pages = rag.extract_pdf(pdf)
    assert [p for p, _, _ in pages] == [1, 2, 3]
    assert [s for _, s, _ in pages] == ["1. Objet", "2. Feu rouge", "3. Vitesse"]
    assert "marquer l'arrêt" in pages[1][2] and "cinémomètre" in pages[2][2]


def test_pdf_illisible_signale_sans_bloquer_les_autres(tmp_path):
    make_corpus(tmp_path)
    (tmp_path / "docs" / "reg" / "casse.pdf").write_bytes(b"%PDF-1.4 ceci n'est pas un pdf")
    idx = rag.RagIndex.build(rag_cfg(tmp_path), tmp_path)
    docs = {d["path"].split("/")[-1]: d for d in idx.store.meta["documents"]}
    assert docs["casse.pdf"]["status"] == "erreur" and "illisible" in docs["casse.pdf"]["error"]
    assert docs["procedure.pdf"]["status"] == "indexé" and docs["procedure.pdf"]["pages"] == 3
    assert docs["manuel.md"]["status"] == "indexé"


def test_markdown_par_section_sans_titre_de_document():
    blocks = rag.extract_markdown(TECH_MD + "\n```\n# pas un titre\n```\n### Sous-partie\ntexte final ici\n")
    sections = [s for s, _ in blocks]
    assert sections[0] == "Calibration" and sections[1] == "Congestion"
    assert sections[-1] == "Congestion > Sous-partie"
    assert any("# pas un titre" in t for _, t in blocks)        # bloc de code conservé


def test_decoupage_taille_recouvrement_et_frontieres():
    words = " ".join(f"mot{i}" for i in range(600))
    pieces = rag.split_text(words, size=300, overlap=60)
    assert len(pieces) > 5 and all(len(p) <= 300 for p in pieces)
    assert all(p.startswith("mot") for p in pieces)              # jamais coupé dans un mot
    for a, b in zip(pieces, pieces[1:]):
        assert a.split()[-1] in b or a.split()[-2] in b           # recouvrement
    joined = set(" ".join(pieces).split())
    assert joined == set(words.split())                          # rien n'est perdu
    assert rag.split_text("", 300, 60) == []


# ---------------------------------------------------------------- manifeste
def test_manifeste_absent_invalide_et_documents_manquants(tmp_path):
    with pytest.raises(rag.RagError, match="introuvable"):
        rag.load_manifest(tmp_path / "absent.json", tmp_path)
    (tmp_path / "m.json").write_text("{pas du json", encoding="utf-8")
    with pytest.raises(rag.RagError, match="illisible"):
        rag.load_manifest(tmp_path / "m.json", tmp_path)
    (tmp_path / "m.json").write_text(json.dumps({"sources": [{"path": "x", "category": "loi"}]}),
                                     encoding="utf-8")
    with pytest.raises(rag.RagError, match="catégorie"):
        rag.load_manifest(tmp_path / "m.json", tmp_path)
    make_corpus(tmp_path, extra=[{"path": str(tmp_path / "manquant.pdf"), "category": "pedagogique"}])
    sources, missing = rag.load_manifest(tmp_path / "sources.json", tmp_path)
    names = sorted(s.path.name for s in sources)
    assert names == ["manuel.md", "procedure.pdf"]               # « _A_LIRE » et .png ignorés
    assert missing == [{"path": str(tmp_path / "manquant.pdf"), "category": "pedagogique"}]
    idx = rag.RagIndex.build(rag_cfg(tmp_path), tmp_path)
    assert idx.store.meta["missing"] == missing


# ---------------------------------------------------------------- embeddings
def test_embeddings_tfidf_normalises_et_racinisation():
    emb = rag.TfidfEmbedder().fit(["les vitesses des véhicules", "le feu rouge du carrefour",
                                   "calibration du sol"])
    m = emb.embed(["la vitesse du véhicule", "feu rouge", "recette de cuisine"])
    assert np.allclose(np.linalg.norm(m[:2], axis=1), 1.0, atol=1e-5)
    assert not m[2].any()                                        # aucun terme connu -> vecteur nul
    docs = emb.embed(["les vitesses des véhicules", "le feu rouge du carrefour"])
    assert float(m[0] @ docs[0]) > 0.5 > float(m[0] @ docs[1])  # « vitesse » ~ « vitesses »
    assert rag.stem("franchissements") == rag.stem("franchissement")
    with pytest.raises(rag.RagError):
        rag.TfidfEmbedder().embed(["x"])


def test_embeddings_ollama_indisponible_message_clair():
    emb = rag.OllamaEmbedder("bge-m3", "http://127.0.0.1:9", timeout=2)
    with pytest.raises(rag.RagError, match="Ollama indisponibles"):
        emb.embed(["test"])


# ---------------------------------------------------------------- base vectorielle
def test_base_vectorielle_sauvegarde_rechargement_et_filtre(index, tmp_path):
    loaded = rag.RagIndex.load(rag_cfg(tmp_path), tmp_path)
    assert len(loaded.store.chunks) == len(index.store.chunks) > 0
    q = "arrêt devant la ligne quand le feu est rouge"
    assert [(h.chunk.source, h.chunk.page) for h in loaded.search(q, 3)] == \
           [(h.chunk.source, h.chunk.page) for h in index.search(q, 3)]
    hits = loaded.search(q, 5, categories=["technique"])
    assert hits and all(h.chunk.category == "technique" for h in hits)
    scores = [h.score for h in loaded.search(q, 5)]
    assert scores == sorted(scores, reverse=True)


def test_index_absent_corrompu_ou_incompatible(tmp_path, index):
    with pytest.raises(rag.RagError, match="absent"):
        rag.RagIndex.load(rag_cfg(tmp_path, index_dir=str(tmp_path / "vide")), tmp_path)
    with pytest.raises(rag.RagError, match="Reconstruisez"):
        rag.RagIndex.load(rag_cfg(tmp_path, embedding_backend="ollama"), tmp_path)
    (tmp_path / "index" / "chunks.json").write_text("[{", encoding="utf-8")
    with pytest.raises(rag.RagError, match="corrompu"):
        rag.RagIndex.load(rag_cfg(tmp_path), tmp_path)


# ---------------------------------------------------------------- recherche et citations
def test_recherche_cite_fichier_page_et_section(index):
    hits = index.relevant("Que doit faire un conducteur devant la ligne d'arrêt au feu rouge ?")
    top = hits[0].chunk
    assert top.source.endswith("procedure.pdf") and top.page == 2 and top.section == "2. Feu rouge"
    assert top.category == "reglementaire"
    assert "page 2" in top.citation() and "2. Feu rouge" in top.citation()
    hits = index.relevant("Comment fonctionne la calibration du sol ?")
    assert hits[0].chunk.source.endswith("manuel.md") and hits[0].chunk.section == "Calibration"
    assert hits[0].chunk.page is None


def test_reponse_extractive_avec_sources(index):
    a = rag.answer("Comment est mesurée la vitesse ?", index)
    assert a.mode == "extractif" and a.sufficient
    assert a.sources[0].chunk.page == 3 and "[1]" in a.text
    text = a.render()
    assert "Aucune réponse n'est rédigée" in text and "Réglementaire" in text and "page 3" in text


def test_question_sans_reponse_aucune_source(index):
    a = rag.answer("Quelle est la recette de la tarte aux pommes ?", index)
    assert a.mode == "aucune_source" and not a.sufficient and a.sources == []
    assert a.text == rag.NO_ANSWER_TEXT
    assert "Sources : aucune" in a.render()
    with pytest.raises(rag.RagError):
        rag.answer("   ", index)


def test_index_vide_aucune_source(tmp_path):
    (tmp_path / "sources.json").write_text(json.dumps({"sources": []}), encoding="utf-8")
    idx = rag.RagIndex.build(rag_cfg(tmp_path), tmp_path)
    assert idx.store.meta["chunk_count"] == 0
    assert rag.answer("feu rouge", idx).mode == "aucune_source"


def test_distinction_reglementaire_et_avertissements(tmp_path):
    make_corpus(tmp_path, regulatory=False)
    idx = rag.RagIndex.build(rag_cfg(tmp_path), tmp_path)
    a = rag.answer("Quelle sanction pour une congestion avec vitesse moyenne faible ?", idx)
    assert rag.NO_REGULATION_WARNING in a.warnings
    assert all(h.chunk.category == "technique" for h in a.sources)


def test_document_reglementaire_present_pas_d_avertissement(index):
    a = rag.answer("Quelle est la règle légale du feu rouge devant la ligne d'arrêt ?", index)
    assert rag.NO_REGULATION_WARNING not in a.warnings
    assert rag.ALERT_DISCLAIMER in a.warnings                   # alerte != infraction
    assert a.sources[0].chunk.category == "reglementaire"


# ---------------------------------------------------------------- génération (LLM simulé)
class FakeGenerator:
    def __init__(self, text=None, error=None):
        self.text, self.error, self.prompts = text, error, []

    def generate(self, prompt):
        self.prompts.append(prompt)
        if self.error:
            raise rag.RagError(self.error)
        return self.text


def test_llm_citations_valides(index):
    gen = FakeGenerator("Le conducteur doit s'arrêter devant la ligne d'arrêt [1].")
    a = rag.answer("Que faire devant la ligne d'arrêt au feu rouge ?", index, gen)
    assert a.mode == "llm" and [h.rank for h in a.sources] == [1]
    prompt = gen.prompts[0]
    assert "uniquement à partir des passages" in prompt and "[1]" in prompt
    assert "alerte potentielle" in prompt


@pytest.mark.parametrize("text", ["Le conducteur doit s'arrêter devant la ligne [9].",
                                  "Le conducteur doit marquer l'arrêt devant la ligne, sans citation."])
def test_llm_citations_invalides_repli_extractif(index, text):
    a = rag.answer("Que faire devant la ligne d'arrêt au feu rouge ?", index, FakeGenerator(text))
    assert a.mode == "extractif" and any("ne cite pas correctement" in w for w in a.warnings)
    assert text not in a.render()


@pytest.mark.parametrize("text", ["[1]", "[1] [2].", ""])
def test_llm_reponse_vide_refusee(index, text):
    a = rag.answer("Que faire devant la ligne d'arrêt au feu rouge ?", index, FakeGenerator(text))
    assert a.mode == "extractif" and any("pas produit de réponse exploitable" in w for w in a.warnings)


def test_llm_information_insuffisante_et_panne(index):
    a = rag.answer("Que faire devant la ligne d'arrêt ?", index,
                   FakeGenerator("Information insuffisante dans les documents."))
    assert a.mode == "aucune_source" and a.sources == []
    a = rag.answer("Que faire devant la ligne d'arrêt ?", index, FakeGenerator(error="serveur arrêté"))
    assert a.mode == "extractif" and any("serveur arrêté" in w for w in a.warnings)


def test_generateur_selon_la_configuration():
    assert rag.make_generator(DEFAULT_CONFIG["rag"]) is None          # défaut : pas de LLM
    gen = rag.make_generator({**DEFAULT_CONFIG["rag"], "llm_backend": "ollama"})
    assert isinstance(gen, rag.OllamaGenerator) and gen.model == "qwen2.5:1.5b"
    with pytest.raises(rag.RagError, match="indisponible"):
        rag.OllamaGenerator(url="http://127.0.0.1:9", timeout=2).generate("test")


# ---------------------------------------------------------------- configuration et sources livrées
@pytest.mark.parametrize("key, bad", [
    ("embedding_backend", "openai"), ("llm_backend", "gpt"), ("top_k", 0), ("top_k", True),
    ("chunk_size", 50), ("chunk_overlap", 600), ("min_score", 1.5), ("manifest", ""),
])
def test_validation_configuration_rag(key, bad):
    cfg = _deep_merge(DEFAULT_CONFIG, {"rag": {key: bad}})
    with pytest.raises(ConfigError, match=f"rag.{key}"):
        validate_config(cfg)


def test_manifeste_du_projet_categories_et_readme(tmp_path):
    """Manifeste livré : README indexé en « technique », dossiers réglementaire et
    pédagogique vides (aucun texte inventé), rapports historiques exclus."""
    cfg = rag_cfg(tmp_path, manifest=str(PROJECT_ROOT / "docs" / "rag" / "sources.json"))
    sources, missing = rag.load_manifest(cfg["manifest"], PROJECT_ROOT)
    cats = {s.rel: s.category for s in sources}
    assert cats["README.md"] == "technique"
    assert not any(c in ("reglementaire", "pedagogique") for c in cats.values())
    assert not any("RAPPORT" in r or "AUDIT" in r for r in cats)
    assert missing == []
    idx = rag.RagIndex.build(cfg, PROJECT_ROOT)
    hits = idx.relevant("Quelles conditions déclenchent une alerte de feu rouge ?")
    assert hits and hits[0].chunk.source == "README.md"
    assert "Règles d'infraction" in hits[0].chunk.section
