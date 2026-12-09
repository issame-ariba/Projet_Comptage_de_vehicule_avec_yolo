# Compte rendu · TP6 : conteneuriser MaintAI (Docker, Docker Compose)

**Groupe :** G1 · **Membre :** Issam Ariba · **Date :** 09/12/2026

---

## 1. Mise en place (dans `TP/TP6`)

Sortie de `docker run hello-world` (première ligne) et de `docker version` (lignes Client et Server) :

```text
Hello from Docker!

Client:
 Version:           29.10.1

Server:
 Engine:
  Version:          29.10.1
```

Dernière ligne de `python -m pytest` après la mise en place :

```text
38 passed, 4 warnings in 31.07s
```

## 2. Image et conteneur (pendant le premier build)

1. **Quelle différence entre une image et un conteneur ?**

   Une image Docker est un modèle immuable qui contient l'application, ses dépendances et les instructions nécessaires à son exécution. Un conteneur est une instance de cette image en cours d'exécution ou arrêtée. Plusieurs conteneurs peuvent être créés à partir de la même image.

2. **Pourquoi `COPY requirements-docker.txt` est-il placé avant `COPY maintai` ?**

   Cette organisation permet de profiter du cache Docker. Les dépendances changent généralement moins souvent que le code source. Docker peut donc réutiliser la couche d'installation des bibliothèques si seul le code de l'application est modifié, ce qui accélère les reconstructions.

3. **Pourquoi `requirements-docker.txt` contient-il `scikit-learn==1.8.0` et pas `scikit-learn>=1.5` ?**

   Le verrouillage de version garantit un environnement reproductible et évite qu'une installation ultérieure récupère une version différente de celle utilisée pour entraîner et sauvegarder le modèle. Cela limite les risques d'incompatibilité entre l'environnement d'entraînement et celui d'exécution.

4. **Pourquoi ni `mlflow`, ni `dvc`, ni `pytest` dans l'image ?**

   Ces outils sont principalement utilisés pendant le développement, l'entraînement, le suivi des expériences ou les tests. L'image de production doit contenir uniquement les dépendances nécessaires à l'exécution de l'API et de l'interface. Cela réduit sa taille et limite les composants inutiles.

## 3. Sprint 1 : le Dockerfile

Votre `Dockerfile` :

```dockerfile
# Image de MaintAI : le code et ses bibliothèques, sans les données ni le modèle.
# Construire : docker build -t maintai:0.4.0 .

# 1. Image de base
FROM python:3.11-slim

# 2. Dossier de travail
WORKDIR /app

# 3. Installer les dépendances avant de copier le code
COPY requirements-docker.txt .
RUN pip install --no-cache-dir -r requirements-docker.txt

# 4. Copier le code de l'application
COPY maintai/ ./maintai/
COPY ui/ ./ui/

# 5. Variables d'environnement
ENV MAINTAI_MODELS_DIR=/app/models
ENV MAINTAI_DATA_PATH=/app/data/sensors.csv

# 6. Port et démarrage de l'API
EXPOSE 8000
CMD ["uvicorn", "maintai.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

| Build | Durée | Taille de l'image (`docker images`) |
|---|---|---|
| Premier build | Non relevée | 260 MB (taille de contenu affichée) |
| Reconstruction après le premier build | Environ 0,9 s pour l'export final ; durée totale non relevée | 260 MB |

**Remarque :** la reconstruction observée a été exécutée sans modification préalable de `maintai/predict.py`. Elle a montré la réutilisation du cache, mais ne constitue pas une mesure après modification du code.

Que signifie `CACHED` dans le journal du second build ?

`CACHED` signifie que Docker a réutilisé une couche déjà construite lors d'une construction précédente, au lieu de refaire cette étape. Dans notre résultat, les étapes `COPY requirements-docker.txt` et `RUN pip install --no-cache-dir -r requirements-docker.txt` étaient en cache. Les copies des dossiers `maintai` et `ui` ont été réexécutées.

## 4. Sprint 1 : lancer un conteneur

Votre commande `docker run` :

```powershell
docker.exe run -d --name maintai-api -p 8001:8000 --env-file .env -v "${PWD}/models:/app/models:ro" maintai:0.4.0
```

| Essai | Réponse |
|---|---|
| `GET /health` | `{"status":"ok","model_loaded":true}` |
| `POST /v1/predict` sans clé | Requête refusée : `Clé API absente ou invalide`. |
| `POST /v1/predict` avec la clé | Prédiction réussie : probabilité de panne de `0.96`, alerte `true`, seuil `0.30` pour les valeurs testées. |

**Piège 1.** Sans l'option `-v ...models...`, que répondent `/health` et `/v1/predict` ? Pourquoi ?

Sans montage du dossier contenant le modèle, le résultat de `GET /health` est :

```json
{
  "status": "ok",
  "model_loaded": false
}
```

L'API démarre, mais le modèle n'est pas chargé car le dossier `models` n'est pas disponible dans le conteneur. Une prédiction valide n'est donc pas possible dans cette configuration. Le résultat HTTP précis de `POST /v1/predict` n'a pas été conservé pendant l'expérience.

**Piège 2.** Avec `--host 127.0.0.1`, que disent `docker logs test` et `http://localhost:8002/health` ? Pourquoi ?

Les journaux du conteneur indiquent :

```text
INFO:     Started server process [1]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:8000
```

Dans notre essai, le port hôte utilisé était `8003` (et non `8002`). La requête vers `http://localhost:8003/health` a échoué avec :

