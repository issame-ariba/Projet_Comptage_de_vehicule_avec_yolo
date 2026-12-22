from src.tracking_count import VehicleTrackerCounter


def det(y, **extra):
    return {"class": "car", "confidence": 0.9, "bbox": [0, y - 10, 20, y + 10], **extra}


def test_sans_id_comptage_unique():
    t = VehicleTrackerCounter(line_y=100)
    for y in (70, 90, 110, 90):
        t.update([det(y)])
    assert t.total_count == 1


def test_id_bytetrack_vehicule_rapide():
    t = VehicleTrackerCounter(line_y=100)
    t.update([det(40, id=7)])
    vehicles = t.update([det(160, id=7)])  # saut de 120 px
    assert vehicles[0]["id"] == 7
    assert t.get_summary()["by_direction"] == {"down": 1, "up": 0}


def test_suivi_supprime_apres_absence():
    t = VehicleTrackerCounter(max_missed=2)
    t.update([det(50)])
    for _ in range(3):
        t.update([])
    assert t.tracks == {}
