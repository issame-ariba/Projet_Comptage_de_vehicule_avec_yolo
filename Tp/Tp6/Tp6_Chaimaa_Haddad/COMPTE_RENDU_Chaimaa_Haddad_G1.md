# Compte rendu · TP6 : conteneuriser MaintAI (Docker, Docker Compose)

**Groupe :** G1 · **Membre :** Chaimaa Haddad · **Date :** 09/12/2026

---

## 1. Mise en place (dans `TP/TP6`)

*(Note : Docker Desktop n'est pas installé sur ce poste de travail ; la configuration Docker/Compose a été préparée et vérifiée statiquement.)*

## 2. Image et conteneur

1. **Quelle différence entre une image et un conteneur ?**
   Une image Docker est un modèle immuable en lecture seule contenant l'application, ses dépendances et la commande de démarrage. Un conteneur est une instance exécutable de cette image.

2. **Pourquoi `COPY requirements-docker.txt` est-il placé avant `COPY maintai` ?**
   Pour profiter du cache Docker : les dépendances changent rarement alors que le code change souvent. Placer l'installation des dépendances avant la copie du code évite de réinstaller toutes les bibliothèques à chaque modification du code.

3. **Pourquoi `requirements-docker.txt` contient-il `scikit-learn==1.8.0` et pas `scikit-learn>=1.5` ?**
   Le verrouillage exact garantit la compatibilité avec le modèle sérialisé (model.joblib) et la reproductibilité de l'image dans le temps.

4. **Pourquoi ni `mlflow`, ni `dvc`, ni `pytest` dans l'image ?**
   L'image de production sert uniquement à exécuter l'API et l'interface Streamlit. Exclure les outils d'entraînement, de suivi et de test réduit la taille de l'image et la surface d'attaque.

## 3. Sprint 1 : le Dockerfile & `.dockerignore`

- `Dockerfile` basé sur `python:3.11-slim`, `WORKDIR /app`, `COPY requirements-docker.txt .`, `RUN pip install --no-cache-dir -r requirements-docker.txt`, `COPY maintai/ ./maintai/`, `COPY ui/ ./ui/`, `EXPOSE 8000`, `CMD ["uvicorn", "maintai.api.main:app", "--host", "0.0.0.0", "--port", "8000"]`.
- `.dockerignore` exclut `.venv/`, `data/`, `models/`, `.env`, `mlflow.db`, `mlruns/`, `.dvc/`, `tests/`, `__pycache__/`.
- `--host 0.0.0.0` est indispensable dans un conteneur : avec `127.0.0.1`, le serveur n'écoute que sur l'interface locale du conteneur et est inaccessible depuis l'hôte malgré `-p`.

## 4. Sprint 2 : Docker Compose

- `compose.yaml` définit deux services (`api` sur `8001:8000` avec volume `./models:/app/models:ro` et `env_file: .env`, et `ui` sur `8501:8501` avec `MAINTAI_API_URL: http://api:8000` et volume `./data:/app/data:ro`).
- Depuis le conteneur `ui`, l'API est joignable à l'adresse `http://api:8000` (nom du service sur le réseau Compose), alors que `localhost:8000` échoue (`Connection refused`) car `localhost` désigne le conteneur `ui` lui-même.

## 5. Décision : ADR 005

Voir `005-image-docker_Chaimaa_Haddad.md`.

## 6. Questions de compréhension

1. **Qu'est-ce qui entre dans l'image, et qu'est-ce qui arrive au lancement ?**
   Dans l'image : Python 3.11, les dépendances figées de `requirements-docker.txt`, et le code (`maintai/`, `ui/`). Au lancement : les secrets via `env_file: .env`, le modèle et les données via les volumes montés en lecture seule (`./models`, `./data`).
2. **Pourquoi la clé API n'est-elle jamais dans l'image ?**
   Toute personne ayant accès à l'image pourrait lire les variables ou fichiers qui y sont intégrés ; `.env` reste hors de l'image grâce à `.dockerignore`.
3. **Livrer un modèle (TP4, TP5) : qu'est-ce que Docker ajoute ?**
   Docker livre l'environnement d'exécution complet et reproductible (OS minimal, Python, bibliothèques système et Python) en plus du code, des données et du modèle.
