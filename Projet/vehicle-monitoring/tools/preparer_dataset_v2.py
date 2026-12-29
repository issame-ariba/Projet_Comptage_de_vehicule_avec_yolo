"""Préparation du jeu de données 5 classes (bus, car, motorbike, truck, bicycle).

Étapes (chaque étape relit ce que la précédente a écrit) :

  extraire   images des vidéos du projet (pas fixe en secondes) + boîtes
             PROPOSÉES par deux modèles (union de best.pt et du modèle COCO
             externe). Une proposition n'est PAS une annotation.
  planches   planches de vignettes numérotées des boîtes à vérifier à l'œil
             (toute boîte qu'un des modèles ne classe pas « car »).
  construire jeu YOLO final dans data/dataset_v2/ à partir de :
             - Roboflow « Vehicle Detection v2 » (CC BY 4.0, 4 classes,
               dataset/), découpé PAR CAMÉRA (image_1/2 -> entraînement,
               image_3 -> validation) ;
             - COCO val2017 (tools/telecharger_coco_vehicules.py), boîtes
               COCO d'origine (annotations humaines), 85 % / 15 % ;
             - images des vidéos d'entraînement / validation, avec les
               classes VÉRIFIÉES (docs/verification_categories/revue_annotations_v2.json).

Les vidéos de TEST ne sont jamais extraites ici (pas de fuite) : leur jeu
d'évaluation est construit à part (tools/evaluer_modeles.py).

Usage :
    python tools/preparer_dataset_v2.py extraire
    python tools/preparer_dataset_v2.py planches
    python tools/preparer_dataset_v2.py construire
"""
import argparse
import csv
import json
import random
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VIDEOS = ROOT / "videos" / "input"
WORK = ROOT / "data" / "dataset_v2_travail"
OUT = ROOT / "data" / "dataset_v2"
REVIEW = ROOT / "docs" / "verification_categories" / "revue_annotations_v2.json"
CLASSES = ["bus", "car", "motorbike", "truck", "bicycle"]   # indices 0-3 = best.pt
COCO_KEEP = {1: "bicycle", 2: "car", 3: "motorbike", 5: "bus", 7: "truck"}   # yolo11n.pt
COCO_JSON_TO_PROJECT = {2: "bicycle", 3: "car", 4: "motorbike", 6: "bus", 8: "truck"}

