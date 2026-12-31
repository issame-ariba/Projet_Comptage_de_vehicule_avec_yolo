"""Client de l'API (TP3) : ce que l'interface Streamlit et le simulateur de requêtes appellent.

Une seule classe, sans état caché : l'adresse et la clé sont passées à la construction.
Toute erreur (API arrêtée, clé refusée, réponse 4xx/5xx) devient une ``ApiError`` lisible.
"""
import os

import requests

URL_DEFAUT = os.environ.get("VEHICULES_API_URL", "http://127.0.0.1:8000")


class ApiError(RuntimeError):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class ApiClient:
    def __init__(self, base_url=URL_DEFAUT, api_key=None, timeout=10, session=None):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key if api_key is not None else os.environ.get("VEHICULES_API_KEY", "")
        self.timeout = timeout
        self.http = session or requests.Session()

    def _appel(self, methode, chemin, timeout=None, **kwargs):
        entetes = {"X-API-Key": self.api_key} if self.api_key else {}
        try:
            r = self.http.request(methode, self.base_url + chemin, headers=entetes,
                                  timeout=timeout or self.timeout, **kwargs)
        except requests.RequestException as exc:
            raise ApiError(f"API injoignable à {self.base_url} ({type(exc).__name__})") from None
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail", r.text)
            except ValueError:
                detail = r.text
            raise ApiError(f"{r.status_code} : {detail}", r.status_code)
        return r.json()

    # ---- sans clé
    def sante(self):
        return self._appel("GET", "/health")

    def stats(self):
        return self._appel("GET", "/stats")

    # ---- avec clé
    def analyses(self):
        return self._appel("GET", "/v1/analyses")

    def evenements(self, analysis_id):
        return self._appel("GET", f"/v1/analyses/{int(analysis_id)}/events")

    def explication(self, analysis_id, event_id):
        return self._appel("GET", f"/v1/analyses/{int(analysis_id)}/events/{int(event_id)}/explication")

    def analyser(self, nom, contenu, ligne=50, max_frames=300, timeout=1800):
        """Envoie une vidéo ; l'analyse YOLO tourne côté API (longue : délai d'attente élevé)."""
        return self._appel("POST", "/v1/analyses", timeout=timeout,
                           params={"ligne": ligne, "max_frames": max_frames},
                           files={"video": (nom, contenu, "application/octet-stream")})

    def question(self, texte):
        return self._appel("POST", "/v1/question", json={"question": texte})

    def incident(self, message):
        return self._appel("POST", "/v1/incident", json={"message": message}, timeout=120)
