class CongestionEstimator:
    """Estimation simple du niveau de congestion routière."""

    def __init__(self, low_threshold=5, high_threshold=12):
        if low_threshold < 0 or high_threshold <= low_threshold:
            raise ValueError("Les seuils doivent vérifier 0 <= low_threshold < high_threshold.")
        self.low_threshold = low_threshold
        self.high_threshold = high_threshold

    def estimate(self, vehicle_count):
        """
        Retourne le niveau de congestion selon le nombre de véhicules détectés/suivis.

        Niveaux :
        - "fluide"  : vehicle_count <= low_threshold
        - "modérée" : low_threshold < vehicle_count <= high_threshold
        - "dense"   : vehicle_count > high_threshold
        """
        if vehicle_count < 0:
            raise ValueError("Le nombre de véhicules ne peut pas être négatif.")

        if vehicle_count <= self.low_threshold:
            level = "fluide"
        elif vehicle_count <= self.high_threshold:
            level = "modérée"
        else:
            level = "dense"

        return {
            "vehicle_count": vehicle_count,
            "level": level,
        }


class CongestionMonitor:
    """Congestion prolongée (règle 7.3 du cahier des charges).

    Ajout d'intégration (la classe CongestionEstimator ci-dessus est inchangée) :
    une congestion potentielle est signalée quand le niveau est « dense » ET que
    la vitesse moyenne reste inférieure à ``slow_speed_kmh`` pendant au moins
    ``min_duration_s`` secondes de vidéo. Si aucune vitesse n'est disponible
    (pas de calibration), seule la densité est utilisée et l'événement le précise.
    Un seul événement est émis par épisode de congestion.
    """

    def __init__(self, estimator=None, slow_speed_kmh=10.0, min_duration_s=5.0):
        if min_duration_s <= 0:
            raise ValueError("min_duration_s doit être > 0.")
        self.estimator = estimator or CongestionEstimator()
        self.slow_speed_kmh = slow_speed_kmh
        self.min_duration_s = min_duration_s
        self._episode_start = None
        self._reported = False

    def update(self, vehicle_count, mean_speed_kmh, time_s):
        """Retourne {"vehicle_count", "level", "congested", "event"}.

        ``event`` vaut None, sauf à l'instant où la congestion est confirmée.
        """
        state = self.estimator.estimate(vehicle_count)
        slow = mean_speed_kmh is None or mean_speed_kmh < self.slow_speed_kmh
        event = None
        if state["level"] == "dense" and slow:
            if self._episode_start is None:
                self._episode_start = time_s
            duration = time_s - self._episode_start
            if not self._reported and duration >= self.min_duration_s:
                self._reported = True
                event = {
                    "start_s": self._episode_start,
                    "timestamp": time_s,
                    "duration_s": round(duration, 2),
                    "vehicle_count": vehicle_count,
                    "mean_speed_kmh": None if mean_speed_kmh is None else round(mean_speed_kmh, 1),
                    "speed_available": mean_speed_kmh is not None,
                }
        else:
            self._episode_start = None
            self._reported = False
        return {**state, "congested": self._reported, "event": event}


class CongestionZone:
    """Zone de surveillance de la congestion (ajout d'intégration, optionnel).

    Les classes ci-dessus sont inchangées : la zone sert seulement à choisir
    les véhicules transmis à ``CongestionMonitor.update`` (nombre et vitesse
    moyenne). Sans zone, c'est toute l'image, comme avant.

    ``points`` : polygone d'au moins 3 sommets [x, y] en PIXELS de l'image
    (pas en proportions), dans le même repère que la ligne de comptage.
    Un point situé exactement sur le bord est considéré dans la zone.
    """

    def __init__(self, points):
        pts = [(float(p[0]), float(p[1])) for p in points]
        if len(pts) < 3:
            raise ValueError("La zone de congestion doit avoir au moins 3 points.")
        area2 = sum(pts[i][0] * pts[i - 1][1] - pts[i - 1][0] * pts[i][1]
                    for i in range(len(pts)))
        if abs(area2) < 1e-9:
            raise ValueError("La zone de congestion a une aire nulle (points alignés).")
        self.points = pts

    @staticmethod
    def _on_edge(px, py, a, b, eps=1e-9):
        (ax, ay), (bx, by) = a, b
        if abs((bx - ax) * (py - ay) - (by - ay) * (px - ax)) > eps:
            return False
        return (min(ax, bx) - eps <= px <= max(ax, bx) + eps
                and min(ay, by) - eps <= py <= max(ay, by) + eps)

    def contains(self, point):
        """True si ``point`` (x, y) est dans le polygone ou sur son bord."""
        px, py = float(point[0]), float(point[1])
        pts = self.points
        inside = False
        for i in range(len(pts)):
            a, b = pts[i - 1], pts[i]
            if self._on_edge(px, py, a, b):
                return True
            (ax, ay), (bx, by) = a, b
            if (ay > py) != (by > py):
                x_cross = ax + (py - ay) * (bx - ax) / (by - ay)
                if px < x_cross:
                    inside = not inside
        return inside

    def select(self, vehicles, key="ground_point"):
        """Véhicules (format commun) dont le point ``key`` est dans la zone."""
        return [v for v in vehicles if self.contains(v[key])]

    def as_int_points(self):
        return [(int(round(x)), int(round(y))) for x, y in self.points]
