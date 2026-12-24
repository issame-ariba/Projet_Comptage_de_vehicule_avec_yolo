"""Tests de la congestion prolongée (CongestionMonitor ajouté à congestion.py).

DONNÉES SYNTHÉTIQUES : nombres de véhicules et vitesses moyennes choisis.
"""
import pytest

from src.congestion import CongestionEstimator, CongestionMonitor


def make():
    return CongestionMonitor(CongestionEstimator(2, 4), slow_speed_kmh=10, min_duration_s=3)


def test_congestion_signalee_apres_la_duree_et_une_seule_fois():
    m = make()
    events = [m.update(6, 4.0, t)["event"] for t in range(0, 6)]
    assert events[:3] == [None, None, None]
    assert events[3]["duration_s"] == 3 and events[3]["speed_available"] is True
    assert events[4:] == [None, None]


def test_dense_mais_rapide_pas_de_congestion():
    m = make()
    assert all(m.update(6, 40.0, t)["event"] is None for t in range(10))


def test_episode_interrompu_puis_nouvel_episode():
    m = make()
    for t in range(4):
        m.update(6, 4.0, t)
    assert m.update(1, 4.0, 4)["level"] == "fluide"     # fin d'épisode
    events = [m.update(6, 4.0, t)["event"] for t in range(5, 9)]
    assert events[-1] is not None                       # nouvel épisode signalé


def test_sans_vitesse_seule_la_densite_compte():
    m = make()
    out = [m.update(6, None, t) for t in range(4)]
    assert out[3]["event"]["speed_available"] is False
    assert out[3]["congested"] is True


def test_duree_invalide():
    with pytest.raises(ValueError):
        CongestionMonitor(min_duration_s=0)
