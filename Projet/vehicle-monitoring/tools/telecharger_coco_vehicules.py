"""Télécharge les images COCO val2017 utiles au modèle 5 classes, avec leur licence.

Source : COCO 2017 (https://cocodataset.org). Annotations sous CC BY 4.0
(COCO Consortium) ; chaque image garde la licence Flickr indiquée dans
`instances_val2017.json` (champ `license`). Seules les licences de LICENCES_OK
sont retenues (les licences « NoDerivs » sont exclues). Les licences « NC »
limitent le jeu de données et le modèle dérivé à un usage non commercial
(projet universitaire).

Pourquoi val2017 : le modèle de départ `yolo11n.pt` a été entraîné sur train2017 ;
les images val2017 n'ont donc pas été vues. Le fichier d'annotations train2017
(153 Mo) n'a pas été téléchargé (connexion à ~30 Ko/s).

Usage :
    python tools/telecharger_coco_vehicules.py [--max-par-classe 200] [--workers 6]

Écrit dans data/externe/coco/ (ignoré par Git) :
    val2017/<id>.jpg et provenance_coco.csv (fichier, id, licence, URL).
"""
import argparse
import csv
import json
import sys
import time
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COCO_DIR = ROOT / "data" / "externe" / "coco"
USER_AGENT = "vehicle-monitoring-student-project/1.0"
# id COCO -> classe du projet
COCO_TO_PROJECT = {2: "bicycle", 3: "car", 4: "motorbike", 6: "bus", 8: "truck"}
# 1 BY-NC-SA, 2 BY-NC, 4 BY, 5 BY-SA, 7 aucune restriction connue, 8 gouv. américain
LICENCES_OK = {1, 2, 4, 5, 7, 8}
# classes rares d'abord : une image est retenue pour la première classe qui la demande
PRIORITY = ("bicycle", "bus", "truck", "motorbike", "car")


def select_images(coco, max_per_class, licences=LICENCES_OK):
    images = {im["id"]: im for im in coco["images"]}
    per_class = defaultdict(set)
    for a in coco["annotations"]:
        cls = COCO_TO_PROJECT.get(a["category_id"])
        if cls and not a.get("iscrowd") and images[a["image_id"]]["license"] in licences:
            per_class[cls].add(a["image_id"])
    chosen = set()
    for cls in PRIORITY:
        ids = sorted(per_class[cls] - chosen)[:max_per_class]
        chosen.update(ids)
    return [images[i] for i in sorted(chosen)]


def _download(image, dest_dir, retries=6):
    dest = dest_dir / image["file_name"]
    if dest.exists() and dest.stat().st_size > 0:
        return dest, "déjà présent"
    req = urllib.request.Request(image["coco_url"], headers={"User-Agent": USER_AGENT})
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                data = r.read()
            tmp = dest.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(dest)
            return dest, "téléchargé"
        except OSError as exc:
            last = exc
            time.sleep(5 * (attempt + 1))
    return dest, f"échec : {last}"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--annotations", default=str(COCO_DIR / "instances_val2017.json"))
    ap.add_argument("--max-par-classe", type=int, default=200)
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args(argv)
    coco = json.loads(Path(args.annotations).read_text(encoding="utf-8"))
    licences = {lic["id"]: lic for lic in coco["licenses"]}
    selected = select_images(coco, args.max_par_classe)
    dest_dir = COCO_DIR / "val2017"
    dest_dir.mkdir(parents=True, exist_ok=True)
    print(f"{len(selected)} images retenues", flush=True)
    results = {}
    with ThreadPoolExecutor(args.workers) as pool:
        for n, (im, (path, status)) in enumerate(
                zip(selected, pool.map(lambda im: _download(im, dest_dir), selected)), 1):
            results[im["id"]] = status
            if n % 20 == 0 or status.startswith("échec"):
                print(f"{n}/{len(selected)} {im['file_name']} {status}", flush=True)
    with open(COCO_DIR / "provenance_coco.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["fichier", "coco_id", "licence", "licence_url", "flickr_url", "coco_url",
                    "statut"])
        for im in selected:
            lic = licences[im["license"]]
            w.writerow([im["file_name"], im["id"], lic["name"], lic["url"],
                        im.get("flickr_url", ""), im["coco_url"], results[im["id"]]])
    failed = sum(1 for s in results.values() if s.startswith("échec"))
    print(f"terminé : {len(selected) - failed} images, {failed} échecs", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
