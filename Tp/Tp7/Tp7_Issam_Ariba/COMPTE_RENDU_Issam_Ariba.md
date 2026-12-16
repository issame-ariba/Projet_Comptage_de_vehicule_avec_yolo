# Compte rendu · TP7 : intégration continue, surveillance et déploiement

**Groupe :** à compléter · **Membres :** à compléter · **Date :** à compléter

> Les mentions « confirmé » reprennent des éléments vérifiés dans le dépôt, l’historique GitHub Actions ou les informations de déploiement communiquées par le groupe. Les essais sans résultat disponible restent explicitement « à réaliser ».

## 1. Mise en place (dans `TP/TP7`)

### Emplacement et organisation

Le workflow se trouve à la racine du dépôt, dans `.github/workflows/ci.yml`. Le dépôt étudié ici a pour racine `TP7` ; le chemin depuis cette racine est donc `.github/workflows/ci.yml` (et non `TP/TP7/.github/workflows/ci.yml`).

| Chemin | Rôle |
|---|---|
| `maintai/dataset.py`, `data.py`, `train.py`, `predict.py` | génération, chargement, apprentissage et prédiction |
| `maintai/api/` | API FastAPI et validation/authentification |
| `maintai/monitoring.py`, `drift.py`, `simulate.py` | journalisation, statistiques, dérive et simulation de relevés |
| `tests/` | tests pytest du package, de l’API, de la surveillance, de l’interface et de la configuration |
| `ui/app.py` | interface Streamlit |
| `Dockerfile`, `compose.yaml` | image et composition locale de l’API et de l’interface |
| `deploy/compose.yaml`, `deploy/.env.example` | composition prévue pour la machine de déploiement |
| `docs/adr/` | décisions d’architecture (l’ADR 006 demandé n’est pas présent dans le dépôt) |

### Résultat de pytest

Résultat communiqué pour l’exécution de mise en place :

```text
50 passed, 4 warnings in 10.72s
```

Le run GitHub Actions du tag `v0.5.0` a également collecté et réussi 50 tests, avec 4 warnings en 14.51 secondes. Ce résultat distant est distinct de la durée locale ci-dessus.

## 2. Sprint 1 : le fichier `ci.yml`

### Contenu du workflow présent dans le dépôt

Le workflow comporte les jobs `test` et `image`. Le job `image` dépend du succès de `test`. Voici la configuration présente dans `.github/workflows/ci.yml` :

```yaml
# Intégration continue de MaintAI (TP7).
# GitHub ne lit ce fichier qu'à la racine du dépôt : .github/workflows/ci.yml
# À chaque push sur main et à chaque pull request :
# lint, génération des données, entraînement, tests et image Docker.
# À chaque tag v* (v0.5.0, v0.5.1...) : publication sur ghcr.io.

name: ci

on:
  push:
    branches: [main]
    tags: ["v*"]
  pull_request:

defaults:
  run:
    working-directory: .

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      # Récupérer le code du dépôt
      - uses: actions/checkout@v5

      # Installer Python 3.11
      - uses: actions/setup-python@v6
        with:
          python-version: "3.11"
          cache: pip
          cache-dependency-path: requirements.txt

      # Installer les dépendances
      - run: pip install -r requirements.txt

      # Installer le package en mode éditable
      - run: pip install -e .

      # Vérifier la qualité du code avec Ruff
      - run: ruff check maintai tests ui

      # Générer les données d'entraînement
      - run: python -m maintai.dataset

      # Entraîner le modèle
      - run: python -m maintai.train

      # Exécuter les tests automatisés
      - run: python -m pytest

      # Sauvegarder le modèle et les données générées
      - uses: actions/upload-artifact@v6
        with:
          name: maintai-modele
          path: |
            models/
            data/sensors.csv

  image:
    # Construire l'image uniquement si le job test réussit
    needs: test
    runs-on: ubuntu-latest

    # Autorisations nécessaires pour publier sur GitHub Container Registry
    permissions:
      contents: read
      packages: write
    steps:
      # Récupérer le code
      - uses: actions/checkout@v5

      # Construire l'image Docker
      - run: docker build -t maintai:ci .

      # Publier l'image uniquement pour un tag v*
      - name: Publier l'image (tags v* seulement)
        if: startsWith(github.ref, 'refs/tags/v')
        run: |
          IMAGE=ghcr.io/${GITHUB_REPOSITORY_OWNER,,}/maintai:${GITHUB_REF_NAME}
          echo "${{ secrets.GITHUB_TOKEN }}" | docker login ghcr.io -u "${{ github.actor }}" --password-stdin
          docker tag maintai:ci "$IMAGE"
          docker push "$IMAGE"
          echo "Image publiée : $IMAGE"
```

