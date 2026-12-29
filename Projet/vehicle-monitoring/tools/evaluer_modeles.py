"""Évaluation image par image de best.pt et du modèle 5 classes sur les vidéos de TEST.

Les vidéos de test (A40, E18 Ramsum, E18 Lysaker, San Francisco, Tioumen,
Cuttack) ne sont jamais utilisées pour l'entraînement ni la validation
(tools/preparer_dataset_v2.py).

Vérité terrain : docs/verification_categories/verite_test_v2.json. Elle part
des boîtes proposées par un TROISIÈME modèle (yolo11n COCO externe), ni best.pt
ni le nouveau modèle, puis chaque image est revue à l'œil : classe corrigée,
fausses boîtes retirées, véhicules manqués ajoutés. Les objets dont le plus
petit côté est < MIN_SIDE px sont ignorés (ni vrais, ni faux positifs).
La classe « autre » marque une zone à ignorer (tricycle motorisé, tramway,
véhicule trop masqué ou file lointaine indistincte) : une prédiction qui y tombe
n'est comptée ni juste ni fausse, et la zone n'est pas un objet à trouver.

  extraire   images de test + propositions + vues numérotées avec grille
  decisions  convertit les fichiers de revue (planches + véhicules manqués) en
             decisions.json
  verite     construit verite_test_v2.json depuis les décisions de revue
  evaluer    précision, rappel, mAP50, mAP50-95, matrice de confusion par
             classe et par vidéo, pour chaque modèle donné

Usage :
    python tools/evaluer_modeles.py extraire
    python tools/evaluer_modeles.py decisions <revue.txt> <manques.txt> --sortie <decisions.json>
    python tools/evaluer_modeles.py verite <decisions.json>
    python tools/evaluer_modeles.py evaluer models/best.pt models/best_5classes_v1.pt [--json sortie.json]
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from preparer_dataset_v2 import COCO_KEEP, SPLITS, VIDEOS, iou  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "data" / "test_v2"
GT_FILE = ROOT / "docs" / "verification_categories" / "verite_test_v2.json"
CLASSES = ["bus", "car", "motorbike", "truck", "bicycle"]
MIN_SIDE = 16
IGNORE = "autre"
DUP_IOU = 0.7            # deux boîtes de vérité aussi recouvrantes = le même objet
DUP_IOS_SAME_CLASS = 0.75  # boîte de même classe presque incluse dans une autre
DUP_IOU_MIN = 0.3
TOKEN_CLASSES = {"c": "car", "t": "truck", "b": "bus", "m": "motorbike", "v": "bicycle",
                 "x": "x", "i": IGNORE}
FRAMES_PER_VIDEO = 8
# Images CIBLÉES (en plus des 8 images régulières) : passage des camions, bus,
# vélos et motos identifiés au diagnostic du 24/12/2026
# (docs/verification_categories/etiquettes_manuelles.json), car ces classes rares
# seraient presque absentes d'un échantillon régulier.
TARGET_FRAMES = {
    "a40_dortmund": [477, 592, 667, 711],
    "e18_ramsum": [299, 417, 616, 1293],
    "e18_lysaker": [74, 907],
    "san_francisco": [95, 613, 743],
    "tioumen": [273, 409],
    "cuttack": [59, 115, 1037, 2311, 2985],
}


def extraire(args):
    import cv2
    from ultralytics import YOLO
    coco = YOLO(str(ROOT / "models" / "externe" / "yolo11n.pt"))
    (WORK / "images").mkdir(parents=True, exist_ok=True)
    (WORK / "vues").mkdir(parents=True, exist_ok=True)
    props = {}
    for name, (rel, split, _lic) in SPLITS.items():
        if split != "test":
            continue
        cap = cv2.VideoCapture(str(VIDEOS / rel))
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        idxs = list(np.linspace(n * 0.05, n * 0.95, FRAMES_PER_VIDEO).astype(int))
        for t in TARGET_FRAMES.get(name, []):
            if all(abs(t - i) > 10 for i in idxs):
                idxs.append(t)
        for idx in sorted(idxs):
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(idx))
            ok, img = cap.read()
            if not ok:
                continue
            fname = f"{name}_{idx:05d}.jpg"
            cv2.imwrite(str(WORK / "images" / fname), img, [cv2.IMWRITE_JPEG_QUALITY, 95])
            r = coco(img, conf=args.conf, verbose=False)[0].boxes
            boxes = [[COCO_KEEP[int(c)], round(float(s), 3), [round(v, 1) for v in b]]
                     for c, s, b in zip(r.cls.tolist(), r.conf.tolist(), r.xyxy.tolist())
                     if int(c) in COCO_KEEP]
            props[fname] = {"video": name, "frame": int(idx), "size": [img.shape[1], img.shape[0]],
                            "proposals": boxes}
            view = img.copy()
            h, w = img.shape[:2]
            for x in range(0, w, 100):
                cv2.line(view, (x, 0), (x, h), (255, 255, 0), 1)
                cv2.putText(view, str(x), (x + 2, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 0), 1)
            for y in range(0, h, 100):
                cv2.line(view, (0, y), (w, y), (255, 255, 0), 1)
                cv2.putText(view, str(y), (2, y + 14), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 0), 1)
            for k, (cls, conf, (x1, y1, x2, y2)) in enumerate(boxes):
                cv2.rectangle(view, (int(x1), int(y1)), (int(x2), int(y2)), (0, 0, 255), 2)
                cv2.putText(view, f"{k}{cls[:2]}", (int(x1), max(12, int(y1) - 3)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
            cv2.imwrite(str(WORK / "vues" / fname), view, [cv2.IMWRITE_JPEG_QUALITY, 90])
    (WORK / "propositions.json").write_text(json.dumps(props, indent=1), encoding="utf-8")
    print(f"{len(props)} images de test, {sum(len(p['proposals']) for p in props.values())} propositions")


def decisions(args):
    """Convertit les fichiers de revue en decisions.json.

    revue.txt : exceptions par numéro de vignette des planches (index.json),
      jetons « <n><lettre> » : c car, t truck, b bus, m motorbike, v bicycle,
      x pas un véhicule / doublon, i zone ignorée ; un jeton plus tardif
      remplace le précédent ; une vignette sans jeton garde la classe proposée.
    manques.txt : « image.jpg|classe x1 y1 x2 y2;classe ... » véhicules manqués
      (classe « autre » = zone ignorée).
    --x-ignore VIDEO : pour cette vidéo, un rejet « x » devient une zone ignorée
      (rejets jugés peu sûrs après revue des vues complètes).
    """
    props = json.loads((WORK / "propositions.json").read_text(encoding="utf-8"))
    index = json.loads((WORK / "planches" / "index.json").read_text(encoding="utf-8"))
    tokens = {}
    for line in Path(args.revue).read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0]
        for tok in line.split():
            n, letter = tok[:-1], tok[-1]
            if not n.isdigit() or letter not in TOKEN_CLASSES:
                sys.exit(f"Jeton invalide dans {args.revue} : {tok!r}")
            if n not in index:
                sys.exit(f"Vignette inconnue : {n}")
            tokens[n] = TOKEN_CLASSES[letter]
    out = {fname: {"classes": {}, "ajouts": [], "note": ""} for fname in props}
    for n, cls in tokens.items():
        fname, k = index[n]
        if cls == "x" and props[fname]["video"] in (args.x_ignore or []):
            cls = IGNORE
        out[fname]["classes"][str(k)] = cls
    for line in Path(args.manques).read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        fname, rest = line.split("|", 1)
        if fname not in out:
            sys.exit(f"Image inconnue dans {args.manques} : {fname}")
        for item in rest.split(";"):
            parts = item.split()
            if not parts:
                continue
            cls, coords = parts[0], [float(v) for v in parts[1:]]
            if cls not in CLASSES + [IGNORE] or len(coords) != 4:
                sys.exit(f"Ajout invalide pour {fname} : {item!r}")
            out[fname]["ajouts"].append([cls] + coords)
    result = {"_description": args.description, **out}
    Path(args.sortie).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    n_cls = sum(len(d["classes"]) for d in out.values())
    n_add = sum(len(d["ajouts"]) for d in out.values())
    print(f"{len(out)} images, {n_cls} décisions de classe, {n_add} ajouts -> {args.sortie}")


def _ios(a, b):
    """Part de la boîte a couverte par b."""
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    area = max(1e-9, (a[2] - a[0]) * (a[3] - a[1]))
    return ix * iy / area


def dedupe_boxes(boxes, manual=None):
    """Retire les doublons de vérité (même objet proposé deux fois, ex. bus+truck).

    Ordre = priorité (propositions par confiance décroissante, puis ajouts).
    Un doublon : IoU > DUP_IOU avec une boîte gardée, ou PROPOSITION de même
    classe couverte à plus de DUP_IOS_SAME_CLASS par une boîte gardée de même
    classe avec IoU > DUP_IOU_MIN (fragment du même véhicule). Un véhicule
    réellement masqué derrière un autre (IoU faible) ou ajouté à la main n'est
    pas retiré par cette seconde règle. Les zones « autre » sont conservées.
    """
    manual = manual or [False] * len(boxes)
    kept, dropped = [], []
    for b, is_manual in zip(boxes, manual):
        if b[0] != IGNORE:
            dup = False
            for k in kept:
                if k[0] == IGNORE:
                    continue
                overlap = iou(b[1:], k[1:])
                if overlap > DUP_IOU or (not is_manual and k[0] == b[0] and overlap > DUP_IOU_MIN
                                         and _ios(b[1:], k[1:]) > DUP_IOS_SAME_CLASS):
                    dup = True
                    break
            if dup:
                dropped.append(b)
                continue
        kept.append(b)
    return kept, dropped


def verite(args):
    """decisions.json : {image: {"classes": {"<k>": "car"|...|"autre"|"x"}, "ajouts": [[cls,x1,y1,x2,y2],...],
    "note": "..."}} ; une proposition absente de "classes" garde la classe proposée."""
    props = json.loads((WORK / "propositions.json").read_text(encoding="utf-8"))
    decisions = json.loads(Path(args.decisions).read_text(encoding="utf-8"))
    images = {}
    n_dropped = 0
    for fname, p in props.items():
        d = decisions.get(fname)
        if d is None:
            sys.exit(f"Image non revue : {fname}")
        boxes = []
        for k, (cls, _conf, box) in enumerate(p["proposals"]):
            c = d.get("classes", {}).get(str(k), cls)
            if c != "x":
                boxes.append([c] + box)
        n_prop = len(boxes)
        boxes += [list(a) for a in d.get("ajouts", [])]
        boxes, dropped = dedupe_boxes(boxes, [i >= n_prop for i in range(len(boxes))])
        n_dropped += len(dropped)
        images[fname] = {"video": p["video"], "frame": p["frame"], "size": p["size"],
                         "boxes": [b for b in boxes if b[0] != IGNORE],
                         "ignore": [b[1:] for b in boxes if b[0] == IGNORE],
                         "note": d.get("note", "")}
    out = {"_description": decisions.get("_description", ""), "min_side_px": MIN_SIDE,
           "classes": CLASSES, "images": images}
    GT_FILE.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    n = sum(len(v["boxes"]) for v in images.values())
    counts = {c: sum(1 for v in images.values() for b in v["boxes"] if b[0] == c and not _small(b[1:]))
              for c in CLASSES}
    print(f"{len(images)} images, {n} boîtes de vérité ({n_dropped} doublons retirés), "
          f"{sum(len(v['ignore']) for v in images.values())} zones ignorées")
    print("objets évalués (côté >= %d px) : %s" % (MIN_SIDE, counts))


def _small(box):
    return min(box[2] - box[0], box[3] - box[1]) < MIN_SIDE


def _ap(tp, conf, n_gt):
    """AP (interpolation COCO 101 points) pour une classe et un seuil IoU."""
    if n_gt == 0:
        return float("nan")
    if len(tp) == 0:
        return 0.0
    order = np.argsort(-np.asarray(conf))
    tp = np.asarray(tp, float)[order]
    ctp, cfp = np.cumsum(tp), np.cumsum(1 - tp)
    recall = ctp / n_gt
    precision = ctp / np.maximum(ctp + cfp, 1e-9)
    precision = np.maximum.accumulate(precision[::-1])[::-1]
    return float(np.mean([precision[recall >= r].max() if (recall >= r).any() else 0.0
                          for r in np.linspace(0, 1, 101)]))


def _ignored(box, im):
    """Prédiction sans vrai objet mais tombant dans une zone ignorée ou sur un
    objet trop petit : ni vrai ni faux positif."""
    zones = list(im.get("ignore", [])) + [b[1:] for b in im["boxes"] if _small(b[1:])]
    return any(_ios(box, z) >= 0.5 for z in zones)


def evaluate_model(model_path, gt, conf_eval=0.25, iou_match=0.5):
    from ultralytics import YOLO
    model = YOLO(str(model_path))
    # noms COCO -> noms du projet (le modèle COCO dit « motorcycle »)
    names = {k: {"motorcycle": "motorbike"}.get(v, v) for k, v in model.names.items()}
    preds = {}
    for fname in gt["images"]:
        r = model(str(WORK / "images" / fname), conf=0.001, verbose=False)[0].boxes
        preds[fname] = [(names[int(c)], float(s), b) for c, s, b in
                        zip(r.cls.tolist(), r.conf.tolist(), r.xyxy.tolist()) if names[int(c)] in CLASSES]
    thresholds = np.linspace(0.5, 0.95, 10)
    per_class = {}
    for cls in CLASSES:
        aps = []
        for thr in thresholds:
            tp, confs, n_gt = [], [], 0
            for fname, im in gt["images"].items():
                g = [b[1:] for b in im["boxes"] if b[0] == cls]
                big = [not _small(b) for b in g]
                n_gt += sum(big)
                used = [False] * len(g)
                for pc, s, b in sorted([p for p in preds[fname] if p[0] == cls], key=lambda p: -p[1]):
                    ious = [iou(b, gb) if not used[i] else -1 for i, gb in enumerate(g)]
                    j = int(np.argmax(ious)) if ious else -1
                    if j >= 0 and ious[j] >= thr:
                        used[j] = True
                        if big[j]:
                            tp.append(1)
                            confs.append(s)
                    elif not _small(b) and not _ignored(b, im):
                        tp.append(0)
                        confs.append(s)
            aps.append(_ap(tp, confs, n_gt))
        per_class[cls] = {"n_gt": n_gt, "AP50": aps[0], "AP50_95": float(np.nanmean(aps)) if n_gt else float("nan")}
    # précision / rappel / confusion au seuil d'utilisation (conf_eval), IoU 0,5 toutes classes
    labels = CLASSES + ["fond"]
    cm = {a: {b: 0 for b in labels} for a in labels}        # cm[vrai][prédit]
    missed = []
    per_video = {}
    for fname, im in gt["images"].items():
        g = [b for b in im["boxes"] if not _small(b[1:])]
        p = sorted([q for q in preds[fname] if q[1] >= conf_eval and not _small(q[2])], key=lambda q: -q[1])
        used = [False] * len(g)
        vid = per_video.setdefault(im["video"], {c: {"tp": 0, "fp": 0, "fn": 0} for c in CLASSES})
        for pc, s, b in p:
            ious = [iou(b, gb[1:]) if not used[i] else -1 for i, gb in enumerate(g)]
            j = int(np.argmax(ious)) if ious else -1
            if j >= 0 and ious[j] >= iou_match:
                used[j] = True
                cm[g[j][0]][pc] += 1
                if g[j][0] == pc:
                    vid[pc]["tp"] += 1
                else:
                    vid[pc]["fp"] += 1
                    vid[g[j][0]]["fn"] += 1
            else:
                if _ignored(b, im):
                    continue
                # doublon d'un objet déjà apparié, ou fausse détection
                dup = any(iou(b, gb[1:]) >= iou_match for gb in g)
                cm["fond"][pc] += 1
                vid[pc]["fp"] += 1
                if dup:
                    vid[pc].setdefault("doublons", 0)
                    vid[pc]["doublons"] = vid[pc].get("doublons", 0) + 1
        for i, gb in enumerate(g):
            if not used[i]:
                cm[gb[0]]["fond"] += 1
                vid[gb[0]]["fn"] += 1
                missed.append([fname, gb[0]] + [round(v) for v in gb[1:]])
    for cls in CLASSES:
        tp = cm[cls][cls]
        fp = sum(cm[o][cls] for o in labels if o != cls)
        fn = sum(cm[cls][o] for o in labels if o != cls)
        per_class[cls].update({"P": tp / (tp + fp) if tp + fp else float("nan"),
                               "R": tp / (tp + fn) if tp + fn else float("nan"),
                               "tp": tp, "fp": fp, "fn": fn})
    valid = [c for c in CLASSES if per_class[c]["n_gt"]]
    return {"model": str(model_path), "model_classes": list(names.values()),
            "conf_eval": conf_eval, "per_class": per_class,
            "mAP50": float(np.mean([per_class[c]["AP50"] for c in valid])),
            "mAP50_95": float(np.mean([per_class[c]["AP50_95"] for c in valid])),
            "mAP50_4classes": float(np.mean([per_class[c]["AP50"] for c in valid if c != "bicycle"])),
            "confusion": cm, "per_video": per_video, "missed": missed}


def evaluer(args):
    gt = json.loads(GT_FILE.read_text(encoding="utf-8"))
    results = [evaluate_model(m, gt, conf_eval=args.conf) for m in args.models]
    for r in results:
        print(f"\n== {r['model']}  (conf {r['conf_eval']})  mAP50 {r['mAP50']:.3f}  "
              f"mAP50-95 {r['mAP50_95']:.3f}  mAP50 sans vélo {r['mAP50_4classes']:.3f}")
        print(f"{'classe':10} {'n':>4} {'P':>6} {'R':>6} {'AP50':>6} {'AP50-95':>8}")
        for c, v in r["per_class"].items():
            print(f"{c:10} {v['n_gt']:4d} {v['P']:6.3f} {v['R']:6.3f} {v['AP50']:6.3f} {v['AP50_95']:8.3f}")
        print("confusion (ligne = vrai, colonne = prédit) :")
        labels = CLASSES + ["fond"]
        print(" " * 10 + "".join(f"{lab[:7]:>8}" for lab in labels))
        for a in labels:
            print(f"{a:10}" + "".join(f"{r['confusion'][a][b]:8d}" for b in labels))
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=1, default=float), encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extraire")
    e.add_argument("--conf", type=float, default=0.15)
    dc = sub.add_parser("decisions")
    dc.add_argument("revue")
    dc.add_argument("manques")
    dc.add_argument("--sortie", required=True)
    dc.add_argument("--x-ignore", nargs="*", default=[])
    dc.add_argument("--description", default="")
    v = sub.add_parser("verite")
    v.add_argument("decisions")
    ev = sub.add_parser("evaluer")
    ev.add_argument("models", nargs="+")
    ev.add_argument("--conf", type=float, default=0.25)
    ev.add_argument("--json")
    args = ap.parse_args(argv)
    {"extraire": extraire, "decisions": decisions, "verite": verite, "evaluer": evaluer}[args.cmd](args)


if __name__ == "__main__":
    main()
