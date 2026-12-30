"""Génère l'arrière-plan de la page de connexion : assets/login/background.jpg.

Image RÉELLE, annotée par le système lui-même. Il n'y a ni véhicule ajouté, ni
détection inventée :
- source : image 812 de ``videos/input/nouvelles/trafic_dense_e18_lysaker.mp4``,
  domaine public (Wikimedia Commons, « E18-Lysaker (02).ogv », Kjetil_r), voir
  docs/NOUVELLES_VIDEOS.md ;
- détections : ``models/best_5classes_v1.pt`` (modèle expérimental, plus complet
  que best.pt sur les images), suivi ByteTrack sur les 150 images précédentes pour
  les identifiants et les trajectoires ; seules les détections de confiance >= 0,45 sont
  dessinées ; les petites boîtes lointaines n'ont pas d'étiquette (lisibilité) ;
- ligne de comptage : ``line_y`` de configs/nouv_trafic_dense_e18_lysaker.json ;
- légende des classes : nombre RÉEL de chaque classe sur l'image. Aucune moto
  n'étant détectée sur aucune image de la vidéo en même temps qu'un bus et un camion,
  MOTORCYCLE y vaut 0 (choix : ne rien inventer).

Usage (vidéo et modèle présents localement ; une seule fois, le JPEG est versionné) :
    .venv\\Scripts\\python.exe tools\\generer_fond_connexion.py
L'image est décorative : ce n'est pas un résultat de validation.
"""
import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
VIDEO = ROOT / "videos/input/nouvelles/trafic_dense_e18_lysaker.mp4"
CONFIG = ROOT / "configs/nouv_trafic_dense_e18_lysaker.json"
MODEL = ROOT / "models/best_5classes_v1.pt"
OUT = ROOT / "assets/login/background.jpg"
W, H = 1920, 1080
LABELS = {"car": "CAR", "truck": "TRUCK", "bus": "BUS", "motorbike": "MOTORCYCLE", "bicycle": "BICYCLE"}
COLORS = {"CAR": (34, 211, 238), "TRUCK": (59, 130, 246), "BUS": (129, 140, 248),
          "MOTORCYCLE": (56, 189, 248), "BICYCLE": (125, 211, 252)}
LEGEND = ("CAR", "MOTORCYCLE", "BUS", "TRUCK")
MIN_CONF = 0.45          # détections dessinées
MIN_LABEL_H = 48         # hauteur minimale (px, image finale) pour afficher l'étiquette


