"""Séquence CONTRÔLÉE pour la démonstration du contresens : la vidéo lue à l'envers.

Chaque véhicule parcourt alors la trajectoire réelle de la vidéo d'origine en
sens inverse ; avec les voies de test de config.demo_contresens.json, les 4
véhicules comptés deviennent des cas de contresens connus d'avance. Ce n'est PAS
une vraie scène de contresens (voir docs/GUIDE_DEMO.md).

Usage : python tools/inverser_video.py videos/input/car-detection.mp4 videos/input/car-detection_inverse.mp4
"""
import sys

import cv2

if len(sys.argv) != 3:
    sys.exit(__doc__)
cap = cv2.VideoCapture(sys.argv[1])
fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
frames = []
while True:
    ok, frame = cap.read()
    if not ok:
        break
    frames.append(frame)
cap.release()
if not frames:
    sys.exit(f"Vidéo illisible : {sys.argv[1]}")
h, w = frames[0].shape[:2]
out = cv2.VideoWriter(sys.argv[2], cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
if not out.isOpened():
    sys.exit(f"Écriture impossible : {sys.argv[2]}")
for frame in reversed(frames):
    out.write(frame)
out.release()
print(f"{len(frames)} images ({w}x{h}, {fps:g} img/s) écrites à l'envers dans {sys.argv[2]}")
