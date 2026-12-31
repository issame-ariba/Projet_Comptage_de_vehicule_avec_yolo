"""Tests de comportement du modèle (TP10), avec le VRAI models/best.pt sur CPU.

On ne mesure pas la précision (voir docs/model_card.md) mais ce que le modèle DOIT faire :
  - invariance  : retourner l'image ou changer un peu la lumière ne change pas les véhicules vus ;
  - direction   : masquer un véhicule le fait disparaître ;
  - minimum     : une image vide ne contient aucun véhicule ; deux passages donnent le même résultat.

Images : dataset/test (20 premières images annotées, Roboflow CC BY 4.0), 293 véhicules vus.
Mesuré le 31/12/2026 : retournement 0,91 retrouvés / 0,98 même classe ; lumière ×0,85 et ×1,15
0,98–0,99 / 1,00 ; masquage 18/20. Seuils : 0,85, 0,90 et 80 %. Inférence seule sur CPU.
"""
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "models" / "best.pt"
IMAGES = sorted((ROOT / "dataset" / "test" / "images").glob("*.jpg"))[:20]
CONF = 0.25

pytest.importorskip("ultralytics")
cv2 = pytest.importorskip("cv2")
pytestmark = pytest.mark.skipif(not MODEL.exists() or len(IMAGES) < 20,
                                reason="models/best.pt ou dataset/test absent")


@pytest.fixture(scope="module")
def detecter():
    from ultralytics import YOLO
    modele = YOLO(str(MODEL))

    def run(image):
        r = modele.predict(image, device="cpu", conf=CONF, verbose=False)[0]
        return r.boxes.xyxy.numpy(), r.boxes.cls.numpy().astype(int), r.boxes.conf.numpy()
    return run


@pytest.fixture(scope="module")
def images():
    return [cv2.imread(str(p)) for p in IMAGES]


def iou(a, b):
    x1 = np.maximum(a[:, None, 0], b[None, :, 0])
    y1 = np.maximum(a[:, None, 1], b[None, :, 1])
    x2 = np.minimum(a[:, None, 2], b[None, :, 2])
    y2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
    aire = lambda z: (z[:, 2] - z[:, 0]) * (z[:, 3] - z[:, 1])  # noqa: E731
    return inter / (aire(a)[:, None] + aire(b)[None, :] - inter + 1e-9)


def retrouves(ref, autre):
    """Sur toutes les images : part des véhicules de ``ref`` retrouvés (IoU ≥ 0,5) dans ``autre``,
    et part de ceux-là qui gardent la même classe."""
    vus = trouves = meme_classe = 0
    for (ba, ca, _), (bb, cb, _) in zip(ref, autre):
        vus += len(ba)
        if len(ba) and len(bb):
            m = iou(ba, bb)
            ok = m.max(1) >= 0.5
            trouves += int(ok.sum())
            meme_classe += int((ca[ok] == cb[m.argmax(1)[ok]]).sum())
    return trouves / vus, meme_classe / max(trouves, 1)


@pytest.fixture(scope="module")
def reference(detecter, images):
    ref = [detecter(im) for im in images]
    assert sum(len(b) for b, _, _ in ref) >= 100     # assez de véhicules pour mesurer
    return ref


def test_image_vide_aucun_vehicule(detecter):
    for image in (np.full((640, 640, 3), 114, np.uint8), np.zeros((480, 640, 3), np.uint8),
                  np.full((480, 640, 3), 255, np.uint8)):
        assert len(detecter(image)[0]) == 0


def test_meme_image_meme_resultat(detecter, images, reference):
    for image, (b, c, s) in zip(images[:5], reference[:5]):
        b2, c2, s2 = detecter(image)
        assert np.allclose(b, b2) and (c == c2).all() and np.allclose(s, s2)


def test_invariance_au_retournement_horizontal(detecter, images, reference):
    retournes = []
    for image in images:
        b, c, s = detecter(cv2.flip(image, 1))
        b = b.copy()
        b[:, [0, 2]] = image.shape[1] - b[:, [2, 0]]      # boîtes remises dans l'image d'origine
        retournes.append((b, c, s))
    part, classe = retrouves(reference, retournes)
    assert part >= 0.85 and classe >= 0.90, (part, classe)


@pytest.mark.parametrize("facteur", [0.85, 1.15])
def test_invariance_a_la_luminosite(detecter, images, reference, facteur):
    autres = [detecter(cv2.convertScaleAbs(im, alpha=facteur)) for im in images]
    part, classe = retrouves(reference, autres)
    assert part >= 0.90 and classe >= 0.90, (facteur, part, classe)


def test_masquer_un_vehicule_le_fait_disparaitre(detecter, images, reference):
    disparus = 0
    for image, (b, _, s) in zip(images, reference):
        i = int(s.argmax())                                   # le véhicule le plus sûr
        x1, y1, x2, y2 = b[i].astype(int)
        masque = image.copy()
        masque[y1:y2, x1:x2] = 114
        apres = detecter(masque)[0]
        disparus += not (len(apres) and iou(b[i:i + 1], apres).max() >= 0.5)
    assert disparus >= 0.8 * len(images), disparus
