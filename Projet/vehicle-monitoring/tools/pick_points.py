"""Cliquer sur la 1re image pour obtenir les coordonnées en pixels.
Usage : python tools/pick_points.py videos/input/test.mp4   (q pour quitter)"""
import sys

import cv2

cap = cv2.VideoCapture(sys.argv[1])
ok, frame = cap.read()
cap.release()
if not ok:
    sys.exit("Vidéo illisible.")


def on_click(event, x, y, flags, param):
    if event == cv2.EVENT_LBUTTONDOWN:
        print(f"[{x}, {y}]")
        cv2.circle(frame, (x, y), 4, (0, 0, 255), -1)


cv2.namedWindow("points")
cv2.setMouseCallback("points", on_click)
while cv2.waitKey(20) & 0xFF != ord("q"):
    cv2.imshow("points", frame)
cv2.destroyAllWindows()
