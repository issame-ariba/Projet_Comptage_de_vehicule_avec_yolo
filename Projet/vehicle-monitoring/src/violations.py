"""Règles d'infraction (membre 4, F06/F08, section 7 du cahier des charges).

Toutes les alertes produites ici sont des ÉVÉNEMENTS POTENTIELS à vérifier par
un humain (review_status = "à vérifier") ; ce ne sont pas des constats.

Format véhicule attendu (construit par src/main.py à partir des sorties des
membres 2 et 3) :
    {"id", "class", "bbox", "center", "ground_point", "direction",
     "speed_kmh" (None possible), "timestamp", "frame"}
"""
from dataclasses import asdict, dataclass, field

RED_LIGHT = "red_light"
SPEEDING = "speeding"
CONGESTION = "congestion"
EVENT_LABELS_FR = {RED_LIGHT: "Feu rouge (potentiel)",
                   SPEEDING: "Excès de vitesse (potentiel)",
                   CONGESTION: "Congestion prolongée"}
PENDING_REVIEW = "à vérifier"

_DIRECTION_VECTORS = {"down": (0, 1), "up": (0, -1), "left": (-1, 0), "right": (1, 0)}


@dataclass
class ViolationEvent:
    event_type: str
    track_id: int | None
    vehicle_class: str | None
    frame: int
    timestamp: float
    speed_kmh: float | None = None
    speed_limit_kmh: float | None = None
    light_state: str | None = None
    confidence: float | None = None
    details: dict = field(default_factory=dict)
    review_status: str = PENDING_REVIEW
    bbox: list | None = None

    def to_dict(self):
        return asdict(self)


def _cross(o, a, b):
    """Produit vectoriel (a - o) x (b - o)."""
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _on_segment(a, b, c):
    """c (colinéaire à ab) est-il dans la boîte englobante de [a, b] ?"""
    return (min(a[0], b[0]) <= c[0] <= max(a[0], b[0])
            and min(a[1], b[1]) <= c[1] <= max(a[1], b[1]))


def _segments_intersect(p1, p2, q1, q2):
    """Test classique d'intersection de deux segments (extrémités incluses)."""
    d1, d2 = _cross(q1, q2, p1), _cross(q1, q2, p2)
    d3, d4 = _cross(p1, p2, q1), _cross(p1, p2, q2)
    if ((d1 > 0 > d2) or (d1 < 0 < d2)) and ((d3 > 0 > d4) or (d3 < 0 < d4)):
        return True
    return ((d1 == 0 and _on_segment(q1, q2, p1)) or (d2 == 0 and _on_segment(q1, q2, p2))
            or (d3 == 0 and _on_segment(p1, p2, q1)) or (d4 == 0 and _on_segment(p1, p2, q2)))


class StopLine:
    """Segment de ligne d'arrêt et côté « franchi » (côté intersection).

    Le côté franchi est donné soit par ``after_point`` (un point situé au-delà
    de la ligne), soit par ``crossing_direction`` (down/up/left/right).
    """

    def __init__(self, points, crossing_direction="down", after_point=None):
        (x1, y1), (x2, y2) = points
        self.a, self.b = (float(x1), float(y1)), (float(x2), float(y2))
        if self.a == self.b:
            raise ValueError("La ligne d'arrêt doit avoir deux points distincts.")
        if after_point is None:
            if crossing_direction not in _DIRECTION_VECTORS:
                raise ValueError(f"Direction inconnue : {crossing_direction}")
            dx, dy = _DIRECTION_VECTORS[crossing_direction]
            mx, my = (self.a[0] + self.b[0]) / 2, (self.a[1] + self.b[1]) / 2
            after_point = (mx + 100 * dx, my + 100 * dy)
        self.after_sign = self._sign(after_point)
        if self.after_sign == 0:
            raise ValueError("Le côté franchi est indéterminé (point/direction parallèle à la ligne).")

    def _sign(self, point):
        c = _cross(self.a, self.b, point)
        return 0 if abs(c) < 1e-9 else (1 if c > 0 else -1)

    def side(self, point):
        """+1 : côté franchi ; -1 : côté d'approche ; 0 : sur la ligne."""
        return self._sign(point) * self.after_sign

    def crossed(self, p_prev, p_cur):
        """Vrai si le trajet p_prev -> p_cur passe du côté d'approche au côté
        franchi en coupant réellement le segment."""
        return (self.side(p_prev) < 0 < self.side(p_cur)
                and _segments_intersect(p_prev, p_cur, self.a, self.b))

    def as_int_points(self):
        return (int(self.a[0]), int(self.a[1])), (int(self.b[0]), int(self.b[1]))


