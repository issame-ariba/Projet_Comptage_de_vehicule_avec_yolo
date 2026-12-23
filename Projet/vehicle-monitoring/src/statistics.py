"""Historique, statistiques et export CSV (membre 4, F09/F11/F13).

ATTENTION : ce fichier porte le même nom que le module standard « statistics ».
Lancer le projet avec ``python -m src.main`` (jamais ``python src/main.py``),
sinon le dossier src/ passerait en tête du chemin d'import.

Les fonctions de calcul travaillent sur des listes de dicts (lignes SQLite ou
événements en mémoire) : elles sont testables sans base de données.
"""
import csv
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

# Colonnes documentées des exports CSV (voir README, section « Export CSV »).
EVENT_CSV_COLUMNS = ["analysis_id", "event_id", "event_type", "video_time_s", "frame_index",
                     "track_id", "vehicle_class", "speed_kmh", "speed_limit_kmh",
                     "light_state", "confidence", "snapshot_path", "review_status",
                     "calibration_status"]
VEHICLE_CSV_COLUMNS = ["analysis_id", "track_id", "vehicle_class", "first_time_s",
                       "last_time_s", "direction", "counted", "counted_time_s",
                       "last_speed_kmh", "max_speed_kmh", "median_speed_kmh",
                       "n_speed_samples", "calibration_status"]
# calibration_status (dernière colonne, ajoutée après l'audit) : "verified",
# "unverified" ou "absente". Les km/h ne sont issus d'une calibration vérifiée
# que pour "verified" ; sinon ce sont des estimations brutes NON validées.
STATS_CSV_COLUMNS = ["analysis_id", "dimension", "key", "value"]


class VehicleAggregator:
    """Résumé par véhicule suivi, construit image par image.

    Les vitesses sont celles fournies par le membre 3 : on ne fait que les
    agréger (dernière, maximale, médiane des valeurs disponibles).
    """

    def __init__(self):
        self._data = {}

    def update(self, vehicles, counted_ids_now=()):
        counted_now = set(counted_ids_now)
        for v in vehicles:
            d = self._data.setdefault(v["id"], {
                "track_id": v["id"], "classes": Counter(), "first_time_s": v["timestamp"],
                "last_time_s": v["timestamp"], "direction": None, "counted": False,
                "counted_time_s": None, "speeds": []})
            d["classes"][v["class"]] += 1
            d["last_time_s"] = v["timestamp"]
            if v.get("direction"):
                d["direction"] = v["direction"]
            if v.get("speed_kmh") is not None:
                d["speeds"].append(float(v["speed_kmh"]))
            if v["id"] in counted_now and not d["counted"]:
                d["counted"], d["counted_time_s"] = True, v["timestamp"]

    def get(self, track_id):
        return self._row(self._data[track_id]) if track_id in self._data else None

    @staticmethod
    def _row(d):
        speeds = d["speeds"]
        return {
            "track_id": d["track_id"],
            # catégorie la plus fréquente sur la durée du suivi
            "vehicle_class": d["classes"].most_common(1)[0][0] if d["classes"] else None,
            "first_time_s": round(d["first_time_s"], 3),
            "last_time_s": round(d["last_time_s"], 3),
            "direction": d["direction"], "counted": d["counted"],
            "counted_time_s": None if d["counted_time_s"] is None else round(d["counted_time_s"], 3),
            "last_speed_kmh": round(speeds[-1], 1) if speeds else None,
            "max_speed_kmh": round(max(speeds), 1) if speeds else None,
            "median_speed_kmh": round(float(np.median(speeds)), 1) if speeds else None,
            "n_speed_samples": len(speeds),
        }

    def rows(self):
        return [self._row(d) for d in self._data.values()]


# ---------- statistiques ----------
def count_by(rows, key):
    """Nombre de lignes par valeur de ``key`` (None -> 'non renseigné')."""
    return dict(Counter(r.get(key) if r.get(key) is not None else "non renseigné" for r in rows))


def stats_by_category(events):
    return count_by(events, "vehicle_class")


def stats_by_type(events):
    return count_by(events, "event_type")


def period_label(start_s, period_s):
    def fmt(t):
        t = int(round(t))
        return f"{t // 60:02d}:{t % 60:02d}"
    return f"{fmt(start_s)}-{fmt(start_s + period_s)}"


