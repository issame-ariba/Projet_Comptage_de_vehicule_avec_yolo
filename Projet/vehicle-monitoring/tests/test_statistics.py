"""Tests des statistiques et de l'export CSV (statistics.py).

DONNÉES SYNTHÉTIQUES : véhicules et événements construits pour le test.
"""
import csv

import pytest

from src import statistics as stats

EVENTS = [
    {"id": 1, "analysis_id": 1, "event_type": "red_light", "vehicle_class": "car", "track_id": 3,
     "video_time_s": 12.4, "frame_index": 124, "speed_kmh": 48.5, "light_state": "red",
     "review_status": "à vérifier", "snapshot_path": "results/c.jpg"},
    {"id": 2, "analysis_id": 1, "event_type": "speeding", "vehicle_class": "truck", "track_id": 5,
     "video_time_s": 75.0, "frame_index": 750, "speed_kmh": 71.0, "speed_limit_kmh": 50.0,
     "review_status": "confirmé"},
    {"id": 3, "analysis_id": 1, "event_type": "speeding", "vehicle_class": "car", "track_id": 8,
     "video_time_s": 80.0, "frame_index": 800, "speed_kmh": 66.0, "speed_limit_kmh": 50.0,
     "review_status": "à vérifier"},
]


def test_agregation_par_vehicule():
    agg = stats.VehicleAggregator()
    frames = [
        [{"id": 1, "class": "car", "timestamp": 0.0, "direction": None, "speed_kmh": None}],
        [{"id": 1, "class": "truck", "timestamp": 0.1, "direction": "down", "speed_kmh": 30.0}],
        [{"id": 1, "class": "car", "timestamp": 0.2, "direction": "down", "speed_kmh": 40.0}],
        [{"id": 1, "class": "car", "timestamp": 0.3, "direction": "down", "speed_kmh": 35.0}],
    ]
    for i, vs in enumerate(frames):
        agg.update(vs, counted_ids_now={1} if i == 2 else set())
    (row,) = agg.rows()
    assert row["vehicle_class"] == "car"            # catégorie majoritaire
    assert row["first_time_s"] == 0.0 and row["last_time_s"] == 0.3
    assert row["counted"] and row["counted_time_s"] == 0.2
    assert (row["last_speed_kmh"], row["max_speed_kmh"], row["median_speed_kmh"]) == (35.0, 40.0, 35.0)
    assert row["n_speed_samples"] == 3


def test_vitesses_indisponibles():
    agg = stats.VehicleAggregator()
    agg.update([{"id": 2, "class": "bus", "timestamp": 1.0, "direction": "up", "speed_kmh": None}])
    row = agg.get(2)
    assert row["max_speed_kmh"] is None and row["n_speed_samples"] == 0
    assert stats.speed_summary([row])["mean_kmh"] is None


def test_statistiques_par_categorie_type_et_periode():
    assert stats.stats_by_category(EVENTS) == {"car": 2, "truck": 1}
    assert stats.stats_by_type(EVENTS) == {"red_light": 1, "speeding": 2}
    assert stats.stats_by_period(EVENTS, 60) == {0: {"red_light": 1}, 60: {"speeding": 2}}
    assert stats.period_label(60, 60) == "01:00-02:00"
    with pytest.raises(ValueError):
        stats.stats_by_period(EVENTS, 0)


def test_trafic_par_periode():
    vehicles = [{"counted": True, "counted_time_s": 10, "vehicle_class": "car"},
                {"counted": True, "counted_time_s": 70, "vehicle_class": "car"},
                {"counted": True, "counted_time_s": 75, "vehicle_class": "bus"},
                {"counted": False, "counted_time_s": None, "vehicle_class": "car"}]
    assert stats.traffic_by_period(vehicles, 60) == {0: {"car": 1}, 60: {"car": 1, "bus": 1}}


