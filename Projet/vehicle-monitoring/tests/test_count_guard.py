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


# ---------------------------------------------------------------- R3 (25/12/2026)
def _sf351_frames(fragment_start=10):
    """Géométrie de San Francisco #250/#351 (échelle réduite, ligne à 300) :
    le parent #250 franchit vers l'image 7 ; une boîte du HAUT de #250 (#351)
    apparaît contenue dans #250, disparaît 6 images, puis revient en grande
    boîte (IoU ~0,85 avec #250) dont le centroïde passe la ligne."""
    frames = []
    for f in range(30):
        dets = [det(250, moving((100, 150, 500, 400), 4 * f))]          # centroïde 275 + 4f
        if fragment_start <= f <= fragment_start + 6:
            dets.append(det(351, moving((150, 160, 450, 220), 4 * f)))   # contenu dans #250
        elif f >= fragment_start + 13:
            dets.append(det(351, moving((120, 140, 520, 380), 4 * f)))   # grande boîte
        frames.append(dets)
    return frames


def test_r3_boite_partielle_reprise_apres_comptage_du_parent_ecartee():
    plain, guarded = run(_sf351_frames())
    assert plain.total_count == 2                      # le compteur seul compte #351
    assert guarded.counted_ids == {250}
    reason = guarded.guard.report()["351"]
    assert reason["rule"].startswith("R3") and reason["duplicate_of"] == 250
    assert reason["nested_frames"] >= 3


def test_r3_desactivee_redonne_le_comportement_precedent():
    from src.count_guard import DuplicateCountGuard
    g = GuardedTrackerCounter(line_y=LINE, guard=DuplicateCountGuard(("R1", "R2")))
    for dets in _sf351_frames():
        g.update([dict(d) for d in dets])
    assert g.counted_ids == {250, 351}


def test_r3_ne_retire_pas_un_vehicule_apparu_avant_le_comptage_du_parent():
    # même géométrie, mais la seconde boîte existe AVANT le comptage de #250
    # (image 7) : R3 ne s'applique pas ; la grande boîte a une IoU < PAIR_IOU
    # avec #250, donc R2 non plus : le véhicule reste compté.
    frames = []
    for f in range(30):
        dets = [det(250, moving((100, 150, 500, 400), 4 * f))]
        if 2 <= f <= 8:
            dets.append(det(351, moving((150, 160, 450, 220), 4 * f)))
        elif f >= 15:
            dets.append(det(351, moving((250, 160, 650, 390), 4 * f)))   # IoU ~0,5
        frames.append(dets)
    plain, guarded = run(frames)
    assert guarded.counted_ids == plain.counted_ids == {250, 351}


def test_r3_petite_voiture_contenue_dans_un_bus_deja_compte_reste_comptee():
    # voiture entièrement dans la boîte d'un bus compté, apparue APRÈS son
    # comptage : contenue (IoS = 1) mais IoU ~0,07 avec le bus : comptée.
    frames = []
    for f in range(30):
        dets = [det(1, moving((100, 60, 500, 330), 8 * f), "bus")]      # compté vers l'image 14
        if f >= 16:
            dets.append(det(2, moving((220, 90, 320, 160), 8 * f)))     # franchit vers l'image 22
        frames.append(dets)
    plain, guarded = run(frames)
    assert guarded.counted_ids == plain.counted_ids == {1, 2}
    assert guarded.guard.report() == {}


# ---------------------------------------------------------------- E1 (25/12/2026)
def test_e1_vehicule_detecte_juste_apres_la_ligne_est_compte():
    # centroïde à 305 (ligne 300) dès la 1re détection, boîte de 60 px, puis s'éloigne
    frames = [[det(7, moving((100, 275, 180, 335), 10 * f), "motorbike")] for f in range(8)]
    plain, guarded = run(frames)
    assert plain.total_count == 0                      # le compteur seul ne le voit jamais franchir
    assert guarded.counted_ids == {7}
    assert guarded.counts_by_direction["down"] == 1
    assert guarded.counts_by_class == {"motorbike": 1}
    info = guarded.late_entries[7]
    assert info["rule"].startswith("E1") and info["first_offset_px"] == 5.0


