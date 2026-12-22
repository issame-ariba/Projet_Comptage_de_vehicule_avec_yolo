import pytest

from src.speed import SpeedEstimator

# calibration simple : 10 pixels = 1 mètre
ZONE = [[0, 0], [100, 0], [100, 400], [0, 400]]


def test_vitesse_36_kmh():
    s = SpeedEstimator(ZONE, width_m=10, length_m=40)
    v = None
    for i in range(31):  # 10 m/s à 30 images/s
        v = s.update(1, (50, 10 + i * 100 / 30), i / 30)
    assert v == pytest.approx(36, rel=0.01)


def test_pas_de_vitesse_trop_tot_ni_hors_zone():
    s = SpeedEstimator(ZONE, width_m=10, length_m=40)
    assert s.update(1, (50, 10), 0.0) is None
    assert s.update(1, (50, 20), 0.1) is None
    assert s.update(2, (500, 10), 0.0) is None
