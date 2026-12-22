"""Lecture d'une vidéo enregistrée."""
import cv2


def video_info(path):
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise FileNotFoundError(f"Impossible d'ouvrir la vidéo : {path}")
    info = {
        "fps": cap.get(cv2.CAP_PROP_FPS),
        "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
        "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
    }
    cap.release()
    if info["fps"] <= 0:
        raise ValueError("FPS illisible : convertissez la vidéo en MP4.")
    return info


def read_frames(path):
    """Produit (numéro, temps en secondes, image)."""
    fps = video_info(path)["fps"]
    cap = cv2.VideoCapture(str(path))
    index = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            yield index, index / fps, frame
            index += 1
    finally:
        cap.release()
