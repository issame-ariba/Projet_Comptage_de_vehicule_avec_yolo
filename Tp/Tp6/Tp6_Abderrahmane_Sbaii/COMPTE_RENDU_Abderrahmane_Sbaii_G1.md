# Compte rendu · TP6 : conteneuriser MaintAI (Docker, Docker Compose)

**Groupe :** G1 · **Membre :** Abderrahmane Sbaii · **Date :** 09/12/2026

---

## 1. Mise en place

Docker fonctionne. Première ligne utile de `docker run --rm hello-world` :

```text
Hello from Docker!
```

Sortie de `docker version` :

```text
Client:
 Version:           29.8.2
 API version:       1.56
 Go version:        go1.26.8
 Git commit:        7fc2dff
 Built:             Wed Sep 30 19:35:42 2026
 OS/Arch:           windows/amd64
 Context:           desktop-linux

Server: Docker Desktop 4.95.0 (242831)
 Engine:
  Version:          29.8.2
  API version:      1.56 (minimum version 1.40)
  Go version:       go1.26.8
  Git commit:       8af9fe3
  Built:            Wed Sep 30 19:32:25 2026
  OS/Arch:          linux/amd64
  Experimental:     false
 containerd:
  Version:          v2.3.6
 runc:
  Version:          1.5.1
 docker-init:
  Version:          0.19.0
```

À la fin, `python -m pytest` :

```text
======================= 38 passed, 4 warnings in 58.95s =======================
```

Les quatre avertissements sont des dépréciations/hints de FastAPI, SQLAlchemy et MLflow; aucun test n'a échoué.

## 2. Image et conteneur

1. Une **image** est le modèle immuable contenant le système de fichiers et la configuration nécessaires. Un **conteneur** est une instance en cours d'exécution de cette image.
2. Les dépendances changent moins souvent que le code. Copier puis installer `requirements-docker.txt` avant le code permet à Docker de réutiliser cette couche en cache lorsque seuls les fichiers de l'application changent.
3. Le verrouillage `scikit-learn==1.8.0` rend l'environnement reproductible et cohérent avec la version qui a entraîné/sauvegardé le modèle. Une contrainte `>=1.5` laisserait pip choisir une version différente susceptible de modifier la compatibilité ou le comportement.
4. MLflow et DVC servent au suivi/versionnement pendant le développement; pytest sert aux tests. Ils ne sont pas nécessaires pour servir l'API et l'interface, et les exclure garde l'image plus légère.

## 3. Sprint 1 : le Dockerfile

```dockerfile
FROM python:3.11-slim

WORKDIR /app

COPY requirements-docker.txt .
RUN pip install --no-cache-dir -r requirements-docker.txt

COPY maintai/ ./maintai/
COPY ui/ ./ui/

ENV MAINTAI_MODELS_DIR=/app/models
ENV MAINTAI_DATA_PATH=/app/data/sensors.csv

EXPOSE 8000
CMD ["uvicorn", "maintai.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

Résultat de `docker build -t maintai:0.4.0 .` puis `docker images maintai:0.4.0` :

| Build | Durée | Taille rapportée par Docker |
|---|---:|---|
| Build réalisé | 559,3 s | 1,13 GB sur disque (260 MB de contenu) |
| Après modification de `maintai/predict.py` | Non réalisé | — |

```text
IMAGE           ID             DISK USAGE   CONTENT SIZE   EXTRA
maintai:0.4.0   87ec0f2e575f       1.13GB          260MB
```

`CACHED` signifie que BuildKit a réutilisé une couche déjà construite parce que ses entrées n'avaient pas changé; le build évite alors de refaire ce travail.

## 4. Sprint 1 : lancer un conteneur

Commande autonome possible pour l'API (la vérification effectuée pour ce compte rendu a utilisé Compose) :

```powershell
docker run -d --name maintai-api -p 8000:8000 --env-file .env -v "${PWD}/models:/app/models:ro" maintai:0.4.0
```

Essais HTTP réels sur le service Compose, pour le relevé `72.5 °C, 6.1 mm/s, 85 %, 15000 h` :

| Essai | Réponse |
|---|---|
| `GET /health` | `HTTP 200 {"status":"ok","model_loaded":true}` |
| `POST /v1/predict` sans clé | `HTTP 401 {"detail":"Clé API absente ou invalide"}` |
| `POST /v1/predict` avec la clé de `.env` | `HTTP 200 {"failure_probability":0.9553,"alert":true,"threshold":0.3,"model_version":"2026-12-09T18:48:43Z"}` |

**Piège 1.** Sans montage du modèle, l'API peut démarrer mais `/health` indique `{"status":"ok","model_loaded":false}`. `/v1/predict` répond `503` avec le message demandant d'entraîner le modèle : l'API ne trouve pas `model.joblib` dans le conteneur.

**Piège 2.** Avec `--host 127.0.0.1`, Uvicorn n'écoute que sur l'interface de boucle locale du conteneur (les logs annoncent l'adresse `127.0.0.1`). Le port publié ne peut donc pas joindre l'application depuis l'hôte; `http://localhost:8002/health` échoue. Il faut écouter sur `0.0.0.0`.

