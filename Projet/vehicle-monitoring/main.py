import argparse
import json

from src.detection import VehicleDetector
from src.pipeline import process_video
from src.speed import SpeedEstimator
from src.tracking_count import VehicleTrackerCounter


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--video", required=True)
    p.add_argument("--model", default="models/best.pt")
    p.add_argument("--config", default="config.json")
    p.add_argument("--show", action="store_true")
    args = p.parse_args()

    with open(args.config, encoding="utf-8") as f:
        cfg = json.load(f)
    calib = cfg.get("calibration")
    speed = SpeedEstimator(**calib) if calib else None

    detector = VehicleDetector(args.model)
    print("Classes du modèle :", detector.model.names)
    tracker = VehicleTrackerCounter(line_y=cfg["line_y"])
    summary = process_video(args.video, detector, tracker, speed, show=args.show)
    print("Résumé :", summary)


if __name__ == "__main__":
    main()