class RedLightViolationDetector:
    """Passage potentiel au feu rouge (règle 7.2).

    Conditions, toutes nécessaires :
    1. le véhicule (identifié par son ID de suivi) a été vu du côté d'approche,
       puis franchit réellement la ligne d'arrêt (point de contact au sol) ;
    2. au moment du franchissement, l'état STABILISÉ du feu est rouge depuis au
       moins ``min_red_duration_s`` (évite les transitions orange -> rouge) ;
    3. si ``allowed_directions`` est fourni, le sens du véhicule y appartient ;
    4. le véhicule reste du côté franchi pendant ``confirm_frames`` images
       (élimine le tremblement des boîtes autour de la ligne).
    Un véhicule déjà au-delà de la ligne à sa première apparition n'est jamais
    signalé. Un seul événement par ID.
    """

    def __init__(self, stop_line, confirm_frames=3, min_red_duration_s=0.5,
                 allowed_directions=None):
        if confirm_frames < 1:
            raise ValueError("confirm_frames doit être >= 1.")
        self.stop_line = stop_line
        self.confirm_frames = int(confirm_frames)
        self.min_red_duration_s = float(min_red_duration_s)
        self.allowed_directions = set(allowed_directions) if allowed_directions else None
        self._last_point = {}
        self._seen_approach = set()
        self._pending = {}
        self.flagged_ids = set()
        self.undetermined_ids = set()   # franchissements avec feu inconnu
        self.crossings = 0              # tous franchissements observés

    def _emit(self, pending, vehicle):
        self.flagged_ids.add(pending["track_id"])
        return ViolationEvent(
            event_type=RED_LIGHT, track_id=pending["track_id"],
            vehicle_class=pending["class"], frame=pending["frame"],
            timestamp=pending["timestamp"], speed_kmh=pending["speed_kmh"],
            light_state="red", confidence=pending["light_score"],
            details={"light_source": pending["light_source"],
                     "red_duration_s": round(pending["red_duration_s"], 2),
                     "confirmed_frame": vehicle["frame"],
                     "direction": pending["direction"]},
            bbox=pending["bbox"])

    def update(self, vehicles, light):
        """vehicles : liste de dicts (format ci-dessus) ; light : LightReading
        ou None. Retourne la liste des nouveaux ViolationEvent."""
        events = []
        for v in vehicles:
            tid, point = v["id"], tuple(v["ground_point"])
            side = self.stop_line.side(point)
            if side < 0:
                self._seen_approach.add(tid)

            pending = self._pending.get(tid)
            if pending is not None:
                if side > 0:
                    pending["after_frames"] += 1
                    if pending["after_frames"] >= self.confirm_frames:
                        events.append(self._emit(pending, v))
                        del self._pending[tid]
                else:                       # revenu en arrière : annulé
                    del self._pending[tid]

            prev = self._last_point.get(tid)
            if side != 0:       # un point exactement sur la ligne ne sert pas de référence
                self._last_point[tid] = point
            if (prev is None or tid in self.flagged_ids or tid in self._pending
                    or tid not in self._seen_approach or not self.stop_line.crossed(prev, point)):
                continue
            self.crossings += 1
            if self.allowed_directions and v.get("direction") not in self.allowed_directions:
                continue
            if light is None or light.state == "unknown":
                self.undetermined_ids.add(tid)
                continue
            if light.state != "red" or light.state_duration_s < self.min_red_duration_s:
                continue
            pending = {"track_id": tid, "class": v.get("class"), "frame": v["frame"],
                       "timestamp": v["timestamp"],
                       "speed_kmh": None if v.get("speed_kmh") is None else round(v["speed_kmh"], 1),
                       "bbox": list(v["bbox"]), "direction": v.get("direction"),
                       "light_source": light.source, "light_score": light.score,
                       "red_duration_s": light.state_duration_s, "after_frames": 1}
            if self.confirm_frames <= 1:
                events.append(self._emit(pending, v))
            else:
                self._pending[tid] = pending
        return events

    def forget(self, active_ids):
        """Libère la mémoire des pistes disparues (les IDs signalés restent)."""
        active = set(active_ids)
        for store in (self._last_point, self._pending):
            for tid in [t for t in store if t not in active]:
                del store[tid]
        self._seen_approach &= active | self.flagged_ids


class SpeedViolationRecorder:
    """Transforme les alertes du membre 3 (SpeedLimitChecker) en événements.

    Aucun calcul de vitesse ici : on enregistre l'alerte fournie, une seule
    fois par ID, en la complétant avec la catégorie et la boîte du véhicule.
    """

    def __init__(self):
        self.recorded_ids = set()

    def update(self, speed_alerts, vehicles_by_id, frame):
        events = []
        for alert in speed_alerts:
            tid = alert["track_id"]
            if tid in self.recorded_ids:
                continue
            self.recorded_ids.add(tid)
            v = vehicles_by_id.get(tid, {})
            events.append(ViolationEvent(
                event_type=SPEEDING, track_id=tid, vehicle_class=v.get("class"),
                frame=frame, timestamp=alert["timestamp"], speed_kmh=alert["speed_kmh"],
                speed_limit_kmh=alert["limit_kmh"],
                details={"margin_kmh": alert.get("margin_kmh"),
                         "max_speed_kmh": alert.get("max_speed_kmh"),
                         "consecutive": alert.get("consecutive")},
                bbox=list(v["bbox"]) if "bbox" in v else None))
        return events


def congestion_event(info, frame):
    """Événement de congestion à partir de CongestionMonitor (membre 2)."""
    return ViolationEvent(
        event_type=CONGESTION, track_id=None, vehicle_class=None, frame=frame,
        timestamp=info["timestamp"], speed_kmh=info["mean_speed_kmh"],
        details={"start_s": info["start_s"], "duration_s": info["duration_s"],
                 "vehicle_count": info["vehicle_count"],
                 "speed_available": info["speed_available"]})
