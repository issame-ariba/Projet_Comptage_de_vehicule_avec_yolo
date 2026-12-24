"""Diagnostic « vélo détecté comme moto » sur les résultats réels d'une scène.

Pour chaque identifiant que l'application a classé « motorbike » (tracks.csv
produit par tools/tester_nouvelles_videos.py) :
  1. la prédiction BRUTE de best.pt sans suivi sur la même image (classe,
     confiance) et les scores bruts des 4 classes en sortie du réseau, avant NMS ;
  2. facultatif (--coco) : un contrôle indépendant par un modèle pré-entraîné
     sur COCO, qui distingue « bicycle » et « motorcycle » ; ce n'est PAS une
     vérité terrain : la planche produite sert à vérifier à l'œil ;
  3. la classe au franchissement de la ligne (celle qui est comptée) et les
     changements de classe du même identifiant.

Ce script ne modifie ni best.pt, ni l'application : il lit les résultats et la vidéo.

    python tools\\diagnostic_velo_moto.py nouv_intersection_montreal_pie_ix --coco chemin\\yolo11n.pt

Sorties : results/diagnostic_velo_moto/<scène>/{planche.jpg, rapport.json}
"""
import argparse
import collections
import csv
import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.scenes import load_scenes  # noqa: E402

RESULTS = ROOT / "results" / "tests_nouvelles_videos"
OUT_ROOT = ROOT / "results" / "diagnostic_velo_moto"
COCO_KEEP = {0: "person", 1: "bicycle", 3: "motorcycle"}


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def track_summary(rows):
    """Par identifiant : classes vues, classe comptée (au franchissement), lignes « motorbike »."""
    by = collections.defaultdict(list)
    for r in rows:
        by[int(r["track_id"])].append(r)
    out = {}
    for tid, rs in sorted(by.items()):
        classes = collections.Counter(r["class"] for r in rs)
        crossing = next((r["class"] for r in rs if r.get("counted") == "1"), None)
        out[tid] = {"classes": dict(classes), "classe_comptee": crossing,
                    "majoritaire": classes.most_common(1)[0][0],
                    "moto": [r for r in rs if r["class"] == "motorbike"]}
    return out


def raw_scores(model, frame, box):
    """Scores bruts des classes (sortie du réseau avant NMS) de l'ancre qui recouvre le mieux box."""
    import torch
    from ultralytics.data.augment import LetterBox
    net = model.model.eval()
    p = next(net.parameters())
    h0, w0 = frame.shape[:2]
    r = min(640 / h0, 640 / w0)
    pw, ph = (640 - w0 * r) / 2, (640 - h0 * r) / 2
    im = LetterBox((640, 640), auto=False)(image=frame)
    x = torch.from_numpy(im[:, :, ::-1].copy()).permute(2, 0, 1)[None].to(p.device, p.dtype) / 255
    with torch.no_grad():
        out = net(x)[0][0].float().cpu().numpy()
    xywh, sc = out[:4].T, out[4:].T
    boxes = np.stack([xywh[:, 0] - xywh[:, 2] / 2, xywh[:, 1] - xywh[:, 3] / 2,
                      xywh[:, 0] + xywh[:, 2] / 2, xywh[:, 1] + xywh[:, 3] / 2], 1)
    t = np.asarray(box, float) * r + np.array([pw, ph, pw, ph])
    ious = np.array([iou(b, t) for b in boxes])
    sel = ious > 0.5
    if not sel.any():
        return None
    k = int(np.argmax(np.where(sel, sc.max(1), -1)))
    return {model.names[i]: round(float(v), 3) for i, v in enumerate(sc[k])}


