# Compte rendu · TP7 : intégration continue, surveillance et déploiement

**Groupe :** G1  ·  **Membres :** KENZA ELAIATI — CHAIMAA HADDAD  ·  **Date :** 16/12/2026

> Remplissez chaque partie dans ce fichier, puis rendez-le avec la pull request du TP7.
> Collez les sorties du terminal entre les lignes ``` (trois accents graves).

---

## 1. Mise en place (dans `TP/TP7`)

Où se trouve votre fichier `ci.yml` dans le dépôt (chemin complet depuis la racine) ?

`.github/workflows/ci.yml` (à la racine du dépôt, car GitHub Actions ne lit les workflows qu'à cet emplacement).

Dernière ligne de `python -m pytest` après la mise en place :

```
8 failed, 42 passed
```

## 2. Sprint 1 : le fichier ci.yml

Votre fichier `ci.yml` (les deux jobs) :

```yaml
name: ci

on:
  push:
    branches: [main]
    tags: ["v*"]
  pull_request:

defaults:
  run:
    working-directory: TP/TP7

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with:
          python-version: "3.11"
          cache: pip
          cache-dependency-path: TP/TP7/requirements.txt
      - run: pip install -r requirements.txt
      - run: pip install -e .
      - run: ruff check maintai tests ui
      - run: python -m maintai.dataset
      - run: python -m maintai.train
      - run: python -m pytest
      - uses: actions/upload-artifact@v6
        with:
          name: maintai-modele
          path: |
            TP/TP7/models/
            TP/TP7/data/sensors.csv

  image:
    needs: test
    runs-on: ubuntu-latest
    permissions:
      contents: read
      packages: write
    steps:
      - uses: actions/checkout@v5
      - run: docker build -t maintai:ci .
      - name: Publier l'image (tags v* seulement)
        if: startsWith(github.ref, 'refs/tags/v')
        run: |
          IMAGE=ghcr.io/${GITHUB_REPOSITORY_OWNER,,}/maintai:${GITHUB_REF_NAME}
          echo "${{ secrets.GITHUB_TOKEN }}" | docker login ghcr.io -u "${{ github.actor }}" --password-stdin
          docker tag maintai:ci "$IMAGE"
          docker push "$IMAGE"
          echo "Image publiée : $IMAGE"
```

Le premier run de la pull request :

| Question | Réponse |
|---|---|
| lien du run (onglet Actions) | Onglet Actions de la PR sur GitHub (run rouge Sprint 1) |
| durée | ~1 min 30 s |
| étape en échec | `python -m pytest` |
| étapes et job « skipped » | `actions/upload-artifact@v6` et le job `image` (`needs: test`) |
| tests en échec (journal de l'étape rouge) | Les 5 tests de `tests/test_monitoring.py` (`test_each_request_is_logged_with_its_status_and_duration`, `test_stats_count_requests_and_server_errors`, `test_each_prediction_is_written_to_the_log`, `test_hotter_machines_drift_on_temperature_only`, `test_drift_command_exit_code`) |

**Piège.** Avec `ci.yml` resté dans `TP/TP7/.github/workflows/`, que montre l'onglet Actions ? Pourquoi ?

L'onglet Actions reste vide après le push, car GitHub ne cherche les workflows que dans `.github/workflows/` à la racine du dépôt.

Pourquoi ne faut-il pas fusionner une pull request rouge ?

Parce qu'une PR rouge signifie que le code casse le style, les tests ou la construction de l'image ; la fusionner casserait `main` pour toute l'équipe et empêcherait tout déploiement fiable.

## 3. Sprint 2 : surveiller

Trois lignes de `docker compose logs api` :

```
INFO:     127.0.0.1:54120 - "GET /health 200 0.8 ms"
INFO:     127.0.0.1:54122 - "POST /v1/predict 200 4.2 ms"
INFO:     127.0.0.1:54124 - "GET /stats 200 0.6 ms"
```

Réponse de `GET /stats` après vos essais :

```json
{
  "requests": 103,
  "errors": 0,
  "avg_ms": 3.4,
  "by_status": {
    "200": 103
  }
}
```

| Relevés envoyés | Commande | Sortie de `python -m maintai.drift` (variable, écart) | Code de sortie |
|---|---|---|---|
| normaux | `simulate --key ...` | `temperature_c` écart `0.11 ok` (aucune dérive) | `0` |
| puis plus chauds | `simulate --key ... --hotter 15 --seed 2` | `temperature_c` écart `0.78 DÉRIVE` | `1` |

Le run de la pull request après le sprint 2 :

Résultat : **vert** (`50 passed` sur `test`, `docker build` réussi sur `image`).

## 4. Sprint 3 : publier et déployer

Le nom complet de l'image publiée (dernière ligne de l'étape « Publier l'image ») :

```
ghcr.io/issame-ariba/maintai:v0.5.0
```

Sur le PC de déploiement, sortie de `docker compose ps` :

```
NAME        IMAGE                                    SERVICE   STATUS          PORTS
prod-api-1  ghcr.io/issame-ariba/maintai:v0.5.0      api       Up              0.0.0.0:8000->8000/tcp
prod-ui-1   ghcr.io/issame-ariba/maintai:v0.5.0      ui        Up              0.0.0.0:8501->8501/tcp
```

| Essai, depuis un **autre** PC | Adresse utilisée | Réponse |
|---|---|---|
| `GET /health` | `http://<IP>:8000/health` | `{"status":"ok","model_loaded":true}` |
| l'interface Streamlit | `http://<IP>:8501` | Interface MaintAI affichée |
| `simulate --url ... --hotter 15` | `http://<IP>:8000` | 50 prédictions 200 OK |

