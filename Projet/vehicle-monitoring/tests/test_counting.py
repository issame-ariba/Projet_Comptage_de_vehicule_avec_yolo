import pytest

from src.congestion import CongestionEstimator
from src.tracking_count import VehicleTrackerCounter


def make_detection(cls_name, x1, y1, x2, y2, conf=0.9):
    return {
        "class": cls_name,
        "confidence": conf,
        "bbox": [x1, y1, x2, y2],
    }


def test_tracking_assigns_consistent_ids_across_frames():
    tracker = VehicleTrackerCounter(line_y=300, max_distance=50.0)

    frame1 = [make_detection("car", 100, 100, 140, 140)]
    frame2 = [make_detection("car", 105, 120, 145, 160)]

    res1 = tracker.update(frame1)
    res2 = tracker.update(frame2)

    assert len(res1) == 1
    assert len(res2) == 1
    assert res1[0]["id"] == res2[0]["id"]


def test_virtual_line_counting_no_duplicates_and_by_category():
    tracker = VehicleTrackerCounter(line_y=200, max_distance=60.0)

    # Frame 1: voiture au-dessus de la ligne (y_center = 180)
    tracker.update([make_detection("car", 100, 160, 140, 200)])
    # Frame 2: voiture franchit la ligne vers le bas (y_center = 210)
    tracker.update([make_detection("car", 100, 190, 140, 230)])
    # Frame 3: voiture oscille et repasse au-dessus (ne doit pas être recomptée)
    tracker.update([make_detection("car", 100, 170, 140, 210)])
    # Frame 4: voiture redescend encore (toujours pas de doublon)
    tracker.update([make_detection("car", 100, 195, 140, 235)])

    summary = tracker.get_summary()
    assert summary["total"] == 1
    assert summary["by_class"] == {"car": 1}
    assert summary["by_direction"]["down"] == 1
    assert summary["by_direction"]["up"] == 0


def test_counting_multiple_categories_and_directions():
    tracker = VehicleTrackerCounter(line_y=250, max_distance=60.0)

    # Frame 1: un camion descend (y=230), un bus monte (y=270)
    tracker.update([
        make_detection("truck", 50, 210, 90, 250),
        make_detection("bus", 200, 250, 240, 290),
    ])

    # Frame 2: camion franchit vers le bas (y=260), bus franchit vers le haut (y=240)
    tracked = tracker.update([
        make_detection("truck", 50, 240, 90, 280),
        make_detection("bus", 200, 220, 240, 260),
    ])

    assert len(tracked) == 2
    directions = {v["class"]: v["direction"] for v in tracked}
    assert directions["truck"] == "down"
    assert directions["bus"] == "up"

    summary = tracker.get_summary()
    assert summary["total"] == 2
    assert summary["by_class"] == {"truck": 1, "bus": 1}
    assert summary["by_direction"] == {"down": 1, "up": 1}


def test_congestion_estimator_levels():
    estimator = CongestionEstimator(low_threshold=3, high_threshold=7)

    assert estimator.estimate(0)["level"] == "fluide"
    assert estimator.estimate(3)["level"] == "fluide"
    assert estimator.estimate(5)["level"] == "modérée"
    assert estimator.estimate(7)["level"] == "modérée"
    assert estimator.estimate(10)["level"] == "dense"


def test_congestion_estimator_invalid_inputs():
    with pytest.raises(ValueError):
        CongestionEstimator(low_threshold=5, high_threshold=5)

    estimator = CongestionEstimator()
    with pytest.raises(ValueError):
        estimator.estimate(-1)
