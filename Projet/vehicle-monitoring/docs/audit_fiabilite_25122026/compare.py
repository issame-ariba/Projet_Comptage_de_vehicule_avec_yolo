"""Compare la référence à l'aveugle aux comptages (après = tracks.csv ; avant = rejeu R1,R2).

usage: compare.py REF.json OUT.json  (lit results/apres_bestpt_25122026 et apres_5classes_25122026)
"""
import json, sys
from pathlib import Path

PROJ = Path(r"C:\Projet_Comptage_de_vehicule_avec_yolo\Projet\vehicle-monitoring")
sys.path.insert(0, str(PROJ))
sys.path.insert(0, str(PROJ / "tools"))
import diagnostic_comptage as dc  # noqa: E402

LINES = {"autoroute_a40": 600, "nouv_autoroute_e18_ramsum": 700,
         "nouv_intersection_tioumen": 700, "nouv_trafic_dense_e18_lysaker": 450}
MODELS = {"best.pt": "apres_bestpt_25122026", "best_5classes_v1.pt": "apres_5classes_25122026"}


def direction(by_id_frames, by_frame, tid):
    frs = sorted(by_id_frames[tid])
    y = lambda f: (by_frame[f][tid][1] + by_frame[f][tid][3]) / 2
    return "down" if y(frs[-1]) - y(frs[0]) > 0 else "up"


def evaluate(ref, amb, counted, fps, W, by_frame, by_id):
    tol_f, tol_x = dc.TOL_S * fps, dc.TOL_X * W
    pairs = []
    for i, g in enumerate(ref):
        for j, c in enumerate(counted):
            df, dx = abs(c["frame"] - g["frame"]), abs(c["x"] - g["x"])
            if df <= tol_f and dx <= tol_x:
                pairs.append((df / tol_f + dx / tol_x, i, j))
    used_g, used_c, match = set(), set(), {}
    for _, i, j in sorted(pairs):
        if i not in used_g and j not in used_c:
            used_g.add(i); used_c.add(j); match[i] = j
    res = {"reference": len(ref), "retrouves": len(match), "manques": [], "faux_positifs": [],
           "doublons": [], "mauvaise_classe": [], "mauvais_sens": [], "ambigus_comptes": []}
    for i, g in enumerate(ref):
        if i not in match:
            res["manques"].append({"t_s": round(g["frame"] / fps, 2), **g})
            continue
        c = counted[match[i]]
        d = direction(by_id, by_frame, c["id"])
        if c["classe"] != g["classe"]:
            res["mauvaise_classe"].append({"t_s": round(g["frame"] / fps, 2), "id": c["id"],
                                           "reference": g["classe"], "compte": c["classe"],
                                           "ambigu": "classe_ambigue" in g})
        if d != g["sens"]:
            res["mauvais_sens"].append({"t_s": round(g["frame"] / fps, 2), "id": c["id"],
                                        "reference": g["sens"], "compte": d})
    for j, c in enumerate(counted):
        if j in used_c:
            continue
        a = [g for g in amb if abs(c["frame"] - g["frame"]) <= tol_f and abs(c["x"] - g["x"]) <= tol_x]
        if a:
            res["ambigus_comptes"].append({"t_s": round(c["frame"] / fps, 2), "id": c["id"], "x": round(c["x"])})
            continue
        near = [i for i in match if abs(ref[i]["frame"] - c["frame"]) <= 3 * tol_f
                and abs(ref[i]["x"] - c["x"]) <= 2 * tol_x]
        item = {"t_s": round(c["frame"] / fps, 2), "frame": c["frame"], "id": c["id"],
                "x": round(c["x"]), "classe": c["classe"]}
        if near:
            i = min(near, key=lambda i: abs(ref[i]["frame"] - c["frame"]))
            item["double_de_id"] = counted[match[i]]["id"]
            item["ref_t_s"] = round(ref[i]["frame"] / fps, 2)
            res["doublons"].append(item)
        else:
            res["faux_positifs"].append(item)
    return res


def main():
    ref_all = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["scenes"]
    out = {}
    for sid, r in ref_all.items():
        for mname, mdir in MODELS.items():
            adir = dc.analysis_dir(PROJ / "results" / mdir, sid)
            counted, supp, by_frame, by_id, q = dc.counted_crossings(adir)
            before = dc.replay(adir, LINES[sid], rules=("R1", "R2"))[0]
            after_replay = dc.replay(adir, LINES[sid])[0]
            for label, cc in (("avant_R1R2", before), ("apres", counted), ("apres_rejeu", after_replay)):
                res = evaluate(r["franchissements"], r.get("ambigus", []), cc, r["fps"], r["W"], by_frame, by_id)
                res["comptes"] = len(cc)
                out[f"{sid}|{mname}|{label}"] = res
    Path(sys.argv[2]).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{'scène|modèle|état':62s} ref cpt ret man FP dbl cls sens amb")
    for k, v in out.items():
        print(f"{k:62s} {v['reference']:3d} {v['comptes']:3d} {v['retrouves']:3d} {len(v['manques']):3d} "
              f"{len(v['faux_positifs']):2d} {len(v['doublons']):3d} {len(v['mauvaise_classe']):3d} "
              f"{len(v['mauvais_sens']):4d} {len(v['ambigus_comptes']):3d}")


main()

