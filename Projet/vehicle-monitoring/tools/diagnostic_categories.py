"""Diagnostic des catégories sur les vidéos réelles (membre 4, 24/12/2026).

Compare les véhicules COMPTÉS d'une analyse (tracks.csv, et la table
``vehicles`` si une base est donnée) à l'étiquetage MANUEL de
``docs/verification_categories/etiquettes_manuelles.json``.

- Analyse de référence (celle qui a été étiquetée) : appariement direct par ID.
- Autre analyse de la même vidéo (ex. ``agnostic_nms``, mode vélo) : chaque
  véhicule compté est apparié à un véhicule compté de la référence si son
  franchissement a lieu à ±20 images et si les boîtes se recouvrent
  (IoU >= 0,3) ; les non-appariés sont listés « à vérifier à l'image ».

Mesures : matrice catégorie observée × catégorie comptée, doubles comptages
(même objet compté deux fois), changements de classe d'un même ID (image par
image), doubles boîtes (deux IDs, IoU >= 0,6, même image). Aucune valeur
n'est corrigée : ce sont les sorties de l'application.

Usage :
  python tools/diagnostic_categories.py <scene_id> <tracks.csv> [--db hist.db --analysis N]
         [--reference <tracks.csv de référence>] [--json sortie.json]
"""
import argparse
import csv
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LABELS = ROOT / "docs" / "verification_categories" / "etiquettes_manuelles.json"


def iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def load_tracks(path):
    """Lignes de tracks.csv groupées par ID + franchissement de chaque ID compté."""
    by_id, crossings = defaultdict(list), {}
    with open(path, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            tid = int(r["track_id"])
            box = [int(float(r[k])) for k in ("x1", "y1", "x2", "y2")]
            row = {"frame": int(r["frame"]), "class": r["class"], "conf": float(r["confidence"]), "box": box}
            by_id[tid].append(row)
            if r["counted"] == "1" and tid not in crossings:
                crossings[tid] = row
    return by_id, crossings


def counted_classes(crossings, db=None, analysis=None):
    """Catégorie comptée de chaque ID : table vehicles si fournie (catégorie
    réellement enregistrée), sinon classe de l'image du franchissement."""
    if db and analysis is not None:
        con = sqlite3.connect(db)
        try:
            rows = con.execute("SELECT track_id, vehicle_class FROM vehicles WHERE analysis_id=? AND counted=1",
                               (analysis,)).fetchall()
        finally:
            con.close()
        return {int(t): c for t, c in rows}
    return {t: r["class"] for t, r in crossings.items()}


def match(crossings, ref_crossings, max_gap=20, min_iou=0.3):
    """Appariement glouton franchissement -> franchissement de référence."""
    pairs, used = {}, set()
    cands = []
    for t, r in crossings.items():
        for rt, rr in ref_crossings.items():
            gap = abs(r["frame"] - rr["frame"])
            if gap <= max_gap:
                v = iou(r["box"], rr["box"])
                if v >= min_iou:
                    cands.append((gap - v, t, rt))
    for _, t, rt in sorted(cands):
        if t not in pairs and rt not in used:
            pairs[t] = rt
            used.add(rt)
    return pairs


def duplicate_boxes(by_id, threshold=0.6):
    frames = defaultdict(list)
    for tid, rows in by_id.items():
        for r in rows:
            frames[r["frame"]].append((tid, r))
    pairs = Counter()
    kinds = {}
    for items in frames.values():
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                (ta, a), (tb, b) = items[i], items[j]
                if iou(a["box"], b["box"]) >= threshold:
                    key = tuple(sorted((ta, tb)))
                    pairs[key] += 1
                    kinds.setdefault(key, "/".join(sorted((a["class"], b["class"]))))
    return {"paires": len(pairs), "paires_car_truck": sum(1 for k in pairs if kinds[k] == "car/truck"),
            "par_type": dict(Counter(kinds.values()))}


def evaluate(scene_id, tracks, db=None, analysis=None, reference=None):
    labels = json.loads(LABELS.read_text(encoding="utf-8"))["scenes"][scene_id]
    by_id, crossings = load_tracks(tracks)
    counted = counted_classes(crossings, db, analysis)
    if reference:
        _, ref_crossings = load_tracks(reference)
        mapping = match(crossings, ref_crossings)
    else:
        ref_crossings = crossings
        mapping = {t: t for t in crossings}
    confusion, errors, doubles, unmatched, seen_objects = Counter(), [], [], [], {}
    for tid in sorted(counted):
        pred = counted[tid]
        if tid not in mapping:
            unmatched.append({"id": tid, "compte": pred, "image": crossings[tid]["frame"] if tid in crossings else None})
            continue
        ref = mapping[tid]
        lab = labels["ids"].get(str(ref), {})
        obs = lab.get("observe", labels["default"])
        obj = lab.get("doublon_de", ref)
        if obj in seen_objects:
            doubles.append({"id": tid, "id_reference": ref, "meme_objet_que": obj, "compte": pred})
            continue
        seen_objects[obj] = tid
        confusion[(obs, pred)] += 1
        if obs != pred:
            errors.append({"id": tid, "id_reference": ref, "observe": obs, "compte": pred,
                           "image": crossings[tid]["frame"] if tid in crossings else None,
                           "ambigu": lab.get("ambigu")})
    lost = sorted(set(ref_crossings) - set(mapping.values())) if reference else []
    flicker = sum(1 for rows in by_id.values() if len({r["class"] for r in rows}) > 1)
    return {"scene": scene_id, "comptes": len(counted), "par_categorie": dict(Counter(counted.values())),
            "objets_distincts_apparies": len(seen_objects), "doubles_comptages": doubles,
            "erreurs_de_categorie": errors,
            "matrice_observe_compte": {f"{o}->{p}": n for (o, p), n in sorted(confusion.items())},
            "non_apparies_a_verifier": unmatched,
            # véhicules comptés dans la référence et absents ici (ex. deux
            # véhicules proches fusionnés en une seule boîte)
            "reference_non_retrouves": lost,
            "ids_suivis": len(by_id), "ids_avec_changement_de_classe": flicker,
            "doubles_boites": duplicate_boxes(by_id)}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("scene")
    p.add_argument("tracks")
    p.add_argument("--db")
    p.add_argument("--analysis", type=int)
    p.add_argument("--reference")
    p.add_argument("--json")
    a = p.parse_args(argv)
    res = evaluate(a.scene, a.tracks, a.db, a.analysis, a.reference)
    text = json.dumps(res, ensure_ascii=False, indent=1)
    if a.json:
        Path(a.json).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    sys.exit(main())
