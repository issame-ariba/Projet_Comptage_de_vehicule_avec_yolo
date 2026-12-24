"""État du feu de circulation (membre 4, F07).

Trois sources d'état, toutes avec la même interface ``update(frame, frame_index,
timestamp) -> LightReading`` :

- ``TrafficLightClassifier`` (mode "hsv") : couleur dominante dans une région
  d'intérêt (ROI) configurée, puis stabilisation temporelle. Méthode simple,
  NON réputée fiable tant qu'elle n'a pas été mesurée sur une vidéo réelle.
- ``ScheduledTrafficLight`` (mode "schedule") : cycle vert/orange/rouge défini
  dans la configuration ; état SIMULÉ, pour les démonstrations et les vidéos
  où le feu n'est pas visible (le cahier autorise « détecter ou définir »).
- ``ManualTrafficLight`` (mode "manual") : état choisi par l'opérateur.

Diagnostic en ligne de commande :
    python -m src.traffic_light --image img.jpg --roi x1 y1 x2 y2
    python -m src.traffic_light --video v.mp4 --roi x1 y1 x2 y2 [--csv sortie.csv]
"""
import argparse
import csv
import threading
from collections import Counter, deque
from dataclasses import asdict, dataclass

import cv2
import numpy as np

STATES = ("red", "yellow", "green")
UNKNOWN = "unknown"
STATE_LABELS_FR = {"red": "ROUGE", "yellow": "ORANGE", "green": "VERT", UNKNOWN: "INCONNU"}
# Couleurs BGR pour l'annotation
STATE_COLORS = {"red": (0, 0, 255), "yellow": (0, 200, 255), "green": (0, 200, 0),
                UNKNOWN: (160, 160, 160)}

# Plages de teinte OpenCV (H dans [0, 179]). Le rouge est coupé en deux.
DEFAULT_HSV_RANGES = {
    "red": [[0, 10], [170, 179]],
    "yellow": [[15, 35]],
    "green": [[40, 95]],
}


@dataclass
class LightReading:
    state: str              # état stabilisé : red | yellow | green | unknown
    raw_state: str          # état brut de l'image courante
    score: float            # proportion de pixels de la couleur retenue (0-1)
    frame: int
    timestamp: float
    since_timestamp: float  # instant où l'état stabilisé a commencé
    source: str             # "hsv" | "simulé" | "manuel"

    @property
    def state_duration_s(self):
        return max(0.0, self.timestamp - self.since_timestamp)

    def to_dict(self):
        return asdict(self)


class StateStabilizer:
    """Réduit les changements d'état instables (vote sur une fenêtre glissante).

    - l'état stable ne change que si un état obtient ``min_votes`` voix parmi
      les ``window`` dernières images ;
    - si l'image est incertaine (unknown), l'état stable est conservé au plus
      ``hold_frames`` images (scintillement des LED), puis devient unknown.
    """

    def __init__(self, window=7, min_votes=5, hold_frames=15):
        if not 1 <= min_votes <= window:
            raise ValueError("Il faut 1 <= min_votes <= window.")
        self.window, self.min_votes, self.hold_frames = window, min_votes, hold_frames
        self.reset()

    def reset(self):
        self._buffer = deque(maxlen=self.window)
        self.state = UNKNOWN
        self.since_timestamp = 0.0
        self._last_known_frame = None

    def _set(self, state, timestamp):
        if state != self.state:
            self.state = state
            self.since_timestamp = timestamp

    def update(self, raw_state, frame_index, timestamp):
        self._buffer.append(raw_state)
        if raw_state != UNKNOWN:
            self._last_known_frame = frame_index
        votes = Counter(s for s in self._buffer if s != UNKNOWN)
        if votes:
            candidate, n = votes.most_common(1)[0]
            if n >= self.min_votes:
                self._set(candidate, timestamp)
        if (self.state != UNKNOWN and (self._last_known_frame is None
                                       or frame_index - self._last_known_frame > self.hold_frames)):
            self._set(UNKNOWN, timestamp)
        return self.state


class TrafficLightClassifier:
    """Classification HSV de la couleur allumée dans une ROI [x1, y1, x2, y2]."""

    def __init__(self, roi, hsv_ranges=None, s_min=90, v_min=120, min_ratio=0.03,
                 min_margin=1.5, window=7, min_votes=5, hold_frames=15):
        x1, y1, x2, y2 = (int(round(v)) for v in roi)
        if x2 <= x1 or y2 <= y1:
            raise ValueError("ROI invalide : il faut x2 > x1 et y2 > y1.")
        self.roi = (x1, y1, x2, y2)
        self.hsv_ranges = hsv_ranges or DEFAULT_HSV_RANGES
        self.s_min, self.v_min = s_min, v_min
        self.min_ratio, self.min_margin = min_ratio, min_margin
        self.stabilizer = StateStabilizer(window, min_votes, hold_frames)

    def crop(self, frame):
        h, w = frame.shape[:2]
        x1, y1, x2, y2 = self.roi
        x1, x2 = max(0, x1), min(w, x2)
        y1, y2 = max(0, y1), min(h, y2)
        if x2 <= x1 or y2 <= y1:
            raise ValueError(f"La ROI du feu {self.roi} est hors de l'image ({w}x{h}).")
        return frame[y1:y2, x1:x2]

    def color_ratios(self, frame):
        """Proportion de pixels lumineux et saturés de chaque couleur dans la ROI."""
        hsv = cv2.cvtColor(self.crop(frame), cv2.COLOR_BGR2HSV)
        h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
        bright = (s >= self.s_min) & (v >= self.v_min)
        total = h.size
        ratios = {}
        for state in STATES:
            mask = np.zeros_like(bright)
            for lo, hi in self.hsv_ranges[state]:
                mask |= (h >= lo) & (h <= hi)
            ratios[state] = float(np.count_nonzero(mask & bright)) / total
        return ratios

    def classify_raw(self, frame):
        """État d'une seule image, sans lissage : (état, score)."""
        ratios = self.color_ratios(frame)
        ranked = sorted(ratios.items(), key=lambda kv: kv[1], reverse=True)
        (best, best_ratio), (_, second_ratio) = ranked[0], ranked[1]
        if best_ratio < self.min_ratio:
            return UNKNOWN, best_ratio
        if second_ratio > 0 and best_ratio / second_ratio < self.min_margin:
            return UNKNOWN, best_ratio          # deux couleurs comparables : ambigu
        return best, best_ratio

    def update(self, frame, frame_index, timestamp):
        raw, score = self.classify_raw(frame)
        state = self.stabilizer.update(raw, frame_index, timestamp)
        return LightReading(state, raw, round(score, 4), frame_index, timestamp,
                            self.stabilizer.since_timestamp, "hsv")

    def reset(self):
        self.stabilizer.reset()


