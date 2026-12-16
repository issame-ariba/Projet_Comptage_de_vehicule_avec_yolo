# ADR 006 : Déploiement de MaintAI avec GitHub Actions, ghcr.io et Docker Compose

Date : 16/12/2026 · Auteurs : KENZA ELAIATI — CHAIMAA HADDAD

## Contexte
MaintAI doit être livré sur une machine de production qui ne dispose ni de Python ni du code source du projet, tout en garantissant que chaque version déployée a passé les tests automatisés et peut être remplacée par la version précédente en moins d'une minute.

## Options étudiées
1. **Déploiement manuel depuis Git** : cloner le dépôt sur le serveur, installer Python et les dépendances, puis lancer Uvicorn. Simple au début, mais lent, dépendant de la machine cible et risqué pour les retours arrière.
2. **CI/CD GitHub Actions + registre `ghcr.io` + Docker Compose (`deploy/compose.yaml`)** :
   - À chaque `push` sur `main` ou `pull_request`, GitHub Actions exécute `ruff`, génère les données, entraîne le modèle, lance les 50 tests `pytest`, puis construit l'image Docker.
   - À chaque tag `v*` (ex. `v0.5.0`, `v0.5.1`), l'image est publiée sur `ghcr.io/<owner>/maintai:<tag>` et le modèle est conservé en artefact (`maintai-modele`).

## Décision
Nous retenons le pipeline **GitHub Actions + `ghcr.io` + `deploy/compose.yaml`** :
- **Arrivée de l'image et du modèle sur le PC de déploiement :** le dossier `deploy/` (`compose.yaml`, `.env.example`) et l'artefact `maintai-modele` (`models/`, `data/sensors.csv`) sont placés dans le répertoire de production ; `.env` définit `MAINTAI_IMAGE=ghcr.io/<owner>/maintai:v0.5.0` et `MAINTAI_API_KEY`. `docker compose up -d` télécharge l'image depuis `ghcr.io` et monte `./models` et `./data` en lecture seule (`:ro`).
- **Retour arrière :** il suffit de modifier `MAINTAI_IMAGE` dans `.env` (par exemple de `v0.5.1` vers `v0.5.0`) puis de relancer `docker compose up -d` (quelques secondes).

## Conséquences
- **Ce que cela facilite :** déploiement reproductible sans Python ni code source sur la machine cible, rollback quasi instantané, et garantie que seule une version ayant passé les 50 tests est publiée.
- **Ce que cela coûte :** dépendance à Docker Desktop, au registre `ghcr.io` (visibilité du paquet à passer en *Public*), et transfert manuel de l'artefact `maintai-modele` lors d'un changement de modèle.
- **Ce qu'il faudra surveiller :** `/health` (disponibilité et `model_loaded`), `/stats` (taux d'erreurs 5xx et latence), et `python -m maintai.drift` (dérive des données reçues par rapport aux données d'entraînement).
