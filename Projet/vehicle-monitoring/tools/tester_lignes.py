import csv
import sys
from collections import defaultdict
sys.path.insert(0, ".")
from src.tracking_count import VehicleTrackerCounter

images = defaultdict(list)
for r in csv.DictReader(open("results/tracks.csv")):
    images[int(r["frame"])].append({
        "id": int(r["track_id"]), "class": r["class"],
        "confidence": float(r["confidence"]),
        "bbox": [int(r[k]) for k in ("x1", "y1", "x2", "y2")]})

for y in range(120, 421, 30):
    t = VehicleTrackerCounter(line_y=y)
    for i in range(max(images) + 1):
        t.update(images.get(i, []))
    print(y, t.get_summary()["by_direction"])