def font(size, bold=False):
    for name in (("seguisb.ttf", "segoeuib.ttf") if bold else ("segoeui.ttf",)) + ("arial.ttf",):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def mono(size):
    for name in ("CascadiaMono.ttf", "consola.ttf", "cour.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return font(size)


def track(frame_index, history):
    """Suivi ByteTrack de (frame_index - history) à frame_index : boîtes finales et trajectoires."""
    from ultralytics import YOLO
    model = YOLO(str(MODEL))
    cap = cv2.VideoCapture(str(VIDEO))
    cap.set(cv2.CAP_PROP_POS_FRAMES, frame_index - history)
    trails, last, frame = defaultdict(list), [], None
    for _ in range(history + 1):
        ok, frame = cap.read()
        if not ok:
            raise SystemExit("vidéo trop courte")
        r = model.track(frame, persist=True, conf=0.3, tracker="bytetrack.yaml", verbose=False)[0]
        last = []
        if r.boxes.id is None:
            continue
        for box, tid, cls, conf in zip(r.boxes.xyxy.tolist(), r.boxes.id.int().tolist(),
                                       r.boxes.cls.int().tolist(), r.boxes.conf.tolist()):
            x1, y1, x2, y2 = box
            trails[tid].append(((x1 + x2) / 2, y2))
            if conf >= MIN_CONF:
                last.append((tid, model.names[cls], conf, box))
    cap.release()
    return frame, last, trails


def render(frame, detections, trails, line_y, fps, frame_no):
    sx, sy = W / frame.shape[1], H / frame.shape[0]
    base = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)).resize((W, H), Image.LANCZOS)
    # étalonnage « salle de supervision » : désaturé, bleu nuit, assombri
    arr = np.asarray(base).astype(np.float32) / 255.0
    lum = arr @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    tint = np.stack([lum * 0.55, lum * 0.78, lum * 1.05], axis=-1)
    arr = np.clip((0.35 * arr + 0.65 * tint) * 0.62, 0, 1)
    yy, xx = np.mgrid[0:H, 0:W]
    vignette = 1 - 0.55 * (((xx - W / 2) / (W / 1.6)) ** 2 + ((yy - H / 2) / (H / 1.3)) ** 2)
    arr *= np.clip(vignette, 0.35, 1)[..., None]
    img = Image.fromarray((arr * 255).astype(np.uint8)).convert("RGBA")

    over = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    for y in range(0, H, 4):                         # lignes de balayage très discrètes
        d.line([(0, y), (W, y)], fill=(120, 180, 255, 6))
    for x in range(0, W, 120):                       # grille d'analyse
        d.line([(x, 0), (x, H)], fill=(34, 211, 238, 10))
    for y in range(0, H, 120):
        d.line([(0, y), (W, y)], fill=(34, 211, 238, 10))

    # ligne de comptage (position réelle de la configuration), avec halo
    ly = int(line_y * sy)
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glow).line([(0, ly), (W, ly)], fill=(34, 211, 238, 170), width=10)
    over = Image.alpha_composite(over, glow.filter(ImageFilter.GaussianBlur(9)))
    d = ImageDraw.Draw(over)
    for x in range(0, W, 28):
        d.line([(x, ly), (x + 16, ly)], fill=(165, 243, 252, 235), width=3)
    d.text((W * 0.60, ly + 14), "COUNTING LINE 01  ·  DIRECTION ↑↓", font=mono(20), fill=(165, 243, 252, 230))

    # trajectoires (point au sol suivi par ByteTrack)
    shown = {tid for tid, *_ in detections}
    for tid, pts in trails.items():
        if tid not in shown or len(pts) < 3:
            continue
        pts = [(x * sx, y * sy) for x, y in pts[-45:]]
        for i in range(1, len(pts)):
            a = int(25 + 150 * i / len(pts))
            d.line([pts[i - 1], pts[i]], fill=(34, 211, 238, a), width=2)

    # boîtes, numérotées dans l'ordre d'apparition (ID: 01, 02, …)
    renum = {tid: i + 1 for i, tid in enumerate(sorted(shown))}
    placed = []
    f_lab = font(17, bold=True)
    counts = Counter()
    for tid, name, conf, (x1, y1, x2, y2) in sorted(detections, key=lambda d_: d_[3][3]):
        label = LABELS.get(name, name.upper())
        counts[label] += 1
        col = COLORS.get(label, (34, 211, 238))
        x1, y1, x2, y2 = x1 * sx, y1 * sy, x2 * sx, y2 * sy
        d.rectangle([x1, y1, x2, y2], outline=col + (120,), width=1)
        c = max(8, min(22, (x2 - x1) / 4))
        for (px, py, dx, dy) in ((x1, y1, 1, 1), (x2, y1, -1, 1), (x1, y2, 1, -1), (x2, y2, -1, -1)):
            d.line([(px, py), (px + dx * c, py)], fill=col + (255,), width=3)
            d.line([(px, py), (px, py + dy * c)], fill=col + (255,), width=3)
        text = f"ID: {renum[tid]:02d}  {label}  {conf:.2f}"
        tw = d.textlength(text, font=f_lab)
        ty = max(0, y1 - 26)
        rect = (x1, ty, min(W, x1 + tw + 16), ty + 23)
        if (y2 - y1 < MIN_LABEL_H or x1 + tw + 16 > W
                or any(not (rect[2] < r[0] or rect[0] > r[2] or rect[3] < r[1] or rect[1] > r[3]) for r in placed)):
            continue                                  # boîte seule : étiquette illisible ou masquée
        placed.append(rect)
        d.rectangle([x1, ty, x1 + tw + 16, ty + 23], fill=(5, 12, 26, 205))
        d.rectangle([x1, ty, x1 + 3, ty + 23], fill=col + (255,))
        d.text((x1 + 9, ty + 1), text, font=f_lab, fill=(236, 246, 255, 255))

    # HUD discret : en-tête et légende des classes (nombres réels sur cette image)
    f_hud, f_small = mono(19), mono(16)
    d.rounded_rectangle([28, 24, 600, 66], radius=8, fill=(5, 12, 26, 170), outline=(34, 211, 238, 90))
    d.ellipse([44, 38, 58, 52], fill=(34, 211, 238, 255))
    # vidéo enregistrée (pas un flux en direct) : seules des informations vraies
    d.text((70, 33), f"VIDEO  ·  E18 LYSAKER  ·  {fps:.0f} FPS  ·  FRAME {frame_no}", font=f_hud,
           fill=(226, 240, 255, 240))
    lx, ly2 = W - 430, H - 214
    d.rounded_rectangle([lx, ly2, W - 28, H - 28], radius=10, fill=(5, 12, 26, 175), outline=(34, 211, 238, 90))
    d.text((lx + 18, ly2 + 14), "YOLO DETECTION · BYTETRACK", font=f_small, fill=(125, 211, 252, 235))
    for i, label in enumerate(LEGEND):
        y = ly2 + 50 + i * 33
        d.rectangle([lx + 20, y + 5, lx + 34, y + 19], fill=COLORS[label] + (255,))
        d.text((lx + 48, y), f"{label:<11} {counts.get(label, 0):>3}", font=f_hud, fill=(236, 246, 255, 240))
    return Image.alpha_composite(img, over).convert("RGB"), counts


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--image", type=int, default=812)
    p.add_argument("--historique", type=int, default=150)
    p.add_argument("--sortie", default=str(OUT))
    args = p.parse_args(argv)
    for path in (VIDEO, MODEL, CONFIG):
        if not path.exists():
            raise SystemExit(f"Fichier absent : {path}")
    line_y = json.loads(CONFIG.read_text(encoding="utf-8"))["line_y"]
    frame, dets, trails = track(args.image, args.historique)
    cap = cv2.VideoCapture(str(VIDEO))
    fps = cap.get(cv2.CAP_PROP_FPS) or 0          # cadence réelle de la vidéo (30 i/s)
    cap.release()
    img, counts = render(frame, dets, trails, line_y, fps, args.image)
    out = Path(args.sortie)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, quality=90, optimize=True, progressive=True)
    print(f"{out} : {img.size[0]}x{img.size[1]}, détections {dict(counts)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