def test_export_csv_evenements_colonnes_documentees(tmp_path):
    path = stats.export_events_csv(EVENTS, tmp_path / "out" / "evenements.csv")
    with open(path, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    assert reader.fieldnames == stats.EVENT_CSV_COLUMNS
    assert len(rows) == 3
    assert rows[0]["event_id"] == "1" and rows[0]["review_status"] == "à vérifier"
    assert rows[1]["light_state"] == ""             # valeur absente -> vide


def test_export_csv_vehicules_et_statistiques(tmp_path):
    vehicles = [{"analysis_id": 1, "track_id": 1, "vehicle_class": "car", "first_time_s": 0,
                 "last_time_s": 3, "direction": "down", "counted": 1, "counted_time_s": 1.5,
                 "last_speed_kmh": 30, "max_speed_kmh": 35, "median_speed_kmh": 31,
                 "n_speed_samples": 12}]
    p = stats.export_vehicles_csv(vehicles, tmp_path / "v.csv")
    with open(p, encoding="utf-8-sig") as f:
        assert next(csv.reader(f)) == stats.VEHICLE_CSV_COLUMNS
    rows = stats.summary_rows(1, vehicles, EVENTS, 60)
    keys = {(r["dimension"], r["key"]): r["value"] for r in rows}
    assert keys[("total", "véhicules_comptés")] == 1
    assert keys[("comptage_par_catégorie", "car")] == 1
    assert keys[("événements_par_type", "speeding")] == 2
    p = stats.export_stats_csv(rows, tmp_path / "s.csv")
    with open(p, encoding="utf-8-sig") as f:
        assert next(csv.reader(f)) == stats.STATS_CSV_COLUMNS


# ---------- ajout après l'audit : statut de calibration dans les exports ----------
def test_exports_indiquent_le_statut_de_calibration(tmp_path):
    """Les km/h bruts sont conservés ; calibration_status permet de les qualifier."""
    events = [{**e, "analysis_id": e.get("analysis_id", 1)} for e in EVENTS]
    p = stats.export_events_csv(events, tmp_path / "e.csv", calibration_status={1: "unverified"})
    with open(p, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert stats.EVENT_CSV_COLUMNS[-1] == "calibration_status"
    assert {r["calibration_status"] for r in rows} == {"unverified"}
    assert [r["speed_kmh"] for r in rows] == ["" if e.get("speed_kmh") is None else str(e["speed_kmh"])
                                               for e in events]          # valeurs brutes intactes
    vehicles = [{"analysis_id": 1, "track_id": 1, "median_speed_kmh": 31}]
    p = stats.export_vehicles_csv(vehicles, tmp_path / "v.csv", calibration_status="verified")
    with open(p, encoding="utf-8-sig") as f:
        row = next(csv.DictReader(f))
    assert row["calibration_status"] == "verified" and row["median_speed_kmh"] == "31"
    rows = stats.summary_rows(1, vehicles, [], 60, calibration_status="unverified")
    assert {(r["dimension"], r["key"]): r["value"] for r in rows}[("vitesse", "calibration_status")] == "unverified"
    # sans statut fourni : colonne vide, pas de valeur inventée
    p = stats.export_vehicles_csv(vehicles, tmp_path / "v2.csv")
    with open(p, encoding="utf-8-sig") as f:
        assert next(csv.DictReader(f))["calibration_status"] == ""


# ---------- 26/12/2026 : une estimation non validée n'est jamais présentée comme une mesure ----------
def test_exports_disent_si_la_vitesse_est_une_mesure_ou_une_estimation(tmp_path):
    assert stats.EVENT_CSV_COLUMNS[-2:] == ["speed_nature", "calibration_status"]
    assert stats.VEHICLE_CSV_COLUMNS[-2:] == ["speed_nature", "calibration_status"]
    events = [{"analysis_id": 1, "id": 1, "event_type": "speeding", "speed_kmh": 72.0},
              {"analysis_id": 2, "id": 2, "event_type": "speeding", "speed_kmh": 65.0},
              {"analysis_id": 1, "id": 3, "event_type": "wrong_way", "speed_kmh": None}]
    p = stats.export_events_csv(events, tmp_path / "e.csv",
                                calibration_status={1: "unverified", 2: "verified"})
    with open(p, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert rows[0]["speed_nature"] == "estimation NON validee - pas une mesure"
    assert rows[1]["speed_nature"] == "mesure (calibration verifiee)"
    assert rows[2]["speed_nature"] == ""                     # pas de km/h : rien à qualifier
    assert rows[0]["speed_kmh"] == "72.0"                    # valeur brute conservée
    vehicles = [{"analysis_id": 1, "track_id": 4, "median_speed_kmh": 40}]
    p = stats.export_vehicles_csv(vehicles, tmp_path / "v.csv")   # statut inconnu
    with open(p, encoding="utf-8-sig") as f:
        row = next(csv.DictReader(f))
    assert row["speed_nature"].startswith("estimation NON validee")
