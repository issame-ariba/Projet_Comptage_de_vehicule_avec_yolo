"""Règles d'infraction (membre 4, F06/F08, section 7 du cahier des charges).

Toutes les alertes produites ici sont des ÉVÉNEMENTS POTENTIELS à vérifier par
un humain (review_status = "à vérifier") ; ce ne sont pas des constats.

Format véhicule attendu (construit par src/main.py à partir des sorties des
membres 2 et 3) :
    {"id", "class", "bbox", "center", "ground_point", "direction",
     "speed_kmh" (None possible), "timestamp", "frame"}
"""
import math
from collections import deque
from dataclasses import asdict, dataclass, field

RED_LIGHT = "red_light"
SPEEDING = "speeding"
# Dépassement mesuré avec une calibration NON vérifiée : indication, pas une
# infraction (type distinct pour ne jamais être confondu avec SPEEDING).
SPEEDING_INDICATIVE = "speeding_indicative"
CONGESTION = "congestion"
# Circulation potentielle à contresens : sens observé opposé au sens autorisé
# DE LA VOIE configurée (wrong_way.lanes), jamais déduit du seul « up/down ».
WRONG_WAY = "wrong_way"
SPEED_EVENT_TYPES = (SPEEDING, SPEEDING_INDICATIVE)
EVENT_LABELS_FR = {RED_LIGHT: "Feu rouge (potentiel)",
                   SPEEDING: "Excès de vitesse (potentiel)",
                   SPEEDING_INDICATIVE: "Vitesse indicative (calibration non validée)",
                   CONGESTION: "Congestion prolongée",
                   WRONG_WAY: "Contresens (potentiel)"}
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


def crossing_direction(p_prev, p_cur, tracker_direction=None):
    """Sens vertical du franchissement, mesuré sur le point de contact au sol.

    Retourne ``(direction, source)`` :
    - ``("down"|"up", "ground_point")`` si le déplacement du point au sol entre
      les deux positions est principalement vertical (|dy| >= |dx| et dy != 0) ;
      « down » = y image croissant, même convention que le suivi (membre 2) ;
    - sinon repli sûr sur le sens fourni par le suivi :
      ``(tracker_direction, "tracker")`` (peut être ``None``).
    Le sens du suivi est calculé sur le centre de la boîte : quand la boîte
    grandit (véhicule qui s'approche), il peut être opposé au mouvement réel du
    point au sol, d'où la priorité donnée au point au sol au franchissement.
    """
    if p_prev is not None and p_cur is not None:
        dx, dy = p_cur[0] - p_prev[0], p_cur[1] - p_prev[1]
        if dy != 0 and abs(dy) >= abs(dx):
            return ("down" if dy > 0 else "up"), "ground_point"
    return tracker_direction, "tracker"