class ScheduledTrafficLight:
    """Cycle simulé, ex. [["green", 10], ["yellow", 3], ["red", 10]] (secondes)."""

    def __init__(self, cycle, offset_s=0.0, roi=None):
        if not cycle:
            raise ValueError("Le cycle du feu est vide.")
        self.cycle = [(str(s), float(d)) for s, d in cycle]
        for state, duration in self.cycle:
            if state not in STATES or duration <= 0:
                raise ValueError(f"Élément de cycle invalide : {state}, {duration}")
        self.offset_s = float(offset_s)
        self.period = sum(d for _, d in self.cycle)
        self.roi = roi

    def state_at(self, timestamp):
        """(état, début de cet état en secondes vidéo)."""
        t = (timestamp + self.offset_s) % self.period
        cycle_start = timestamp - t
        elapsed = 0.0
        for state, duration in self.cycle:
            if t < elapsed + duration:
                return state, cycle_start + elapsed
            elapsed += duration
        return self.cycle[-1][0], cycle_start + elapsed - self.cycle[-1][1]

    def update(self, frame, frame_index, timestamp):
        state, since = self.state_at(timestamp)
        return LightReading(state, state, 1.0, frame_index, timestamp, since, "simulé")

    def reset(self):
        pass


class ManualTrafficLight:
    """État fixé par l'opérateur (thread-safe : l'interface appelle set_state)."""

    def __init__(self, initial=UNKNOWN, roi=None):
        self._lock = threading.Lock()
        self._state, self._pending = UNKNOWN, initial
        self._since = 0.0
        self.roi = roi

    def set_state(self, state):
        if state not in STATES + (UNKNOWN,):
            raise ValueError(f"État inconnu : {state}")
        with self._lock:
            self._pending = state

    def update(self, frame, frame_index, timestamp):
        with self._lock:
            if self._pending != self._state:
                self._state, self._since = self._pending, timestamp
            state, since = self._state, self._since
        return LightReading(state, state, 1.0, frame_index, timestamp, since, "manuel")

    def reset(self):
        pass


def build_traffic_light(light_cfg):
    """Fabrique la source d'état du feu à partir de la section traffic_light."""
    mode = light_cfg.get("mode", "off")
    if mode == "off":
        return None
    if mode == "hsv":
        return TrafficLightClassifier(
            light_cfg["roi"], light_cfg.get("hsv_ranges"), light_cfg.get("s_min", 90),
            light_cfg.get("v_min", 120), light_cfg.get("min_ratio", 0.03),
            light_cfg.get("min_margin", 1.5), light_cfg.get("window", 7),
            light_cfg.get("min_votes", 5), light_cfg.get("hold_frames", 15))
    if mode == "schedule":
        return ScheduledTrafficLight(light_cfg["cycle"], light_cfg.get("offset_s", 0.0),
                                     light_cfg.get("roi"))
    if mode == "manual":
        return ManualTrafficLight(roi=light_cfg.get("roi"))
    raise ValueError(f"Mode de feu inconnu : {mode}")


def _main():
    p = argparse.ArgumentParser(description="Diagnostic HSV du feu sur une image ou une vidéo.")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--image")
    src.add_argument("--video")
    p.add_argument("--roi", type=int, nargs=4, required=True, metavar=("X1", "Y1", "X2", "Y2"))
    p.add_argument("--csv", help="Écrit l'état par image dans ce fichier (vidéo).")
    args = p.parse_args()
    clf = TrafficLightClassifier(args.roi)
    if args.image:
        frame = cv2.imread(args.image)
        if frame is None:
            raise SystemExit(f"Image illisible : {args.image}")
        state, score = clf.classify_raw(frame)
        print(f"état={state} score={score:.4f} ratios={clf.color_ratios(frame)}")
        return
    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        raise SystemExit(f"Vidéo illisible : {args.video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    rows, index = [], 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        r = clf.update(frame, index, index / fps)
        rows.append([index, round(r.timestamp, 3), r.raw_state, r.state, r.score])
        index += 1
    cap.release()
    counts = Counter(row[3] for row in rows)
    print(f"{index} images ; états stabilisés : {dict(counts)}")
    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["frame", "time_s", "raw_state", "state", "score"])
            w.writerows(rows)
        print(f"CSV écrit : {args.csv}")


if __name__ == "__main__":
    _main()
