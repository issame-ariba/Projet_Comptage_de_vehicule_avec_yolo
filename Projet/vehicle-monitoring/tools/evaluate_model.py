"""Évalue models/best.pt sur un split du dataset (mAP, précision, rappel).

Le split est COPIÉ dans results/eval/ avant l'évaluation : Ultralytics réécrit
les fichiers labels.cache, qui sont suivis par Git dans dataset/.

Usage (depuis la racine du projet) :
    python tools/evaluate_model.py [--split test] [--device 0|cpu]
"""
import argparse
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("YOLO_CONFIG_DIR", str(ROOT / ".ultralytics"))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--split", default="test", choices=["train", "valid", "test"])
    p.add_argument("--model", default=str(ROOT / "models" / "best.pt"))
    p.add_argument("--device", default=None)
    args = p.parse_args()

    import yaml
    from ultralytics import YOLO

    src = ROOT / "dataset"
    work = ROOT / "results" / "eval"
    data_dir = work / "data" / args.split
    if data_dir.exists():
        shutil.rmtree(data_dir)
    for sub in ("images", "labels"):
        shutil.copytree(src / args.split / sub, data_dir / sub)
    with open(src / "data.yaml", encoding="utf-8") as f:
        names = yaml.safe_load(f)["names"]
    data_yaml = work / f"data_{args.split}.yaml"
    data_yaml.write_text(yaml.safe_dump({"path": str(work / "data"), "train": f"{args.split}/images",
                                         "val": f"{args.split}/images", "names": names}),
                         encoding="utf-8")

    model = YOLO(args.model)
    metrics = model.val(data=str(data_yaml), split="val", imgsz=640, batch=8, device=args.device,
                        project=str(work / "runs"), name=args.split, exist_ok=True, plots=True,
                        verbose=True)
    result = {
        "split": args.split, "images": len(list((data_dir / "images").glob("*"))),
        "precision": round(float(metrics.box.mp), 4), "recall": round(float(metrics.box.mr), 4),
        "mAP50": round(float(metrics.box.map50), 4), "mAP50_95": round(float(metrics.box.map), 4),
        "per_class_mAP50_95": {model.names[int(c)]: round(float(m), 4)
                               for c, m in zip(metrics.box.ap_class_index, metrics.box.maps[metrics.box.ap_class_index])},
    }
    out = work / f"metrics_{args.split}.json"
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    print(f"Résultats : {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
