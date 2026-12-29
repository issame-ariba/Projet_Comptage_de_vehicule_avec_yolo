"""Analyse réelle des scènes « nouvelles vidéos » avec le modèle du projet (best.pt).

Pour chaque scène du catalogue (configs/scenes.json) dont l'identifiant commence
par ``nouv_`` (ou celles passées en argument) :
- analyse complète par ``AnalysisSession`` (même chaîne que l'interface) ;
- résultats dans un dossier SÉPARÉ : ``results/tests_nouvelles_videos/<scène>/``
  (vidéo annotée, tracks.csv, captures, quality.json) et une base SQLite
  dédiée ``results/tests_nouvelles_videos/historique.db`` : l'historique de
  l'interface n'est pas modifié ;
- quelques images annotées représentatives (``apercu_*.jpg``) ;
- indicateurs calculés depuis tracks.csv : détections par image, IDs,
  durée de vie des IDs, changements de classe d'un même ID, comptage par
  classe et par sens, états de la vitesse affichée, débit (images/s) ;
- ``resume.json`` par scène et ``resume_global.json``.

Aucune valeur n'est corrigée : les chiffres sont ceux produits par le pipeline.

Usage : python tools/tester_nouvelles_videos.py [id_scene ...] [--max-frames N] [--sans-video]
"""
import argparse
import csv
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from config import load_config  # noqa: E402
from src.database import Database  # noqa: E402
from src.main import AnalysisSession  # noqa: E402
from src.scenes import load_scenes  # noqa: E402

OUT_ROOT = ROOT / "results" / "tests_nouvelles_videos"


