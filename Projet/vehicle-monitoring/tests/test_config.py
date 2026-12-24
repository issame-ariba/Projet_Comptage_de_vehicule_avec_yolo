"""Tests du chargement de la configuration (config.py)."""
import json

import pytest

from config import PROJECT_ROOT, ConfigError, load_config


def write(tmp_path, data):
    p = tmp_path / "c.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


def test_valeurs_par_defaut():
    cfg = load_config()
    assert cfg["traffic_light"]["mode"] == "off" and cfg["stop_line"] is None
    assert cfg["speed"]["calibration_status"] == "unverified"


def test_fichiers_du_depot_valides():
    team = load_config(PROJECT_ROOT / "config.json")          # config de l'équipe, inchangée
    assert team["line_y"] == 120 and team["calibration"]["width_m"] == 7.3
    demo = load_config(PROJECT_ROOT / "config.demo.json")
    assert demo["traffic_light"]["mode"] == "schedule"


def test_fusion_partielle(tmp_path):
    cfg = load_config(write(tmp_path, {"speed": {"limit_kmh": 30}}))
    assert cfg["speed"]["limit_kmh"] == 30 and cfg["speed"]["margin_kmh"] == 5.0


@pytest.mark.parametrize("bad", [
    {"line_y": -1},
    {"calibration": {"image_points": [[0, 0]], "width_m": 1, "length_m": 1}},
    {"traffic_light": {"mode": "hsv"}},                                  # ROI manquante
    {"traffic_light": {"mode": "hsv", "roi": [10, 10, 5, 20]}},
    {"traffic_light": {"mode": "laser"}},
    {"traffic_light": {"mode": "schedule", "cycle": [["bleu", 3]]}},
    {"stop_line": {"points": [[0, 0]]}},
    {"stop_line": {"points": [[0, 0], [0, 0]]}},
    {"congestion": {"low_threshold": 5, "high_threshold": 5}},
    {"speed": {"calibration_status": "peut-être"}},
])
def test_erreurs_de_configuration_explicites(tmp_path, bad):
    with pytest.raises(ConfigError):
        load_config(write(tmp_path, bad))


def test_fichier_absent_ou_json_invalide(tmp_path):
    with pytest.raises(ConfigError, match="introuvable"):
        load_config(tmp_path / "absent.json")
    p = tmp_path / "bad.json"
    p.write_text("{ pas du json", encoding="utf-8")
    with pytest.raises(ConfigError, match="JSON invalide"):
        load_config(p)


# ---------- ajouts après l'audit (AUDIT_FINAL.md) ----------
def test_nouvelles_cles_par_defaut_et_fichiers_existants_inchanges():
    """Les nouvelles clés sont optionnelles : sans elles, comportement d'origine
    (pas de filtre de sens, congestion sur toute l'image), km/h non validés masqués."""
    for cfg in (load_config(), load_config(PROJECT_ROOT / "config.json"),
                load_config(PROJECT_ROOT / "config.demo.json")):
        assert cfg["violations"]["allowed_directions"] is None
        assert cfg["congestion"]["zone"] is None
        assert cfg["speed"]["show_unverified_kmh"] is False


def test_nouvelles_cles_valides(tmp_path):
    cfg = load_config(write(tmp_path, {
        "violations": {"allowed_directions": ["down"]},
        "congestion": {"zone": [[0, 0], [100, 0], [100, 50], [0, 50]]},
        "speed": {"show_unverified_kmh": True}}))
    assert cfg["violations"]["allowed_directions"] == ["down"]
    assert cfg["violations"]["confirm_frames"] == 3              # fusion préservée
    assert len(cfg["congestion"]["zone"]) == 4 and cfg["congestion"]["low_threshold"] == 5


@pytest.mark.parametrize("bad, message", [
    ({"violations": {"allowed_directions": "down"}}, "allowed_directions"),     # pas une liste
    ({"violations": {"allowed_directions": []}}, "allowed_directions"),
    ({"violations": {"allowed_directions": ["left"]}}, "allowed_directions"),   # non produit par le suivi
    ({"violations": {"allowed_directions": ["down", "down"]}}, "allowed_directions"),
    ({"congestion": {"zone": [[0, 0], [10, 0]]}}, "congestion.zone"),
    ({"congestion": {"zone": [[0, 0], [10, 10], [20, 20]]}}, "aire nulle"),
    ({"congestion": {"zone": [[0, 0], [10, 0], "x"]}}, "congestion.zone"),
    ({"congestion": {"zone": [0.1, 0.2, 0.3]}}, "congestion.zone"),
    ({"speed": {"show_unverified_kmh": "oui"}}, "show_unverified_kmh"),
])
def test_nouvelles_cles_invalides(tmp_path, bad, message):
    with pytest.raises(ConfigError, match=message):
        load_config(write(tmp_path, bad))



@pytest.mark.parametrize("bad", [
    {"stop_line": {"points": [[True, 0], [100, 0]]}},
    {"calibration": {"image_points": [[0, 0], [1, 0], [1, 1], [0, False]], "width_m": 1, "length_m": 1}},
])
def test_booleens_refuses_comme_coordonnees(tmp_path, bad):
    with pytest.raises(ConfigError, match="point"):
        load_config(write(tmp_path, bad))