# vidéo -> (fichier, découpage, licence) ; sources détaillées dans docs/VIDEOS_TEST.md
# et docs/NOUVELLES_VIDEOS.md. Les vidéos de test sont listées pour mémoire.
SPLITS = {
    "parking_intel": ("car-detection.mp4", "train", "CC BY 4.0 (Intel)"),
    "gau_bischofsheim": ("feu_gau_bischofsheim.webm", "train", "CC0"),
    "shanghai": ("feu_shanghai.webm", "train", "CC0"),
    "munich_sendling": ("rue_munich_sendling.webm", "train", "CC BY-SA 3.0"),
    "montreal_pie_ix": ("nouvelles/intersection_montreal_pie_ix.mp4", "train", "CC BY-SA 4.0"),
    "la_crosse": ("nouvelles/rond_point_la_crosse.mp4", "train", "CC0"),
    "jiangsu_s238": ("nouvelles/infractions/contresens_jiangsu_s238.webm", "train", "domaine public"),
    "ottawa_chantier": ("nouvelles/infractions/feu_chantier_colonel_by_ottawa.webm", "train", "CC0"),
    "tirana": ("nouvelles/infractions/originaux/feux_tirana.webm", "train", "CC BY 4.0"),
    "israel_drones": ("nouvelles/infractions/originaux/police_israel_drones.webm", "train",
                      "CC BY-SA 3.0"),
    "e63_tampere": ("nouvelles/autoroute_e63_tampere.mp4", "val", "CC BY 3.0"),
    "gaithersburg": ("nouvelles/feux_gaithersburg_md355.mp4", "val", "CC BY 4.0"),
    # TEST (jamais utilisées pour l'entraînement ni la validation)
    "a40_dortmund": ("autoroute_a40_dortmund.webm", "test", "CC BY 3.0"),
    "e18_ramsum": ("nouvelles/autoroute_e18_ramsum.mp4", "test", "CC BY-SA 4.0"),
    "e18_lysaker": ("nouvelles/trafic_dense_e18_lysaker.mp4", "test", "domaine public"),
    "san_francisco": ("nouvelles/multi_categories_san_francisco.mp4", "test", "CC BY 3.0"),
    "tioumen": ("nouvelles/intersection_tioumen.mp4", "test", "CC BY-SA 4.0"),
    "cuttack": ("trafic_dense_cuttack.webm", "test", "CC BY-SA 3.0"),
}
STEP_S = {"train": 1.0, "val": 2.0}


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def merge_proposals(best_boxes, coco_boxes, thr=0.5):
    """Union des deux modèles : une proposition par objet (IoU > thr, toutes
    classes), avec l'avis de chaque modèle. Boîte gardée : celle de plus forte
    confiance."""
    props = []
    for src, boxes in (("best", best_boxes), ("coco", coco_boxes)):
        for cls, conf, box in boxes:
            match = max(props, key=lambda p: iou(p["bbox"], box), default=None)
            if match is not None and iou(match["bbox"], box) > thr and match.get(src) is None:
                match[src] = [cls, round(conf, 3)]
                if conf > match["conf"]:
                    match["bbox"], match["conf"] = [round(v, 1) for v in box], round(conf, 3)
            else:
                props.append({"bbox": [round(v, 1) for v in box], "conf": round(conf, 3),
                              "best": None, "coco": None, src: [cls, round(conf, 3)]})
    return props


def needs_review(p):
    """Seules les voitures sur lesquelles aucun modèle ne dit autre chose sont
    acceptées sans revue (119/119 voitures comptées étaient justes)."""
    opinions = {o[0] for o in (p["best"], p["coco"]) if o}
    return opinions != {"car"}


def extraire(args):
    import cv2
    from ultralytics import YOLO
    best = YOLO(str(ROOT / "models" / "best.pt"))
    coco = YOLO(str(ROOT / "models" / "externe" / "yolo11n.pt"))
    for name, (rel, split, _lic) in SPLITS.items():
        if split == "test" or (args.video and name not in args.video):
            continue
        cap = cv2.VideoCapture(str(VIDEOS / rel))
        fps = cap.get(cv2.CAP_PROP_FPS) or 25
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        step = max(1, round(fps * STEP_S[split]))
        out_dir = WORK / "images" / name
        out_dir.mkdir(parents=True, exist_ok=True)
        frames = {}
        for idx in range(0, n, step):
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ok, img = cap.read()
            if not ok:
                break
            fname = f"{name}_{idx:05d}.jpg"
            cv2.imwrite(str(out_dir / fname), img, [cv2.IMWRITE_JPEG_QUALITY, 92])
            rb = best(img, conf=args.conf, verbose=False)[0].boxes
            rc = coco(img, conf=args.conf, verbose=False)[0].boxes
            bb = [(best.names[int(c)], float(s), b) for c, s, b in
                  zip(rb.cls.tolist(), rb.conf.tolist(), rb.xyxy.tolist())]
            cb = [(COCO_KEEP[int(c)], float(s), b) for c, s, b in
                  zip(rc.cls.tolist(), rc.conf.tolist(), rc.xyxy.tolist()) if int(c) in COCO_KEEP]
            frames[fname] = {"size": [img.shape[1], img.shape[0]],
                             "proposals": merge_proposals(bb, cb)}
        (WORK / "propositions").mkdir(parents=True, exist_ok=True)
        (WORK / "propositions" / f"{name}.json").write_text(
            json.dumps({"video": rel, "split": split, "frames": frames}, indent=1), encoding="utf-8")
        n_rev = sum(needs_review(p) for f in frames.values() for p in f["proposals"])
        print(f"{name}: {len(frames)} images, "
              f"{sum(len(f['proposals']) for f in frames.values())} propositions, "
              f"{n_rev} à vérifier", flush=True)


