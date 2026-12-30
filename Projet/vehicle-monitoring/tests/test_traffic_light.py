"""Tests du module feu (membre 4).

DONNÉES SYNTHÉTIQUES : les images sont générées avec NumPy (rectangles de
couleur unie). Elles valident la logique, PAS la fiabilité sur vidéo réelle.
"""
import cv2
import numpy as np
import pytest

from src.traffic_light import (ManualTrafficLight, ScheduledTrafficLight, StateStabilizer,
                               TrafficLightClassifier, build_traffic_light)

ROI = (10, 10, 50, 90)
BGR = {"red": (0, 0, 255), "yellow": (0, 210, 255), "green": (0, 200, 0)}


def frame_with(color=None, size=(120, 160), bgr=None):
    """Image noire ; la ROI contient un disque allumé de la couleur demandée."""
    img = np.zeros((size[0], size[1], 3), np.uint8)
    if color or bgr:
        cv2.circle(img, (30, 50), 15, bgr or BGR[color], -1)
    return img


@pytest.mark.parametrize("color", ["red", "yellow", "green"])
def test_classification_brute_des_trois_couleurs(color):
    clf = TrafficLightClassifier(ROI)
    state, score = clf.classify_raw(frame_with(color))
    assert state == color
    assert score > 0.1


def test_rouge_des_deux_cotes_de_la_teinte():
    clf = TrafficLightClassifier(ROI)
    # H ≈ 2 (rouge orangé) et H ≈ 175 (rouge magenta)
    low = cv2.cvtColor(np.uint8([[[2, 255, 255]]]), cv2.COLOR_HSV2BGR)[0, 0].tolist()
    high = cv2.cvtColor(np.uint8([[[175, 255, 255]]]), cv2.COLOR_HSV2BGR)[0, 0].tolist()
    assert clf.classify_raw(frame_with(bgr=tuple(low)))[0] == "red"
    assert clf.classify_raw(frame_with(bgr=tuple(high)))[0] == "red"


def test_roi_eteinte_ou_grise_donne_inconnu():
    clf = TrafficLightClassifier(ROI)
    assert clf.classify_raw(frame_with())[0] == "unknown"
    assert clf.classify_raw(frame_with(bgr=(128, 128, 128)))[0] == "unknown"  # gris : non saturé


def test_deux_couleurs_comparables_donnent_inconnu():
    clf = TrafficLightClassifier(ROI)
    img = np.zeros((120, 160, 3), np.uint8)
    cv2.rectangle(img, (10, 10), (50, 30), BGR["red"], -1)
    cv2.rectangle(img, (10, 70), (50, 90), BGR["green"], -1)
    assert clf.classify_raw(img)[0] == "unknown"


def test_roi_hors_image_leve_une_erreur_claire():
    clf = TrafficLightClassifier((500, 500, 600, 600))
    with pytest.raises(ValueError, match="hors de l'image"):
        clf.classify_raw(frame_with("red"))
    with pytest.raises(ValueError):
        TrafficLightClassifier((50, 10, 10, 90))


def test_stabilisation_ignore_une_image_isolee():
    clf = TrafficLightClassifier(ROI, window=5, min_votes=3, hold_frames=10)
    states = []
    sequence = ["red"] * 6 + ["green"] + ["red"] * 3          # un vert parasite
    for i, color in enumerate(sequence):
        states.append(clf.update(frame_with(color), i, i / 10).state)
    assert states[0] == "unknown"           # pas encore assez de votes
    assert states[2] == "red"
    assert states[6] == "red"               # l'image verte isolée ne change rien
    assert set(states[2:]) == {"red"}


def test_changement_reel_apres_confirmation_et_duree_de_l_etat():
    stab = StateStabilizer(window=5, min_votes=3, hold_frames=10)
    for i in range(5):
        stab.update("green", i, i * 0.1)
    assert stab.state == "green"
    stab.update("red", 5, 0.5)
    stab.update("red", 6, 0.6)
    assert stab.state == "green"            # 2 votes rouges : pas encore
    stab.update("red", 7, 0.7)
    assert stab.state == "red"
    assert stab.since_timestamp == pytest.approx(0.7)


def test_maintien_puis_expiration_si_incertain():
    stab = StateStabilizer(window=3, min_votes=2, hold_frames=4)
    for i in range(3):
        stab.update("red", i, i)
    for i in range(3, 7):                   # 4 images incertaines : maintenu
        assert stab.update("unknown", i, i) == "red"
    assert stab.update("unknown", 7, 7) == "unknown"   # au-delà de hold_frames


def test_parametres_de_stabilisation_invalides():
    with pytest.raises(ValueError):
        StateStabilizer(window=3, min_votes=4)


def test_cycle_simule():
    light = ScheduledTrafficLight([["green", 5], ["yellow", 2], ["red", 3]])
    assert light.state_at(0)[0] == "green"
    assert light.state_at(5.5)[0] == "yellow"
    state, since = light.state_at(8.0)
    assert state == "red" and since == pytest.approx(7.0)
    assert light.state_at(10.5)[0] == "green"            # cycle suivant
    reading = light.update(None, 80, 8.0)
    assert reading.source == "simulé" and reading.state_duration_s == pytest.approx(1.0)


def test_feu_manuel_et_fabrique():
    light = ManualTrafficLight()
    assert light.update(None, 0, 0.0).state == "unknown"
    light.set_state("red")
    r = light.update(None, 1, 2.0)
    assert r.state == "red" and r.since_timestamp == 2.0 and r.source == "manuel"
    with pytest.raises(ValueError):
        light.set_state("bleu")
    assert build_traffic_light({"mode": "off"}) is None
    assert isinstance(build_traffic_light({"mode": "hsv", "roi": [0, 0, 10, 10]}), TrafficLightClassifier)
    assert isinstance(build_traffic_light({"mode": "schedule", "cycle": [["red", 1]]}), ScheduledTrafficLight)


def test_sequence_video_synthetique(tmp_path):
    """Vidéo SYNTHÉTIQUE écrite puis relue (compression mp4v incluse)."""
    path = tmp_path / "feu.mp4"
    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (160, 120))
    plan = ["green"] * 15 + ["yellow"] * 10 + ["red"] * 15
    for color in plan:
        w.write(frame_with(color))
    w.release()
    clf = TrafficLightClassifier(ROI)
    cap = cv2.VideoCapture(str(path))
    states, i = [], 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        states.append(clf.update(frame, i, i / 10).state)
        i += 1
    assert i == len(plan)
    assert states[10] == "green" and states[22] == "yellow" and states[-1] == "red"
