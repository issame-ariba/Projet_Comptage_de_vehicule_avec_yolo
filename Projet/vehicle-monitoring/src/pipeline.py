"""Assemble lecture, suivi, comptage, vitesse et exports."""
import csv
from pathlib import Path

import cv2

from .video_loader import read_frames, video_info

# Format transmis au membre 4
FIELDS = ["frame", "time_s", "track_id", "class", "confidence",
          "x1", "y1", "x2", "y2", "direction", "speed_kmh", "counted"]


def process_video(video, detector, tracker, speed=None,
                  output_video="videos/output/result.mp4",
                  output_csv="results/tracks.csv", show=False):
    info = video_info(video)
    for path in (output_video, output_csv):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(
        str(output_video), cv2.VideoWriter_fourcc(*"mp4v"),
        info["fps"], (info["width"], info["height"]))
    if not writer.isOpened():
        raise RuntimeError("Impossible de créer la vidéo de sortie.")
    try:
        with open(output_csv, "w", newline="", encoding="utf-8") as f:
            rows = csv.DictWriter(f, fieldnames=FIELDS)
            rows.writeheader()
            for index, time_s, frame in read_frames(video):
                already = set(tracker.counted_ids)
                for v in tracker.update(detector.track_frame(frame)):
                    x1, y1, x2, y2 = (int(n) for n in v["bbox"])
                    # vitesse : milieu du bas de la boîte (contact avec la route)
                    ground = ((x1 + x2) / 2, y2)
                    kmh = speed.update(v["id"], ground, time_s) if speed else None
                    counted = v["id"] in tracker.counted_ids - already
                    rows.writerow(dict(zip(FIELDS, [
                        index, round(time_s, 3), v["id"], v["class"],
                        v["confidence"], x1, y1, x2, y2, v["direction"] or "",
                        "" if kmh is None else round(kmh, 1), int(counted)])))
                    label = f"#{v['id']} {v['class']} {v['confidence']:.2f}"
                    if kmh is not None:
                        label += f" {kmh:.0f} km/h"
                    cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
                    cv2.putText(frame, label, (x1, max(15, y1 - 5)),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
                cv2.line(frame, (0, tracker.line_y),
                         (info["width"], tracker.line_y), (0, 0, 255), 2)
                cv2.putText(frame, f"Total: {tracker.total_count}", (10, 30),
                            cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 2)
                writer.write(frame)
                if show:
                    cv2.imshow("Trafic (q pour quitter)", frame)
                    if cv2.waitKey(1) & 0xFF == ord("q"):
                        break
    finally:
        writer.release()
        if show:
            cv2.destroyAllWindows()
    return tracker.get_summary()