class RedLightViolationDetector:
    """Passage potentiel au feu rouge (règle 7.2).

    Conditions, toutes nécessaires :
    1. le véhicule (identifié par son ID de suivi) a été vu du côté d'approche,
       puis franchit réellement la ligne d'arrêt (point de contact au sol) ;
    2. au moment du franchissement, l'état STABILISÉ du feu est rouge depuis au
       moins ``min_red_duration_s`` (évite les transitions orange -> rouge) ;
    3. si ``allowed_directions`` est fourni, le sens du véhicule y appartient :
       sens du point au sol au franchissement (voir ``crossing_direction``),
       repli sur le sens du suivi ; sens indéterminé -> non signalé ;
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
                     "direction": pending["direction"],
                     "direction_source": pending["direction_source"],
                     "direction_ground": pending["direction_ground"],
                     "direction_tracker": pending["direction_tracker"]},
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
            tracker_dir = v.get("direction")
            direction, dir_source = crossing_direction(prev, point, tracker_dir)
            if self.allowed_directions and direction not in self.allowed_directions:
                continue                    # sens filtré ou indéterminé : jamais signalé
            if light is None or light.state == "unknown":
                self.undetermined_ids.add(tid)
                continue
            if light.state != "red" or light.state_duration_s < self.min_red_duration_s:
                continue
            pending = {"track_id": tid, "class": v.get("class"), "frame": v["frame"],
                       "timestamp": v["timestamp"],
                       "speed_kmh": None if v.get("speed_kmh") is None else round(v["speed_kmh"], 1),
                       "bbox": list(v["bbox"]), "direction": direction,
                       "direction_source": dir_source,
                       "direction_ground": direction if dir_source == "ground_point" else None,
                       "direction_tracker": tracker_dir,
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

    ``event_type`` : ``SPEEDING`` (calibration vérifiée, défaut) ou
    ``SPEEDING_INDICATIVE`` (calibration non vérifiée : indication, pas une
    infraction). ``calibration_status`` est recopié dans ``details``.
    ``smoother`` (SpeedSmoother, optionnel) : si le checker reçoit des vitesses
    stabilisées, la fenêtre et les estimations brutes du moment sont recopiées
    dans ``details`` (traçabilité et explication).
    ``demo_limit`` : la limite est un réglage de DÉMONSTRATION (pas une limite
    réglementaire de la scène) ; recopié dans ``details``.
    """

    def __init__(self, event_type=SPEEDING, calibration_status=None, smoother=None,
                 demo_limit=False):
        if event_type not in SPEED_EVENT_TYPES:
            raise ValueError(f"Type d'événement de vitesse inconnu : {event_type}")
        self.event_type = event_type
        self.calibration_status = calibration_status
        self.smoother = smoother
        self.demo_limit = bool(demo_limit)
        self.recorded_ids = set()

    def update(self, speed_alerts, vehicles_by_id, frame):
        events = []
        for alert in speed_alerts:
            tid = alert["track_id"]
            if tid in self.recorded_ids:
                continue
            self.recorded_ids.add(tid)
            v = vehicles_by_id.get(tid, {})
            details = {"margin_kmh": alert.get("margin_kmh"),
                       "max_speed_kmh": alert.get("max_speed_kmh"),
                       "consecutive": alert.get("consecutive"),
                       "calibration_status": self.calibration_status,
                       "alert_basis": ("calibration_verifiee" if self.event_type == SPEEDING
                                       else "estimation_non_validee")}
            if self.demo_limit:
                details["demo_limit"] = True
            if self.smoother is not None:
                details.update({"smoothing_window": self.smoother.window,
                                "speed_basis": ("mediane_glissante" if self.smoother.window > 1
                                                else "estimation_brute"),
                                "raw_speeds_window_kmh": self.smoother.values(tid),
                                "raw_speed_kmh": (None if v.get("speed_kmh") is None
                                                  else round(v["speed_kmh"], 1))})
            events.append(ViolationEvent(
                event_type=self.event_type, track_id=tid, vehicle_class=v.get("class"),
                frame=frame, timestamp=alert["timestamp"], speed_kmh=alert["speed_kmh"],
                speed_limit_kmh=alert["limit_kmh"], details=details,
                bbox=list(v["bbox"]) if "bbox" in v else None))
        return events