def _all_review_items():
    items = []
    for pf in sorted((WORK / "propositions").glob("*.json")):
        data = json.loads(pf.read_text(encoding="utf-8"))
        for fname, fr in data["frames"].items():
            for k, p in enumerate(fr["proposals"]):
                if needs_review(p):
                    items.append((pf.stem, fname, k, p))
    return items


def planches(args):
    import cv2
    import numpy as np
    items = _all_review_items()
    out = WORK / "planches"
    out.mkdir(parents=True, exist_ok=True)
    tile, cols, rows = 220, 6, 5
    index = {}
    for s in range(0, len(items), cols * rows):
        sheet = np.full((rows * (tile + 22), cols * tile, 3), 255, np.uint8)
        for j, (video, fname, k, p) in enumerate(items[s:s + cols * rows]):
            num = s + j
            index[str(num)] = f"{fname}#{k}"
            img = cv2.imread(str(WORK / "images" / video / fname))
            x1, y1, x2, y2 = map(int, p["bbox"])
            w, h = x2 - x1, y2 - y1
            pad = int(0.25 * max(w, h)) + 4
            X1, Y1 = max(0, x1 - pad), max(0, y1 - pad)
            X2, Y2 = min(img.shape[1], x2 + pad), min(img.shape[0], y2 + pad)
            crop = img[Y1:Y2, X1:X2].copy()
            cv2.rectangle(crop, (x1 - X1, y1 - Y1), (x2 - X1, y2 - Y1), (0, 0, 255), 2)
            sc = tile / max(crop.shape[:2])
            crop = cv2.resize(crop, (max(1, int(crop.shape[1] * sc)), max(1, int(crop.shape[0] * sc))))
            r, c = divmod(j, cols)
            oy, ox = r * (tile + 22), c * tile
            sheet[oy:oy + crop.shape[0], ox:ox + crop.shape[1]] = crop
            b = p["best"][0][:4] if p["best"] else "-"
            o = p["coco"][0][:4] if p["coco"] else "-"
            cv2.putText(sheet, f"{num} b:{b} c:{o} {w}x{h}", (ox + 2, oy + tile + 16),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1)
        cv2.imwrite(str(out / f"planche_{s // (cols * rows):03d}.jpg"), sheet,
                    [cv2.IMWRITE_JPEG_QUALITY, 85])
    (out / "index.json").write_text(json.dumps(index, indent=0), encoding="utf-8")
    print(f"{len(items)} boîtes à vérifier, {len(range(0, len(items), cols * rows))} planches")


def _yolo_line(cls, box, w, h):
    x1, y1, x2, y2 = box
    x1, y1, x2, y2 = max(0, x1), max(0, y1), min(w, x2), min(h, y2)
    return (f"{CLASSES.index(cls)} {(x1 + x2) / 2 / w:.6f} {(y1 + y2) / 2 / h:.6f} "
            f"{(x2 - x1) / w:.6f} {(y2 - y1) / h:.6f}")


