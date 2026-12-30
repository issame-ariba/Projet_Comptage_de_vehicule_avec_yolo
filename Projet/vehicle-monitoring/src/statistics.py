"""Historique, statistiques et export CSV (membre 4, F09/F11/F13).

ATTENTION : ce fichier porte le même nom que le module standard « statistics ».
Lancer le projet avec ``python -m src.main`` (jamais ``python src/main.py``),
sinon le dossier src/ passerait en tête du chemin d'import.

Les fonctions de calcul travaillent sur des listes de dicts (lignes SQLite ou
événements en mémoire) : elles sont testables sans base de données.
"""
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

# Colonnes documentées des exports CSV (voir README, section « Export CSV »).
EVENT_CSV_COLUMNS = ["analysis_id", "event_id", "event_type", "video_time_s", "frame_index",
                     "track_id", "vehicle_class", "speed_kmh", "speed_limit_kmh",
                     "light_state", "confidence", "snapshot_path", "review_status",
                     "details_json", "speed_nature", "calibration_status"]
# details_json : détails de l'événement en JSON (ex. contresens : sens observé,
# sens autorisé, voie, déplacement ; vitesse : fenêtre de lissage, valeurs brutes).
VEHICLE_CSV_COLUMNS = ["analysis_id", "track_id", "vehicle_class", "first_time_s",
                       "last_time_s", "direction", "counted", "counted_time_s",
                       "last_speed_kmh", "max_speed_kmh", "median_speed_kmh",
                       "n_speed_samples", "speed_nature", "calibration_status"]
# calibration_status (dernière colonne, ajoutée après l'audit) : "verified",
# "unverified" ou "absente". Les km/h ne sont issus d'une calibration vérifiée
# que pour "verified" ; sinon ce sont des estimations brutes NON validées.
# speed_nature (26/12/2026) dit en clair la nature des km/h de la ligne, pour qu'une
# estimation ne soit jamais lue comme une mesure (vide si la ligne n'a aucun km/h).
SPEED_NATURE = {"verified": "mesure (calibration verifiee)",
                "unverified": "estimation NON validee - pas une mesure"}
SPEED_NATURE_UNKNOWN = "estimation NON validee - statut de calibration inconnu"
_SPEED_FIELDS = ("speed_kmh", "last_speed_kmh", "max_speed_kmh", "median_speed_kmh")


def speed_nature(row):
    """Nature des km/h d'une ligne d'export (vide si la ligne n'a aucune vitesse)."""
    if all(row.get(k) in (None, "") for k in _SPEED_FIELDS):
        return ""
    return SPEED_NATURE.get(row.get("calibration_status"), SPEED_NATURE_UNKNOWN)
STATS_CSV_COLUMNS = ["analysis_id", "dimension", "key", "value"]