def box_iou(a, b):
    """Intersection sur union de deux boîtes [x1, y1, x2, y2]."""
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def _median(values):
    ordered = sorted(values)
    n = len(ordered)
    return ordered[n // 2] if n % 2 else (ordered[n // 2 - 1] + ordered[n // 2]) / 2.0


class SpeedSmoother:
    """Stabilisation temporelle des vitesses (membre 4), en AVAL du membre 3.

    ``SpeedEstimator`` (membre 3) n'est pas modifié : ses valeurs brutes sont
    conservées telles quelles (tracks.csv, colonne ``speed_kmh``). Cette
    classe calcule, pour chaque ID, la MÉDIANE GLISSANTE des ``window``
    dernières estimations brutes disponibles ; c'est cette valeur stabilisée
    qui est transmise au ``SpeedLimitChecker`` (inchangé).

    - Une estimation indisponible (None : véhicule hors de la zone calibrée)
      vide l'historique de l'ID : pas de médiane entre deux passages distincts.
    - Une médiane n'est produite qu'à partir de ``window // 2 + 1`` valeurs :
      une seule mesure aberrante ne peut alors jamais déterminer le résultat
      (elle reste minoritaire dans la fenêtre).
    - ``window = 1`` : aucune stabilisation (valeur brute renvoyée).
    """

    def __init__(self, window=5):
        if isinstance(window, bool) or not isinstance(window, int) or window < 1:
            raise ValueError("La fenêtre de lissage doit être un entier >= 1.")
        self.window = window
        self.min_values = window // 2 + 1
        self._history = {}

    def update(self, track_id, raw_kmh):
        if raw_kmh is None:
            self._history.pop(track_id, None)
            return None
        hist = self._history.setdefault(track_id, deque(maxlen=self.window))
        hist.append(float(raw_kmh))
        if len(hist) < self.min_values:
            return None
        return _median(hist)

    def values(self, track_id):
        """Estimations brutes actuellement dans la fenêtre (pour l'explication)."""
        return [round(v, 1) for v in self._history.get(track_id, ())]

    def forget(self, active_ids):
        active = set(active_ids)
        for tid in [t for t in self._history if t not in active]:
            del self._history[tid]


def direction_vector(direction):
    """Vecteur unitaire (repère image, y vers le bas) d'un sens configuré :
    "down"/"up"/"left"/"right" ou vecteur [dx, dy] non nul."""
    if isinstance(direction, str):
        if direction not in _DIRECTION_VECTORS:
            raise ValueError(f"Direction inconnue : {direction}")
        dx, dy = _DIRECTION_VECTORS[direction]
    else:
        dx, dy = (float(v) for v in direction)
    norm = math.hypot(dx, dy)
    if norm == 0:
        raise ValueError("Le sens autorisé ne peut pas être un vecteur nul.")
    return dx / norm, dy / norm


def direction_name(dx, dy):
    """Nom du sens dominant d'un déplacement (repère image)."""
    if dx == 0 and dy == 0:
        return None
    if abs(dy) >= abs(dx):
        return "down" if dy > 0 else "up"
    return "right" if dx > 0 else "left"


class Lane:
    """Voie de circulation : zone (polygone en pixels, None = toute l'image)
    et sens de circulation AUTORISÉ dans cette zone."""

    def __init__(self, name, allowed_direction, zone=None):
        from .congestion import CongestionZone     # même polygone que la congestion
        self.name = str(name)
        self.allowed_direction = allowed_direction
        self.unit = direction_vector(allowed_direction)
        self.zone = CongestionZone(zone) if zone is not None else None

    def contains(self, point):
        return self.zone is None or self.zone.contains(point)

    @property
    def expected_name(self):
        if isinstance(self.allowed_direction, str):
            return self.allowed_direction
        return direction_name(*self.unit)


class WrongWayDetector:
    """Circulation potentielle à contresens (membre 4).

    Le sens « interdit » n'est PAS déduit de ``up``/``down`` : il est défini
    voie par voie par la configuration (``Lane.allowed_direction``). Le suivi
    du membre 2 (``tracking_count.py``, non modifié) fournit seulement les ID.

    Pour chaque ID, sur le point de contact au sol (milieu du bas de la boîte) :
    1. la voie est celle dont la zone contient le point ; hors voie ou
       changement de voie -> historique remis à zéro ;
    2. une OBSERVATION compare la position actuelle à celle mémorisée
       ``window`` observations plus tôt (même ID, même voie ; une image où
       l'ID n'est pas détecté ne compte pas) : déplacement d ;
       - |d| < ``min_displacement_px`` : mouvement insuffisant (tremblement
         de boîte, arrêt) -> la confirmation repart de zéro ;
       - angle entre d et le sens OPPOSÉ au sens autorisé <= ``max_angle_deg``
         -> observation « à contresens » ; sinon -> confirmation remise à zéro ;
    3. alerte après ``min_observations`` observations « à contresens »
       CONSÉCUTIVES ; un seul événement par ID ;
    4. un ID absent plus de ``max_gap_frames`` images repart de zéro
       (disparition / réapparition : pas de déplacement calculé à travers le trou) ;
    5. double détection : si, à l'image de l'alerte, la boîte de l'ID recouvre
       celle d'un ID DÉJÀ signalé avec un IoU >= ``duplicate_iou`` (même véhicule
       détecté deux fois, p. ex. « car » et « truck » sur le même camion), aucune
       seconde alerte n'est émise ; l'ID est noté dans ``duplicates``.
       ``duplicate_iou=None`` désactive ce contrôle.
    """

    def __init__(self, lanes, min_displacement_px=20.0, min_observations=5, window=5,
                 max_angle_deg=45.0, max_gap_frames=5, duplicate_iou=0.8):
        if not lanes:
            raise ValueError("Il faut au moins une voie.")
        if min_displacement_px <= 0 or min_observations < 1 or window < 1:
            raise ValueError("min_displacement_px > 0, min_observations >= 1, window >= 1.")
        if not 0 < max_angle_deg < 90:
            raise ValueError("max_angle_deg doit être dans ]0, 90[.")
        if max_gap_frames < 1:
            raise ValueError("max_gap_frames doit être >= 1.")
        if duplicate_iou is not None and not 0 < duplicate_iou <= 1:
            raise ValueError("duplicate_iou doit être dans ]0, 1] ou None.")
        self.lanes = [ln if isinstance(ln, Lane) else
                      Lane(ln.get("name") or f"voie {i + 1}", ln["allowed_direction"], ln.get("zone"))
                      for i, ln in enumerate(lanes)]
        self.min_displacement_px = float(min_displacement_px)
        self.min_observations = int(min_observations)
        self.window = int(window)
        self.max_angle_deg = float(max_angle_deg)
        self._cos_min = math.cos(math.radians(self.max_angle_deg))
        self.max_gap_frames = int(max_gap_frames)
        self._state = {}            # tid -> {"lane", "points": deque, "streak", "last_frame", ...}
        self.flagged_ids = set()
        self.duplicate_iou = duplicate_iou
        self.duplicates = {}        # tid -> ID déjà signalé dont il est le doublon
        self.observations = 0       # observations à déplacement suffisant

    def lane_of(self, point):
        return next((ln for ln in self.lanes if ln.contains(point)), None)

    def _reset(self, tid, lane, frame):
        st = {"lane": lane, "points": deque(maxlen=self.window + 1), "streak": 0,
              "first_against": None, "last_frame": frame}
        self._state[tid] = st
        return st

    def _duplicate_of(self, v, vehicles):
        """ID déjà signalé dont la boîte, à la même image, recouvre celle de ``v``."""
        if self.duplicate_iou is None or not v.get("bbox"):
            return None
        for other in vehicles:
            if (other["id"] != v["id"] and other["id"] in self.flagged_ids and other.get("bbox")
                    and box_iou(v["bbox"], other["bbox"]) >= self.duplicate_iou):
                return other["id"]
        return None

    def update(self, vehicles, frame=None):
        events = []
        for v in vehicles:
            tid = v["id"]
            if tid in self.flagged_ids:
                continue
            f = v["frame"] if frame is None else frame
            point = (float(v["ground_point"][0]), float(v["ground_point"][1]))
            lane = self.lane_of(point)
            st = self._state.get(tid)
            if lane is None:
                self._state.pop(tid, None)
                continue
            if st is None or st["lane"] is not lane or f - st["last_frame"] > self.max_gap_frames:
                st = self._reset(tid, lane, f)
            st["last_frame"] = f
            st["points"].append((f, point))
            if len(st["points"]) <= self.window:
                continue                        # pas encore assez de recul
            (f0, p0) = st["points"][0]
            dx, dy = point[0] - p0[0], point[1] - p0[1]
            norm = math.hypot(dx, dy)
            if norm < self.min_displacement_px:
                st["streak"], st["first_against"] = 0, None
                continue
            self.observations += 1
            ux, uy = lane.unit
            cos_against = -(dx * ux + dy * uy) / norm   # cosinus avec le sens interdit
            if cos_against < self._cos_min:
                st["streak"], st["first_against"] = 0, None
                continue
            st["streak"] += 1
            if st["first_against"] is None:
                st["first_against"] = {"frame": f, "timestamp": v.get("timestamp"),
                                       "point": [round(point[0], 1), round(point[1], 1)]}
            if st["streak"] < self.min_observations:
                continue
            self.flagged_ids.add(tid)
            self._state.pop(tid, None)
            dup = self._duplicate_of(v, vehicles)
            if dup is not None:              # même véhicule déjà signalé : pas de 2e alerte
                self.duplicates[tid] = dup
                continue
            angle = math.degrees(math.acos(max(-1.0, min(1.0, cos_against))))
            events.append(ViolationEvent(
                event_type=WRONG_WAY, track_id=tid, vehicle_class=v.get("class"),
                frame=v["frame"], timestamp=v["timestamp"],
                speed_kmh=None if v.get("speed_kmh") is None else round(v["speed_kmh"], 1),
                confidence=v.get("confidence"),
                details={"lane": lane.name,
                         "expected_direction": lane.expected_name,
                         "expected_vector": [round(lane.unit[0], 3), round(lane.unit[1], 3)],
                         "observed_direction": direction_name(dx, dy),
                         "observed_vector_px": [round(dx, 1), round(dy, 1)],
                         "displacement_px": round(norm, 1),
                         "displacement_from_frame": f0,
                         "angle_to_forbidden_deg": round(angle, 1),
                         "consecutive_observations": st["streak"],
                         "first_against_frame": st["first_against"]["frame"],
                         "first_against_timestamp": st["first_against"]["timestamp"],
                         "ground_point": [round(point[0], 1), round(point[1], 1)],
                         "tracker_direction": v.get("direction"),
                         "min_displacement_px": self.min_displacement_px,
                         "window_frames": self.window,
                         "min_observations": self.min_observations,
                         "max_angle_deg": self.max_angle_deg},
                bbox=list(v["bbox"])))
        if frame is not None or vehicles:
            now = frame if frame is not None else max(v["frame"] for v in vehicles)
            for tid in [t for t, st in self._state.items()
                        if now - st["last_frame"] > self.max_gap_frames]:
                del self._state[tid]
        return events

    def streak(self, track_id):
        st = self._state.get(track_id)
        return st["streak"] if st else 0


def congestion_event(info, frame):
    """Événement de congestion à partir de CongestionMonitor (membre 2)."""
    return ViolationEvent(
        event_type=CONGESTION, track_id=None, vehicle_class=None, frame=frame,
        timestamp=info["timestamp"], speed_kmh=info["mean_speed_kmh"],
        details={"start_s": info["start_s"], "duration_s": info["duration_s"],
                 "vehicle_count": info["vehicle_count"],
                 "speed_available": info["speed_available"]})