def track_metrics(tracks_csv, fps):
    """Indicateurs de détection / suivi / classification depuis tracks.csv."""
    per_frame = Counter()
    ids = defaultdict(list)
    classes = defaultdict(Counter)
    speed_rows = 0
    with open(tracks_csv, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            fr = int(row["frame"])
            tid = int(row["track_id"])
            per_frame[fr] += 1
            ids[tid].append(fr)
            classes[tid][row["class"]] += 1
            if row.get("speed_kmh"):
                speed_rows += 1
    rows = sum(per_frame.values())
    lifetimes = sorted((max(f) - min(f) + 1) / fps for f in ids.values())
    switching = [tid for tid, c in classes.items() if len(c) > 1]
    majority = Counter(c.most_common(1)[0][0] for c in classes.values())
    short = sum(1 for d in lifetimes if d < 1.0)
    return {
        "lignes_tracks": rows,
        "images_avec_detection": len(per_frame),
        "detections_par_image_moy": round(rows / len(per_frame), 2) if per_frame else 0.0,
        "detections_par_image_max": max(per_frame.values()) if per_frame else 0,
        "ids_distincts": len(ids),
        "ids_moins_de_1s": short,
        "duree_id_mediane_s": round(lifetimes[len(lifetimes) // 2], 2) if lifetimes else None,
        "ids_avec_changement_de_classe": len(switching),
        "classe_majoritaire_par_id": dict(majority),
        "lignes_avec_vitesse_brute": speed_rows,
    }


def run_scene(scene, max_frames=None, save_video=True, model_path=None):
    cfg = load_config(scene.config)
    if model_path:                  # autre modèle que celui de la configuration (best.pt)
        cfg["model_path"] = model_path
    if not save_video:              # disque presque plein : pas de vidéo annotée (captures gardées)
        cfg["output"]["save_video"] = False
    out = OUT_ROOT / scene.id
    out.mkdir(parents=True, exist_ok=True)
    session = AnalysisSession(scene.video, cfg, db_path=OUT_ROOT / "historique.db", output_dir=out)
    best = {}                   # images annotées les plus chargées (par tiers de vidéo)
    speed_states = Counter()
    light_states = Counter()
    fps_samples = []
    # catégorie d'un même ID : classe brute de l'image (best.pt) et catégorie
    # affichée (src/categories.py) ; on compte les changements d'une image à l'autre
    last_raw, last_shown = {}, {}
    raw_changes, shown_changes = Counter(), Counter()
    t0 = time.perf_counter()

    def on_frame(image, state):
        n = len(state["vehicles"])
        third = 0
        if state.get("frame_count"):
            third = min(2, int(3 * state["frame"] / state["frame_count"]))
        if n and n >= best.get(third, (-1,))[0]:
            best[third] = (n, state["frame"], image.copy())
        for v in state["vehicles"]:
            speed_states[v.get("speed_state") or "aucune"] += 1
            tid = v["track_id"]
            for key, last, changes in (("detected_class", last_raw, raw_changes),
                                       ("vehicle_class", last_shown, shown_changes)):
                if tid in last and v.get(key) != last[tid]:
                    changes[tid] += 1
                last[tid] = v.get(key)
        if state.get("light"):
            light_states[state["light"]["state"]] += 1
        if state.get("processing_fps"):
            fps_samples.append(state["processing_fps"])

    result = session.run(on_frame=on_frame, max_frames=max_frames)
    wall = time.perf_counter() - t0
    for third, (n, frame, image) in sorted(best.items()):
        cv2.imwrite(str(out / f"apercu_{third + 1}_image{frame}_{n}veh.jpg"), image,
                    [cv2.IMWRITE_JPEG_QUALITY, 88])
    db = Database(OUT_ROOT / "historique.db")
    try:
        events = db.list_events(result["analysis_id"])
        saved = {v["track_id"]: v["vehicle_class"] for v in db.list_vehicles(result["analysis_id"])}
    finally:
        db.close()
    fps = result.get("video_fps") or (session.quality or {}).get("video_fps") or 25.0
    summary = {
        "scene": scene.id, "titre": scene.title, "categorie": scene.category,
        "video": scene.video.relative_to(ROOT).as_posix(),
        "config": scene.config.relative_to(ROOT).as_posix(),
        "statut": result["status"], "images_traitees": result["frames_processed"],
        "duree_traitement_s": round(wall, 1),
        "debit_images_par_s": round(result["frames_processed"] / wall, 1) if wall else None,
        "comptage_total": result.get("total"), "par_classe": result.get("by_class"),
        "par_sens": result.get("by_direction"),
        "suivi": track_metrics(result["tracks_csv"], fps),
        "etats_vitesse_affichee": dict(speed_states),
        "etats_feu": dict(light_states),
        "evenements": dict(Counter(e["event_type"] for e in events)),
        "categories": {
            "changements_classe_brute": sum(raw_changes.values()),
            "ids_classe_brute_changeante": len(raw_changes),
            "changements_categorie_affichee": sum(shown_changes.values()),
            "ids_categorie_affichee_changeante": len(shown_changes),
            "alertes_categorie_differente_de_la_base": sum(
                1 for e in events if e["track_id"] is not None
                and saved.get(e["track_id"]) not in (None, e["vehicle_class"])),
        },
        "qualite": {k: (session.quality or {}).get(k) for k in
                    ("possible_double_counts", "iou_threshold", "min_frames")}
                   | {"paires_suspectes": len((session.quality or {}).get("duplicate_pairs", []))},
        "deux_roues_modele_externe": {
            "statut": session.two_wheeler_status,
            "verdicts": (result.get("two_wheelers") or {}).get("summary"),
            "velos_probables_comptes": (result.get("two_wheelers") or {}).get("counted_bicycles_probable"),
        },
        "sorties": str(out.relative_to(ROOT).as_posix()),
    }
    (out / "resume.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False), encoding="utf-8")
    return summary


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("scenes", nargs="*", help="identifiants de scène (défaut : toutes les nouv_*)")
    p.add_argument("--max-frames", type=int, default=None)
    p.add_argument("--dossier", default=None,
                   help="dossier de sortie (défaut results/tests_nouvelles_videos) ; "
                        "un autre dossier évite d'écraser les résumés existants")
    p.add_argument("--modele", default=None,
                   help="modèle de détection à utiliser (défaut : celui de chaque configuration, best.pt)")
    p.add_argument("--sans-video", action="store_true",
                   help="ne pas écrire la vidéo annotée (gain de place ; captures et tracks.csv gardés)")
    a = p.parse_args(argv)
    catalog = load_scenes()
    unknown = sorted(set(a.scenes) - {s.id for s in catalog})
    if unknown:
        sys.exit("Scène(s) inconnue(s) dans configs/scenes.json : " + ", ".join(unknown))
    scenes = [s for s in catalog if (s.id in a.scenes if a.scenes else s.id.startswith("nouv_"))]
    if not scenes:
        sys.exit("Aucune scène correspondante dans configs/scenes.json")
    global OUT_ROOT
    if a.dossier:
        OUT_ROOT = Path(a.dossier).resolve()
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    results = []
    for scene in scenes:
        missing = scene.missing()
        if missing:
            print(f"[{scene.id}] IGNORÉE : " + "; ".join(missing))
            continue
        print(f"[{scene.id}] analyse de {scene.video.name} ...", flush=True)
        s = run_scene(scene, a.max_frames, save_video=not a.sans_video, model_path=a.modele)
        results.append(s)
        print(json.dumps(s, ensure_ascii=False), flush=True)
    path = OUT_ROOT / "resume_global.json"
    previous = {}
    if path.is_file():
        previous = {r["scene"]: r for r in json.loads(path.read_text(encoding="utf-8"))}
    previous.update({r["scene"]: r for r in results})
    path.write_text(json.dumps(list(previous.values()), indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"Résumé : {path}")


if __name__ == "__main__":
    main()
