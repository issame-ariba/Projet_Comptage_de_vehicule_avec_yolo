# ADR 007 : Choix de la taille des morceaux et du chevauchement pour le RAG

Date : 23/12/2026 · Auteurs : KENZA ELAIATI — CHAIMAA HADDAD

## Contexte
MaintAI doit découper les 17 documents techniques de l'atelier (`corpus/*.md`) en morceaux pour les indexer avec `qwen3-embedding:0.6b` et retrouver les bons passages à partir des questions des techniciens. Il faut choisir une taille de morceau et un chevauchement qui maximisent la précision de recherche (`hit@1` et `hit@3`) tout en restant adaptés au LLM en séance 11.

## Options étudiées
Mesures réalisées sur les 15 questions de `rag_eval/questions.jsonl` avec `qwen3-embedding:0.6b` :

1. **Morceaux courts (`taille=30`, `chevauchement=10`)** — 118 morceaux, indexation 45 s :
   - `hit@1 = 0.53` (8/15), `hit@3 = 0.80` (12/15).
   - Avantages : passages très ciblés.
   - Inconvénients : trop fragmentés, les phrases explicatives ou le contexte (titre + consigne) sont coupés, ce qui dégrade à la fois `hit@1` et `hit@3`.
2. **Morceaux moyens (`taille=60`, `chevauchement=15`)** — 55 morceaux, indexation 44 s :
   - `hit@1 = 0.60` (9/15), `hit@3 = 0.87` (13/15).
   - Avantages : bon équilibre entre concision et contexte.
   - Inconvénients : `hit@1` reste inférieur à la taille 150 (certaines réponses comme la vibration > 15 mm/s se trouvent dans le 2e morceau plutôt que le 1er).
3. **Morceaux longs (`taille=150`, `chevauchement=30`)** — 22 morceaux, indexation 31 s :
   - `hit@1 = 0.67` (10/15), `hit@3 = 0.87` (13/15).
   - Avantages : meilleur `hit@1` (`0.67`), indexation plus rapide (31 s contre 45 s), et moins de coupures au milieu des procédures.
   - Inconvénients : morceaux plus longs envoyés au LLM en séance 11.

## Décision
Nous retenons **`taille = 150` mots et `chevauchement = 30` mots** : cette configuration obtient le meilleur `hit@1` (`0.67`, 10/15 questions), égale le meilleur `hit@3` (`0.87`, 13/15 questions) et construit l'index plus rapidement (`31 s` pour 22 morceaux).

## Conséquences
- **Ce que cela facilite :** la recherche place plus souvent le bon passage dès le premier résultat (`hit@1`), et chaque document court tient en 1 ou 2 morceaux complets.
- **Ce que cela coûte en séance 11 :** chaque morceau transmis au LLM dans `<document>` contient jusqu'à 150 mots (donc jusqu'à 450 mots pour `k=3`), ce qui allonge légèrement le temps d'inférence de `qwen2.5:1.5b` et augmente la quantité de contexte à lire par le modèle.
- **Ce qu'il faudra surveiller :** les cas où une information précise en début de section est séparée de sa fin par la coupure (comme `"fût rouge"` dans `manuel_atelier.md`), et le compromis taille/latence lorsque le corpus grandira.
