
"""API MaintAI : expose le modèle de prédiction de panne.

Lancement : uvicorn maintai.api.main:app --reload
"""
import time
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

from maintai import __version__
from maintai.api.schemas import HealthOut, PredictionOut, SensorReading
from maintai.api.security import require_api_key
from maintai.config import get_settings
from maintai.monitoring import RequestStats, log_prediction, logger
from maintai.predict import Predictor

# État partagé de l'API : contient le modèle chargé au démarrage
state: dict = {}

# Compteurs des requêtes HTTP depuis le démarrage de l'API
stats = RequestStats()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Le modèle est chargé une seule fois, au démarrage,
    # et non à chaque requête.
    try:
        state["predictor"] = Predictor.load(get_settings())
    except FileNotFoundError:
        # L'API démarre même si le modèle n'existe pas.
        # La route /health indiquera alors que le modèle n'est pas chargé.
        state["predictor"] = None

    yield

    # Nettoyage de l'état à l'arrêt de l'API
    state.clear()


# Création de l'application FastAPI
app = FastAPI(
    title="MaintAI API",
    version=__version__,
    description="Prédiction de panne à partir de relevés de capteurs.",
    lifespan=lifespan,
)

# Configuration du CORS pour autoriser les requêtes du frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(get_settings().cors_origins),
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-API-Key"],
)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Enregistre chaque requête HTTP et mesure son temps de réponse."""

    # 1. Enregistrer le temps de début de la requête
    start = time.perf_counter()

    # 2. Exécuter la requête et récupérer la réponse
    response = await call_next(request)

    # 3. Calculer la durée d'exécution en millisecondes
    duration_ms = (time.perf_counter() - start) * 1000

    # 4. Mettre à jour les compteurs de statistiques
    stats.record(response.status_code, duration_ms)

    # 5. Écrire les informations de la requête dans le journal
    logger.info(
        "%s %s %d %.1f ms",
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
    )

    return response


# Les routes /v1 nécessitent une clé API valide
router = APIRouter(
    prefix="/v1",
    dependencies=[Depends(require_api_key)],
)


@app.get("/health", response_model=HealthOut)
def health() -> HealthOut:
    """Vérifie l'état de fonctionnement de l'API et du modèle."""

    return HealthOut(
        status="ok",
        model_loaded=state.get("predictor") is not None,
    )


@app.get("/stats")
def get_stats() -> dict:
    """Retourne les statistiques des requêtes depuis le démarrage."""

    return stats.summary()


@router.post("/predict", response_model=PredictionOut)
def predict(reading: SensorReading) -> PredictionOut:
    """Effectue une prédiction à partir d'un relevé de capteurs."""

    # Récupérer le modèle chargé au démarrage
    predictor = state.get("predictor")

    # Vérifier que le modèle est disponible
    if predictor is None:
        raise HTTPException(
            status_code=503,
            detail="Modèle non chargé : lancez python -m maintai.train puis redémarrez l'API",
        )

    # Convertir le relevé en dictionnaire et effectuer la prédiction
    reading_data = reading.model_dump()
    result = predictor.predict(reading_data)

    # Enregistrer le relevé et le résultat dans le journal des prédictions
    settings = get_settings()
    log_prediction(settings.predictions_log, reading_data, result)

    # Retourner le résultat au format attendu par l'API
    return PredictionOut(**result)


# Ajouter les routes protégées à l'application
app.include_router(router)
