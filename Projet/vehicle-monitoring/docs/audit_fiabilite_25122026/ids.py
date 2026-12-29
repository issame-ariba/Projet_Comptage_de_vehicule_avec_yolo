"""ids.py VIDEO TRACKS.csv LINE_Y OUT.png ID[:frame] ...  -> vignette de chaque ID à son image de comptage
(ou à l'image donnée), avec toutes les boîtes comptées de cette image en vert, l'ID visé en rouge."""
import csv, sys, cv2, numpy as np
from collections import defaultdict
video, tracks, ly, out = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
req = sys.argv[5:]
by_frame, first_count = defaultdict(dict), {}
for r in csv.DictReader(open(tracks, encoding="utf-8")):
    f, t = int(r["frame"]), int(r["track_id"])
    by_frame[f][t] = (int(float(r["x1"])), int(float(r["y1"])), int(float(r["x2"])), int(float(r["y2"])),
                      r["class"], r["counted"] == "1")
    if r["counted"] == "1" and t not in first_count:
        first_count[t] = f
cap = cv2.VideoCapture(video)
frames = {}
for q in req:
    t, _, f = q.partition(":")
    frames[q] = int(f) if f else first_count.get(int(t))
need = set(v for v in frames.values() if v is not None)
seq = video.endswith(".webm")
imgs = {}
if seq:
    i = 0
    while need and i <= max(need):
        ok, im = cap.read()
        if not ok:
            break
        if i in need:
            imgs[i] = im
        i += 1
tiles = []
for q in req:
    f = frames[q]
    t = int(q.split(":")[0])
    if f is None:
        print("ID jamais compté :", t); continue
    if seq:
        im = imgs[f].copy()
    else:
        cap.set(cv2.CAP_PROP_POS_FRAMES, f); ok, im = cap.read()
    cv2.line(im, (0, ly), (im.shape[1], ly), (255, 0, 255), 2)
    for tid, (x1, y1, x2, y2, c, cnt) in by_frame[f].items():
        col = (0, 0, 255) if tid == t else ((0, 255, 0) if cnt else (200, 200, 200))
        cv2.rectangle(im, (x1, y1), (x2, y2), col, 3 if tid == t else 1)
        cv2.putText(im, f"{tid} {c}", (x1, max(15, y1 - 5)), 0, 0.8, col, 2)
    s = 640 / im.shape[1]
    im = cv2.resize(im, None, fx=s, fy=s)
    cv2.putText(im, f"ID {t} f{f} ({f/30:.2f}s)", (10, 30), 0, 0.9, (0, 255, 255), 2)
    tiles.append(im)
while len(tiles) % 3:
    tiles.append(np.zeros_like(tiles[0]))
cv2.imwrite(out, np.vstack([np.hstack(tiles[i:i + 3]) for i in range(0, len(tiles), 3)]))
