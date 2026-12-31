"""Simulateur de requêtes (TP7) : un trafic réaliste envoyé à l'API, puis ce que /stats en a vu.

  python -m uvicorn api.main:app                       # dans un autre terminal
  python tools/simulateur_requetes.py --n 50 --cle <VEHICULES_API_KEY>

Mélange : santé, historique, questions de rag_eval/questions.jsonl, et une part de requêtes
volontairement fautives (clé fausse -> 401, question trop courte -> 422) pour vérifier que le
journal et /stats comptent bien les erreurs. Aucune vidéo n'est envoyée : pas de calcul YOLO.
"""
import argparse
import json
import random
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ui.client import URL_DEFAUT, ApiClient, ApiError  # noqa: E402

POIDS = {"sante": 3, "historique": 3, "question": 3, "cle_fausse": 1, "question_invalide": 1}


def questions():
    lignes = (ROOT / "rag_eval" / "questions.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(x)["question"] for x in lignes if x.strip()]


def simuler(client, n=30, graine=0, pause_s=0.0):
    """Envoie ``n`` requêtes tirées au sort ; rend codes et durées par type, et /stats."""
    hasard, qs = random.Random(graine), questions()
    fausse = ApiClient(client.base_url, "cle-fausse", client.timeout, client.http)
    actions = {
        "sante": client.sante,
        "historique": client.analyses,
        "question": lambda: client.question(hasard.choice(qs)),
        "cle_fausse": fausse.analyses,
        "question_invalide": lambda: client.question("?"),
    }
    noms = list(POIDS)
    codes, durees = defaultdict(Counter), defaultdict(list)
    for _ in range(n):
        nom = hasard.choices(noms, weights=[POIDS[k] for k in noms])[0]
        debut = time.perf_counter()
        try:
            actions[nom]()
            code = 200
        except ApiError as exc:
            code = exc.status or 0          # 0 : API injoignable
        durees[nom].append((time.perf_counter() - debut) * 1000)
        codes[nom][code] += 1
        if pause_s:
            time.sleep(pause_s)
    par_type = {k: {"envoyees": len(durees[k]), "codes": dict(codes[k]),
                    "ms_moyen": round(sum(durees[k]) / len(durees[k]), 1)} for k in noms if durees[k]}
    return {"par_type": par_type, "stats_api": client.stats()}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--url", default=URL_DEFAUT)
    p.add_argument("--cle", default=None, help="clé opérateur (sinon VEHICULES_API_KEY)")
    p.add_argument("--n", type=int, default=30)
    p.add_argument("--graine", type=int, default=0)
    p.add_argument("--pause", type=float, default=0.0, help="secondes entre deux requêtes")
    a = p.parse_args(argv)
    try:
        rapport = simuler(ApiClient(a.url, a.cle), a.n, a.graine, a.pause)
    except ApiError as exc:
        print(f"Simulation impossible : {exc}", file=sys.stderr)
        return 1
    print(json.dumps(rapport, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