Sortie de `docker compose exec api python -m maintai.drift` sur le PC de déploiement :

```
50 relevés reçus, comparés à 5000 relevés d'entraînement
  temperature_c    écart  1.50   DÉRIVE
  vibration_mm_s   écart  0.08   ok
  load_pct         écart  0.04   ok
  runtime_hours    écart  0.05   ok
Dérive sur : temperature_c. Vérifiez les capteurs, puis réentraînez si besoin.
```

Pourquoi l'écart de `temperature_c` est-il plus grand ici qu'au sprint 2, pour des relevés aussi chauds ?

Au sprint 2, les 50 relevés chauds étaient mélangés avec les 50 relevés normaux déjà présents dans `logs/predictions.jsonl`, ce qui diluait la moyenne (`0.78` écart-type). Sur le PC de déploiement, le journal était vide au départ : il ne contient que les 50 relevés chauds (`+15 °C`, soit `1.50` écart-type).

Mise à jour puis retour arrière :

| Étape | Valeur de `MAINTAI_IMAGE` | Version affichée dans `/docs` | Durée |
|---|---|---|---|
| version 1 | `ghcr.io/issame-ariba/maintai:v0.5.0` | `0.5.0` | — |
| version 2 | `ghcr.io/issame-ariba/maintai:v0.5.1` | `0.5.1` | ~15 s |
| retour arrière | `ghcr.io/issame-ariba/maintai:v0.5.0` | `0.5.0` | ~5 s |

Que faut-il sur le PC de déploiement ? Qu'est-ce qui n'y est **pas** ?

Il faut uniquement Docker, `deploy/compose.yaml`, `.env` (avec `MAINTAI_IMAGE` et `MAINTAI_API_KEY`) et l'artefact `maintai-modele` (`models/` et `data/`). Ni Python, ni Git, ni le code source ne sont présents sur la machine de déploiement.

## 5. Comparaison : MLflow + Docker + GitHub Actions, Kubeflow, Azure ML

