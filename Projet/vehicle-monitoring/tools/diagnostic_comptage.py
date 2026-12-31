"""Diagnostic du comptage (membre 4) : franchissements de référence et erreurs.

La ligne de comptage est horizontale (``line_y``). Un véhicule qui la franchit
laisse une trace dans le « balayage de ligne » : la rangée de pixels de la
ligne, empilée image après image (axe vertical = temps, axe horizontal = x).
On y relève chaque franchissement (image, x, classe, sens) indépendamment de
l'application, puis on compare aux comptages enregistrés (``tracks.csv``).

Sous-commandes :

  balayage  images du balayage de ligne d'une scène, découpées en tranches,
            avec une grille (x en pixels d'origine, temps en images).
            ``--marqueurs DIR...`` ajoute les franchissements comptés par une ou
            plusieurs analyses (aide à la relecture, mais biaise : pour une
            annotation humaine indépendante, ne pas les afficher).
  vignettes planche de vignettes de l'image du franchissement pour chaque
            franchissement de référence (pour vérifier la classe et le sens).
  evaluer   compare les franchissements comptés aux franchissements de
            référence et range chaque erreur par origine probable :
              - manqué / détecteur   : aucune détection (mobile) près du point
                                       de franchissement ;
              - manqué / fusion      : seuls des ID déjà comptés pour un voisin
                                       sont proches (boîte ou ID partagé) ;
              - manqué / suivi       : des ID non comptés sont de part et
                                       d'autre de la ligne, mais aucun ne la
                                       passe seul (changement d'ID) ;
              - manqué / perdu_avant : la piste s'approche de la ligne puis
                                       disparaît avant (détecteur intermittent) ;
              - manqué / apparu_apres: la piste n'apparaît qu'après la ligne ;
              - manqué / comptage    : un ID non compté passe la ligne ;
              - manqué / garde       : un ID a franchi la ligne, mais la garde
                                       anti-double comptage l'a écarté ;
            (les objets immobiles, p. ex. une fausse boîte « bus » fixe, et les
            ID déjà comptés ou écartés par la garde sont exclus de l'analyse
            des causes)
              - double               : un 2e ID compté pour le même véhicule ;
              - faux positif         : compté sans véhicule de référence ;
              - mauvaise classe      : catégorie comptée ≠ catégorie de référence.

La référence (``docs/verification_comptage/franchissements_reference.json``) est
une **proposition** relevée par un assistant d'IA sur les balayages et les vignettes : elle
doit être validée par un humain (protocole :
``docs/PROTOCOLE_VALIDATION_HUMAINE.md``).

Usage :
    python tools/diagnostic_comptage.py balayage SCENE [--marqueurs DIR ...] [--sortie D]
    python tools/diagnostic_comptage.py vignettes SCENE [--sortie D]
    python tools/diagnostic_comptage.py evaluer DIR_ANALYSES [--reference F] [--json F] [--regles R1,R2,R3]
    python tools/diagnostic_comptage.py rejouer DIR_ANALYSES [--regles R1,R2,R3] [--json F]
"""
import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.scenes import load_scenes  # noqa: E402
from src.count_guard import DuplicateCountGuard, GuardedTrackerCounter  # noqa: E402

REFERENCE = ROOT / "docs" / "verification_comptage" / "franchissements_reference.json"
OUT = ROOT / "results" / "diag_comptage"
CHUNK = 450                 # images par tranche de balayage
WIDTH = 1200                # largeur affichée
TOL_S = 0.8                 # tolérance temporelle d'appariement (s)
TOL_X = 0.12                # tolérance en x (fraction de la largeur)
STATIC_FRAC = 0.02          # centroïde qui bouge de moins de 2 % de H : objet immobile
NEAR_PX = 0.06              # « détection près du point » (fraction de la largeur)
COLORS = [(0, 255, 0), (255, 0, 255), (0, 200, 255), (255, 255, 0)]


def scene(sid):
    for s in load_scenes():
        if s.id == sid:
            cfg = json.loads(Path(s.config).read_text(encoding="utf-8"))
            return s, cfg
    sys.exit(f"Scène inconnue : {sid}")