class VehicleAggregator:
    """Résumé par véhicule suivi, construit image par image.

    Les vitesses sont celles fournies par le membre 3 : on ne fait que les
    agréger (dernière, maximale, médiane des valeurs disponibles).

    Catégorie et sens (source de vérité commune avec le tracker du membre 2) :
    - véhicule COMPTÉ : catégorie et sens de l'image du franchissement de la
      ligne, c'est-à-dire exactement les valeurs que ``VehicleTrackerCounter``
      ajoute à ``by_class`` / ``by_direction``. Ils sont figés : un tremblement
      ou un changement de sens après le franchissement ne les modifie pas ;
    - véhicule NON compté : catégorie majoritaire et dernier sens observé
      (descriptif, n'entre dans aucun comptage).
    """

    def __init__(self):
        self._data = {}

    def update(self, vehicles, counted_ids_now=()):
        counted_now = set(counted_ids_now)
        for v in vehicles:
            d = self._data.setdefault(v["id"], {
                "track_id": v["id"], "classes": Counter(), "first_time_s": v["timestamp"],
                "last_time_s": v["timestamp"], "direction": None, "counted": False,
                "counted_time_s": None, "counted_class": None, "counted_direction": None,
                "speeds": []})
            d["classes"][v["class"]] += 1
            d["last_time_s"] = v["timestamp"]
            if v.get("direction"):
                d["direction"] = v["direction"]
            if v.get("speed_kmh") is not None:
                d["speeds"].append(float(v["speed_kmh"]))
            if v["id"] in counted_now and not d["counted"]:
                # valeurs du franchissement (celles comptées par le tracker), figées
                d["counted"], d["counted_time_s"] = True, v["timestamp"]
                d["counted_class"], d["counted_direction"] = v["class"], v.get("direction")

    def class_counts(self, track_id):
        """Nombre d'images par classe de best.pt pour cet ID (décision sur plusieurs images)."""
        d = self._data.get(track_id)
        return dict(d["classes"]) if d else {}

    def get(self, track_id):
        return self._row(self._data[track_id]) if track_id in self._data else None

    @staticmethod
    def _row(d):
        speeds = d["speeds"]
        if d["counted"]:      # source de vérité : le franchissement (comme le tracker)
            vehicle_class, direction = d["counted_class"], d["counted_direction"]
        else:                 # descriptif : catégorie majoritaire, dernier sens observé
            vehicle_class = d["classes"].most_common(1)[0][0] if d["classes"] else None
            direction = d["direction"]
        return {
            "track_id": d["track_id"],
            "vehicle_class": vehicle_class,
            "first_time_s": round(d["first_time_s"], 3),
            "last_time_s": round(d["last_time_s"], 3),
            "direction": direction, "counted": d["counted"],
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


# Compteurs d'alertes SÉPARÉS (un excès vérifié, une vitesse indicative et un
# contresens ne sont jamais additionnés sous une même rubrique).
ALERT_COUNT_KEYS = (("speeding", "excès_de_vitesse_calibration_vérifiée"),
                    ("speeding_indicative", "vitesses_indicatives_non_validées"),
                    ("wrong_way", "contresens_potentiels"),
                    ("red_light", "feux_rouges_potentiels"),
                    ("congestion", "congestions"))


def alert_counts(events):
    """Nombre d'événements par rubrique d'alerte (0 si aucun)."""
    by_type = stats_by_type(events)
    return {label: by_type.get(etype, 0) for etype, label in ALERT_COUNT_KEYS}


# Ordre d'affichage des types d'alerte (tableau de bord)
ALERT_TYPES_ORDER = ("red_light", "wrong_way", "speeding", "speeding_indicative", "congestion")


def alert_availability(config):
    """Pour chaque type d'alerte : None si la règle est active avec cette configuration de
    scène, sinon la raison (texte court). Sert à distinguer « 0 alerte » de « règle
    impossible sur cette scène » (30/12/2026). ``config`` : dict de la configuration
    enregistrée avec l'analyse (``config_json``) ; None = inconnue (ancienne analyse)."""
    if not isinstance(config, dict):
        return {k: None for k in ALERT_TYPES_ORDER}
    reasons = {}
    light = (config.get("traffic_light") or {}).get("mode", "off")
    if not config.get("stop_line"):
        reasons["red_light"] = "pas de ligne d'arrêt dans cette scène"
    elif light in (None, "off"):
        reasons["red_light"] = "aucun feu configuré"
    else:
        reasons["red_light"] = None
    ww = config.get("wrong_way") or {}
    reasons["wrong_way"] = None if ww.get("lanes") else "aucun sens de circulation configuré"
    speed = config.get("speed") or {}
    verified = speed.get("calibration_status") == "verified"
    if not config.get("calibration"):
        reasons["speeding"] = reasons["speeding_indicative"] = "scène non calibrée (pas de vitesse)"
    elif verified:
        reasons["speeding"] = None
        reasons["speeding_indicative"] = "calibration vérifiée : excès réels à la place"
    else:
        reasons["speeding"] = "calibration non vérifiée : vitesses indicatives seulement"
        reasons["speeding_indicative"] = (None if speed.get("unverified_alerts", "indicative") != "off"
                                          else "alertes indicatives désactivées")
    reasons["congestion"] = None if config.get("congestion") else "surveillance désactivée"
    return reasons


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
    for k, n in alert_counts(events).items():
        rows.append((analysis_id, "alertes", k, n))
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


def _with_details_json(events):
    out = []
    for e in events:
        if "details_json" not in e:
            e = {**e, "details_json": json.dumps(e.get("details") or {}, ensure_ascii=False)}
        out.append(e)
    return out


def _with_speed_nature(rows):
    return [{**r, "speed_nature": speed_nature(r)} for r in rows]


def export_events_csv(events, path, calibration_status=None):
    rows = _with_speed_nature(_with_calibration(_with_details_json(events), calibration_status))
    return _write_csv(rows, path, EVENT_CSV_COLUMNS, {"event_id": "id"})


def export_vehicles_csv(vehicles, path, calibration_status=None):
    rows = _with_speed_nature(_with_calibration(vehicles, calibration_status))
    return _write_csv(rows, path, VEHICLE_CSV_COLUMNS)


def export_stats_csv(rows, path):
    return _write_csv(rows, path, STATS_CSV_COLUMNS)


# ----------------------------------------------------------------- rapport PDF
EVENT_SHORT_FR = {"red_light": "Feu rouge", "speeding": "Excès de vitesse",
                  "speeding_indicative": "Vitesse indicative", "congestion": "Congestion",
                  "wrong_way": "Contresens"}


def _pdf_speed(value, speed_mode):
    if value is None:
        return "—"
    if speed_mode == "masked":
        return "masquée"
    return f"{value:.1f}" + ("" if speed_mode == "verified" else "*")


def export_report_pdf(path, analysis, vehicles, events, period_s=60, speed_mode="masked",
                      quality=None, natures=None, report_text=""):
    """Rapport PDF d'une analyse (matplotlib, sans dépendance supplémentaire) :
    page 1 = synthèse + graphiques ; pages suivantes = tableau des événements.
    Les km/h suivent le mode d'affichage (``*`` = estimation non validée)."""
    from matplotlib.backends.backend_pdf import PdfPages
    from matplotlib.figure import Figure

    natures = natures or {}
    counted = [v for v in vehicles if v.get("counted")]
    by_class = count_by(counted, "vehicle_class")
    by_type = stats_by_type(events)
    speed = speed_summary(vehicles)
    with PdfPages(path) as pdf:
        fig = Figure(figsize=(8.27, 11.69))            # A4 portrait
        fig.text(0.07, 0.955, "Rapport d'analyse — surveillance du trafic routier",
                 fontsize=15, weight="bold")
        fig.text(0.07, 0.935, "Alertes POTENTIELLES à vérifier par un humain ; ce rapport n'est pas "
                 "un constat officiel.", fontsize=8, color="#9a3412")
        lines = (report_text or "").splitlines()
        if speed["n_vehicles_with_speed"] and speed_mode != "masked":
            lines.append(f"Vitesses (médiane par véhicule, {speed['n_vehicles_with_speed']} véhicules) : "
                         f"moyenne {_pdf_speed(speed['mean_kmh'], speed_mode)} km/h, max "
                         f"{_pdf_speed(speed['max_kmh'], speed_mode)} km/h"
                         + ("  (* = estimation, calibration non vérifiée)" if speed_mode != "verified" else ""))
        import textwrap
        wrapped = [w for line in lines for w in (textwrap.wrap(line, 105) or [""])]
        fig.text(0.07, 0.915, "\n".join(wrapped[:22]), fontsize=7.5, va="top", family="monospace")
        ax1 = fig.add_axes([0.09, 0.36, 0.38, 0.22])
        ax1.bar(list(by_class), list(by_class.values()), color="#0e7490")
        ax1.set_title("Véhicules comptés par catégorie", fontsize=9)
        ax2 = fig.add_axes([0.58, 0.36, 0.36, 0.22])
        ax2.barh([EVENT_SHORT_FR.get(k, k) for k in by_type], list(by_type.values()), color="#b45309")
        ax2.set_title("Alertes potentielles par type", fontsize=9)
        ax3 = fig.add_axes([0.09, 0.07, 0.85, 0.22])
        traffic = traffic_by_period(vehicles, period_s)
        if traffic:
            starts = list(traffic)
            classes = sorted({c for g in traffic.values() for c in g})
            bottom = [0] * len(starts)
            x = [period_label(s, period_s) for s in starts]
            for cls in classes:
                vals = [traffic[s].get(cls, 0) for s in starts]
                ax3.bar(x, vals, bottom=bottom, label=cls)
                bottom = [b + v for b, v in zip(bottom, vals)]
            ax3.legend(fontsize=7)
            ax3.tick_params(axis="x", labelrotation=30, labelsize=7)
        ax3.set_title(f"Trafic par période de {period_s} s (véhicules suivis)", fontsize=9)
        for ax in (ax1, ax2, ax3):
            ax.tick_params(labelsize=7)
            ax.grid(axis="y", alpha=0.3)
        pdf.savefig(fig)
        rows = [(str(e["id"]), f"{(e.get('video_time_s') or 0):.2f}",
                 EVENT_SHORT_FR.get(e["event_type"], e["event_type"]),
                 "—" if e.get("track_id") is None else str(e["track_id"]), e.get("vehicle_class") or "—",
                 "—" if e["event_type"] == "wrong_way" else _pdf_speed(e.get("speed_kmh"), speed_mode),
                 natures.get(e["id"], ""), e.get("review_status") or "") for e in events]
        header = ("N°", "Temps (s)", "Type", "ID", "Catégorie", "km/h", "Nature", "Revue")
        per_page = 38
        for start in range(0, len(rows), per_page) if rows else []:
            fig = Figure(figsize=(8.27, 11.69))
            fig.text(0.07, 0.955, f"Événements (analyse n°{analysis['id']}) — "
                     f"{start + 1} à {min(start + per_page, len(rows))} sur {len(rows)}",
                     fontsize=12, weight="bold")
            ax = fig.add_axes([0.05, 0.05, 0.9, 0.87])
            ax.axis("off")
            table = ax.table(cellText=rows[start:start + per_page], colLabels=header, loc="upper center",
                             colWidths=[0.07, 0.1, 0.18, 0.07, 0.12, 0.1, 0.22, 0.12])
            table.auto_set_font_size(False)
            table.set_fontsize(7.5)
            table.scale(1, 1.35)
            pdf.savefig(fig)
    return path
