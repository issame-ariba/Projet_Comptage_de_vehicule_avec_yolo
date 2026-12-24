"""Tests du complément « comparaison avec la limite » (src/speed_estimation.py).

DONNÉES SYNTHÉTIQUES : suites de vitesses écrites à la main.
"""
import pytest

from src.speed import SpeedEstimator as OriginalEstimator
from src.speed_estimation import SpeedEstimator, SpeedLimitChecker


def test_reexporte_l_estimateur_du_membre_3_sans_le_modifier():
    assert SpeedEstimator is OriginalEstimator


def test_alerte_apres_confirmation_sur_plusieurs_mesures():
    c = SpeedLimitChecker(limit_kmh=50, margin_kmh=5, min_consecutive=3)
    assert c.update(1, 60, 0.0) is None
    assert c.update(1, 62, 0.1) is None
    alert = c.update(1, 64, 0.2)
    assert alert["track_id"] == 1 and alert["speed_kmh"] == 62.0 and alert["max_speed_kmh"] == 64.0
    assert alert["limit_kmh"] == 50 and alert["timestamp"] == 0.2


def test_marge_respectee():
    c = SpeedLimitChecker(50, margin_kmh=5, min_consecutive=1)
    assert c.update(1, 55.0, 0) is None          # = limite + marge : pas d'alerte
    assert c.update(1, 55.1, 0.1) is not None


def test_une_seule_alerte_par_vehicule():
    c = SpeedLimitChecker(30, min_consecutive=1)
    assert c.update(7, 40, 0) is not None
    assert c.update(7, 45, 0.1) is None


def test_vitesse_indisponible_remet_la_confirmation_a_zero():
    c = SpeedLimitChecker(30, min_consecutive=2)
    assert c.update(1, 40, 0) is None
    assert c.update(1, None, 0.1) is None        # mesure indisponible
    assert c.update(1, 40, 0.2) is None          # on recommence à 1
    assert c.update(1, 41, 0.3) is not None


def test_pic_isole_ne_declenche_pas():
    c = SpeedLimitChecker(30, min_consecutive=3)
    for t, v in enumerate([20, 80, 20, 25, 90, 22]):
        assert c.update(1, v, t) is None


def test_parametres_invalides():
    with pytest.raises(ValueError):
        SpeedLimitChecker(0)
    with pytest.raises(ValueError):
        SpeedLimitChecker(50, margin_kmh=-1)
    with pytest.raises(ValueError):
        SpeedLimitChecker(50, min_consecutive=0)


def test_chaine_estimateur_puis_comparaison():
    """Vitesse calculée par l'estimateur du membre 3 (10 px = 1 m), puis comparée."""
    est = SpeedEstimator([[0, 0], [100, 0], [100, 400], [0, 400]], width_m=10, length_m=40)
    c = SpeedLimitChecker(30, margin_kmh=0, min_consecutive=3)
    alerts = []
    for i in range(31):                           # 10 m/s = 36 km/h à 30 img/s
        kmh = est.update(1, (50, 10 + i * 100 / 30), i / 30)
        a = c.update(1, kmh, i / 30)
        if a:
            alerts.append(a)
    assert len(alerts) == 1 and alerts[0]["speed_kmh"] == pytest.approx(36, rel=0.01)
