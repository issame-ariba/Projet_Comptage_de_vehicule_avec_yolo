"""Catalogue des scènes de démonstration (membre 4).

Une scène associe une vidéo de ``videos/input/`` à SA configuration
(``configs/scenes.json``). L'interface s'en sert pour lancer une analyse
sans saisir de chemin, et pour signaler une configuration qui ne correspond
pas à la vidéo choisie (jamais d'application silencieuse d'une autre scène).
Aucune logique d'analyse ici : seulement des chemins et des contrôles.
"""
import json
from dataclasses import dataclass
from pathlib import Path

from config import PROJECT_ROOT, resolve_path

CATALOG_PATH = PROJECT_ROOT / "configs" / "scenes.json"
# scènes créées depuis la page « Paramètres » de l'interface (non versionnées)
LOCAL_DIR = PROJECT_ROOT / "configs" / "local"
LOCAL_CATALOG_PATH = LOCAL_DIR / "scenes.json"


class SceneCatalogError(ValueError):
    """Catalogue illisible ou mal formé (message lisible)."""


@dataclass(frozen=True)
class Scene:
    id: str
    title: str
    video: Path
    config: Path
    usage: str = ""
    controlled: bool = False

    @property
    def video_exists(self):
        return self.video.is_file()

    @property
    def config_exists(self):
        return self.config.is_file()

    def missing(self):
        """Fichiers manquants (liste de messages, vide si tout est présent)."""
        out = []
        if not self.video_exists:
            out.append(f"vidéo absente : {self.video}")
        if not self.config_exists:
            out.append(f"configuration absente : {self.config}")
        return out

    def label(self):
        """Libellé de la liste déroulante (fichiers manquants signalés)."""
        text = self.title
        if not self.video_exists:
            text += "  [vidéo absente]"
        elif not self.config_exists:
            text += "  [configuration absente]"
        return text


def same_path(a, b):
    try:
        return Path(a).resolve() == Path(b).resolve()
    except (OSError, ValueError):
        return False


def load_scenes(path=None, include_local=None):
    """Scènes du catalogue (chemins résolus depuis la racine du projet).

    Sans ``path`` : catalogue du projet PUIS scènes locales (``configs/local``,
    créées depuis l'interface). Catalogue absent -> liste vide (l'interface
    garde la sélection manuelle). Catalogue mal formé -> SceneCatalogError."""
    if include_local is None:
        include_local = path is None
    scenes = _load_catalog(Path(path) if path else CATALOG_PATH)
    if include_local:
        ids = {s.id for s in scenes}
        scenes += [s for s in _load_catalog(LOCAL_CATALOG_PATH) if s.id not in ids]
    return scenes


def register_local_scene(scene_id, title, video, config, usage=""):
    """Ajoute (ou remplace) une scène du catalogue LOCAL ; retourne la Scene."""
    LOCAL_CATALOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = json.loads(LOCAL_CATALOG_PATH.read_text(encoding="utf-8"))
        entries = [e for e in data.get("scenes", []) if e.get("id") != scene_id]
    except (OSError, ValueError, AttributeError):
        entries = []

    def rel(p):
        p = Path(p).resolve()
        try:
            return p.relative_to(PROJECT_ROOT).as_posix()
        except ValueError:
            return str(p)
    entries.append({"id": scene_id, "titre": title, "video": rel(video), "config": rel(config),
                    "usage": usage})
    LOCAL_CATALOG_PATH.write_text(json.dumps(
        {"_commentaire": "Scenes creees depuis l'interface (page Parametres). Non versionne.",
         "scenes": entries}, indent=2, ensure_ascii=False), encoding="utf-8")
    return next(s for s in _load_catalog(LOCAL_CATALOG_PATH) if s.id == scene_id)


def _load_catalog(path):
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        entries = data["scenes"]
        scenes, ids = [], set()
        for e in entries:
            sid = str(e["id"])
            if sid in ids:
                raise SceneCatalogError(f"Scène en double dans {path.name} : {sid}")
            ids.add(sid)
            scenes.append(Scene(id=sid, title=str(e.get("titre") or sid),
                                video=resolve_path(e["video"]), config=resolve_path(e["config"]),
                                usage=str(e.get("usage") or ""),
                                controlled=bool(e.get("controlee", False))))
        return scenes
    except SceneCatalogError:
        raise
    except (ValueError, KeyError, TypeError) as exc:
        raise SceneCatalogError(f"Catalogue de scènes invalide ({path}) : {exc}") from None


def scenes_for_video(video, scenes):
    """Scènes dont la vidéo est ``video`` (ordre du catalogue)."""
    return [s for s in scenes if video and same_path(s.video, video)]


def config_warning(video, config, scenes):
    """Message si la configuration ne correspond pas à la vidéo, sinon None.

    - vidéo du catalogue + configuration d'une AUTRE scène (ou hors catalogue)
      -> avertissement (ex. config du parking appliquée à l'autoroute) ;
    - vidéo hors catalogue -> None (choix manuel assumé, rien à comparer)."""
    matching = scenes_for_video(video, scenes)
    if not matching or not config:
        return None
    if any(same_path(s.config, config) for s in matching):
        return None
    expected = ", ".join(s.config.name for s in matching)
    return (f"La configuration « {Path(config).name} » n'est pas celle prévue pour la vidéo "
            f"« {Path(video).name} » (attendue : {expected}). Les lignes, zones, calibration et "
            "limites risquent de ne pas correspondre à la scène.")
