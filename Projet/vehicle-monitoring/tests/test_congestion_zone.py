"""Zone de surveillance de la congestion (CongestionZone, ajout membre 4).

Tests unitaires + intégration sur la scène SYNTHÉTIQUE (tests/synthetic.py) :
véhicule 1 au point au sol x=155, véhicule 2 (images 30+) à x=240.
Aucune donnée réelle : ces tests vérifient la logique, pas des seuils réels.
"""
import pytest

from src.congestion import CongestionEstimator, CongestionMonitor, CongestionZone
from src.main import AnalysisError, AnalysisSession
from tests.synthetic import FakeDetector, make_video, scene_config

SQUARE = [[0, 0], [100, 0], [100, 100], [0, 100]]


def test_point_dedans_dehors_et_sur_le_bord():
    z = CongestionZone(SQUARE)
    assert z.contains((50, 50))
    assert not z.contains((150, 50)) and not z.contains((-1, 50))
    assert z.contains((100, 50)) and z.contains((0, 0))        # bord et sommet = dedans


def test_polygone_concave():
    # « U » : le creux (x 40..60, y 0..60) n'appartient pas à la zone
    u = CongestionZone([[0, 0], [40, 0], [40, 60], [60, 60], [60, 0], [100, 0],
                        [100, 100], [0, 100]])
    assert u.contains((20, 20)) and u.contains((80, 20)) and u.contains((50, 80))
    assert not u.contains((50, 30))


@pytest.mark.parametrize("bad", [[[0, 0], [10, 0]], [[0, 0], [10, 10], [20, 20]]])
def test_zone_invalide(bad):
    with pytest.raises(ValueError):
        CongestionZone(bad)


def test_selection_par_point_au_sol():
    z = CongestionZone(SQUARE)
    vehicles = [{"id": 1, "ground_point": [50, 90]}, {"id": 2, "ground_point": [50, 130]}]
    assert [v["id"] for v in z.select(vehicles)] == [1]


def test_api_du_membre_2_inchangee():
    """La zone ne change pas CongestionMonitor : elle filtre seulement les véhicules."""
    m = CongestionMonitor(CongestionEstimator(0, 1), slow_speed_kmh=10, min_duration_s=1)
    z = CongestionZone(SQUARE)
    vehicles = [{"ground_point": [10, 10]}, {"ground_point": [20, 20]}, {"ground_point": [500, 500]}]
    state = m.update(len(z.select(vehicles)), None, 0.0)
    assert state["vehicle_count"] == 2 and state["level"] == "dense"


def _run(tmp_path, **cong):
    # slow_speed_kmh élevé : la vitesse moyenne de la scène (7,2 et 18 km/h)
    # compte comme « lente », seule la densité décide ici.
    cfg = scene_config(tmp_path, congestion={"low_threshold": 0, "high_threshold": 1,
                                             "slow_speed_kmh": 50, "min_duration_s": 0.5,
                                             **cong})
    states = []
    session = AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=FakeDetector())
    session.run(on_frame=lambda f, s: states.append(s))
    return states


def test_integration_sans_zone_toute_l_image(tmp_path):
    states = _run(tmp_path)                                    # comportement d'origine
    assert states[40]["congestion"]["vehicle_count"] == 2
    assert states[40]["congestion_zone"] is False
    assert any(e["event_type"] == "congestion" for s in states for e in s["new_events"])


def test_integration_zone_moitie_gauche(tmp_path):
    states = _run(tmp_path, zone=[[0, 0], [200, 0], [200, 240], [0, 240]])
    assert states[40]["congestion"]["vehicle_count"] == 1      # seul le véhicule 1 (x=155)
    assert states[40]["congestion_zone"] is True
    assert not any(e["event_type"] == "congestion" for s in states for e in s["new_events"])


def test_zone_hors_image_refusee(tmp_path):
    cfg = scene_config(tmp_path, congestion={"zone": [[0, 0], [500, 0], [500, 100]]})
    with pytest.raises(AnalysisError, match="zone de congestion"):
        AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=FakeDetector()).run()


# ---------- m5 : validation des zones (audit de compatibilité) ----------
U_SHAPE = [[0, 0], [40, 0], [40, 60], [60, 60], [60, 0], [100, 0], [100, 100], [0, 100]]


@pytest.mark.parametrize("bad, message", [
    ([[0, 0], [100, 100], [100, 0], [0, 60]], "se croisent"),           # exemple de l'audit
    ([[0, 0], [100, 0], [0, 100], [100, 100]], "se croisent"),          # nœud papillon
    ([[0, 0], [50, 50], [100, 0], [100, 100], [50, 50], [0, 100]], "se croisent"),  # contact en un sommet
    ([[0, 0], [100, 0], [50, 0], [50, 80]], "revient sur lui-même"),    # pointe aplatie
    ([[0, 0], [100, 0], [100, 0], [0, 100]], "identiques"),
    ([[True, 0], [100, 0], [0, 100]], "booléen"),
    ([[0, 0], [100, False], [0, 100]], "booléen"),
    ([[0, 0], [100, 0], "x"], "point n°2"),
])
def test_zones_invalides_refusees_avec_message_clair(bad, message):
    with pytest.raises(ValueError, match=message):
        CongestionZone(bad)


@pytest.mark.parametrize("good", [
    SQUARE, U_SHAPE, [[0, 0], [100, 0], [50, 80]],
    [[0, 0], [50, 0], [100, 0], [100, 100], [0, 100]],      # sommet aligné (pas de retour en arrière)
    [[0.5, 0.5], [99.5, 0.5], [99.5, 99.5]],
])
def test_zones_valides_conservees(good):
    z = CongestionZone(good)
    assert len(z.points) == len(good)


def test_regle_du_bord_inchangee_apres_validation():
    z = CongestionZone(U_SHAPE)
    assert z.contains((40, 30)) and z.contains((0, 0)) and z.contains((50, 60))   # bords et sommet
    assert not z.contains((50, 30))                                               # creux du U


def test_configuration_refuse_les_memes_zones(tmp_path):
    import json
    from config import ConfigError, load_config
    for bad, message in [([[0, 0], [100, 100], [100, 0], [0, 60]], "se croisent"),
                         ([[True, 0], [100, 0], [0, 100]], "congestion.zone")]:
        p = tmp_path / "z.json"
        p.write_text(json.dumps({"congestion": {"zone": bad}}), encoding="utf-8")
        with pytest.raises(ConfigError, match=message):
            load_config(p)
    p.write_text(json.dumps({"congestion": {"zone": U_SHAPE}}), encoding="utf-8")
    assert load_config(p)["congestion"]["zone"] == U_SHAPE
