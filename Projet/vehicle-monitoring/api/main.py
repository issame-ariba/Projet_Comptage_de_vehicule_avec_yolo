"""API du comptage de véhicules : analyses, historique, assistant documentaire, surveillance.

Lancement : uvicorn api.main:app            Documentation : http://localhost:8000/docs
"""
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from api.schemas import AnalysisOut, AnswerOut, HealthOut, MessageIn, QuestionIn
from api.security import require_admin, require_api_key
from config import PROJECT_ROOT, load_config, resolve_path
from src import __version__
from src import explainability as xai
from src.database import Database
from src.llm import Signalement, extraire_signalement, ollama_signalement
from src.monitoring import RequestStats, log_analysis, logger, video_signals
from src.rag import RagError, RagIndex, answer, make_generator
from src.video_loader import video_info

VIDEO_TYPES = {".mp4", ".avi", ".mov", ".webm"}
MAX_UPLOAD = 200 * 1024 * 1024
app = FastAPI(title="Comptage de véhicules", version=__version__)
stats = RequestStats()
une_analyse = threading.Lock()   # un seul calcul YOLO à la fois
# CORS (TP2) : seules ces origines peuvent appeler l'API depuis un navigateur.
ORIGINES = [o.strip() for o in os.environ.get(
    "VEHICULES_CORS_ORIGINS", "http://localhost:8501,http://127.0.0.1:8501").split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=ORIGINES, allow_methods=["GET", "POST"],
                   allow_headers=["X-API-Key", "Content-Type"])


@app.middleware("http")
async def journal(request: Request, call_next):
    """Chaque requête : une ligne dans le journal et un passage dans les compteurs."""
    debut = time.perf_counter()
    response = await call_next(request)
    ms = (time.perf_counter() - debut) * 1000
    stats.record(response.status_code, ms)
    logger.info("%s %s %d %.1f ms", request.method, request.url.path, response.status_code, ms)
    return response


def get_session_factory():
    """L'analyse réelle ; les tests la remplacent par un faux (dependency_overrides)."""
    from src.main import AnalysisSession
    return AnalysisSession


def get_llm():
    return ollama_signalement


def get_config():
    return load_config()


Cfg = Annotated[dict, Depends(get_config)]


def _base(cfg):
    return Database(resolve_path(cfg["output"]["db_path"]))


def _index(cfg):
    try:
        return RagIndex.load(cfg["rag"], PROJECT_ROOT)
    except (RagError, OSError):
        return RagIndex.build(cfg["rag"], PROJECT_ROOT)


@app.get("/", include_in_schema=False)
def page():
    return FileResponse(PROJECT_ROOT / "web" / "index.html")


@app.get("/health", response_model=HealthOut)
def health(cfg: Cfg):
    return HealthOut(status="ok", model_loaded=resolve_path(cfg["model_path"]).is_file())


@app.get("/stats")
def get_stats():
    return stats.summary()


router = APIRouter(prefix="/v1", dependencies=[Depends(require_api_key)])


@router.post("/analyses", response_model=AnalysisOut)
def analyser(cfg: Cfg, factory: Annotated[object, Depends(get_session_factory)],
             video: Annotated[UploadFile, File()],
             max_frames: Annotated[int, Query(ge=1, le=5000)] = 300,
             ligne: Annotated[int, Query(ge=10, le=90)] = 50):
    """Analyse une vidéo envoyée ; ``ligne`` = hauteur de la ligne de comptage en %."""
    suffixe = Path(video.filename or "").suffix.lower()
    if suffixe not in VIDEO_TYPES:
        raise HTTPException(415, f"Format accepté : {', '.join(sorted(VIDEO_TYPES))}")
    if not une_analyse.acquire(blocking=False):
        raise HTTPException(429, "Une analyse est déjà en cours")
    chemin = None
    try:
        # nom choisi par le serveur : celui du client n'est jamais utilisé comme chemin
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffixe) as f:
            chemin, taille = Path(f.name), 0
            while bloc := video.file.read(1 << 20):
                taille += len(bloc)
                if taille > MAX_UPLOAD:
                    raise HTTPException(413, "Vidéo trop grande (200 Mo au plus)")
                f.write(bloc)
        try:
            hauteur = video_info(chemin)["height"]
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(422, "Vidéo illisible") from exc
        cfg = {**cfg, "line_y": int(hauteur * ligne / 100)}
        resultat = factory(chemin, cfg).run(max_frames=max_frames)
        log_analysis({**video_signals(chemin, max_frames), "total": resultat["total"]})
        return AnalysisOut(**{k: resultat[k] for k in AnalysisOut.model_fields})
    finally:
        une_analyse.release()
        if chemin:
            chemin.unlink(missing_ok=True)


@router.get("/analyses")
def historique(cfg: Cfg):
    db = _base(cfg)
    try:
        return [{k: a[k] for k in ("id", "status", "frames_processed", "total_count")}
                for a in db.list_analyses()]
    finally:
        db.close()


@router.get("/analyses/{analysis_id}/events")
def evenements(analysis_id: int, cfg: Cfg):
    db = _base(cfg)
    try:
        if db.get_analysis(analysis_id) is None:
            raise HTTPException(404, "Analyse inconnue")
        return [{k: e[k] for k in ("id", "event_type", "track_id", "vehicle_class", "video_time_s",
                                   "review_status")} for e in db.list_events(analysis_id)]
    finally:
        db.close()


@router.get("/analyses/{analysis_id}/events/{event_id}/explication")
def explication(analysis_id: int, event_id: int, cfg: Cfg):
    """Pourquoi cette alerte (TP10) : faits mesurés, règle déclenchée, conclusion et limites.

    Même module que l'onglet « Explication » de la fenêtre (src/explainability.py)."""
    db = _base(cfg)
    try:
        analyse = db.get_analysis(analysis_id)
        evenement = next((e for e in db.list_events(analysis_id) if e["id"] == event_id), None)
    finally:
        db.close()
    if analyse is None or evenement is None:
        raise HTTPException(404, "Analyse ou événement inconnu")
    pistes = {}
    chemin = analyse.get("tracks_csv")
    if chemin and resolve_path(chemin).is_file():
        pistes = xai.read_tracks(resolve_path(chemin))
    return xai.explain_event(evenement, analyse, pistes).to_dict()


@router.post("/question", response_model=AnswerOut)
def question(body: QuestionIn, cfg: Cfg):
    """Réponse à partir des documents du projet, avec ses sources (mêmes droits que la fenêtre)."""
    try:
        r = answer(body.question, _index(cfg), make_generator(cfg["rag"]))
    except RagError as exc:
        raise HTTPException(503, str(exc)) from None
    return AnswerOut(reponse=r.text, mode=r.mode, avertissements=r.warnings,
                     sources=[h.chunk.citation() for h in r.sources])


@router.post("/signalement", response_model=Signalement)
@router.post("/incident", response_model=Signalement)
def signalement(body: MessageIn, llm: Annotated[object, Depends(get_llm)]):
    """Le message libre d'un opérateur, rendu en signalement vérifié (LLM local Ollama)."""
    try:
        return extraire_signalement(body.message, llm)
    except ValueError as exc:
        raise HTTPException(502, str(exc)) from None
    except OSError as exc:
        raise HTTPException(503, "LLM Ollama indisponible") from exc


@router.post("/reindex", dependencies=[Depends(require_admin)])
def reindex(cfg: Cfg):
    index = RagIndex.build(cfg["rag"], PROJECT_ROOT)
    return {"passages": index.store.meta["chunk_count"]}


app.include_router(router)
