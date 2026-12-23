# ADR 007 : taille des morceaux pour la recherche par le sens

Date : 23/12/2026 · Auteurs : Issam Ariba (groupe G1)

## Contexte
La recherche de MaintAI découpe les documents de `corpus/` en morceaux, puis rend les k morceaux les plus proches de la question ; ces morceaux seront donnés au LLM (qwen2.5:1.5b) en séance 11. La taille des morceaux décide à la fois si la bonne réponse est trouvée et combien de texte le petit modèle devra lire.

Mesures sur les 15 questions de `rag_eval/questions.jsonl`, modèle d'embedding qwen3-embedding:0.6b :

| Taille, chevauchement | Morceaux | Durée de l'index (s) | hit@1 | hit@3 |
|---|---|---|---|---|
| 30 / 10 | 118 | 5 | 0.53 (8/15) | 0.73 (11/15) |
| 60 / 15 | 55 | 37 | 0.60 (9/15) | 0.87 (13/15) |
| 150 / 30 | 22 | 3 | 0.67 (10/15) | 0.87 (13/15) |

La durée de 37 s pour 60/15 vient probablement du chargement du modèle d'embedding au premier appel (premier index construit) ; les deux index construits ensuite ont pris 5 s et 3 s.

## Options étudiées
1. **30 mots, chevauchement 10** : morceaux très précis, peu de texte à lire (environ 90 mots pour le LLM avec k = 3) ; mais le pire hit@3 (0.73) et le pire hit@1 (0.53) ; notre explication : un morceau trop court perd le contexte, et la recherche peut trouver le bon document mais pas le morceau qui contient la réponse.
2. **60 mots, chevauchement 15** : hit@3 de 0.87 (13/15), environ 180 mots à lire pour le LLM avec k = 3 ; hit@1 de 0.60, une question de moins que 150/30.
3. **150 mots, chevauchement 30** : meilleur hit@1 (0.67) et même hit@3 (0.87) ; mais environ 450 mots à lire pour le LLM avec k = 3, et deux questions sur des documents longs et variés sont ratées même en hit@3 (« chiffons pleins d'huile » dans `manuel_atelier.md`, « courroie du compresseur C1 » dans `registre_maintenance_2025.md`) : la phrase utile est noyée dans un morceau qui parle de plusieurs sujets.

## Décision
Nous gardons **60 mots avec un chevauchement de 15**. Il a le même hit@3 que 150/30 (13/15), mais donne environ 180 mots à lire au LLM en séance 11 au lieu de 450, ce qui compte pour un petit modèle de 1,5 milliard de paramètres. L'écart en hit@1 n'est que d'une question sur 15 : c'est trop peu pour décider.

**Coût en séance 11.** Pour chaque question, le LLM lira les 3 morceaux trouvés (k = 3), soit 3 × 60 = environ 180 mots de contexte. Ce serait environ 90 mots en 30/10 (3 × 30) et 450 mots en 150/30 (3 × 150).

## Conséquences
- Facilite : des consignes plus courtes pour le LLM (plus rapides, moins de texte hors sujet), et les documents longs (manuel, registre) restent bien trouvés.
- Inconvénients : hit@1 un peu plus bas (0.60 contre 0.67 pour 150/30), et la question « Le moteur de la presse est brûlant, faut-il l'arrêter ? » reste ratée, même en hit@3 : la question dit « brûlant » et « presse », le document `procedure_surchauffe.md` dit « température excessive » et « carter du moteur ».
- À surveiller : refaire la mesure si le corpus ou le modèle d'embedding change ; 15 questions, c'est peu : une question vaut 1/15, soit environ 0.07 de hit@k. L'index a été reconstruit en 60/15 après les mesures (55 morceaux), pour correspondre à cette décision.
