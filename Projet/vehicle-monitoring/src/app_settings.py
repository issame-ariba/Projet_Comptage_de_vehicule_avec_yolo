"""Préférences de l'interface (membre 4), persistées dans
``results/app_settings.json`` (dossier non versionné).

Ces préférences ne concernent QUE l'affichage dans l'interface ; les règles
d'analyse (seuils, calibration, zones) restent dans les fichiers de
configuration JSON, validés par ``config.validate_config``.
"""
import json
from pathlib import Path

from config import PROJECT_ROOT

SETTINGS_PATH = PROJECT_ROOT / "results" / "app_settings.json"

DEFAULTS = {
    # vitesses estimées (calibration non vérifiée) affichées avec la mention
    # « ~ … est. » dans l'interface ; False -> politique du fichier de config
    "show_estimated_speeds": True,
    # calques de l'aperçu vidéo (la vidéo enregistrée garde tout)
    "layers": {"boxes": True, "labels": True, "zones": True},
}


def _merge(base, extra):
    out = dict(base)
    for key, value in (extra or {}).items():
        if key in base and isinstance(base[key], dict) and isinstance(value, dict):
            out[key] = {k: bool(value.get(k, v)) for k, v in base[key].items()}
        elif key in base and isinstance(base[key], bool):
            out[key] = bool(value)
    return out


def load(path=None):
    """Préférences (valeurs par défaut si le fichier est absent ou illisible)."""
    path = Path(path or SETTINGS_PATH)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    return _merge(DEFAULTS, data if isinstance(data, dict) else {})


def save(settings, path=None):
    path = Path(path or SETTINGS_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = _merge(DEFAULTS, settings)
    path.write_text(json.dumps(clean, indent=2, ensure_ascii=False), encoding="utf-8")
    return clean


def session_config(cfg, settings):
    """Copie de ``cfg`` pour une analyse lancée depuis l'interface : si la
    préférence « vitesses estimées » est active et que la calibration n'est pas
    vérifiée, les km/h sont affichés (marqués « ~ … est. ») au lieu d'être
    masqués. Les alertes, seuils et valeurs enregistrées ne changent pas."""
    import copy
    out = copy.deepcopy(cfg)
    speed = out.get("speed") or {}
    if (settings.get("show_estimated_speeds") and out.get("calibration")
            and speed.get("calibration_status") != "verified"):
        speed["show_unverified_kmh"] = True
        out["speed"] = speed
    return out