def diagnose(scene, tracks_csv, coco_path=None, per_id=5):
    from ultralytics import YOLO
    model = YOLO(str(ROOT / "models" / "best.pt"))
    coco = YOLO(str(coco_path)) if coco_path else None
    rows = list(csv.DictReader(open(tracks_csv, encoding="utf-8")))
    summary = track_summary(rows)
    cap = cv2.VideoCapture(str(scene.video))
    report, tiles = [], []
    for tid, s in summary.items():
        if not s["moto"]:
            continue
        m = s["moto"]
        pick = [m[int(i)] for i in np.linspace(0, len(m) - 1, min(per_id, len(m)))]
        frames = []
        for row in pick:
            f = int(row["frame"])
            cap.set(cv2.CAP_PROP_POS_FRAMES, f)
            ok, frame = cap.read()
            if not ok:
                continue
            box = [float(row[k]) for k in ("x1", "y1", "x2", "y2")]
            res = model.predict(frame, conf=0.1, verbose=False)[0]
            match = max(((iou(b.xyxy[0].tolist(), box), model.names[int(b.cls)], float(b.conf))
                         for b in res.boxes), default=(0, None, 0))
            entry = {"image": f, "classe_app": row["class"], "confiance_app": float(row["confidence"]),
                     "brut_classe": match[1] if match[0] > 0.5 else None,
                     "brut_confiance": round(match[2], 3) if match[0] > 0.5 else None,
                     "scores_bruts": raw_scores(model, frame, box)}
            x1, y1, x2, y2 = (int(v) for v in box)
            mw, mh = int(0.4 * (x2 - x1)), int(0.4 * (y2 - y1))
            crop = frame[max(0, y1 - mh):y2 + mh, max(0, x1 - mw):x2 + mw]
            if coco is not None and crop.size:
                cr = coco.predict(crop, conf=0.25, classes=list(COCO_KEEP), imgsz=320, verbose=False)[0]
                seen = {}
                for b in cr.boxes:
                    n = COCO_KEEP[int(b.cls)]
                    seen[n] = max(seen.get(n, 0.0), round(float(b.conf), 2))
                two = {k: v for k, v in seen.items() if k != "person"}
                entry["coco"] = max(two, key=two.get) if two else ("person seul" if seen else "rien")
            frames.append(entry)
            if row is pick[len(pick) // 2] and crop.size:
                t = cv2.resize(crop, (200, 240))
                cv2.rectangle(t, (0, 0), (200, 44), (0, 0, 0), -1)
                cv2.putText(t, f"#{tid} img {f} best.pt moto {entry['confiance_app']:.2f}", (2, 14), 0, 0.38,
                            (0, 255, 0), 1)
                if "coco" in entry:
                    cv2.putText(t, f"COCO : {entry['coco']}", (2, 32), 0, 0.45, (0, 255, 255), 1)
                tiles.append(t)
        report.append({"id": tid, "classes": s["classes"], "classe_comptee": s["classe_comptee"],
                       "images": frames})
    cap.release()
    return report, tiles


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("scenes", nargs="+", help="identifiants de scène (configs/scenes.json)")
    p.add_argument("--coco", help="poids d'un modèle COCO (bicycle/motorcycle) pour le contrôle indépendant")
    a = p.parse_args(argv)
    catalog = {s.id: s for s in load_scenes()}
    unknown = sorted(set(a.scenes) - set(catalog))
    if unknown:
        sys.exit("Scène(s) inconnue(s) dans configs/scenes.json : " + ", ".join(unknown))
    for sid in a.scenes:
        found = sorted((RESULTS / sid).glob("analysis_*/tracks.csv"))
        if not found:
            print(f"[{sid}] aucun tracks.csv : lancer d'abord tools/tester_nouvelles_videos.py {sid}")
            continue
        report, tiles = diagnose(catalog[sid], found[-1], a.coco)
        out = OUT_ROOT / sid
        out.mkdir(parents=True, exist_ok=True)
        (out / "rapport.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        if tiles:
            while len(tiles) % 8:
                tiles.append(np.zeros_like(tiles[0]))
            cv2.imwrite(str(out / "planche.jpg"),
                        np.vstack([np.hstack(tiles[i:i + 8]) for i in range(0, len(tiles), 8)]))
        coco = collections.Counter(collections.Counter(e.get("coco", "?") for e in r["images"]).most_common(1)[0][0]
                                   for r in report if r["images"])
        print(f"[{sid}] {len(report)} identifiant(s) classé(s) « motorbike » ; comptés comme motorbike : "
              f"{sum(r['classe_comptee'] == 'motorbike' for r in report)} ; avec changement de classe : "
              f"{sum(len(r['classes']) > 1 for r in report)} ; contrôle COCO (majoritaire) : {dict(coco)} -> {out}")


if __name__ == "__main__":
    main()
