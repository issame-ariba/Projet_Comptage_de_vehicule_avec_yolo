"""Cohérence des comptages : tracker (membre 2) = statistiques / base / CSV (I1).

Scénario P2 de l'audit de compatibilité, données SYNTHÉTIQUES :
- véhicule 1 : franchit la ligne vers le bas (classe « car » à cet instant),
  puis s'arrête et tremble ; son dernier mouvement est vers le haut ;
- véhicule 2 : franchit la ligne en « truck », puis est détecté « car » sur la
  plupart des images suivantes (classe majoritaire « car »).
Le tracker compte {car: 1, truck: 1} et {down: 2, up: 0}. Avant la
correction, l'agrégateur donnait {car: 2} et {down: 1, up: 1}.
"""
import csv
import json

from src import statistics as stats
from src.database import Database
from src.main import AnalysisSession, to_common_format
from src.tracking_count import VehicleTrackerCounter
from tests.synthetic import FakeDetector, make_video, scene_config

LINE_Y = 120
JITTER = [125, 124]      # centre immobile qui tremble après le franchissement


def p2_boxes(i):
    """Détections de l'image i (centre y -> boîte de 20 px de haut)."""
    out = []
    cy1 = 100 + 2 * i if i <= 12 else JITTER[i % 2]
    out.append({"id": 1, "class": "truck" if i == 0 else "car", "confidence": 0.9,
                "bbox": [40, cy1 - 10, 60, cy1 + 10]})
    cy2 = 80 + 3 * i if i <= 15 else JITTER[i % 2]
    out.append({"id": 2, "class": "truck" if i <= 14 else "car", "confidence": 0.8,
                "bbox": [200, cy2 - 10, 220, cy2 + 10]})
    return out


class P2Detector(FakeDetector):
    def track_frame(self, frame, confidence=None):
        self.i += 1
        return p2_boxes(self.i)


def _expected_tracker_counts(n=60):
    tr = VehicleTrackerCounter(line_y=LINE_Y)
    for i in range(n):
        tr.update(p2_boxes(i))
    return tr.get_summary()


def test_scenario_p2_unitaire_agregateur_egal_tracker():
    tr, agg = VehicleTrackerCounter(line_y=LINE_Y), stats.VehicleAggregator()
    for i in range(60):
        already = set(tr.counted_ids)
        vs = tr.update(p2_boxes(i))
        agg.update([to_common_format(v, None, i / 10, i) for v in vs], tr.counted_ids - already)
    summary = tr.get_summary()
    assert summary["by_class"] == {"car": 1, "truck": 1}
    assert summary["by_direction"] == {"down": 2, "up": 0}
    counted = [r for r in agg.rows() if r["counted"]]
    assert stats.count_by(counted, "vehicle_class") == summary["by_class"]
    assert stats.count_by(counted, "direction") == {"down": 2}
    rows = {r["track_id"]: r for r in agg.rows()}
    assert rows[1]["direction"] == "down"          # tremblement final vers le haut ignoré
    assert rows[2]["vehicle_class"] == "truck"     # classe au franchissement, pas la majorité


def test_franchissement_fige_meme_si_le_sens_change_ensuite():
    agg = stats.VehicleAggregator()
    seq = [("down", set()), ("down", {7}), ("up", set()), ("up", set())]
    for i, (direction, counted) in enumerate(seq):
        agg.update([{"id": 7, "class": "bus", "timestamp": i, "direction": direction,
                     "speed_kmh": None}], counted)
    row = agg.get(7)
    assert row["direction"] == "down" and row["counted_time_s"] == 1


def test_vehicule_non_compte_reste_descriptif():
    agg = stats.VehicleAggregator()
    for i, cls in enumerate(["car", "truck", "truck"]):
        agg.update([{"id": 3, "class": cls, "timestamp": i, "direction": "up" if i else None,
                     "speed_kmh": None}])
    row = agg.get(3)
    assert not row["counted"] and row["vehicle_class"] == "truck" and row["direction"] == "up"


def test_scenario_p2_chaine_complete_base_csv_statistiques(tmp_path):
    """Tableau de bord (résumé du tracker) = analyses.by_*_json = table vehicles
    = vehicules.csv = statistiques.csv, sur le scénario P2."""
    cfg = scene_config(tmp_path, line_y=LINE_Y)
    states = []
    result = AnalysisSession(make_video(tmp_path / "p2.mp4"), cfg, detector=P2Detector()).run(
        on_frame=lambda f, s: states.append(s))
    expected = _expected_tracker_counts()
    assert {k: result[k] for k in ("by_class", "by_direction")} == \
        {k: expected[k] for k in ("by_class", "by_direction")}
    # tableau de bord : état transmis à l'interface (dernier état)
    assert states[-1]["by_class"] == expected["by_class"]
    assert states[-1]["by_direction"] == expected["by_direction"]
    with Database(cfg["output"]["db_path"]) as db:
        analysis = db.get_analysis(result["analysis_id"])
        vehicles = db.list_vehicles(result["analysis_id"])
    assert json.loads(analysis["by_class_json"]) == expected["by_class"]
    assert json.loads(analysis["by_direction_json"]) == expected["by_direction"]
    counted = [v for v in vehicles if v["counted"]]
    assert stats.count_by(counted, "vehicle_class") == expected["by_class"]
    assert stats.count_by(counted, "direction") == {"down": 2}
    # exports CSV
    p = stats.export_vehicles_csv([{**v, "analysis_id": 1} for v in vehicles], tmp_path / "v.csv")
    with open(p, encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r["counted"] == "1"]
    assert sorted((r["vehicle_class"], r["direction"]) for r in rows) == [("car", "down"), ("truck", "down")]
    srows = stats.summary_rows(1, vehicles, [], 10)
    keyed = {(r["dimension"], r["key"]): r["value"] for r in srows}
    assert keyed[("comptage_par_catégorie", "car")] == 1 and keyed[("comptage_par_catégorie", "truck")] == 1
    assert keyed[("comptage_par_sens", "down")] == 2 and ("comptage_par_sens", "up") not in keyed
    assert keyed[("total", "véhicules_comptés")] == result["total"] == 2
