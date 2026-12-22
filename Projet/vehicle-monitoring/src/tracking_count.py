import math


class VehicleTrackerCounter:
    """Suivi des véhicules, attribution d'identifiants, comptage sans doublons et sens de circulation."""

    def __init__(self, line_y=300, max_distance=60.0, max_missed=30):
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

    def _match(self, detections, centroids):
        """Retourne {index de détection: identifiant}."""
        # Identifiants fournis par ByteTrack : on les garde tels quels
        if all("id" in d for d in detections):
            return {i: d["id"] for i, d in enumerate(detections)}

        # Sinon : association au centre le plus proche
        pairs = sorted(
            (self._distance(track["centroid"], c), track_id, i)
            for track_id, track in self.tracks.items()
            for i, c in enumerate(centroids)
        )
        ids, used = {}, set()
        for dist, track_id, i in pairs:
            if dist <= self.max_distance and i not in ids and track_id not in used:
                ids[i] = track_id
                used.add(track_id)
        for i in range(len(detections)):
            if i not in ids:
                ids[i] = self.next_id
                self.next_id += 1
        return ids

    def update(self, detections):
        """
        Met à jour le suivi avec les détections d'une image.

        detections : list[dict]
            [{"class": str, "confidence": float, "bbox": [x1, y1, x2, y2]}, ...]
            avec en plus "id" si le suivi vient de ByteTrack.

        Retourne la liste des véhicules visibles :
            [{"id", "class", "confidence", "bbox", "centroid", "direction"}, ...]
        """
        centroids = [self._centroid(d["bbox"]) for d in detections]
        ids = self._match(detections, centroids)
        seen = set(ids.values())

        # Vieillir les suivis absents de cette image
        for track_id in list(self.tracks):
            if track_id not in seen:
                self.tracks[track_id]["missed"] += 1
                if self.tracks[track_id]["missed"] > self.max_missed:
                    del self.tracks[track_id]

        visible = []
        for i, det in enumerate(detections):
            track_id = ids[i]
            previous = self.tracks.get(track_id)
            direction = None
            if previous:
                prev_y, curr_y = previous["centroid"][1], centroids[i][1]
                direction = self._update_direction(prev_y, curr_y, previous["direction"])
                self._check_line_crossing(track_id, det["class"], prev_y, curr_y, direction)
            vehicle = {
                "id": track_id,
                "class": det["class"],
                "confidence": det["confidence"],
                "bbox": det["bbox"],
                "centroid": centroids[i],
                "direction": direction,
            }
            self.tracks[track_id] = {**vehicle, "missed": 0}
            visible.append(vehicle)

        return visible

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
