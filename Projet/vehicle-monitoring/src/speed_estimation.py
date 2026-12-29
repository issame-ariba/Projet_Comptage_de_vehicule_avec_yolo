"""Module vitesse du membre 3 (nom prévu par le cahier des charges, section 10).

- ``SpeedEstimator`` : calcul existant du membre 3 (``src/speed.py``),
  réexporté sans modification.
- ``SpeedLimitChecker`` : COMPLÉMENT MINIMAL ajouté lors de l'intégration,
  parce que la « comparaison avec la limite » et les « alertes d'excès de
  vitesse » prévues pour le membre 3 (section 11) n'existaient pas encore.
  Il ne recalcule aucune vitesse : il consomme les valeurs de SpeedEstimator.
  À relire et valider par le membre 3.
"""
import numpy as np

from .speed import SpeedEstimator


def median(values):
    # numpy plutôt que le module standard « statistics » : le projet contient
    # un fichier src/statistics.py qui pourrait le masquer selon le lancement.
    return float(np.median(values))

__all__ = ["SpeedEstimator", "SpeedLimitChecker"]


class SpeedLimitChecker:
    """Compare les vitesses estimées à une limite configurable (règle 7.1).

    Une alerte est émise quand la vitesse dépasse ``limit_kmh + margin_kmh``
    pendant ``min_consecutive`` mesures consécutives d'un même véhicule.
    Une mesure indisponible (None) remet la confirmation à zéro.
    Une seule alerte par identifiant de suivi.
    """

    def __init__(self, limit_kmh, margin_kmh=0.0, min_consecutive=3):
        if limit_kmh is None or limit_kmh <= 0:
            raise ValueError("La limite de vitesse doit être > 0 km/h.")
        if margin_kmh < 0 or min_consecutive < 1:
            raise ValueError("margin_kmh >= 0 et min_consecutive >= 1.")
        self.limit_kmh = float(limit_kmh)
        self.margin_kmh = float(margin_kmh)
        self.min_consecutive = int(min_consecutive)
        self._streaks = {}
        self.alerted_ids = set()

    @property
    def threshold_kmh(self):
        return self.limit_kmh + self.margin_kmh

    def update(self, track_id, speed_kmh, time_s):
        """Retourne un dict d'alerte au moment où le dépassement est confirmé,
        sinon None."""
        if track_id in self.alerted_ids:
            return None
        if speed_kmh is None or speed_kmh <= self.threshold_kmh:
            self._streaks.pop(track_id, None)
            return None
        streak = self._streaks.setdefault(track_id, [])
        streak.append(float(speed_kmh))
        if len(streak) < self.min_consecutive:
            return None
        self.alerted_ids.add(track_id)
        del self._streaks[track_id]
        return {
            "track_id": track_id,
            "speed_kmh": round(median(streak), 1),
            "max_speed_kmh": round(max(streak), 1),
            "limit_kmh": self.limit_kmh,
            "margin_kmh": self.margin_kmh,
            "consecutive": len(streak),
            "timestamp": time_s,
        }
