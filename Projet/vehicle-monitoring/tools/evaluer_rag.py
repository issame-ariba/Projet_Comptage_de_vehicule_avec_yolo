"""Évaluation de l'assistant documentaire : bonne source retrouvée et refus hors corpus.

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
    trouvees = sum(q["source"] in {h.chunk.source.replace("\\", "/")
                                   for h in index.relevant(q["question"])} for q in questions)
    refus = sum(not index.relevant(q["question"]) for q in dehors)
    return {"source_retrouvee": f"{trouvees}/{len(questions)}",
            "refus_hors_corpus": f"{refus}/{len(dehors)}"}


if __name__ == "__main__":
    print(json.dumps(evaluer(RagIndex.build(load_config()["rag"], ROOT)), ensure_ascii=False))
