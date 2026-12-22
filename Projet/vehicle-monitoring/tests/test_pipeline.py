"""Test complet avec un faux détecteur : pas besoin de best.pt."""
import csv

import cv2
import numpy as np

from src.pipeline import process_video
from src.tracking_count import VehicleTrackerCounter


class FakeDetector:
    def __init__(self):
        self.y = 20

    def track_frame(self, frame):
        self.y += 10
        return [{"id": 1, "class": "car", "confidence": 0.9,
                 "bbox": [100, self.y - 20, 140, self.y]}]


def test_chaine_complete(tmp_path):
    video = tmp_path / "in.mp4"
    w = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 30, (320, 240))
    for _ in range(20):
        w.write(np.zeros((240, 320, 3), np.uint8))
    w.release()

    out, table = tmp_path / "out.mp4", tmp_path / "t.csv"
    summary = process_video(video, FakeDetector(), VehicleTrackerCounter(line_y=120),
                           output_video=out, output_csv=table)

    assert summary["by_class"] == {"car": 1}
    assert out.stat().st_size > 0
    with open(table, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 20
    assert sum(int(r["counted"]) for r in rows) == 1
