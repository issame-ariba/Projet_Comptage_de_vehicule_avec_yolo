"""Affichage final des vitesses (membre 4) : états, rafraîchissement, étiquette
au-dessus du véhicule, calques de l'aperçu et diagnostic des doubles détections."""
import numpy as np

from src.main import (ALL_LAYERS, DuplicateMonitor, SpeedDisplay, annotate, speed_label,
                      text_scale)
from src.tracking_count import VehicleTrackerCounter

QUAD = [[50, 50], [250, 50], [250, 200], [50, 200]]


def test_speed_display_etats_sans_valeur_inventee():
    d = SpeedDisplay(QUAD)
    assert d.update(1, None, (100, 100), 0.0) == ("calcul", None)        # dans la zone
    assert d.update(2, None, (10, 10), 0.0) == ("hors_zone", None)       # hors quadrilatère
    assert d.update(3, 400.0, (100, 100), 0.0) == ("instable", None)     # non plausible
    assert d.update(4, 87.4, (100, 100), 0.0) == ("mesure", 87.4)


def test_speed_display_rafraichit_au_plus_toutes_les_demi_secondes():
    d = SpeedDisplay(QUAD, refresh_s=0.5)
    assert d.update(1, 80.0, (100, 100), 1.0)[1] == 80.0
    assert d.update(1, 95.0, (100, 100), 1.2)[1] == 80.0     # valeur tenue (lisible)
    assert d.update(1, 96.0, (100, 100), 1.5)[1] == 96.0     # rafraîchie après 0,5 s
    d.update(1, None, (100, 100), 1.6)                       # perte de mesure : oubli
    assert d.update(1, 70.0, (100, 100), 1.7)[1] == 70.0
    d.forget([])
    assert d._shown == {}


def test_speed_display_sans_quadrilatere():
    assert SpeedDisplay(None).update(1, None, (0, 0), 0.0) == ("calcul", None)


def test_derniere_mesure_conservee_a_la_sortie_de_zone():
    d = SpeedDisplay(QUAD)
    assert d.update(1, 98.0, (100, 100), 1.0) == ("mesure", 98.0)
    # sorti de la zone après une mesure : dernière valeur lissée, marquée
    assert d.update(1, None, (100, 260), 1.1) == ("derniere", 98.0)
    assert d.update(1, None, (100, 300), 2.5) == ("derniere", 98.0)
    # jamais mesuré : toujours « hors zone », aucune valeur inventée
    assert d.update(2, None, (100, 260), 1.1) == ("hors_zone", None)
    # perte de mesure DANS la zone : on oublie la valeur précédente
    d.update(3, 80.0, (100, 100), 1.0)
    assert d.update(3, None, (100, 100), 1.1) == ("calcul", None)
    assert d.update(3, None, (100, 260), 1.2) == ("hors_zone", None)
    d.forget([1])
    assert set(d._last) == {1}
    d.forget([])
    assert d._last == {} and d._shown == {}


def test_etiquette_derniere_mesure():
    v = {"speed_kmh": None, "speed_smoothed_kmh": None, "speed_display": ("derniere", 98.0)}
    assert speed_label(v, True, True, True) == ("98 km/h (derniere mesure)", "normale")
    assert speed_label(v, True, True, False)[0] == "~98 km/h est. (derniere mesure)"
    assert speed_label(v, True, False, False) == ("vitesse masquee", "n/d")


def test_etiquette_etats_et_mode_masque():
    base = {"speed_kmh": 90.0, "speed_smoothed_kmh": 90.0}
    assert speed_label({**base, "speed_display": ("calcul", None)}, True, True, False) == (
        "calcul en cours...", "n/d")
    assert speed_label({**base, "speed_display": ("instable", None)}, True, True, False) == (
        "mesure instable", "n/d")
    # la valeur affichée est celle tenue par SpeedDisplay
    assert speed_label({**base, "speed_display": ("mesure", 88.0)}, True, True, True) == (
        "88 km/h", "normale")
    assert speed_label({**base, "speed_display": ("mesure", 88.0)}, True, False, False) == (
        "vitesse masquee", "n/d")


def test_taille_du_texte_suit_la_resolution():
    assert text_scale(240)[0] == 0.5 and text_scale(1080)[0] > text_scale(720)[0]
    assert text_scale(4000)[0] == 1.4


def test_zone_de_mesure_de_vitesse_dessinee():
    plain = _draw([])
    zone = _draw([], speed_zone=QUAD)
    def on_edge(img):                      # bord droit du quadrilatère (pointillés)
        col = img[60:200, 249:252].reshape(-1, 3)
        return any(tuple(px) == (230, 210, 40) for px in col)
    assert on_edge(zone) and not on_edge(plain)
    assert not on_edge(_draw([], speed_zone=QUAD, layers={"zones": False}))


def _veh(tid, box, kmh=None):
    return {"id": tid, "class": "car", "bbox": box, "speed_kmh": kmh, "speed_smoothed_kmh": kmh,
            "ground_point": [(box[0] + box[2]) / 2, box[3]], "direction": "down"}


def _draw(vehicles, **kw):
    frame = np.zeros((480, 640, 3), np.uint8)
    return annotate(frame, vehicles, VehicleTrackerCounter(line_y=470), None, None, None,
                    {"level": "fluide"}, set(), False, 0, 0.0, show_kmh=True,
                    speed_enabled=True, **kw)


def test_etiquette_au_dessus_meme_en_bas_de_l_image():
    # véhicule collé au bas de l'image (cas du parking) : l'étiquette reste visible au-dessus
    out = _draw([_veh(1, [200, 380, 330, 479], 30.0)])
    assert out[300:378, 200:330].any()


def test_calques_de_l_apercu():
    v = [_veh(1, [200, 200, 300, 300], 30.0)]
    full = _draw(v)
    no_box = _draw(v, layers={**ALL_LAYERS, "boxes": False})
    nothing = _draw(v, layers={"boxes": False, "labels": False, "zones": False})
    assert tuple(full[250, 200]) == (0, 220, 0) and tuple(no_box[250, 200]) != (0, 220, 0)
    assert full[150:198, 200:300].any() and not nothing[150:198, 200:300].any()


def test_diagnostic_doubles_detections_sans_modifier_les_comptages():
    m = DuplicateMonitor(iou=0.6, min_frames=3)
    a, b, c = _veh(1, [0, 0, 100, 100]), _veh(2, [2, 2, 100, 100]), _veh(3, [300, 300, 350, 350])
    for f in range(3):
        m.update([a, b, c], f)
    rep = m.report(counted_ids={1, 2})
    assert [p["ids"] for p in rep["duplicate_pairs"]] == [[1, 2]]
    assert rep["possible_double_counts"] == 1
    m2 = DuplicateMonitor(min_frames=3)
    m2.update([a, b], 0)                        # une seule image : pas signalé
    assert m2.report()["duplicate_pairs"] == []
