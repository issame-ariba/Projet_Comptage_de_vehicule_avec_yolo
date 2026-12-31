"""Préférences de l'interface (membre 4), persistées dans
``results/app_settings.json`` (dossier non versionné).

Ces préférences concernent l'affichage dans l'interface et le CHOIX DU MODÈLE
de détection ; les règles d'analyse (seuils, calibration, zones) restent dans
les fichiers de configuration JSON, validés par ``config.validate_config``.
"""
import json
from pathlib import Path

from config import PROJECT_ROOT

SETTINGS_PATH = PROJECT_ROOT / "results" / "app_settings.json"
MODELS_DIR = PROJECT_ROOT / "models"

DEFAULTS = {
    # vitesses estimées (calibration non vérifiée) affichées avec la mention
    # « ~ … est. » dans l'interface ; False -> politique du fichier de config.
    # Défaut True depuis le 30/12/2026 (demande de l'équipe) : la vitesse estimée de
    # chaque véhicule est affichée, toujours marquée « * » / « ~ … est. » tant que la
    # calibration n'est pas validée ; décocher dans Paramètres pour la masquer.
    # (Du 26/12 au 29/12/2026, le défaut était False : km/h masqués.)
    "show_estimated_speeds": True,
    # calques de l'aperçu vidéo (la vidéo enregistrée garde tout)
    "layers": {"boxes": True, "labels": True, "zones": True},
    # modèle de détection choisi dans l'interface ("" : celui de la configuration,
    # models/best.pt par défaut) ; chemin relatif à la racine du projet
    "detection_model": "",
}


def _merge(base, extra):
    out = dict(base)
    for key, value in (extra or {}).items():
        if key in base and isinstance(base[key], dict) and isinstance(value, dict):
            out[key] = {k: bool(value.get(k, v)) for k, v in base[key].items()}
        elif key in base and isinstance(base[key], bool):
            out[key] = bool(value)
        elif key in base and isinstance(base[key], str):
            out[key] = value if isinstance(value, str) else base[key]
    return out


def available_models(models_dir=None):
    """Modèles de détection proposés : fichiers ``models/*.pt`` (best.pt d'abord).

    Chaque entrée : (chemin relatif au projet, description). La description
    vient du fichier ``<modèle>.json`` voisin s'il existe (classes, données,
    évaluation), sinon du seul nom de fichier."""
    models_dir = Path(models_dir or MODELS_DIR)
    out = []
    for pt in sorted(models_dir.glob("*.pt"), key=lambda p: (p.name != "best.pt", p.name)):
        try:
            rel = pt.resolve().relative_to(PROJECT_ROOT).as_posix()
        except ValueError:
            rel = str(pt)
        info = model_info(pt)
        out.append((rel, info.get("label") or pt.name))
    return out


def model_info(model_path):
    """Métadonnées du fichier ``<modèle>.json`` (vide si absent ou illisible)."""
    meta = Path(model_path).with_suffix(".json")
    try:
        data = json.loads(meta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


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
    chosen = settings.get("detection_model")
    if chosen:
        path = Path(chosen) if Path(chosen).is_absolute() else PROJECT_ROOT / chosen
        if path.exists():           # modèle disparu : celui de la configuration
            out["model_path"] = chosen
    speed = out.get("speed") or {}
    if out.get("calibration") and speed.get("calibration_status") != "verified":
        # 29/12/2026 : dans l'interface, les km/h d'une calibration NON validée ne sont
        # affichés que si l'utilisateur coche « Afficher les vitesses estimées », même si
        # la configuration de la scène les autorise (show_unverified_kmh). Le mode console
        # (--headless) suit toujours la configuration.
        speed["show_unverified_kmh"] = bool(settings.get("show_estimated_speeds"))
        out["speed"] = speed
    return out
