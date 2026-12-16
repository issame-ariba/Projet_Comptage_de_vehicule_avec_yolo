"""API MaintAI : sert les fonctions de santé, de statistiques et de prédiction.

Lancement :
    uvicorn maintai.api.main:app --reload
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

state: dict = {}
stats = RequestStats()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Charge le modèle une fois au démarrage de l'application."""
    try:
        state["predictor"] = Predictor.load(get_settings())
    except FileNotFoundError:
        # L'API reste disponible pour annoncer que le modèle n'est pas chargé.
        state["predictor"] = None
    yield
    state.clear()


app = FastAPI(
    title="MaintAI API",
    version=__version__,
    description="Prédiction de panne à partir de relevés de capteurs.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(get_settings().cors_origins),
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-API-Key"],
)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Mesure chaque requête et conserve ses compteurs en mémoire."""
    start = time.perf_counter()
    response = await call_next(request)
    duration_ms = (time.perf_counter() - start) * 1000
    stats.record(response.status_code, duration_ms)
    logger.info(
        "%s %s %d %.1f ms",
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
    )
    return response


router = APIRouter(
    prefix="/v1",
    dependencies=[Depends(require_api_key)],
)


@app.get("/health", response_model=HealthOut)
def health() -> HealthOut:
    """Indique si le service répond et si son modèle est chargé."""
    return HealthOut(status="ok", model_loaded=state.get("predictor") is not None)


@app.get("/stats")
def get_stats() -> dict:
    """Retourne les compteurs depuis le démarrage de l'API."""
    return stats.summary()


@router.post("/predict", response_model=PredictionOut)
def predict(reading: SensorReading) -> PredictionOut:
    """Valide un relevé, calcule une prédiction et journalise l'observation."""
    predictor = state.get("predictor")
    if predictor is None:
        raise HTTPException(
            status_code=503,
            detail=(
                "Modèle non chargé : lancez python -m maintai.train "
                "puis redémarrez l'API"
            ),
        )

    reading_data = reading.model_dump()
    result = predictor.predict(reading_data)
    log_prediction(get_settings().predictions_log, reading_data, result)
    return PredictionOut(**result)


app.include_router(router)
