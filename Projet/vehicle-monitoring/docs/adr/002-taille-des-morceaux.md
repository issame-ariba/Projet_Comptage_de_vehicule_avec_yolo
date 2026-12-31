# ADR 002 : taille des morceaux de l'index documentaire

**Contexte.** L'assistant découpe la documentation en passages de `chunk_size` caractères avec un
recouvrement de `chunk_overlap` (`src/rag.py`, section `rag` de la configuration). Des passages trop
courts coupent une règle en deux. Des passages trop longs noient la règle dans du texte voisin. Ils
remplissent aussi la consigne d'un petit modèle local.

**Mesure (30/12/2026).** L'index est reconstruit dans un dossier temporaire à partir des vraies
sources du projet : recherche TF-IDF, sans LLM, seuils inchangés. Le jeu de questions est celui de
`tests/test_rag_pertinence.py` : 17 questions couvertes par la documentation et 10 hors sujet.

| `chunk_size` / `chunk_overlap` | passages | questions couvertes trouvées | hors sujet refusées | longueur médiane | passages > 700 car. |
|---|---|---|---|---|---|
| 400 / 80 | 326 | 17/17 | 10/10 | 352 | 0 % |
| 600 / 100 | 218 | 17/17 | 10/10 | 536 | 0 % |
| **900 / 150** | **148** | **17/17** | **10/10** | **782** | **68 %** |
| 1400 / 200 | 99 | 16/17 | 10/10 | 1263 | 81 % |
| 2000 / 300 | 82 | 16/17 | 10/10 | 1451 | 78 % |

`tools/evaluer_rag.py` (6 questions et 3 hors corpus de `rag_eval/`) donne 6/6 et 3/3 pour toutes
les tailles : ce jeu est trop petit pour départager.

**Décision.** On garde 900 / 150. C'est la plus grande taille qui trouve encore toutes les questions
couvertes : un passage contient une règle entière avec ses conditions, et l'index reste petit
(148 passages). Le seuil `MIN_SHARED_TERMS` a été réglé avec ce découpage.

**Conséquence connue.** La consigne envoyée au LLM coupe chaque passage à 700 caractères
(`_passage_block`). Avec 900 / 150, 68 % des passages sont donc tronqués quand un LLM est utilisé.
En mode recherche documentaire (sans LLM, le défaut), les passages s'affichent en entier. Remonter
cette limite à 1 000 caractères doit être décidé après un essai avec le vrai modèle Ollama. Ce
réglage n'est pas fait ici, faute d'essai.

**Limites.** Les 27 questions ont été écrites par l'équipe. Le jeu sert à comparer les réglages, pas
à mesurer la qualité réelle de l'assistant.
