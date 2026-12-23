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
