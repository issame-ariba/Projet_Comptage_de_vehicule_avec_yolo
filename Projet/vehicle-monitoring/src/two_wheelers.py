"""Vérification des deux-roues par un modèle EXTERNE (membre 4, optionnelle).

Le modèle de l'équipe (``models/best.pt``) n'a que 4 classes (bus, car,
motorbike, truck) : un vélo y reçoit la classe « motorbike ». Ce module NE
CHANGE PAS cette classe. Pour chaque véhicule que best.pt classe
« motorbike », il recadre la boîte (avec une marge) quelques fois au cours du
suivi et demande à un modèle externe pré-entraîné sur COCO (par défaut
``models/externe/yolo11n.pt``, Ultralytics, AGPL-3.0) s'il y voit un vélo
(``bicycle``), une moto (``motorcycle``) ou seulement une personne.

Le résultat est une MENTION distincte, attribuée au modèle externe :
- « velo probable » : au moins 2 vérifications « bicycle », plus que « motorcycle » ;
- « moto confirmee » : au moins 2 vérifications « motorcycle », plus que « bicycle » ;
- « non confirme » : vérifications faites, sans majorité claire (souvent une
  personne seule : piéton pris pour une moto, ou cycliste dont le vélo est caché) ;
- aucune mention tant qu'il y a moins de 2 vérifications.

Les comptages, les catégories enregistrées et les alertes restent ceux de
best.pt ; les verdicts sont écrits à part (``two_wheelers.json``).
"""
from collections import Counter
from pathlib import Path

COCO_CLASSES = {0: "person", 1: "bicycle", 3: "motorcycle"}
BICYCLE, MOTORCYCLE, UNCONFIRMED = "velo probable", "moto confirmee", "non confirme"
LABELS_FR = {BICYCLE: "vélo probable", MOTORCYCLE: "moto confirmée", UNCONFIRMED: "non confirmé"}
SOURCE = "modèle externe COCO (pas le modèle de l'équipe)"


def crop_with_margin(frame, bbox, margin=0.4):
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = (float(v) for v in bbox)
    mx, my = margin * (x2 - x1), margin * (y2 - y1)
    xa, ya = max(0, int(x1 - mx)), max(0, int(y1 - my))
    xb, yb = min(w, int(x2 + mx)), min(h, int(y2 + my))
    return frame[ya:yb, xa:xb]


class YoloCocoPredictor:
    """Appelle le modèle COCO sur un recadrage ; renvoie {classe: confiance max}."""

    def __init__(self, model_path, conf=0.25, imgsz=320):
        from ultralytics import YOLO
        self.model = YOLO(str(model_path))
        self.conf, self.imgsz = conf, imgsz
        names = {int(k): v for k, v in self.model.names.items()}
        for idx, name in COCO_CLASSES.items():
            if names.get(idx) != name:
                raise ValueError(f"{model_path} n'est pas un modèle COCO (classe {idx} = {names.get(idx)!r})")

    def __call__(self, crop):
        res = self.model.predict(crop, conf=self.conf, classes=list(COCO_CLASSES), imgsz=self.imgsz,
                                 verbose=False)[0]
        seen = {}
        for b in res.boxes:
            name = COCO_CLASSES[int(b.cls)]
            seen[name] = max(seen.get(name, 0.0), round(float(b.conf), 3))
        return seen


def verdict_of(observations):
    """Mention à partir des observations (une par vérification)."""
    if len(observations) < 2:
        return None
    c = Counter(o for o in observations if o in ("bicycle", "motorcycle"))
    if c["bicycle"] >= 2 and c["bicycle"] > c["motorcycle"]:
        return BICYCLE
    if c["motorcycle"] >= 2 and c["motorcycle"] > c["bicycle"]:
        return MOTORCYCLE
    return UNCONFIRMED


class TwoWheelerCheck:
    """Vérifie les véhicules « motorbike » ; ``predictor(crop) -> {classe: conf}``."""

    def __init__(self, predictor, max_checks=5, every_n_frames=5, target_class="motorbike"):
        self.predictor = predictor
        self.max_checks, self.every_n = int(max_checks), int(every_n_frames)
        self.target_class = target_class
        self._obs = {}            # tid -> [(image, observation, {classe: conf})]

    @staticmethod
    def observation(seen):
        two = {k: v for k, v in seen.items() if k != "person"}
        if two:
            return max(two, key=two.get)
        return "person" if seen else "rien"

    def update(self, vehicles, frame, index):
        for v in vehicles:
            if v["class"] != self.target_class:
                continue
            obs = self._obs.setdefault(v["id"], [])
            if len(obs) >= self.max_checks or (obs and index - obs[-1][0] < self.every_n):
                continue
            crop = crop_with_margin(frame, v["bbox"])
            if crop.size == 0:
                continue
            seen = self.predictor(crop)
            obs.append((index, self.observation(seen), seen))

    def verdict(self, track_id):
        obs = self._obs.get(track_id)
        return verdict_of([o for _, o, _ in obs]) if obs else None

    def report(self, counted_ids=()):
        counted = set(counted_ids)
        tracks = {str(tid): {"verdict": verdict_of([o for _, o, _ in obs]),
                             "checks": [{"image": i, "observation": o, "scores": s} for i, o, s in obs],
                             "counted": tid in counted}
                  for tid, obs in sorted(self._obs.items())}
        summary = Counter(t["verdict"] or "moins de 2 vérifications" for t in tracks.values())
        return {"source": SOURCE, "team_model_unchanged": True, "tracks": tracks,
                "summary": dict(summary),
                "counted_bicycles_probable": sorted(int(t) for t, d in tracks.items()
                                                    if d["counted"] and d["verdict"] == BICYCLE)}


def build_check(cfg_section, project_root):
    """(TwoWheelerCheck | None, statut lisible). Jamais d'exception : un modèle
    externe absent désactive simplement la vérification, et le statut le dit."""
    if not cfg_section or not cfg_section.get("enabled"):
        return None, "désactivée"
    path = Path(cfg_section.get("model_path") or "")
    if not path.is_absolute():
        path = Path(project_root) / path
    if not path.is_file():
        return None, f"modèle externe absent ({cfg_section.get('model_path')}) : vérification non faite"
    try:
        predictor = YoloCocoPredictor(path, cfg_section.get("conf", 0.25))
    except Exception as exc:                 # modèle illisible ou non COCO : statut explicite
        return None, f"modèle externe inutilisable : {exc}"
    return (TwoWheelerCheck(predictor, cfg_section.get("max_checks", 5),
                            cfg_section.get("every_n_frames", 5)),
            f"active ({path.name}, {SOURCE})")
