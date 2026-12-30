"""Authentification par clé API (en-tête X-API-Key) et rôles : opérateur ou admin."""
import os
import secrets
from typing import Annotated

from fastapi import Depends, Header, HTTPException


def _egales(recue, attendue):
    return bool(recue and attendue) and secrets.compare_digest(recue.encode(), attendue.encode())


def require_api_key(x_api_key: str | None = Header(default=None)) -> str:
    """Refuse la requête si la clé est absente ou fausse ; sinon rend le rôle de la clé."""
    cle, cle_admin = os.environ.get("VEHICULES_API_KEY"), os.environ.get("VEHICULES_ADMIN_KEY")
    if not cle:
        raise HTTPException(500, "VEHICULES_API_KEY n'est pas configurée sur le serveur")
    if _egales(x_api_key, cle_admin):
        return "admin"
    if _egales(x_api_key, cle):
        return "operateur"
    raise HTTPException(401, "Clé API absente ou invalide")


def require_admin(role: Annotated[str, Depends(require_api_key)]) -> str:
    """Une clé valide ne suffit pas : il faut la clé admin (403 sinon)."""
    if role != "admin":
        raise HTTPException(403, "Réservé à l'administrateur")
    return role
