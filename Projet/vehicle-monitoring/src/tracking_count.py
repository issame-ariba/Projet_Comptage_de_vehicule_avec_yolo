import math


class VehicleTrackerCounter:
    """Suivi des véhicules, attribution d'identifiants, comptage sans doublons et sens de circulation."""

    def __init__(self, line_y=300, max_distance=60.0, max_missed=10):
        self.line_y = line_y
        self.max_distance = max_distance
        self.max_missed = max_missed

        self.next_id = 1
        self.tracks = {}
        self.counted_ids = set()

        self.total_count = 0
        self.counts_by_class = {}
        self.counts_by_direction = {
            "down": 0,
            "up": 0,
        }

    @staticmethod
    def _centroid(bbox):
        x1, y1, x2, y2 = bbox
        return ((x1 + x2) / 2.0, (y1 + y2) / 2.0)

    @staticmethod
    def _distance(p1, p2):
        return math.hypot(p1[0] - p2[0], p1[1] - p2[1])

    def update(self, detections):
        """
        Met à jour le suivi avec les détections d'une image.

        Paramètres
        ----------
        detections : list[dict]
            Liste de détections au format de VehicleDetector.detect_image :
            [{"class": str, "confidence": float, "bbox": [x1, y1, x2, y2]}, ...]

        Retourne
        --------
        list[dict]
            Véhicules suivis avec leur identifiant et centre :
            [{"id": int, "class": str, "confidence": float, "bbox": list, "centroid": tuple, "direction": str | None}, ...]
        """
        if not detections:
            to_delete = []
            for track_id, track in self.tracks.items():
                track["missed"] += 1
                if track["missed"] > self.max_missed:
                    to_delete.append(track_id)
            for track_id in to_delete:
                del self.tracks[track_id]
            return []

        det_centroids = [self._centroid(d["bbox"]) for d in detections]

        matched_tracks = set()
        matched_dets = set()
        assignments = []

        # Associer chaque détection au suivi le plus proche (distance < max_distance)
        pairs = []
        for track_id, track in self.tracks.items():
            for det_idx, centroid in enumerate(det_centroids):
                dist = self._distance(track["centroid"], centroid)
                if dist <= self.max_distance:
                    pairs.append((dist, track_id, det_idx))

        pairs.sort(key=lambda item: item[0])

        for _, track_id, det_idx in pairs:
            if track_id in matched_tracks or det_idx in matched_dets:
                continue
            matched_tracks.add(track_id)
            matched_dets.add(det_idx)
            assignments.append((track_id, det_idx))

        # Mettre à jour les suivis associés
        for track_id, det_idx in assignments:
            det = detections[det_idx]
            new_centroid = det_centroids[det_idx]
            track = self.tracks[track_id]
            prev_y = track["centroid"][1]
            curr_y = new_centroid[1]

            direction = self._update_direction(prev_y, curr_y, track.get("direction"))
            self._check_line_crossing(track_id, det["class"], prev_y, curr_y, direction)

            track["centroid"] = new_centroid
            track["bbox"] = det["bbox"]
            track["class"] = det["class"]
            track["confidence"] = det["confidence"]
            track["direction"] = direction
            track["missed"] = 0

        # Créer de nouveaux suivis pour les détections non associées
        for det_idx, det in enumerate(detections):
            if det_idx in matched_dets:
                continue
            track_id = self.next_id
            self.next_id += 1
            self.tracks[track_id] = {
                "id": track_id,
                "class": det["class"],
                "confidence": det["confidence"],
                "bbox": det["bbox"],
                "centroid": det_centroids[det_idx],
                "direction": None,
                "missed": 0,
            }

        # Incrémenter missed pour les suivis non associés
        to_delete = []
        for track_id, track in self.tracks.items():
            if track_id not in matched_tracks and track_id < self.next_id:
                # Ne pas pénaliser les pistes créées à cette frame
                if any(t_id == track_id for t_id, _ in assignments):
                    continue
                if track["centroid"] in [det_centroids[i] for i in range(len(detections)) if i not in matched_dets]:
                    continue
                track["missed"] += 1
                if track["missed"] > self.max_missed:
                    to_delete.append(track_id)

        for track_id in to_delete:
            del self.tracks[track_id]

        tracked_vehicles = []
        for track_id, track in self.tracks.items():
            if track["missed"] == 0:
                tracked_vehicles.append({
                    "id": track_id,
                    "class": track["class"],
                    "confidence": track["confidence"],
                    "bbox": track["bbox"],
                    "centroid": track["centroid"],
                    "direction": track["direction"],
                })

        return tracked_vehicles

    @staticmethod
    def _update_direction(prev_y, curr_y, current_direction):
        if curr_y > prev_y:
            return "down"
        if curr_y < prev_y:
            return "up"
        return current_direction

    def _check_line_crossing(self, track_id, vehicle_class, prev_y, curr_y, direction):
        if track_id in self.counted_ids:
            return

        crossed_down = prev_y < self.line_y <= curr_y
        crossed_up = prev_y > self.line_y >= curr_y

        if crossed_down or crossed_up:
            self.counted_ids.add(track_id)
            self.total_count += 1
            self.counts_by_class[vehicle_class] = self.counts_by_class.get(vehicle_class, 0) + 1
            if direction in self.counts_by_direction:
                self.counts_by_direction[direction] += 1

    def get_summary(self):
        """Retourne un résumé des compteurs sans doublons."""
        return {
            "total": self.total_count,
            "by_class": dict(self.counts_by_class),
            "by_direction": dict(self.counts_by_direction),
            "active_tracks": len([t for t in self.tracks.values() if t["missed"] == 0]),
        }