# ---------------------------------------------------------------- tracks.csv
def read_tracks(path):
    """{frame: {id: (x1, y1, x2, y2, classe, counted)}} et {id: [frames]}."""
    by_frame, by_id = defaultdict(dict), defaultdict(list)
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            fr, tid = int(r["frame"]), int(r["track_id"])
            box = tuple(float(r[k]) for k in ("x1", "y1", "x2", "y2"))
            by_frame[fr][tid] = box + (r["class"], r["counted"] == "1")
            by_id[tid].append(fr)
    return by_frame, by_id


def analysis_dir(root, sid):
    """Dernière analyse d'une scène dans un dossier de tester_nouvelles_videos."""
    cands = sorted((Path(root) / sid).glob("analysis_*/tracks.csv"))
    return cands[-1].parent if cands else None


def counted_crossings(adir):
    """Franchissements comptés : [(frame, x, id, classe, sens)] + écartés par la garde."""
    by_frame, by_id = read_tracks(adir / "tracks.csv")
    out, seen = [], set()
    for fr in sorted(by_frame):
        for tid, (x1, y1, x2, y2, cls, counted) in by_frame[fr].items():
            if counted and tid not in seen:
                seen.add(tid)
                out.append({"frame": fr, "x": (x1 + x2) / 2, "id": tid, "classe": cls})
    q = json.loads((adir / "quality.json").read_text(encoding="utf-8"))
    supp = []
    for tid, info in (q.get("suppressed_double_counts") or {}).items():
        fr = info["frame"]
        box = by_frame.get(fr, {}).get(int(tid))
        supp.append({"frame": fr, "x": (box[0] + box[2]) / 2 if box else None, "id": int(tid),
                     "regle": info.get("rule"), "double_de": info.get("duplicate_of")})
    return out, supp, by_frame, by_id, q


# ---------------------------------------------------------------- rejeu
def replay(adir, line_y, rules=DuplicateCountGuard.DEFAULT_RULES):
    """Rejoue tracks.csv dans le compteur gardé (mêmes détections, mêmes IDs ByteTrack).

    Retourne (franchissements comptés, écartés) au même format que counted_crossings.
    """
    by_frame, by_id = read_tracks(adir / "tracks.csv")
    q = json.loads((adir / "quality.json").read_text(encoding="utf-8"))
    n = q.get("frames_processed") or (max(by_frame) + 1 if by_frame else 0)
    counter = GuardedTrackerCounter(line_y=line_y, guard=DuplicateCountGuard(rules))
    out = []
    for fr in range(n):
        dets = [{"id": tid, "class": v[4], "confidence": 1.0, "bbox": list(v[:4])}
                for tid, v in by_frame.get(fr, {}).items()]
        before = set(counter.counted_ids)
        counter.update(dets)
        for tid in counter.counted_ids - before:
            x1, _y1, x2, _y2, cls, _c = by_frame[fr][tid]
            out.append({"frame": fr, "x": (x1 + x2) / 2, "id": tid, "classe": cls})
    supp = []
    for tid, info in counter.guard.suppressed.items():
        box = by_frame.get(info["frame"], {}).get(tid)
        supp.append({"frame": info["frame"], "x": (box[0] + box[2]) / 2 if box else None, "id": tid,
                     "regle": info["rule"], "double_de": info["duplicate_of"]})
    return out, supp, by_frame, by_id, q


