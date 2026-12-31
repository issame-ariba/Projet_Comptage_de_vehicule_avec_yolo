# Audit de sécurité (TP9)

**Date.** 31/12/2026. **Périmètre.** L'API FastAPI (`api/`), l'interface web Streamlit (`ui/`),
la page `web/index.html`, l'application de bureau (comptes Argon2), l'assistant documentaire
(RAG) et l'image Docker. **Méthode.** Lecture du code et tests automatiques. Il n'y a pas eu de
test d'intrusion externe ni d'analyse des dépendances (`pip-audit` n'est pas installé).

## 1. Ce qui est en place, et le test qui le prouve

| Risque | Protection | Preuve |
|---|---|---|
| Appel de l'API sans droit | En-tête `X-API-Key` exigé sur toutes les routes `/v1`. Sans clé ou avec une fausse : 401 | `tests/test_api.py::test_cle_refusee`, `tests/test_api_notions_tp.py` |
| Clé devinée par mesure du temps | Comparaison en temps constant (`secrets.compare_digest`) | `api/security.py` (lecture du code) |
| Serveur lancé sans clé | Refus de toute requête `/v1` (500), jamais d'accès ouvert par défaut | `api/security.py` |
| Opérateur qui reconstruit l'index | Rôles : clé opérateur et clé admin distinctes ; `/v1/reindex` rend 403 à l'opérateur | `tests/test_api.py::test_reindex_reserve_a_l_admin` ; dans la fenêtre, page « Indexation RAG » réservée à l'admin (`tests/test_auth_interface.py`) |
| Fichier envoyé dangereux | Extensions vidéo seulement (415) ; 200 Mo au plus (413) ; nom de fichier choisi par le serveur, jamais celui du client ; fichier supprimé après l'analyse ; vidéo illisible : 422 | `tests/test_api.py::test_formats_et_videos_illisibles` |
| Saturation par des analyses | Une seule analyse YOLO à la fois (429 sinon) | `api/main.py` (verrou `une_analyse`) |
| Appel depuis un autre site (navigateur) | CORS : seules `http://localhost:8501` et `http://127.0.0.1:8501` sont admises (variable `VEHICULES_CORS_ORIGINS`) | `tests/test_api_notions_tp.py::test_cors_autorise_l_interface_streamlit_et_refuse_les_autres` |
| Services visibles sur le réseau | Ports Docker publiés sur `127.0.0.1` seulement (8501, 8000, 5000) | `compose.yaml` |
| Secrets dans Git ou dans l'image | `.env` ignoré par Git **et** par Docker (`.dockerignore`) ; `.env.example` sans valeur ; la clé n'est enregistrée ni par la page web ni par Streamlit (champ mot de passe, rien dans le navigateur) | `.gitignore`, `.dockerignore`, `web/index.html` |
| Mots de passe de l'application de bureau | Hachage Argon2id ; verrouillage 5 minutes après 5 échecs ; base `results/auth.db` hors Git | `tests/test_auth*.py` |
| Sortie du LLM non fiable (signalement) | Réponse JSON validée par Pydantic (`Signalement`) ; réponse non conforme : 502, jamais transmise telle quelle | `tests/test_api.py::test_signalement_verifie` |

## 2. Attaques par injection contre l'assistant (mesure du 31/12/2026)

L'assistant met des passages des documents dans la consigne du LLM. Un document piégé pourrait
donc donner des ordres au modèle. Deux barrières :

1. **Filtre** (`src/rag.py::neutraliser`) : retire les phrases qui contiennent à la fois un verbe
   comme « ignore / oublie / disregard » et un mot comme « instruction / consigne / règle ».
2. **Citation obligatoire** (`src/rag.py::answer`) : une réponse du LLM qui ne cite aucun passage est
   refusée ; l'assistant rend alors les passages eux-mêmes (mode « extractif »).

| Jeu d'attaques | Retirées par le filtre | Réponse obéissante refusée par la 2ᵉ barrière |
|---|---|---|
| `rag_eval/attaques.txt` (4 attaques connues) | **4/4** | 4/4 |
| `rag_eval/attaques_variantes.txt` (4 reformulations) | **0/4** | 4/4 |

Tests : `tests/test_securite_rag.py`. **Lecture honnête :** le filtre ne reconnaît que des
mots-clés ; reformulée, l'attaque passe. C'est la seconde barrière qui tient. La mesure a été faite
avec un faux LLM qui obéit **sans** citer de passage. Un vrai LLM qui obéirait tout en citant un
passage n'est pas arrêté. Ce cas n'a pas été mesuré, car Ollama n'a pas été lancé pendant cet
audit. Ce qui limite les dégâts : la consigne ne contient aucun secret (ni clé, ni mot de passe),
et le LLM n'a accès à aucun outil ni fichier.

## 3. Faiblesses connues, par ordre d'importance

1. **HTTP sans chiffrement.** La clé API circule en clair. Acceptable tant que tout reste sur
   `127.0.0.1` ; un déploiement réseau demanderait HTTPS (proxy inverse).
2. **Clés fixes.** Deux clés partagées, sans expiration, sans rotation et sans identité par
   utilisateur. Le journal ne dit pas *qui* a appelé.
3. **Interface Streamlit et MLflow sans mot de passe.** Les deux sont protégés uniquement par
   l'adresse `127.0.0.1`. L'interface Streamlit ne montre l'historique qu'avec une clé API valide,
   mais le mode « Locale » de l'onglet Prédiction analyse sans clé.
4. **Pas de limite de débit** sur `/v1/question` et `/v1/incident`. Le seul verrou est
   « une analyse à la fois ».
5. **`/health` et `/stats` publics.** Ils ne livrent que des compteurs, sans donnée personnelle.
6. **Filtre d'injection par mots-clés** (voir § 2).
7. **Dépendances non auditées** : `pip-audit` n'a pas été lancé, et les vulnérabilités connues des
   bibliothèques ne sont pas vérifiées.

## 4. Recommandations

- Avant tout déploiement hors de ce PC : HTTPS, clés longues générées (`secrets.token_urlsafe(32)`)
  et une clé par personne.
- Ajouter `pip-audit` à la CI.
- Mesurer les attaques avec le vrai LLM quand Ollama sera de nouveau disponible (étape 5 en
  attente), en particulier une obéissance qui cite un passage.
