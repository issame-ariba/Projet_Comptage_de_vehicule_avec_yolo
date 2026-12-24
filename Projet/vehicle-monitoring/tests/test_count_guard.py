"""Garde anti-double comptage (src/count_guard.py).

Les deux causes démontrées sur vidéo réelle sont rejouées avec des boîtes
reprenant leur géométrie (Lysaker #463/#436, San Francisco #4/#26), et des
véhicules réels proches doivent rester comptés.
"""
import json

from src.count_guard import GuardedTrackerCounter
from src.tracking_count import VehicleTrackerCounter

LINE = 300


def det(tid, box, cls="car"):
    return {"id": tid, "class": cls, "confidence": 0.8, "bbox": list(box)}


def moving(box, dy):
    x1, y1, x2, y2 = box
    return (x1, y1 + dy, x2, y2 + dy)


def run(frames):
    plain, guarded = VehicleTrackerCounter(line_y=LINE), GuardedTrackerCounter(line_y=LINE)
    for dets in frames:
        plain.update([dict(d) for d in dets])
        guarded.update([dict(d) for d in dets])
    return plain, guarded


def test_deux_voitures_cote_a_cote_restent_comptees():
    frames = [[det(1, moving((100, 200, 180, 260), 10 * f)), det(2, moving((190, 205, 270, 265), 10 * f))]
              for f in range(12)]
    plain, guarded = run(frames)
    assert plain.total_count == guarded.total_count == 2
    assert guarded.guard.report() == {}


def test_voiture_partiellement_masquee_par_un_camion_reste_comptee():
    # camion et voiture qui se recouvrent (IoU ~0,3) pendant toute la traversée
    frames = [[det(1, moving((100, 150, 300, 280), 10 * f), "truck"),
               det(2, moving((230, 200, 330, 290), 10 * f))] for f in range(15)]
    plain, guarded = run(frames)
    assert plain.total_count == guarded.total_count == 2


def test_voiture_devant_un_bus_deja_compte_reste_comptee():
    # voiture entièrement DEVANT un bus (vue de face) : contenue dans la boîte du
    # bus, mais IoU faible (petite boîte) et piste établie : pas un doublon
    frames = []
    for f in range(20):
        dets = [det(1, moving((100, 140, 500, 330), 8 * f), "bus")]
        if f >= 3:
            dets.append(det(2, moving((220, 180, 320, 250), 8 * f)))
        frames.append(dets)
    plain, guarded = run(frames)
    assert plain.total_count == guarded.total_count == 2


def test_meme_camion_sous_deux_identifiants_compte_une_fois():
    """Cas San Francisco #4 (« car ») / #26 (« truck ») : boîtes décalées du même camion."""
    frames = []
    for f in range(20):
        a = moving((884, 0, 1528, 280), 12 * f)
        b = moving((950, 5, 1600, 285), 12 * f)
        dets = [det(4, a)]
        if f >= 2:
            dets.append(det(26, b, "truck"))
        frames.append(dets)
    plain, guarded = run(frames)
    assert plain.total_count == 2
    assert guarded.total_count == 1
    (tid, reason), = guarded.guard.report().items()
    assert reason["rule"].startswith("R2") and reason["duplicate_of"] in (4, 26)


def test_double_identifiant_detecte_meme_si_l_autre_disparait_une_image():
    """San Francisco : #4 absent à l'image où #26 franchit (vu 2 images avant)."""
    frames = []
    for f in range(20):
        a = moving((884, 0, 1528, 280), 12 * f)
        b = moving((930, 5, 1580, 285), 12 * f)
        dets = [det(26, b, "truck")] if f >= 2 else []
        if f < 14 or f > 16:                   # #4 manque 3 images
            dets.append(det(4, a))
        frames.append(dets)
    plain, guarded = run(frames)
    assert plain.total_count == 2 and guarded.total_count == 1


def test_boite_geante_ephemere_non_comptee():
    """Cas Lysaker #463 : boîte de 3 images englobant le bus #436 établi."""
    frames = []
    for f in range(30):
        bus = moving((297, 100, 603, 280), 5 * f)
        dets = [det(436, bus, "bus")]
        if 26 <= f <= 28:                      # franchit la ligne à sa 3e image
            dets.append(det(463, (bus[0] - 130, bus[1] - 70, bus[2] + 60, bus[3] + 10)))
        frames.append(dets)
    plain, guarded = run(frames)
    assert 463 in plain.counted_ids              # le compteur seul compte le doublon
    assert 463 not in guarded.counted_ids and 436 in guarded.counted_ids
    assert guarded.guard.report()["463"]["rule"].startswith("R1")


def test_nouveau_vehicule_qui_n_englobe_rien_est_compte():
    frames = []
    for f in range(30):
        dets = [det(1, moving((100, 100, 180, 160), 6 * f))]
        if f >= 20:
            dets.append(det(2, moving((400, 200, 480, 260), 10 * (f - 20))))
        frames.append(dets)
    plain, guarded = run(frames)
    assert guarded.total_count == plain.total_count == 2


def test_velo_et_moto_proches_comptes_separement():
    frames = [[det(1, moving((100, 220, 130, 280), 10 * f), "bicycle"),
               det(2, moving((140, 215, 180, 285), 10 * f), "motorbike")] for f in range(12)]
    plain, guarded = run(frames)
    assert guarded.total_count == 2
    assert guarded.counts_by_class == {"bicycle": 1, "motorbike": 1}


def test_identifiants_attribues_par_le_compteur_sans_bytetrack():
    """Sans identifiant ByteTrack, la garde suit les identifiants du membre 2."""
    frames = [[{"class": "car", "confidence": 0.9, "bbox": list(moving((100, 200, 180, 260), 10 * f))}]
              for f in range(12)]
    plain, guarded = run(frames)
    assert guarded.total_count == plain.total_count == 1


def test_analyse_enregistre_les_doublons_evites(tmp_path):
    from src.main import AnalysisSession
    from tests.synthetic import FakeDetector, make_video, scene_config
    cfg = scene_config(tmp_path)
    session = AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=FakeDetector(),
                              db_path=tmp_path / "h.db", output_dir=tmp_path / "out")
    result = session.run()
    quality = json.loads((tmp_path / "out" / f"analysis_{result['analysis_id']:04d}" /
                          "quality.json").read_text(encoding="utf-8"))
    assert quality["suppressed_double_counts"] == {}
    assert result["total"] == 2


def test_explication_d_un_franchissement_ecarte():
    from src import explainability as xai
    rows = [{"track_id": 463, "frame": f, "time_s": f / 25, "class": "car", "confidence": 0.5,
             "bbox": [100, 100 + f, 200, 200 + f], "direction": "down", "speed_kmh": None,
             "counted": 0} for f in range(3)]
    reason = {"frame": 895, "rule": "R1 boîte géante éphémère", "duplicate_of": 436}
    text = xai.track_summary(rows, suppressed=reason).render()
    assert "écarté comme double de l'ID 436" in text
    assert "ligne de comptage non franchie" not in text
    assert "ligne de comptage non franchie" in xai.track_summary(rows).render()
