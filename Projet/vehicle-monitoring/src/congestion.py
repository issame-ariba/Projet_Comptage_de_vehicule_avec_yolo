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