def cmd_rejouer(a):
    """Rejoue toutes les analyses d'un dossier : exactitude du rejeu et effet de chaque règle."""
    rules = tuple(a.regles.split(",")) if a.regles else DuplicateCountGuard.DEFAULT_RULES
    total = {"avant": 0, "apres": 0}
    rows = []
    for adir in sorted(Path(a.dossier).glob("*/analysis_*")):
        if not (adir / "tracks.csv").exists():
            continue
        sid = adir.parent.name
        try:
            _s, cfg = scene(sid)
        except SystemExit:
            continue
        recorded, *_ = counted_crossings(adir)
        base, _bs, *_ = replay(adir, int(cfg["line_y"]), rules=a.reference_regles.split(","))
        new, supp, *_ = replay(adir, int(cfg["line_y"]), rules=rules)
        exact = {c["id"] for c in base} == {c["id"] for c in recorded}
        removed = sorted({c["id"] for c in base} - {c["id"] for c in new})
        added = sorted({c["id"] for c in new} - {c["id"] for c in base})
        total["avant"] += len(base)
        total["apres"] += len(new)
        newly = [s for s in supp if s["id"] in removed]
        rows.append({"scene": sid, "analyse": adir.name, "rejeu_exact": exact, "avant": len(base),
                     "apres": len(new), "retires": newly, "ajoutes": added})
        flag = "" if exact else "  ATTENTION rejeu différent de l'enregistrement"
        print(f"{sid:38s} {len(base):3d} -> {len(new):3d}  retirés {[(s['id'], s['regle'][:2], s['double_de'], s['frame']) for s in newly]}"
              f"{'  ajoutés ' + str(added) if added else ''}{flag}")
    print(f"Total : {total['avant']} -> {total['apres']}")
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")


# ---------------------------------------------------------------- balayage
def line_scan(video, line_y):
    cap = cv2.VideoCapture(str(video))
    rows = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        y0, y1 = max(0, line_y - 1), min(frame.shape[0], line_y + 2)
        rows.append(frame[y0:y1].mean(axis=0).astype(np.uint8))
    return np.stack(rows), cap.get(cv2.CAP_PROP_FPS) or 25.0