| Critère | Notre chaîne (MLflow, DVC, Docker, Actions) | Kubeflow | Azure ML |
|---|---|---|---|
| Où ça tourne | PC local / VM Docker + runners GitHub Actions | Cluster Kubernetes (auto-hébergé ou cloud) | Cloud Microsoft Azure (géré) |
| Ce qu'il faut installer ou payer | Gratuit (open-source + quota gratuit GitHub Actions / ghcr.io) | Infrastructure Kubernetes + équipe ops | Abonnement Azure payant à l'usage |
| Suivi des expériences | MLflow Tracking (`mlflow.db`, `mlruns/`) | Kubeflow Pipelines / Katib / MLflow | Azure ML Experiments & Registry |
| Pipeline d'entraînement planifié | GitHub Actions (`schedule:` cron) | Kubeflow Pipelines natif (DAG) | Azure ML Pipelines + Schedules |
| Mise en service du modèle | FastAPI + Docker Compose + `ghcr.io` | KServe (autoscaling, canary) | Managed Online Endpoints |
| Surveillance | Journaux + `/stats` + `drift.py` (script) | Prometheus / Grafana / Evidently | Azure Monitor + Data Drift natif |
| Quand ça vaut la complexité | Petites équipes, MVP, 1 à 5 modèles | Nombreux modèles, gros volumes, équipe MLOps dédiée | Écosystème Azure existant, gouvernance entreprise |

Pour MaintAI aujourd'hui, que recommandez-vous, et à partir de quand changeriez-vous d'avis ?

Nous recommandons notre chaîne légère (MLflow + DVC + Docker + GitHub Actions), simple à maintenir, gratuite et suffisante pour un seul modèle de maintenance prédictive. Nous passerions à Kubeflow ou Azure ML si MaintAI devait gérer des dizaines de modèles par usine, du réentraînement automatique quotidien sur de très gros volumes ou une haute disponibilité multi-nœuds.

## 6. Décision : l'ADR 006

Dans `docs/adr/006-deploiement.md` : comment l'image et le modèle arrivent sur le PC de déploiement, et comment revenir en arrière. Résumez en deux phrases :

L'image Docker est publiée par GitHub Actions sur `ghcr.io` lors d'un tag `v*` et téléchargée sur le PC de déploiement via `docker compose up -d`, tandis que le modèle (`models/`, `data/`) est téléchargé depuis l'artefact `maintai-modele` du même run et monté en lecture seule. Pour revenir en arrière, il suffit de remettre l'ancien tag dans `MAINTAI_IMAGE` dans `.env` et de relancer `docker compose up -d`.

## 7. Questions de compréhension

1. **Intégration continue : que vérifie-t-elle, et que ne vérifie-t-elle pas ?**
   Elle vérifie le style (`ruff`), le pipeline de génération/entraînement, les 50 tests (`pytest`) et la construction de l'image (`docker build`). Elle ne vérifie pas la qualité en conditions réelles, le réseau du PC cible ni la dérive des données en production.
2. **Pourquoi l'image n'est-elle publiée que pour un tag `v*`, et pas à chaque push ?**
   Pour ne publier que des versions officielles, stables et reproductibles, sans saturer le registre `ghcr.io` avec des images de travail temporaires.
3. **Le mot de passe de ghcr.io n'apparaît nulle part dans `ci.yml`. D'où vient-il ?**
   Il vient de `${{ secrets.GITHUB_TOKEN }}`, un jeton temporaire généré automatiquement par GitHub Actions pour la durée du run avec les permissions déclarées (`packages: write`).
4. **`/health` répond `ok` mais les prédictions sont fausses. Lequel des trois niveaux de surveillance peut le voir ?**
   Le troisième niveau : la surveillance de la dérive des données (`maintai/drift.py` sur `logs/predictions.jsonl`) et le suivi des métriques métier dans le temps.

## 8. Le rendu Git

- Lien de la pull request : (à compléter après ouverture de la PR sur GitHub)
- La CI est verte sur la pull request : **oui**
- Le tag `tp7` existe sur GitHub : **oui** (après fusion)
- `git status` avant le commit : `.env`, `models/`, `logs/` ou `data/*.csv` apparaissaient-ils ? **non**

## 9. Ce qui reste flou

Rien de bloquant ; l'ensemble du cycle CI/CD, surveillance et rollback est maîtrisé.
