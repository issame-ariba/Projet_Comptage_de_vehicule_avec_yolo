# Assistant documentaire (RAG)

L'assistant répond à des questions sur le fonctionnement du système de
surveillance, ses paramètres et ses règles, à partir de documents indexés
localement. Il fonctionne **sans clé API et sans service payant**. Code :
`src/rag.py` (chaîne RAG), `src/assistant.py` (lien avec l'explicabilité),
onglet « Assistant RAG » de l'interface (`src/interface_xai.py`).

## Sources documentaires

Seuls les fichiers déclarés dans `docs/rag/sources.json` sont indexés. Chaque
source a une catégorie, affichée avec chaque passage cité :

| Catégorie | Contenu | État à la livraison |
|---|---|---|
| `technique` | documentation du projet : `README.md`, `docs/RAG.md`, `docs/EXPLICABILITE.md`, dossier `docs/rag/technique/` | indexée |
| `reglementaire` | textes officiels fournis par l'équipe (dossier `docs/rag/reglementaire/`) | **vide** : aucun texte réglementaire n'a été fourni ; l'assistant n'en invente aucun |
| `pedagogique` | supports explicatifs, cahier des charges (dossier `docs/rag/pedagogique/`) | **vide** (le cahier des charges n'est pas dans le dépôt) |

Les rapports datés (`RAPPORT_FINAL.md`, `AUDIT_FINAL.md`,
`RAPPORT_CORRECTIONS.md`) ne sont **pas** indexés par défaut : ils décrivent des
états passés du code et contiennent des affirmations périmées. Un dossier
déclaré est parcouru récursivement (PDF, `.md`, `.txt`). Les fichiers dont le
nom commence par « _ » (notes `_A_LIRE.txt`) sont ignorés.

**Ajouter un document** : le déposer dans le dossier de sa catégorie (ou
l'ajouter au manifeste), puis reconstruire l'index.

## Chaîne de traitement

1. **Extraction** : PDF page par page avec `pypdf` ; Markdown par section de
   titres ; texte brut. Un PDF illisible ou chiffré est signalé (statut
   « erreur ») sans bloquer les autres documents.
2. **Découpage** : passages d'environ `chunk_size` caractères (900), avec un
   recouvrement de `chunk_overlap` (150), coupés entre paragraphes, phrases ou
   mots. Métadonnées : fichier, page (PDF), section, catégorie.
3. **Embeddings** :
   - `tfidf` (défaut) : vecteurs lexicaux TF-IDF (unigrammes et bigrammes,
     racinisation française légère), calculés en numpy. Aucun modèle à
     télécharger. Ce n'est **pas** un modèle neuronal : deux textes sont proches
     s'ils partagent des termes ; les synonymes ne sont pas rapprochés.
   - `ollama` (optionnel) : modèle d'embeddings servi par un Ollama local, par
     exemple `bge-m3` (multilingue, environ 1,2 Go).
4. **Base vectorielle locale** : `results/rag_index/` (`vectors.npy`,
   `chunks.json`, `meta.json`, `embedder.json`), dans `results/`, ignoré par Git.
5. **Recherche** : similarité cosinus ; seuls les passages dont le score
   atteint `min_score` sont utilisés (défaut : 0,08 en TF-IDF, 0,45 avec Ollama).
6. **Réponse** :
   - `llm_backend: "none"` (défaut) : mode **recherche documentaire**. Les
     passages pertinents sont affichés avec leurs sources ; aucune réponse
     n'est rédigée.
   - `llm_backend: "ollama"` : un LLM local (par défaut `qwen2.5:1.5b`, environ
     1 Go) rédige une réponse à partir des seuls passages, avec citations
     `[n]`. Si la réponse ne cite aucun passage ou cite un numéro inexistant,
     elle n'est pas affichée : on revient aux passages, avec un avertissement.

## Garde-fous

- Aucun passage pertinent : « Je n'ai pas trouvé d'information suffisante dans
  les documents indexés… » et **aucune source** n'est affichée.
- Question juridique (infraction, amende, loi, sanction…) sans document
  réglementaire pertinent : avertissement « Aucun document réglementaire
  indexé ne couvre cette question ».
- Question sur des alertes : rappel « les alertes du système sont des alertes
  POTENTIELLES à vérifier par un humain ; elles ne constituent pas des
  infractions constatées ».

## Questions sur un événement

« Pourquoi le véhicule ID 7 a-t-il reçu une alerte ? »,
« Explique l'événement n° 12 », « le véhicule 3 dans l'analyse 2 » :
1. les **faits** sont lus dans SQLite et `tracks.csv` et mis en forme par le
   module d'explicabilité, jamais par le LLM ;
2. les **règles** correspondant au type d'événement sont recherchées dans les
   documents, avec citations.
Par défaut, la recherche porte sur la dernière analyse, ou sur celle choisie
dans l'onglet. Un véhicule sans événement, ou inconnu, est signalé comme tel :
dans ce cas, aucune règle n'est recherchée.

## Questions sur les résultats d'une analyse (ajout du 24/12/2026)

Exemples : « Combien de véhicules ont été comptés ? », « Quelles catégories
ont été détectées ? », « Quelles alertes ont été générées ? », « Y a-t-il eu
des excès de vitesse ? », « Fais le bilan de la scène ».

- **Réponse factuelle.** Elle est lue dans la base de l'analyse choisie dans
  l'onglet, ou de la plus récente (`explainability.explain_analysis`) :
  - total compté, comptés par catégorie et par sens ;
  - véhicules suivis par catégorie ;
  - alertes, avec leur **nature** (Détection, Estimation, Simulation, Séquence
    contrôlée) ;
  - calibration et mode du feu.
- **Sources.** Chaque ligne cite sa source : table SQLite, module.
- **Rôle du LLM.** Aucun modèle de langage ne produit ces chiffres.
- **Règles liées.** Pour les alertes, la vitesse et la calibration, les règles
  correspondantes sont ensuite citées depuis les documents (RAG).
- **Données absentes.** Le cas est dit explicitement : « Aucune analyse n'est
  enregistrée », « Aucune analyse n° 999 ».
- **Questions de règle ou de fonctionnement** (« Quelle est la règle du feu
  rouge ? », « Comment fonctionne le comptage ? ») : elles restent purement
  documentaires (`assistant.analysis_topics`).

## Configuration (`config.json`, section `rag`)

| Clé | Rôle | Défaut |
|---|---|---|
| `manifest` | liste des sources | `docs/rag/sources.json` |
| `index_dir` | dossier de l'index | `results/rag_index` |
| `embedding_backend` | `tfidf` ou `ollama` | `tfidf` |
| `embedding_model` | modèle Ollama d'embeddings | `bge-m3` |
| `llm_backend` | `none` ou `ollama` | `none` |
| `llm_model` | modèle Ollama de génération | `qwen2.5:1.5b` |
| `ollama_url` | serveur Ollama local | `http://127.0.0.1:11434` |
| `top_k` | passages retenus au plus | 5 |
| `min_score` | score minimal (`null` = défaut du type d'embeddings) | `null` |
| `chunk_size`, `chunk_overlap` | découpage | 900, 150 |

Changer `embedding_backend` ou `embedding_model` impose de reconstruire
l'index : l'assistant le signale.

## Installation et lancement

- Dépendance ajoutée : `pypdf` (pur Python, quelques centaines de ko), dans
  `requirements.txt`.
- Mode par défaut : rien d'autre à installer.
- Mode Ollama (optionnel) : installer Ollama, puis `ollama pull bge-m3` et
  `ollama pull qwen2.5:1.5b`, lancer `ollama serve`, et mettre les backends à
  `"ollama"` dans la configuration.

```bash
python -m src.rag build                         # construire / mettre à jour l'index
python -m src.rag sources                       # documents indexés et statut
python -m src.rag ask "Comment fonctionne la règle du feu rouge ?"
python -m src.rag ask "Quelle amende ?" --categorie reglementaire
python -m src.main                              # interface : onglet « Assistant RAG »
```

## Limites

- Embeddings TF-IDF : recherche lexicale. Une question formulée avec d'autres
  mots que le document peut ne rien trouver. Le mode Ollama (`bge-m3`) est
  plus robuste, mais demande Ollama et ses modèles.
- Corpus livré : documentation technique du projet uniquement. Sans document
  réglementaire, l'assistant ne peut pas répondre sur le droit.
- En mode LLM, la réponse reste à vérifier : le contrôle porte sur la présence
  de citations valides, pas sur la fidélité de chaque phrase au passage cité.
- Extraction PDF : PDF texte uniquement. Un PDF scanné (image) ne donne aucun
  texte, faute d'OCR, et il est signalé « vide ».
- Détection des sections PDF : heuristique (lignes numérotées « 7.2 … » ou
  « Article … »).
