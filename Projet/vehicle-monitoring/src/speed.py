"""Estimation de la vitesse après calibration (homographie)."""
from collections import deque
from math import dist

import cv2
import numpy as np


class SpeedEstimator:
    def __init__(self, image_points, width_m, length_m, window_s=1.0, min_s=0.5):
        """image_points : 4 pixels d'un rectangle au sol, dans l'ordre
        haut-gauche, haut-droit, bas-droit, bas-gauche."""
        if len(image_points) != 4 or width_m <= 0 or length_m <= 0:
            raise ValueError("Il faut 4 points et des distances positives.")
        self._zone = np.array(image_points, dtype=np.float32)
        world = np.array(
            [[0, 0], [width_m, 0], [width_m, length_m], [0, length_m]],
            dtype=np.float32,
        )
        self._matrix = cv2.getPerspectiveTransform(self._zone, world)
        self.window_s, self.min_s = window_s, min_s
        self._history = {}

    def to_world(self, point):
        src = np.array([[point]], dtype=np.float32)
        x, y = cv2.perspectiveTransform(src, self._matrix)[0][0]
        return float(x), float(y)

    def update(self, track_id, point, time_s):
        """Vitesse en km/h, ou None (hors zone ou pas assez de recul)."""
        inside = cv2.pointPolygonTest(
            self._zone, (float(point[0]), float(point[1])), False) >= 0
        if not inside:
            self._history.pop(track_id, None)
            return None
        history = self._history.setdefault(track_id, deque())
        history.append((time_s, self.to_world(point)))
        while time_s - history[0][0] > self.window_s + 1e-6:
            history.popleft()
        t0, p0 = history[0]
        t1, p1 = history[-1]
        if t1 - t0 < self.min_s - 1e-6:
            return None
        return dist(p0, p1) / (t1 - t0) * 3.6
