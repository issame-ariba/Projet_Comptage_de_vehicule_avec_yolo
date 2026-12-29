"""Configuration commune des tests.

- Les réglages d'Ultralytics restent dans le dossier du projet.
- La racine du projet est importable (module ``config``).
"""
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("YOLO_CONFIG_DIR", str(PROJECT_ROOT / ".ultralytics"))
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated_user_files(tmp_path_factory, monkeypatch):
    """Préférences de l'interface et scènes locales : jamais celles de
    l'utilisateur pendant les tests (fichiers temporaires)."""
    base = tmp_path_factory.mktemp("user_files")
    from src import app_settings, scenes
    monkeypatch.setattr(app_settings, "SETTINGS_PATH", base / "app_settings.json")
    monkeypatch.setattr(scenes, "LOCAL_DIR", base / "local")
    monkeypatch.setattr(scenes, "LOCAL_CATALOG_PATH", base / "local" / "scenes.json")
    # comptes : jamais la base results/auth.db ni le fichier des identifiants de démo
    from src import auth
    monkeypatch.setattr(auth, "DEFAULT_DB_PATH", base / "auth.db")
    monkeypatch.setattr(auth, "DEMO_CREDENTIALS_PATH", base / "COMPTES_DEMO.txt")