### Premier lancement observé

La liste des pull requests GitHub est vide au 16 décembre 2026. Le premier run disponible est donc un **push sur `main`**, pas un run de pull request. Il est incorrect de le présenter comme le premier lancement d’une PR.

| Question | Réponse vérifiée |
|---|---|
| Lien du premier run observé | [Actions run 1](https://github.com/issame-ariba/Tp7/actions/runs/49845918603) |
| Événement et durée | Push sur `main` ; environ 1 min 04 s, d’après les horodatages du run |
| Étape en échec | `python -m maintai.simulate` |
| Cause visible dans le journal | `httpx.ConnectError: [Errno 111] Connection refused` : la simulation tentait d’appeler une API qui n’était pas démarrée dans le runner CI |
| Étapes ignorées | Après l’échec : entraînement, pytest et téléversement de l’artefact ; le job `image` entier a été ignoré parce que `test` avait échoué |
| Tests en échec | Aucun test n’a été exécuté dans ce run : l’échec est survenu avant pytest |
| Correction constatée dans le workflow actuel | La CI utilise `python -m maintai.dataset` pour produire les données sans appel réseau, puis entraîne et teste le modèle |

**Que montre l’onglet Actions si `ci.yml` reste dans `TP/TP7/.github/workflows/` ?**  
GitHub ne découvre que les workflows placés dans `.github/workflows/` à la racine du dépôt. Un fichier enfoui dans le sous-dossier du projet ne déclenche donc pas ce workflow.

**Pourquoi ne pas fusionner une pull request rouge ?**  
Un échec indique qu’au moins une vérification obligatoire n’a pas abouti. Fusionner sans comprendre et corriger la cause peut introduire une régression ou rendre le déploiement non reproductible. Il faut examiner l’étape rouge, corriger, puis obtenir un nouveau run vert.

## 3. Sprint 2 : surveiller

### API et journaux

Les services ont été lancés sur la machine Windows de déploiement avec Docker Compose. Les vérifications disponibles sont :

| Vérification | Résultat rapporté |
|---|---|
| `GET http://localhost:8001/health` | HTTP 200 ; `status=ok`, `model_loaded=True` |
| `GET http://localhost:8001/docs` | HTTP 200 |
| Interface Streamlit | Affichage correct sur `http://localhost:8501` |
| `docker compose logs api` | Les lignes réelles n’ont pas été fournies ; elles restent à coller ici |

L’API journalise chaque requête dans la sortie standard au format méthode, chemin, statut HTTP et durée. La sortie réelle ne doit pas être reconstruite à partir de ce format : elle est à récupérer avec `docker compose logs api`.

### Statistiques de l’API

Résultat communiqué pour `GET /stats` après l’essai réalisé :

```text
requests = 1
errors = 0
mean_latency_ms = 2,10
by_status = HTTP 200 : 1
```

Ces compteurs sont gardés en mémoire par le processus API et sont remis à zéro au redémarrage.

### Dérive

Les simulations suivantes ne sont pas confirmées comme ayant été réalisées sur l’API de déploiement. Les sorties et codes de retour sont donc laissés à compléter.

| Relevés | Commande prévue | Résultat observé |
|---|---|---|
| Normaux | `python -m maintai.simulate --key <clé>` | **À réaliser / sortie non fournie** |
| Plus chauds de 15 °C | `python -m maintai.simulate --key <clé> --hotter 15 --seed 2` | **À réaliser / sortie non fournie** |
| Analyse après envoi d’au moins 30 relevés | `python -m maintai.drift` | **À réaliser / sortie et code de retour non fournis** |

Le détecteur compare, pour chacune des quatre variables d’entrée, la moyenne des relevés enregistrés à celle du jeu de référence, en unités d’écart-type de référence. Le seuil par défaut est `0.5`; l’analyse demande au moins 30 relevés. Un code de retour `1` signale une dérive détectée et `0` signifie qu’aucune dérive n’a été signalée (ou qu’il n’y a pas encore assez de relevés).

Le test automatisé `test_hotter_machines_drift_on_temperature_only` vérifie sur des données synthétiques qu’un décalage de température de 15 °C est détecté. Ce test n’est pas une preuve que la simulation a été effectuée sur le service déployé. L’écart mesuré dépend des moyennes et de l’écart-type effectivement observés ; le seul ajout de lignes ne rend pas mécaniquement l’écart normalisé plus grand.

### Exécution de la CI

Le workflow courant utilise bien `python -m maintai.dataset` et comprend Ruff, entraînement, pytest, création d’image et artefact `maintai-modele`.

| Run | Événement / résultat | Durée approximative | Détail |
|---|---|---:|---|
| [Run 4](https://github.com/issame-ariba/Tp7/actions/runs/49858823187) | Push sur `main`, succès | 2 min 19 s | Tests et construction Docker réussis ; publication ignorée, car ce n’était pas un tag `v*` |
| [Run 5](https://github.com/issame-ariba/Tp7/actions/runs/49863959690) | Push du tag `v0.5.0`, succès | 2 min 31 s | Tests, construction Docker et publication GHCR réussis |

Il n’y a pas de run de pull request à référencer dans l’historique consulté : aucun lien, résultat ou durée de CI sur PR ne peut être confirmé.

## 4. Sprint 3 : publier et déployer

### Publication

Le run du tag `v0.5.0` a publié l’image ci-dessous dans GitHub Container Registry (GHCR) :

```text
ghcr.io/issame-ariba/maintai:v0.5.0
```

La publication est réservée aux références Git `v*`. La construction Docker est, elle, réalisée dans le job `image` après le succès du job `test`.

### Déploiement confirmé

Le déploiement a été réalisé sous Windows dans `C:\Users\pc\maintai-prod`. Les deux services sont annoncés `Up` avec les images et ports suivants. La sortie brute de `docker compose ps` n’a pas été conservée dans les éléments disponibles.

| Service | Image | Port publié sur l’hôte | Port dans le conteneur |
|---|---|---:|---:|
| API | `ghcr.io/issame-ariba/maintai:v0.5.0` | 8001 | 8000 |
| UI | `ghcr.io/issame-ariba/maintai:v0.5.0` | 8501 | 8501 |

Le port hôte de l’API est `8001` parce que le port `8000` de cette machine est déjà utilisé par Airbyte. Le processus API écoute toujours sur le port interne `8000` ; le mapping spécifique du déploiement est donc `8001:8000`. Le fichier fourni dans `deploy/compose.yaml` du dépôt indique par défaut `8000:8000` : le mapping `8001:8000` correspond à la configuration effective de la machine de déploiement, et non à la valeur par défaut du fichier versionné.

### Procédure prévue

La composition de déploiement utilise une image déjà publiée (pas de `build` sur le PC serveur), un fichier `.env` local, et des répertoires `models/`, `data/` et `logs/`. L’artefact CI nommé `maintai-modele` contient `models/` et `data/sensors.csv`.

Exemple de séquence prévue dans le dossier de déploiement, après avoir préparé les artefacts et configuré les ports nécessaires :

```powershell
docker compose pull
docker compose up -d
docker compose ps
docker compose logs api
```

La clé API est configurée localement dans `.env`; elle ne doit pas être recopiée dans ce compte rendu.

### Contrôles fonctionnels

| Vérification | Adresse | Résultat confirmé |
|---|---|---|
| `GET /health` | `http://localhost:8001/health` | `status=ok`, `model_loaded=True` |
| `GET /stats` | `http://localhost:8001/stats` | 1 requête, 0 erreur, latence moyenne 2,10 ms, un statut HTTP 200 |
| `GET /docs` | `http://localhost:8001/docs` | HTTP 200 |
| Interface Streamlit | `http://localhost:8501` | Affichage correct |

Les essais suivants n’ont pas été confirmés et restent à réaliser :

| Essai demandé | État |
|---|---|
| Depuis un autre PC : `GET /health` sur `http://<IP>:8001/health` | **À réaliser** ; aucun essai depuis un deuxième PC n’est confirmé |
| Depuis un autre PC : interface sur `http://<IP>:8501` | **À réaliser** |
| Envoyer des relevés chauds avec `--hotter 15` à l’API déployée | **À réaliser** |
| Lancer `python -m maintai.drift` après cette simulation | **À réaliser** |
| `docker compose exec api python -m maintai.drift` | **À réaliser** ; aucune sortie distante n’est disponible |

**Pourquoi l’écart de `temperature_c` serait-il différent après une simulation ?**  
Il n’y a pas de comparaison mesurée disponible ici. Le code calcule `abs(moyenne reçue - moyenne de référence) / écart-type de référence`. Une hausse constante de 15 °C correspondrait à environ 1,5 écart-type si l’écart-type de référence est de 10 °C ; la valeur réelle varie avec le jeu de référence et les relevés générés. Le nombre de relevés améliore la stabilité de la moyenne mais ne suffit pas, à lui seul, à prouver un écart observé plus grand.

### Mise à jour et retour arrière — procédure non testée

L’image et les artefacts du modèle sont livrés séparément : le `Dockerfile` exclut les données et le modèle, tandis que `deploy/compose.yaml` les monte depuis les répertoires locaux. Les lignes ci-dessous décrivent une procédure prévue, **pas une opération confirmée**.

| Étape | `MAINTAI_IMAGE` | Version `/docs` | État / durée |
|---|---|---|---|
| Version déployée | `ghcr.io/issame-ariba/maintai:v0.5.0` | Le service répond HTTP 200 ; version affichée non consignée | Démarrage confirmé, durée non mesurée |
| Mise à jour | Remplacer par le nouveau tag validé, récupérer l’image et les artefacts modèle/données correspondants | À contrôler | **À réaliser** |
| Retour arrière | Remettre l’ancien tag et restaurer l’artefact modèle/données compatible, puis relancer Compose | À contrôler | **À réaliser** |

En pratique, le tag précédent doit être remis dans `MAINTAI_IMAGE`, puis l’image récupérée et les services recréés. Il faut aussi restaurer l’artefact du modèle et les données de référence correspondant à la version visée : remettre uniquement l’image ne restaure pas le modèle monté depuis le disque.

**Que faut-il sur le PC de déploiement ? Qu’est-ce qui n’y est pas ?**  
Il faut Docker avec Compose, un accès réseau à GHCR, `deploy/compose.yaml` (avec les ports adaptés), un `.env` local, ainsi que les répertoires d’artefacts `models/` et `data/`; `logs/` est créé ou utilisé pour la journalisation. Le code Python du projet et l’environnement de développement ne sont pas nécessaires sur l’hôte. L’image fournit le code et ses bibliothèques, mais pas le modèle, les données ni les secrets.

## 5. Comparaison : MLflow + Docker + GitHub Actions, Kubeflow, Azure ML

Dans le dépôt, MLflow est appelé par `maintai/tracking.py` et l’entraînement journalise les paramètres, métriques, empreinte des données et modèle. DVC est déclaré dans `requirements.txt` et décrit dans `README.md`, mais n’est pas utilisé dans le workflow CI actuel ; aucun pipeline DVC n’est présent dans le workflow. La chaîne exécutée ici est donc GitHub Actions + Docker/GHCR + MLflow pour tracer les entraînements, avec une gestion des données DVC décrite mais non intégrée à cette CI.

| Critère | MaintAI : Actions, Docker, MLflow (DVC disponible, pas dans la CI) | Kubeflow | Azure Machine Learning |
|---|---|---|---|
| Où ça tourne | Jobs GitHub Actions sur `ubuntu-latest`; conteneurs Docker Compose sur une machine disposant de Docker; suivi MLflow configuré par défaut dans le dossier local | Sur un cluster Kubernetes administré par l’équipe | Service cloud Azure, avec ressources de calcul et stockage configurées dans l’espace de travail |
| Installation / coût | Peu d’infrastructure à maintenir; limites d’usage GitHub/GHCR et coût éventuel de la machine de déploiement | Kubernetes et composants Kubeflow à installer, mettre à jour et surveiller; coût/complexité d’exploitation élevés | Pas de cluster ML à administrer soi-même, mais coût des ressources cloud, du stockage et des services utilisés |
| Suivi des expériences | MLflow stocke paramètres, métriques, empreinte des données et modèle; l’emplacement actuel est local à chaque run CI | Pipelines et composants d’écosystème à configurer; le suivi des expériences peut nécessiter un composant associé | Suivi des jobs/expériences et artefacts intégré à la plateforme |
| Pipeline d’entraînement planifié | Workflow déclenché par push, PR et tags; pas de planification `schedule` dans le YAML actuel | Orchestration de pipelines Kubernetes et possibilité de planifier après configuration | Pipelines/jobs orchestrés et planifiables par les services Azure |
| Mise en service du modèle | Image publiée pour tag `v*`, artefact modèle séparé, puis lancement Compose; promotion et rollback manuels | Déploiement orchestré possible, mais nécessite l’installation et la configuration des composants de serving | Déploiement vers des endpoints gérés, avec ressources et configuration Azure |
| Surveillance | `/health`, `/stats`, logs Docker et outil de dérive interne; stats en mémoire, sans supervision de service externe | Observabilité intégrable à l’écosystème Kubernetes, à assembler et exploiter | Intégrations cloud pour métriques et surveillance, à configurer selon le modèle et l’endpoint |
| Quand accepter la complexité | Prototype, petite équipe, charge modérée, une machine Docker et coûts d’infrastructure réduits | Besoin d’orchestration Kubernetes, de pipelines multi-étapes et d’une plateforme ML contrôlée par l’équipe | Besoin de services managés, d’intégration Azure, de gouvernance et de déploiements cloud opérés |

**Recommandation pour MaintAI aujourd’hui :** conserver GitHub Actions, Docker Compose et le suivi MLflow actuel. Le projet est un prototype fondé sur des données synthétiques et un déploiement sur une seule machine ; Kubeflow ou Azure ML ajouteraient de l’exploitation et des coûts avant qu’un besoin métier correspondant soit établi. Réexaminer ce choix si plusieurs équipes ou modèles doivent être orchestrés, si le déploiement doit être hautement disponible/automatisé, ou si des contraintes de gouvernance et de supervision managée apparaissent.

## 6. Décision : l’ADR 006

Le fichier demandé, `docs/adr/006-deploiement.md`, n’existe pas dans le dépôt consulté. Le seul document présent dans `docs/adr/` est `000-modele.md`, qui est un gabarit vierge d’ADR ; il ne décrit aucune décision de déploiement. Il n’est donc pas possible de résumer le contexte, la décision, les alternatives et les conséquences de l’ADR 006 sans l’inventer.

Les faits opérationnels disponibles séparément sont les suivants : la CI publie l’image versionnée dans GHCR et téléverse un artefact `maintai-modele` contenant le modèle et les données ; Compose monte ces fichiers dans les conteneurs. La procédure de retour arrière prévue consiste à remettre un tag précédent et l’artefact modèle/données compatible, mais elle n’a pas été testée.

## 7. Questions de compréhension

1. **Intégration continue : que vérifie-t-elle, et que ne vérifie-t-elle pas ?**  
   Le workflow installe les dépendances, installe MaintAI en mode éditable, exécute Ruff, génère les données synthétiques, entraîne le modèle, lance pytest et construit l’image Docker. Il vérifie aussi que l’image ne se publie qu’après le succès des tests et que la publication est conditionnée au tag `v*`. Il ne valide pas à lui seul un déploiement sur la machine cible, un accès depuis un autre PC, le comportement sur des données réelles, ni une mise à jour ou un rollback en production.

2. **Pourquoi l’image n’est-elle publiée que pour un tag `v*`, et pas à chaque push ?**  
   Un tag de version identifie une release destinée au déploiement (`v0.5.0`) et rend le nom de l’image explicite et reproductible. Le workflow construit l’image après chaque CI réussie, mais limite le push GHCR aux références Git `refs/tags/v*`, afin de ne pas publier chaque commit comme une version de déploiement.

3. **Le mot de passe de `ghcr.io` n’apparaît nulle part dans `ci.yml`. D’où vient-il ?**  
   Le workflow utilise le `GITHUB_TOKEN` généré par GitHub Actions pour l’exécution. Le job accorde `packages: write`, puis transmet ce token à `docker login` via l’entrée standard (`--password-stdin`). Aucun mot de passe n’est écrit en clair dans le fichier.

4. **`/health` répond `ok` mais les prédictions sont fausses. Lequel des trois niveaux de surveillance peut le voir ?**  
   Le niveau de surveillance du modèle : les relevés sont enregistrés dans `logs/predictions.jsonl`, puis `python -m maintai.drift` compare leurs distributions à celles des données d’entraînement. `/health` renseigne l’état de l’API et le chargement du modèle ; `/stats` renseigne les requêtes, statuts et latences. La détection de dérive ne prouve toutefois pas que les prédictions sont exactes : il faut des étiquettes réelles et une évaluation dédiée pour mesurer cette exactitude.

## 8. Le rendu Git

| Élément | État vérifié |
|---|---|
| Lien de la pull request | Aucune pull request n’apparaît dans le dépôt au 16 décembre 2026 ; lien à ajouter si une PR est créée |
| CI verte sur la pull request | Non vérifiable / sans objet en l’absence de PR consultable. Le run de tag `v0.5.0`, lui, est vert |
| Tag `tp7` sur GitHub | Non. La liste de tags consultée ne contient que `v0.5.0` |
| `git status` avant le commit | Non vérifiable : le dossier de travail fourni n’est pas un clone Git (pas de métadonnées `.git`) |

Le `.gitignore` local ignore `.env`, `models/`, `logs/` et `data/*.csv`. Cette règle indique l’intention du dépôt, mais ne permet pas de reconstituer le résultat exact de `git status` avant un commit qui n’a pas été observé.

## 9. Ce qui reste flou et conclusion

### Informations et essais manquants

- Nom du groupe, membres et date de remise.
- Lien de la pull request et statut de sa CI, s’il existe une PR créée après la vérification.
- Sortie réelle de `docker compose ps` et quelques lignes réellement obtenues par `docker compose logs api`.
- Sorties réelles de la simulation normale, de la simulation `--hotter 15` et de `python -m maintai.drift`.
- Résultat des tests d’accès depuis un deuxième PC.
- Version affichée dans `/docs` et durées mesurées des étapes ; mise à jour et rollback réellement testés.
- Valeur effective de `git status` avant commit, à relever dans le clone Git du groupe.
- ADR `docs/adr/006-deploiement.md` : absent du dépôt consulté.

### Conclusion

Le Sprint 1 a abouti à un workflow de CI à la racine du dépôt. Le premier run observé a échoué parce que `simulate` tentait de joindre une API absente du runner ; le workflow actuel génère les données directement avec `python -m maintai.dataset`. Les runs ultérieurs du workflow courant sont verts.

Le Sprint 2 fournit une API avec routes de santé et de statistiques, journaux de prédictions et détection de dérive. Les endpoints et une valeur de `/stats` ont été confirmés, mais les simulations de dérive sur le service, leurs sorties et les logs réels restent à produire.

Le Sprint 3 a publié `ghcr.io/issame-ariba/maintai:v0.5.0` et le déploiement Windows a été confirmé : API accessible sur le port hôte 8001, UI sur 8501. Les tests réseau depuis un autre PC et les opérations de mise à jour/rollback ne sont pas encore validés.

Les principales limites sont le caractère synthétique des données, l’absence d’ADR 006 dans le dépôt, la séparation entre image et artefact modèle/données, ainsi que le caractère encore manuel du déploiement et du rollback. Les prochaines étapes sont de compléter les essais manquants avec leurs sorties brutes, de les faire vérifier par une pull request réelle et de documenter la décision de déploiement dans l’ADR attendu.
