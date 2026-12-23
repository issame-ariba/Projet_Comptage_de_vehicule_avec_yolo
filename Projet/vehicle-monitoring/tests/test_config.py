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
