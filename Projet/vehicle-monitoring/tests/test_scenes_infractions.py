"""Scènes RÉELLES ajoutées pour chercher de vraies infractions (24/12/2026).

Aucune ne contient d'infraction exploitable (voir RAPPORT_FINAL_PROJET.md) :
- infra_contresens_jiangsu_s238 : caméra fixe, témoin SANS contresens ;
- infra_feu_chantier_ottawa : feu rouge réel, voiture arrêtée, caméra mobile.
Ces tests vérifient les configurations (pas les vidéos, absentes de Git)."""
import math

from config import PROJECT_ROOT, load_config
from src.scenes import load_scenes

IDS = ("infra_contresens_jiangsu_s238", "infra_feu_chantier_ottawa")


def _scenes():
    return {s.id: s for s in load_scenes()}


def test_scenes_au_catalogue_avec_config_valide():
    cat = _scenes()
    for sid in IDS:
        assert sid in cat, sid
        cfg = load_config(PROJECT_ROOT / cat[sid].config)
        assert cfg["calibration"] is None                 # aucune km/h inventée
        assert "REELLE" in cfg["_commentaire"]


def test_jiangsu_sens_autorises_par_voie_et_feu_desactive():
    cfg = load_config(PROJECT_ROOT / "configs/infra_contresens_jiangsu_s238.json")
    assert cfg["traffic_light"]["mode"] == "off" and cfg["stop_line"] is None
    lanes = {lane["name"]: lane for lane in cfg["wrong_way"]["lanes"]}
    assert len(lanes) == 3
    # premier plan gauche : vers la caméra (dy > 0) ; droite : éloignement (dy < 0)
    assert lanes["premier_plan_gauche_vers_camera"]["allowed_direction"][1] > 0
    assert lanes["premier_plan_droite_eloignement"]["allowed_direction"][1] < 0
    for lane in lanes.values():
        dx, dy = lane["allowed_direction"]
        assert math.hypot(dx, dy) > 0 and len(lane["zone"]) >= 3


def test_ottawa_seuls_les_franchissements_vers_le_feu_sont_controles():
    """Les voitures de la voie opposée (vers la caméra, « down ») ont leur propre
    feu, non visible : elles ne doivent jamais être contrôlées par ce feu."""
    cfg = load_config(PROJECT_ROOT / "configs/infra_feu_chantier_ottawa.json")
    assert cfg["traffic_light"]["mode"] == "hsv"
    assert cfg["stop_line"]["crossing_direction"] == "up"
    assert cfg["violations"]["allowed_directions"] == ["up"]
    assert "zoom" in cfg["_commentaire"]          # limite documentée dans la config