## 5. Sprint 2 : Docker Compose

```yaml
services:
  api:
    build: .
    image: maintai:0.4.0
    env_file: .env
    ports:
      - "8000:8000"
    volumes:
      - ./models:/app/models:ro

  ui:
    image: maintai:0.4.0
    command: ["python", "-m", "streamlit", "run", "ui/app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
    environment:
      MAINTAI_API_URL: http://api:8000
    ports:
      - "8501:8501"
    volumes:
      - ./data:/app/data:ro
    depends_on:
      - api
```

Sortie réelle de `docker compose ps` :

```text
NAME        IMAGE           COMMAND                  SERVICE   CREATED          STATUS          PORTS
tp6-api-1   maintai:0.4.0   "uvicorn maintai.api…"   api       35 seconds ago   Up 19 seconds   0.0.0.0:8000->8000/tcp, [::]:8000->8000/tcp
tp6-ui-1    maintai:0.4.0   "python -m streamlit…"   ui        25 seconds ago   Up 17 seconds   0.0.0.0:8501->8501/tcp, [::]:8501->8501/tcp
```

La barre latérale utilise `http://api:8000`, valeur de `MAINTAI_API_URL` dans l'environnement du service `ui`. Le nom `api` est résolu par le DNS du réseau Compose.

Résultat des deux appels depuis `ui` :

```text
http://api:8000/health
200 {"status":"ok","model_loaded":true}

http://localhost:8000/health
URLError <urlopen error [Errno 111] Connection refused>
```

Dans le conteneur `ui`, `localhost` désigne `ui` lui-même; l'API tourne dans le conteneur séparé `api`. Il faut donc utiliser son nom de service.

Après les corrections de configuration, la dernière ligne de `python -m pytest` est :

```text
======================= 38 passed, 4 warnings in 58.95s =======================
```

Les services ont ensuite été arrêtés par `docker compose down`; `docker compose ps` ne listait plus aucun conteneur.

## 6. Décision : ADR 005

La décision retient une image `maintai:0.4.0` basée sur `python:3.11-slim`, orchestrée en deux services avec Docker Compose, plutôt qu'une installation locale propre à chaque machine. Le code et les dépendances sont dans l'image, tandis que le modèle, les données et le secret API sont montés ou injectés à l'exécution.

## 7. Questions de compréhension

1. L'image contient Python, les bibliothèques figées dans `requirements-docker.txt`, le code `maintai/` et `ui/`. Le modèle et les données arrivent par les volumes en lecture seule `./models:/app/models:ro` et `./data:/app/data:ro`; la clé vient du fichier local `.env` chargé à l'exécution par `env_file`.
2. La clé API est un secret propre à l'environnement. L'intégrer dans l'image la rendrait récupérable et la propagerait à chaque copie de l'image; `.env` est exclu du contexte par `.dockerignore`.
3. Docker ajoute un environnement d'exécution reproductible et transportable. Il ne versionne pas le modèle à la place de DVC/MLflow; il permet de le fournir séparément au conteneur, ici au moyen d'un volume monté.

## 8. Le rendu Git

- Pull request : aucune créée; le travail a été poussé directement sur `main`, conformément à la demande.
- Le tag distant `tp6` existe : non (aucune référence `refs/tags/tp6` n'a été trouvée).
- Avant le commit, `.env`, `models/` et `data/*.csv` apparaissaient dans les fichiers à committer : non; seuls les sept fichiers demandés ont été préparés dans le dépôt de rendu.

## 9. Ce qui reste flou

Aucune question technique restante. Le point de vigilance est de générer le modèle avant le démarrage de l'API et de garder `.env`, `models/` et les données hors du dépôt public.