def test_e1_meme_cas_vers_le_haut():
    frames = [[det(8, moving((100, 265, 180, 325), -10 * f))] for f in range(8)]   # centroïde 295
    _plain, guarded = run(frames)
    assert guarded.counted_ids == {8} and guarded.counts_by_direction["up"] == 1


def test_e1_vehicule_immobile_apres_la_ligne_non_compte():
    frames = [[det(9, (100, 275, 180, 335))] for _ in range(20)]
    _plain, guarded = run(frames)
    assert guarded.total_count == 0 and guarded.late_entries == {}


def test_e1_vehicule_trop_loin_apres_la_ligne_non_compte():
    # centroïde à 330 pour une boîte de 60 px : 50 % de sa hauteur après la ligne
    frames = [[det(10, moving((100, 300, 180, 360), 10 * f))] for f in range(8)]
    _plain, guarded = run(frames)
    assert guarded.total_count == 0


def test_e1_reprise_d_id_apres_comptage_non_comptee():
    # #1 franchit (compté) puis disparaît ; ByteTrack le reprend sous #2 juste
    # après la ligne : pas de second comptage.
    frames = []
    for f in range(16):
        box = moving((100, 230, 180, 290), 8 * f)                        # centroïde 260 + 8f
        frames.append([det(1 if f <= 5 else 2, box)])
    plain, guarded = run(frames)
    assert plain.total_count == 1
    assert guarded.counted_ids == {1}
    assert guarded.late_entries_refused[2]["other"] == 1


def test_e1_vehicule_qui_revient_vers_la_ligne_compte_une_seule_fois():
    # détecté juste après la ligne mais roulant VERS elle : franchissement normal
    frames = [[det(11, moving((100, 275, 180, 335), -6 * f))] for f in range(10)]
    plain, guarded = run(frames)
    assert plain.total_count == guarded.total_count == 1
    assert guarded.late_entries == {}


def test_e1_deux_vehicules_voisins_detectes_apres_la_ligne_comptes():
    # deux motos côte à côte détectées juste après la ligne : deux véhicules
    frames = [[det(21, moving((100, 275, 140, 335), 10 * f), "motorbike"),
               det(22, moving((150, 276, 190, 336), 10 * f), "motorbike")] for f in range(8)]
    _plain, guarded = run(frames)
    assert guarded.counted_ids == {21, 22}


def test_e1_regles_r1_r2_r3_seules_sans_ajout():
    from src.count_guard import DuplicateCountGuard
    g = GuardedTrackerCounter(line_y=LINE, guard=DuplicateCountGuard(("R1", "R2", "R3")))
    for f in range(8):
        g.update([det(7, moving((100, 275, 180, 335), 10 * f))])
    assert g.total_count == 0


def test_analyse_enregistre_les_entrees_tardives(tmp_path):
    from src.main import AnalysisSession
    from tests.synthetic import FakeDetector, make_video, scene_config
    cfg = scene_config(tmp_path)
    session = AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=FakeDetector(),
                              db_path=tmp_path / "h.db", output_dir=tmp_path / "out")
    result = session.run()
    quality = json.loads((tmp_path / "out" / f"analysis_{result['analysis_id']:04d}" /
                          "quality.json").read_text(encoding="utf-8"))
    assert quality["late_entry_counts"] == {} and quality["late_entries_refused"] == {}


def test_explication_d_un_comptage_par_e1():
    from src import explainability as xai
    rows = [{"track_id": 7, "frame": f, "time_s": f / 25, "class": "motorbike", "confidence": 0.6,
             "bbox": [100, 275 + 10 * f, 180, 335 + 10 * f], "direction": "down", "speed_kmh": None,
             "counted": int(f == 3)} for f in range(6)]
    info = {"frame": 3, "rule": "E1 entrée tardive juste après la ligne", "first_frame": 0,
            "first_offset_px": 5.0, "moved_px": 30.0, "kind": "E1"}
    text = xai.track_summary(rows, suppressed=info).render()
    assert "règle E1" in text and "compté à l'image 3" in text
    assert "VehicleTrackerCounter (membre 2)" not in text.split("Comptage")[1].split("\n")[0]