def cmd_balayage(a):
    s, cfg = scene(a.scene)
    scan, fps = line_scan(s.video, int(cfg["line_y"]))
    T, W = scan.shape[:2]
    k = WIDTH / W
    marks = []
    for i, d in enumerate(a.marqueurs or []):
        adir = analysis_dir(d, a.scene)
        if adir:
            cnt, supp, *_ = counted_crossings(adir)
            marks.append((COLORS[i % len(COLORS)], Path(d).name, cnt, supp))
    out = Path(a.sortie) / a.scene
    out.mkdir(parents=True, exist_ok=True)
    for c0 in range(0, T, CHUNK):
        part = cv2.resize(scan[c0:c0 + CHUNK], (WIDTH, min(CHUNK, T - c0)), interpolation=cv2.INTER_AREA)
        img = cv2.copyMakeBorder(part, 30, 4, 60, 4, cv2.BORDER_CONSTANT, value=(30, 30, 30))
        for x in range(0, W, 100):
            X = 60 + int(x * k)
            cv2.line(img, (X, 30), (X, img.shape[0] - 4), (90, 90, 90), 1)
            if x % 200 == 0:
                cv2.putText(img, str(x), (X - 12, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1)
        for fr in range(c0 - c0 % 25, c0 + CHUNK, 25):
            if fr < c0:
                continue
            Y = 30 + fr - c0
            cv2.line(img, (55, Y), (60 + WIDTH, Y), (70, 70, 70), 1)
            if fr % 50 == 0:
                cv2.putText(img, str(fr), (4, Y + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (255, 255, 255), 1)
        for color, _name, cnt, supp in marks:
            for c in cnt:
                if c0 <= c["frame"] < c0 + CHUNK:
                    p = (60 + int(c["x"] * k), 30 + c["frame"] - c0)
                    cv2.circle(img, p, 7, color, 2)
                    cv2.putText(img, f"#{c['id']}", (p[0] + 8, p[1] + 4), cv2.FONT_HERSHEY_SIMPLEX, 0.4, color, 1)
            for c in supp:
                if c["x"] is not None and c0 <= c["frame"] < c0 + CHUNK:
                    p = (60 + int(c["x"] * k), 30 + c["frame"] - c0)
                    cv2.drawMarker(img, p, (0, 255, 255), cv2.MARKER_TILTED_CROSS, 12, 2)
        cv2.imwrite(str(out / f"balayage_{c0:05d}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 85])
    legend = ", ".join(f"{n}={c}" for c, n, *_ in marks) or "sans marqueurs"
    print(f"{a.scene} : {T} images, {fps:.1f} im/s, ligne y={cfg['line_y']}, "
          f"{(T + CHUNK - 1) // CHUNK} tranche(s) dans {out} ({legend} ; croix jaune = écarté par la garde)")


# ---------------------------------------------------------------- référence
def load_reference(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data


def cmd_vignettes(a):
    s, cfg = scene(a.scene)
    ref = load_reference(a.reference)["scenes"].get(a.scene)
    if not ref:
        sys.exit(f"Aucune référence pour {a.scene}")
    cap = cv2.VideoCapture(str(s.video))
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    ly = int(cfg["line_y"])
    half = int(0.12 * W)
    tiles = []
    for i, c in enumerate(ref["franchissements"]):
        cap.set(cv2.CAP_PROP_POS_FRAMES, c["frame"])
        ok, fr = cap.read()
        if not ok:
            continue
        x = int(c["x"])
        x0, x1 = max(0, x - half), min(W, x + half)
        y0, y1 = max(0, ly - half), min(H, ly + half)
        crop = fr[y0:y1, x0:x1].copy()
        cv2.line(crop, (0, ly - y0), (crop.shape[1], ly - y0), (0, 0, 255), 1)
        crop = cv2.resize(crop, (240, 240))
        cv2.putText(crop, f"{i} f{c['frame']}", (4, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 2)
        tiles.append(crop)
    out = Path(a.sortie) / a.scene
    out.mkdir(parents=True, exist_ok=True)
    for p in range(0, len(tiles), 24):
        chunk = tiles[p:p + 24]
        while len(chunk) % 6:
            chunk.append(np.zeros_like(tiles[0]))
        rows = [np.hstack(chunk[r:r + 6]) for r in range(0, len(chunk), 6)]
        cv2.imwrite(str(out / f"vignettes_{p // 24}.jpg"), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 85])
    print(f"{len(tiles)} vignettes dans {out}")


# ---------------------------------------------------------------- évaluation
def _miss_cause_near(by_frame, fr, x, line_y, W, H, window, counted_ids=()):
    """Origine d'un manqué quand des détections existent près du point de franchissement.

    On prend les ID **non comptés** dont la boîte touche la bande de la ligne
    près de x autour de ``fr`` et on regarde de quel côté de la ligne se trouve
    leur centroïde (sur une fenêtre élargie) :
      - un même ID a un centroïde des deux côtés  -> ``comptage`` (il a franchi
        sans être compté) ;
      - seulement l'union de plusieurs ID         -> ``suivi`` (changement d'ID
        pendant le franchissement) ;
      - tous du même côté                         -> ``ligne`` (le centroïde ne
        passe jamais la ligne : véhicule détecté seulement après la ligne,
        perdu juste avant, ou boîte tronquée) ;
      - seuls des ID déjà comptés pour un autre véhicule sont proches
                                                  -> ``fusion`` (le véhicule
        n'a pas eu sa propre piste : boîte ou ID partagé avec un voisin).
    Retourne None si aucune détection proche (manqué du détecteur).
    """
    ids, near_counted = set(), False
    for f in range(fr - window, fr + window + 1):
        for tid, (x1, y1, x2, y2, *_r) in by_frame.get(f, {}).items():
            if x1 - NEAR_PX * W <= x <= x2 + NEAR_PX * W and y1 - 0.05 * H <= line_y <= y2 + 0.05 * H:
                if tid in counted_ids:
                    near_counted = True
                else:
                    ids.add(tid)
    if not ids:
        return "fusion" if near_counted else None
    sides, ys = {}, {}
    for f in range(fr - 3 * window, fr + 3 * window + 1):
        for tid, (x1, y1, x2, y2, *_r) in by_frame.get(f, {}).items():
            if tid in ids:
                cy = (y1 + y2) / 2
                ys.setdefault(tid, []).append(cy)
                if cy != line_y:
                    sides.setdefault(tid, set()).add(cy > line_y)
    # objets immobiles (fausse détection statique) : sans rapport avec le véhicule manqué
    moving = {t for t, v in ys.items() if max(v) - min(v) >= STATIC_FRAC * H}
    if not moving:
        return "fusion" if near_counted else None
    sides = {t: s for t, s in sides.items() if t in moving}
    if any(len(s) == 2 for s in sides.values()):
        return "comptage"
    union = set().union(*sides.values()) if sides else set()
    if len(union) == 2:
        return "suivi"
    # tous du même côté : la piste la plus longue s'approchait-elle de la ligne
    # (perdue avant) ou s'en éloignait-elle (apparue après) ?
    longest = max(moving, key=lambda t: len(ys[t]))
    v = ys[longest]
    return "perdu_avant" if abs(v[-1] - line_y) < abs(v[0] - line_y) else "apparu_apres"


def evaluate_scene(adir, ref, line_y, fps, W, H, rules=None):
    """``rules`` None : comptages enregistrés ; sinon rejeu avec ces règles de garde."""
    if rules is None:
        cnt, supp, by_frame, by_id, q = counted_crossings(adir)
    else:
        cnt, supp, by_frame, by_id, q = replay(adir, line_y, rules=rules)
    tol_f, tol_x = TOL_S * fps, TOL_X * W
    gts = [g for g in ref["franchissements"] if not g.get("ignorer")]
    # appariement glouton par distance normalisée
    pairs = []
    for i, g in enumerate(gts):
        for j, c in enumerate(cnt):
            df, dx = abs(c["frame"] - g["frame"]), abs(c["x"] - g["x"])
            if df <= tol_f and dx <= tol_x:
                pairs.append((df / tol_f + dx / tol_x, i, j))
    pairs.sort()
    gt_of, ct_of = {}, {}
    for _d, i, j in pairs:
        if i not in gt_of and j not in ct_of:
            gt_of[i], ct_of[j] = j, i
    # comptes non appariés : double (près d'un véhicule déjà apparié) ou faux positif
    doubles, fps_ = [], []
    for j, c in enumerate(cnt):
        if j in ct_of:
            continue
        near = [i for i, g in enumerate(gts)
                if abs(c["frame"] - g["frame"]) <= 3 * tol_f and abs(c["x"] - g["x"]) <= 2 * tol_x]
        (doubles if near else fps_).append({**c, "vehicule_ref": near[0] if near else None})
    missed = []
    for i, g in enumerate(gts):
        if i in gt_of:
            continue
        sup = [s for s in supp if s["x"] is not None and abs(s["frame"] - g["frame"]) <= tol_f
               and abs(s["x"] - g["x"]) <= tol_x]
        if sup:
            cause = "garde"
        else:
            cause = _miss_cause_near(by_frame, g["frame"], g["x"], line_y, W, H, int(tol_f),
                                     counted_ids={c["id"] for c in cnt} | {s["id"] for s in supp}
                                     ) or "detecteur"
        missed.append({**g, "index": i, "cause": cause})
    wrong_class = []
    for i, j in gt_of.items():
        g, c = gts[i], cnt[j]
        if g.get("classe") and g["classe"] != "?" and c["classe"] != g["classe"]:
            wrong_class.append({"index": i, "reference": g["classe"], "compte": c["classe"], "id": c["id"]})
    by_cls = defaultdict(lambda: {"reference": 0, "trouves": 0, "bonne_classe": 0})
    for i, g in enumerate(gts):
        k = g.get("classe", "?")
        by_cls[k]["reference"] += 1
        if i in gt_of:
            by_cls[k]["trouves"] += 1
            if cnt[gt_of[i]]["classe"] == k:
                by_cls[k]["bonne_classe"] += 1
    frag = fragmentation(by_id, by_frame, fps)
    return {
        "reference": len(gts), "comptes": len(cnt), "apparies": len(gt_of),
        "erreur_absolue": abs(len(cnt) - len(gts)),
        "manques": {k: sum(m["cause"] == k for m in missed)
                    for k in ("detecteur", "fusion", "suivi", "perdu_avant", "apparu_apres", "comptage", "garde")},
        "doubles": len(doubles), "faux_positifs": len(fps_), "mauvaise_classe": len(wrong_class),
        "rappel_comptage": len(gt_of) / len(gts) if gts else None,
        "precision_comptage": len(gt_of) / len(cnt) if cnt else None,
        "par_classe": dict(by_cls), "fragmentation": frag,
        "detail": {"manques": missed, "doubles": doubles, "faux_positifs": fps_,
                   "mauvaise_classe": wrong_class, "ecartes_par_la_garde": supp},
    }


def fragmentation(by_id, by_frame, fps):
    """Changements d'ID probables : un ID s'arrête et un nouvel ID démarre tout près, peu après."""
    starts, ends = {}, {}
    for tid, frs in by_id.items():
        f0, f1 = min(frs), max(frs)
        b0, b1 = by_frame[f0][tid], by_frame[f1][tid]
        starts[tid] = (f0, b0)
        ends[tid] = (f1, b1)
    n = 0
    max_gap = int(0.5 * fps)
    for a, (f1, b) in ends.items():
        cx, cy, w = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, b[2] - b[0]
        for c, (f0, s) in starts.items():
            if c == a or not (0 < f0 - f1 <= max_gap):
                continue
            sx, sy = (s[0] + s[2]) / 2, (s[1] + s[3]) / 2
            if abs(sx - cx) <= w and abs(sy - cy) <= (b[3] - b[1]):
                n += 1
                break
    short = sum(1 for frs in by_id.values() if len(frs) < fps)
    return {"ids": len(by_id), "ids_moins_de_1s": short, "reprises_probables": n}


def cmd_evaluer(a):
    ref = load_reference(a.reference)
    results = {}
    for sid, r in ref["scenes"].items():
        adir = analysis_dir(a.dossier, sid)
        if not adir:
            continue
        s, cfg = scene(sid)
        cap = cv2.VideoCapture(str(s.video))
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        W, H = cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
        rules = tuple(a.regles.split(",")) if a.regles else None
        res = evaluate_scene(adir, r, int(cfg["line_y"]), fps, W, H, rules=rules)
        res["jeu"] = r.get("jeu")
        results[sid] = res
        m = res["manques"]
        print(f"{sid:38s} [{r.get('jeu', '?'):10s}] réf {res['reference']:3d} compté {res['comptes']:3d} "
              f"| apparié {res['apparies']:3d} | manqués dét {m['detecteur']:2d} fus {m['fusion']} suivi {m['suivi']:2d} "
              f"perdu {m['perdu_avant']:2d} tard {m['apparu_apres']} cpt {m['comptage']} garde {m['garde']} | doubles {res['doubles']} | FP {res['faux_positifs']} "
              f"| classe != {res['mauvaise_classe']} | |erreur| {res['erreur_absolue']}")
    if a.json:
        Path(a.json).parent.mkdir(parents=True, exist_ok=True)
        Path(a.json).write_text(json.dumps(results, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    return results


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("balayage")
    b.add_argument("scene")
    b.add_argument("--marqueurs", nargs="*")
    b.add_argument("--sortie", default=str(OUT))
    v = sub.add_parser("vignettes")
    v.add_argument("scene")
    v.add_argument("--reference", default=str(REFERENCE))
    v.add_argument("--sortie", default=str(OUT))
    e = sub.add_parser("evaluer")
    e.add_argument("dossier")
    e.add_argument("--reference", default=str(REFERENCE))
    e.add_argument("--json")
    e.add_argument("--regles", help="rejouer avec ces règles de garde (ex. R1,R2) au lieu des comptages enregistrés")
    r = sub.add_parser("rejouer")
    r.add_argument("dossier")
    r.add_argument("--regles", help="règles à tester (défaut : toutes)")
    r.add_argument("--reference-regles", default="R1,R2", help="règles de la version de référence (défaut : R1,R2)")
    r.add_argument("--json")
    a = p.parse_args(argv)
    {"balayage": cmd_balayage, "vignettes": cmd_vignettes, "evaluer": cmd_evaluer, "rejouer": cmd_rejouer}[a.cmd](a)


if __name__ == "__main__":
    main()