def construire(args):
    rng = random.Random(0)
    if OUT.exists():
        sys.exit(f"{OUT} existe déjà : déplacez-le ou supprimez-le vous-même avant de reconstruire.")
    for split in ("train", "val"):
        (OUT / split / "images").mkdir(parents=True)
        (OUT / split / "labels").mkdir(parents=True)
    manifest = []
    counts = {s: {c: 0 for c in CLASSES} for s in ("train", "val")}

    def add(split, src_img, name, lines, source, licence):
        shutil.copy2(src_img, OUT / split / "images" / name)
        (OUT / split / "labels" / (Path(name).stem + ".txt")).write_text(
            "\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        for ln in lines:
            counts[split][CLASSES[int(ln.split()[0])]] += 1
        manifest.append([split, name, source, licence])

    # 1) Roboflow : mêmes indices de classes (0-3), découpage par caméra
    rf = ROOT / "dataset"
    for sub in ("train", "valid", "test"):
        for img in sorted((rf / sub / "images").glob("*.jpg")):
            cam = img.name.split("_")[1]
            split = "val" if cam == "3" else "train"
            lab = rf / sub / "labels" / (img.stem + ".txt")
            lines = [ln.strip() for ln in lab.read_text().splitlines() if ln.strip()] if lab.exists() else []
            add(split, img, f"rf_{img.name}", lines,
                "Roboflow skripsi-1qzlz/vehicle-detection-bvxpr v2", "CC BY 4.0")

    # 2) COCO val2017 : boîtes humaines d'origine, licences par image
    coco_dir = ROOT / "data" / "externe" / "coco"
    prov = {r["fichier"]: r for r in csv.DictReader(open(coco_dir / "provenance_coco.csv", encoding="utf-8"))}
    coco = json.loads((coco_dir / "instances_val2017.json").read_text(encoding="utf-8"))
    by_img = {}
    for a in coco["annotations"]:
        by_img.setdefault(a["image_id"], []).append(a)
    for im in coco["images"]:
        r = prov.get(im["file_name"])
        path = coco_dir / "val2017" / im["file_name"]
        if r is None or not path.exists():
            continue
        lines, crowd = [], False
        for a in by_img.get(im["id"], []):
            cls = COCO_JSON_TO_PROJECT.get(a["category_id"])
            if cls is None:
                continue
            if a.get("iscrowd"):
                crowd = True
                continue
            x, y, w, h = a["bbox"]
            lines.append(_yolo_line(cls, (x, y, x + w, y + h), im["width"], im["height"]))
        if crowd:          # foule de véhicules non délimitée : image écartée
            continue
        split = "val" if rng.random() < 0.15 else "train"
        add(split, path, f"coco_{im['file_name']}", lines, f"COCO val2017 id {im['id']}", r["licence"])

    # 3) Vidéos du projet : classes vérifiées
    review = json.loads(REVIEW.read_text(encoding="utf-8"))["decisions"]
    for pf in sorted((WORK / "propositions").glob("*.json")):
        data = json.loads(pf.read_text(encoding="utf-8"))
        lic = SPLITS[pf.stem][2]
        for fname, fr in data["frames"].items():
            w, h = fr["size"]
            lines, kept = [], []
            order = sorted(range(len(fr["proposals"])), key=lambda i: -fr["proposals"][i]["conf"])
            for k in order:
                p = fr["proposals"][k]
                key = f"{fname}#{k}"
                if needs_review(p):
                    cls = review.get(key)
                    if cls is None:
                        sys.exit(f"Boîte non vérifiée : {key}")
                    if cls == "x":                   # pas un véhicule / doublon
                        continue
                else:
                    cls = "car"
                # même objet proposé deux fois (p. ex. boîte car + boîte truck de best.pt)
                if any(iou(p["bbox"], q) > 0.7 for q in kept):
                    continue
                kept.append(p["bbox"])
                lines.append(_yolo_line(cls, p["bbox"], w, h))
            add(data["split"], WORK / "images" / pf.stem / fname, f"vid_{fname}", lines,
                f"vidéo {data['video']}", lic)

    (OUT / "data.yaml").write_text(
        f"path: {OUT.as_posix()}\ntrain: train/images\nval: val/images\n"
        f"nc: {len(CLASSES)}\nnames: {CLASSES}\n", encoding="utf-8")
    with open(OUT / "provenance.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["split", "image", "source", "licence"])
        w.writerows(manifest)
    (OUT / "comptes.json").write_text(json.dumps(counts, indent=1), encoding="utf-8")
    print(json.dumps(counts, indent=1))
    print(f"{len(manifest)} images")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extraire")
    e.add_argument("--conf", type=float, default=0.25)
    e.add_argument("--video", nargs="*")
    sub.add_parser("planches")
    sub.add_parser("construire")
    args = ap.parse_args(argv)
    {"extraire": extraire, "planches": planches, "construire": construire}[args.cmd](args)


if __name__ == "__main__":
    main()