def _bucket(t, period_s):
    return int(float(t) // period_s) * period_s


def stats_by_period(events, period_s=60, time_key="video_time_s", group_key="event_type"):
    """{début de période (s): {valeur de group_key: nombre}} trié par période."""
    if period_s <= 0:
        raise ValueError("La période doit être > 0 seconde.")
    out = defaultdict(Counter)
    for e in events:
        if e.get(time_key) is None:
            continue
        out[_bucket(e[time_key], period_s)][e.get(group_key) or "non renseigné"] += 1
    return {k: dict(out[k]) for k in sorted(out)}


def traffic_by_period(vehicles, period_s=60):
    """Véhicules comptés (franchissement de la ligne) par période et catégorie."""
    counted = [v for v in vehicles if v.get("counted") and v.get("counted_time_s") is not None]
    return stats_by_period(counted, period_s, "counted_time_s", "vehicle_class")


def speed_summary(vehicles):
    """Statistiques descriptives des vitesses médianes par véhicule (si disponibles)."""
    speeds = [v["median_speed_kmh"] for v in vehicles if v.get("median_speed_kmh") is not None]
    if not speeds:
        return {"n_vehicles_with_speed": 0, "mean_kmh": None, "median_kmh": None, "max_kmh": None}
    return {"n_vehicles_with_speed": len(speeds), "mean_kmh": round(float(np.mean(speeds)), 1),
            "median_kmh": round(float(np.median(speeds)), 1), "max_kmh": round(max(speeds), 1)}


def summary_rows(analysis_id, vehicles, events, period_s=60, calibration_status=None):
    """Toutes les statistiques sous forme de lignes (dimension, clé, valeur).

    ``calibration_status`` (optionnel) : ajouté comme ligne
    (« vitesse », « calibration_status ») pour qualifier les vitesses."""
    rows = []
    counted = [v for v in vehicles if v.get("counted")]
    rows.append((analysis_id, "total", "véhicules_comptés", len(counted)))
    rows.append((analysis_id, "total", "véhicules_suivis", len(vehicles)))
    for k, n in sorted(count_by(counted, "vehicle_class").items()):
        rows.append((analysis_id, "comptage_par_catégorie", k, n))
    for k, n in sorted(count_by(counted, "direction").items()):
        rows.append((analysis_id, "comptage_par_sens", k, n))
    for k, n in sorted(stats_by_type(events).items()):
        rows.append((analysis_id, "événements_par_type", k, n))
    for k, n in sorted(stats_by_category([e for e in events if e.get("track_id") is not None]).items()):
        rows.append((analysis_id, "événements_par_catégorie", k, n))
    for start, groups in traffic_by_period(vehicles, period_s).items():
        for k, n in sorted(groups.items()):
            rows.append((analysis_id, f"trafic_par_période_{period_s}s",
                         f"{period_label(start, period_s)} {k}", n))
    for start, groups in stats_by_period(events, period_s).items():
        for k, n in sorted(groups.items()):
            rows.append((analysis_id, f"événements_par_période_{period_s}s",
                         f"{period_label(start, period_s)} {k}", n))
    if calibration_status is not None:
        rows.append((analysis_id, "vitesse", "calibration_status", calibration_status))
    for k, val in speed_summary(vehicles).items():
        rows.append((analysis_id, "vitesse", k, "" if val is None else val))
    return [dict(zip(STATS_CSV_COLUMNS, r)) for r in rows]


# ---------- export CSV ----------
def _write_csv(rows, path, columns, mapping=None):
    """utf-8-sig : accents correctement affichés à l'ouverture dans Excel."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            r = dict(r)
            if mapping:
                for dst, src in mapping.items():
                    r[dst] = r.get(src)
            writer.writerow({c: "" if r.get(c) is None else r.get(c) for c in columns})
    return path


def _with_calibration(rows, calibration_status):
    """Ajoute calibration_status à chaque ligne : une valeur unique (str) ou un
    dict {analysis_id: statut}. None : la valeur éventuelle de la ligne est gardée."""
    if calibration_status is None:
        return rows
    out = []
    for r in rows:
        r = dict(r)
        r["calibration_status"] = (calibration_status.get(r.get("analysis_id"))
                                   if isinstance(calibration_status, dict) else calibration_status)
        out.append(r)
    return out


def export_events_csv(events, path, calibration_status=None):
    return _write_csv(_with_calibration(events, calibration_status), path,
                      EVENT_CSV_COLUMNS, {"event_id": "id"})


def export_vehicles_csv(vehicles, path, calibration_status=None):
    return _write_csv(_with_calibration(vehicles, calibration_status), path, VEHICLE_CSV_COLUMNS)


def export_stats_csv(rows, path):
    return _write_csv(rows, path, STATS_CSV_COLUMNS)