```text
The response ended prematurely. (ResponseEnded)
```

L'application écoute uniquement sur l'interface de boucle locale du conteneur. La publication du port Docker ne suffit pas à rendre le serveur accessible depuis l'extérieur. Il faut utiliser `--host 0.0.0.0` pour écouter sur toutes les interfaces réseau du conteneur.

## 5. Sprint 2 : Docker Compose

Votre `compose.yaml` :

```yaml
services:
  api:
    build: .
    image: maintai:0.4.0
    env_file: .env
    ports:
      - "8001:8000"
    volumes:
      - ./models:/app/models:ro

  ui:
    image: maintai:0.4.0
    command:
      - python
      - -m
      - streamlit
      - run
      - ui/app.py
      - --server.address=0.0.0.0
      - --server.port=8501
      - --server.headless=true
    environment:
      MAINTAI_API_URL: http://api:8000
    ports:
      - "8501:8501"
    volumes:
      - ./data:/app/data:ro
    depends_on:
      - api
```

Sortie de `docker compose ps` :

```text
NAME        IMAGE           COMMAND                  SERVICE   CREATED          STATUS          PORTS
tp6-api-1   maintai:0.4.0   "uvicorn maintai.api…"   api       Up               Up              0.0.0.0:8001->8000/tcp
tp6-ui-1    maintai:0.4.0   "python -m streamlit…"   ui        Up               Up              0.0.0.0:8501->8501/tcp
```

Quelle URL affiche la barre latérale de l'interface ? D'où vient-elle ?

L'URL utilisée pour joindre l'API depuis l'interface est :

```text
http://api:8000
```

Elle provient de la variable d'environnement `MAINTAI_API_URL`, définie dans `compose.yaml`. Le nom `api` correspond au nom du service Docker Compose. Les services d'un même réseau Compose peuvent communiquer entre eux en utilisant leur nom de service. Le port `8000` est le port interne du conteneur API.

Résultat des deux commandes `docker compose exec ui ...` (avec `api` puis avec `localhost`). Pourquoi la seconde échoue-t-elle ?

Commande avec `api` :

```powershell
docker.exe compose exec ui python -c "import urllib.request; print(urllib.request.urlopen('http://api:8000/health').read().decode())"
```

Résultat :

```text
{"status":"ok","model_loaded":true}
```

Commande avec `localhost` :

```powershell
docker.exe compose exec ui python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:8000/health',timeout=3).read().decode())"
```

Résultat :

```text
ConnectionRefusedError: [Errno 111] Connection refused
urllib.error.URLError: <urlopen error [Errno 111] Connection refused>
```

La seconde commande échoue car `localhost` désigne le conteneur UI lui-même, et non le conteneur API. L'API est accessible depuis l'interface avec le nom de service `api` sur le port interne `8000`.

Dernière ligne de `python -m pytest` à la fin du sprint 2 :

```text
38 passed, 4 warnings in 31.07s
```

Les quatre avertissements sont des avertissements de dépréciation ou de schéma MLflow ; ils n'ont pas empêché la réussite des tests.

## 6. Décision : l'ADR 005

La décision est de construire une image Docker `maintai:0.4.0` contenant le code de l'application et ses dépendances d'exécution, sans intégrer les données, le modèle ni les secrets. Le modèle et les données sont fournis au lancement par des volumes, tandis que la clé API est transmise par le fichier `.env` afin de séparer l'image de la configuration et des éléments sensibles.

## 7. Questions de compréhension

1. **Qu'est-ce qui entre dans l'image, et qu'est-ce qui arrive au lancement ? Donnez le moyen pour chaque élément.**

   L'image contient l'environnement Python, les dépendances définies dans `requirements-docker.txt`, ainsi que le code des dossiers `maintai/` et `ui/`, copiés avec les instructions `COPY` du Dockerfile. Le modèle est fourni au lancement par le volume `./models:/app/models:ro`, les données par le volume `./data:/app/data:ro` pour l'interface, et la clé API par `env_file: .env`.

2. **Pourquoi la clé API n'est-elle jamais dans l'image ?**

   La clé API est un secret. L'intégrer à l'image risquerait de la rendre accessible à toute personne ayant accès à cette image. Elle est donc fournie au lancement par le fichier `.env`, qui est exclu du contexte de construction avec `.dockerignore`.

3. **Livrer un modèle (TP4, TP5) : qu'est-ce que Docker ajoute à la liste ?**

   Docker permet de livrer le modèle avec un environnement d'exécution maîtrisé : version de Python, bibliothèques, code et commande de démarrage. Il facilite la reproductibilité du déploiement et réduit les différences entre les environnements de développement et de production. Le modèle peut rester externe à l'image et être monté au lancement.

## 8. Le rendu Git

- **Lien de la pull request :** non réalisé.
- **Le tag `tp6` existe sur GitHub :** non vérifié / non créé.
- **`git status` avant le commit :** non vérifié, aucun commit ni pull request réalisé.

La partie Git n'a pas été effectuée, conformément au choix de ne pas traiter cette partie du TP.

## 9. Ce qui reste flou

Les points qui restent à approfondir sont :
- La différence entre la durée totale d'un build et la durée de certaines étapes affichées dans les journaux Docker.
- Le comportement HTTP exact de `POST /v1/predict` lorsque le modèle n'est pas chargé.
- La réalisation du rendu Git (commit, tag et pull request), qui n'a pas été effectuée dans ce TP.

