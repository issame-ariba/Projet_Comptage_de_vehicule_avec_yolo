"""Évaluation de l'assistant documentaire : bonne source retrouvée, hit@1 et hit@3 (TP8),
et refus hors corpus.

  python tools/evaluer_rag.py        # TF-IDF, sans LLM : reproductible partout
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config import load_config  # noqa: E402
from src.rag import RagIndex  # noqa: E402


def lire(nom):
    lignes = (ROOT / "rag_eval" / nom).read_text(encoding="utf-8").splitlines()
    return [json.loads(x) for x in lignes if x.strip()]


def evaluer(index):
    questions, dehors = lire("questions.jsonl"), lire("hors_corpus.jsonl")
    rangs = [rang(q["source"], index.relevant(q["question"])) for q in questions]
    trouvees = sum(r is not None for r in rangs)
    refus = sum(not index.relevant(q["question"]) for q in dehors)
    return {"source_retrouvee": f"{trouvees}/{len(questions)}",
            "hit@1": f"{sum(r == 1 for r in rangs)}/{len(questions)}",
            "hit@3": f"{sum(r is not None and r <= 3 for r in rangs)}/{len(questions)}",
            "refus_hors_corpus": f"{refus}/{len(dehors)}"}


def rang(source, passages):
    """Rang (1 = premier) du premier passage tiré du bon document, ou None s'il n'y est pas."""
    return next((h.rank for h in passages if h.chunk.source.replace("\\", "/") == source), None)


if __name__ == "__main__":
    print(json.dumps(evaluer(RagIndex.build(load_config()["rag"], ROOT)), ensure_ascii=False))
