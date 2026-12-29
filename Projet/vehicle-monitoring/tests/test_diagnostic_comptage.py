"""Classement des causes de véhicules manqués (tools/diagnostic_comptage.py)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import diagnostic_comptage as d  # noqa: E402

LINE, W, H = 500, 1000, 1000


def track(by_frame, tid, frames, cx, cy0, dy, w=60, h=60):
    for k, f in enumerate(frames):
        cy = cy0 + dy * k
        by_frame.setdefault(f, {})[tid] = (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, "car", False)


def cause(by_frame, counted=()):
    return d._miss_cause_near(by_frame, 20, 300, LINE, W, H, 10, counted_ids=set(counted))


def test_aucune_detection_detecteur():
    assert cause({}) is None


def test_piste_perdue_avant_la_ligne():
    bf = {}
    track(bf, 1, range(0, 18), 300, 420, 4)          # 420 -> 488, disparaît avant 500
    assert cause(bf) == "perdu_avant"


def test_piste_apparue_apres_la_ligne():
    bf = {}
    track(bf, 1, range(20, 40), 300, 505, 4)
    assert cause(bf) == "apparu_apres"


def test_changement_d_id_pendant_le_franchissement():
    bf = {}
    track(bf, 1, range(0, 20), 300, 420, 4)          # jusqu'à 496
    track(bf, 2, range(21, 40), 300, 504, 4)
    assert cause(bf) == "suivi"


def test_seul_un_voisin_deja_compte():
    bf = {}
    track(bf, 9, range(0, 40), 300, 420, 4)
    assert cause(bf, counted=[9]) == "fusion"


def test_objet_immobile_ignore():
    bf = {}
    track(bf, 5, range(0, 40), 300, 505, 0, w=400, h=100)   # fausse boîte fixe sur la ligne
    assert cause(bf) is None
