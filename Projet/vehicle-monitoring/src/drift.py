"""Dérive des données : les vidéos reçues ressemblent-elles aux images d'entraînement ?

Pour chaque signal, écart entre la moyenne des vidéos analysées et celle de l'entraînement,
en écarts-types de l'entraînement. Code de sortie 1 si un signal dérive.

Usage : python -m src.drift --reference     # recalcule models/reference_drift.json depuis dataset/
        python -m src.drift                 # compare results/analyses.jsonl à la référence
"""
import argparse
import json
import sys

import cv2
import numpy as np

from config import PROJECT_ROOT

from .monitoring import image_signals, log_path

REFERENCE = PROJECT_ROOT / "models" / "reference_drift.json"
SIGNALS = ("luminosite", "contraste", "nettete")
LIMIT = 1.0      # écart des moyennes, en écarts-types de l'entraînement
MIN_ROWS = 5     # en dessous, la moyenne reçue n'est pas fiable


def build_reference(images_dir=PROJECT_ROOT / "dataset" / "train" / "images"):
    values = [image_signals(img) for p in sorted(images_dir.glob("*.jpg"))
              if (img := cv2.imread(str(p))) is not None]
    if not values:
        raise FileNotFoundError(f"Aucune image dans {images_dir}")
    return {"images": len(values),
            **{k: {"mean": round(float(np.mean([v[k] for v in values])), 3),
                   "std": round(float(np.std([v[k] for v in values])), 3)} for k in SIGNALS}}


def drift_report(reference, records, limit=LIMIT):
    report = {}
    for signal in SIGNALS:
        current = float(np.mean([r[signal] for r in records]))
        shift = abs(current - reference[signal]["mean"]) / (reference[signal]["std"] or 1.0)
        report[signal] = {"shift": round(shift, 2), "drift": shift > limit}
    return report


def load_records(path):
    if not path.is_file():
        return []
    rows = (json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line)
    return [r for r in rows if all(s in r for s in SIGNALS)]


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m src.drift")
    p.add_argument("--reference", action="store_true", help="recalculer la référence")
    p.add_argument("--limit", type=float, default=LIMIT, help="écart toléré, en écarts-types")
    args = p.parse_args(argv)
    if args.reference:
        REFERENCE.write_text(json.dumps(build_reference(), indent=1), encoding="utf-8")
        print(f"Référence écrite : {REFERENCE}")
        return 0
    records = load_records(log_path())
    if len(records) < MIN_ROWS:
        print(f"{len(records)} vidéos analysées : il en faut au moins {MIN_ROWS} pour juger.")
        return 0
    report = drift_report(json.loads(REFERENCE.read_text(encoding="utf-8")), records, args.limit)
    for signal, r in report.items():
        print(f"  {signal:<12} écart {r['shift']:>5.2f}   {'DÉRIVE' if r['drift'] else 'ok'}")
    return 1 if any(r["drift"] for r in report.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
