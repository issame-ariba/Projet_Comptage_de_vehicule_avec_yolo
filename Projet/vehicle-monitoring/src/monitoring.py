"""Surveillance : journal des requêtes, compteurs et journal des vidéos analysées.

  le service  : répond-il ?                       -> GET /health
  les requêtes : codes, durées, erreurs            -> journal (docker logs) et GET /stats
  le modèle   : les images reçues changent-elles ? -> results/analyses.jsonl, puis python -m src.drift
"""
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np

from config import PROJECT_ROOT

logger = logging.getLogger("vehicules")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


class RequestStats:
    """Compteurs en mémoire depuis le démarrage de l'API."""

    def __init__(self):
        self.requests, self.errors, self.total_ms, self.by_status = 0, 0, 0.0, {}

    def record(self, status_code, ms):
        self.requests += 1
        self.total_ms += ms
        self.by_status[status_code] = self.by_status.get(status_code, 0) + 1
        if status_code >= 500:
            self.errors += 1

    def summary(self):
        return {"requests": self.requests, "errors": self.errors,
                "mean_latency_ms": round(self.total_ms / self.requests, 1) if self.requests else 0.0,
                "by_status": {str(k): v for k, v in sorted(self.by_status.items())}}


def image_signals(image):
    """Luminosité, contraste et netteté d'une image (ce que la caméra envoie au modèle)."""
    gris = cv2.cvtColor(cv2.resize(image, (640, 640)), cv2.COLOR_BGR2GRAY)
    return {"luminosite": float(gris.mean()), "contraste": float(gris.std()),
            "nettete": float(np.log1p(cv2.Laplacian(gris, cv2.CV_64F).var()))}


def video_signals(path, max_frames=300, samples=10):
    """Moyenne des signaux sur quelques images réparties dans la partie analysée."""
    cap = cv2.VideoCapture(str(path))
    try:
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or max_frames
        values = []
        for index in np.linspace(0, max(min(total, max_frames) - 1, 0), samples, dtype=int):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(index))
            ok, frame = cap.read()
            if ok:
                values.append(image_signals(frame))
    finally:
        cap.release()
    return {k: round(float(np.mean([v[k] for v in values])), 3) for k in values[0]} if values else {}


def log_path():
    return Path(os.environ.get("VEHICULES_LOG", PROJECT_ROOT / "results" / "analyses.jsonl"))


def log_analysis(record, path=None):
    path = Path(path) if path else log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    line = {"time": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), **record}
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")
