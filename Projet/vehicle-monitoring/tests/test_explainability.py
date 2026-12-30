"""Tests du module d'explicabilité.

Les événements expliqués sont ceux réellement produits par la chaîne complète
(``AnalysisSession``) sur la scène SYNTHÉTIQUE de tests/synthetic.py, puis lus
dans SQLite et tracks.csv. Le dernier test utilise le vrai modèle best.pt sur
une vraie image du jeu de test (ignoré si le modèle ou les images manquent).
"""
import json
from pathlib import Path

import numpy as np
import pytest

from src import explainability as xai
from src.database import Database
from src.main import AnalysisSession
from tests.synthetic import FakeDetector, make_video, scene_config

ROOT = Path(__file__).resolve().parents[1]


def run_scene(tmp_path, **overrides):
    cfg = scene_config(tmp_path, **overrides)
    result = AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=FakeDetector()).run()
    with Database(cfg["output"]["db_path"]) as db:
        analysis = db.get_analysis(result["analysis_id"])
        events = db.list_events(analysis_id=result["analysis_id"])
    return analysis, events, xai.read_tracks(result["tracks_csv"])


@pytest.fixture
def scene(tmp_path):
    return run_scene(tmp_path)


def items(expl):
    return {i.label: i for i in expl.items}


# ---------------------------------------------------------------- détections
def test_lecture_tracks_csv(scene):
    _, _, tracks = scene
    assert set(tracks) == {1, 2}
    r = tracks[2][0]
    assert r["frame"] == 30 and r["class"] == "truck" and r["confidence"] == pytest.approx(0.8)
    assert r["bbox"] == [220.0, 20.0, 260.0, 60.0]
    assert xai.read_tracks(None) == {} and xai.read_tracks("absent.csv") == {}


def test_explication_d_une_detection(scene):
    _, _, tracks = scene
    row, prev = xai.row_of(tracks, 2, 40)
    e = xai.explain_detection(row, prev, "masked")
    it = items(e)
    assert it["Classe détectée"].value == "truck" and it["Classe détectée"].kind == xai.OBSERVED
    assert it["Confiance du modèle"].value == "0.800"
    assert it["Identifiant de suivi"].value == "2" and it["Identifiant de suivi"].source == "ByteTrack"
    assert it["Boîte englobante"].value == "(220, 70) → (260, 110) px"
    assert it["Point de contact au sol (milieu du bas)"].value == "(240, 110) px"
    assert it["Point de contact au sol (milieu du bas)"].kind == xai.CALCULATED
    assert it["Déplacement du point au sol depuis l'image 39"].value == "dx = +0 px, dy = +5 px"
    assert it["Vitesse estimée"].value.startswith("masquée")          # règle d'affichage 7.1
    assert it["Statut de calibration"].kind == xai.ASSUMED
    assert xai.CONFIDENCE_LIMIT in e.limits                           # confiance != explication


def test_synthese_d_un_suivi(scene):
    _, _, tracks = scene
    e = xai.track_summary(tracks[1], "verified")
    it = items(e)
    assert it["Images où le véhicule est suivi"].value.startswith("60 (images 0 à 59")
    assert it["Classes données par YOLO (nombre d'images)"].value == "car : 60"
    assert it["Comptage"].value.startswith("compté à l'image")
    assert it["Vitesse estimée (médiane)"].value == "7.2 km/h"
    assert xai.track_summary([], "masked") is None


# ---------------------------------------------------------------- vitesse
def test_explication_vitesse_indicative(scene):
    analysis, events, tracks = scene
    ev = next(e for e in events if e["event_type"] == "speeding_indicative")
    e = xai.explain_event(ev, analysis, tracks)
    it = items(e)
    assert e.title == "Vitesse indicative — véhicule ID 2"
    assert it["Véhicule (ID de suivi)"].value == "2"
    assert it["Vitesse estimée au déclenchement"].value.startswith("masquée")
    assert it["Limite configurée"].value == "10 km/h" and it["Limite configurée"].kind == xai.PARAMETER
    assert it["Marge de tolérance"].value == "0 km/h"
    assert it["Mesures consécutives exigées"].value == "3"
    assert it["Statut de calibration"].value.startswith("NON validée")
    assert it["Statut de calibration"].kind == xai.ASSUMED
    assert "limite + marge (= 10 km/h)" in e.rule
    assert "INDICATIVE" in e.conclusion and "PAS une infraction confirmée" in e.conclusion
    assert it["Confiance YOLO à cette image"].value == "0.800"


@pytest.mark.parametrize("speed, shown, conclusion", [
    ({"calibration_status": "unverified", "show_unverified_kmh": True}, "18.0* km/h", "INDICATIVE"),
    ({"calibration_status": "verified"}, "18.0 km/h", "POTENTIEL"),
])
def test_explication_vitesse_selon_la_calibration(tmp_path, speed, shown, conclusion):
    analysis, events, tracks = run_scene(tmp_path, speed=speed)
    ev = next(e for e in events if e["event_type"].startswith("speeding"))
    e = xai.explain_event(ev, analysis, tracks)
    assert items(e)["Vitesse estimée au déclenchement"].value.startswith(shown)
    assert conclusion in e.conclusion and "pas" in e.conclusion.lower()


def test_ancienne_alerte_speeding_non_verifiee_presentee_comme_indicative(scene):
    analysis, events, tracks = scene
    ev = dict(next(e for e in events if e["event_type"] == "speeding_indicative"),
              event_type="speeding", details_json=json.dumps({"margin_kmh": 0}))
    e = xai.explain_event(ev, analysis, tracks)
    assert e.title.startswith("Vitesse indicative") and "INDICATIVE" in e.conclusion


# ---------------------------------------------------------------- feu rouge
def test_explication_feu_rouge(scene):
    analysis, events, tracks = scene
    ev = next(e for e in events if e["event_type"] == "red_light")
    e = xai.explain_event(ev, analysis, tracks)
    it = items(e)
    assert it["Moment"].value == "image 49, t = 4.90 s"
    assert it["État du feu au franchissement"].value == "rouge (état stabilisé)"
    assert it["Origine de l'état du feu"].kind == xai.OBSERVED            # HSV : mesuré
    assert it["Direction calculée"].value.startswith("vers le bas de l'image — d'après : point au sol")
    pos = it["Position du point au sol"].value
    # image 48 : point exactement sur la ligne -> la référence est l'image 47 (comme le détecteur)
    assert pos == "image 47 : (240, 145) px, côté d'approche ; image 49 : (240, 155) px, côté franchi"
    assert it["Ligne d'arrêt"].value.startswith("[0, 150] → [320, 150] px")
    assert it["Images de confirmation"].value == "3" and it["Sens soumis à la règle"].value == "tous"
    assert "ligne d'arrêt" in e.rule and "confirmation" in e.rule
    assert "POTENTIEL" in e.conclusion and "pas une infraction constatée" in e.conclusion
    assert "SIMULÉ" not in e.conclusion


def test_feu_simule_presente_comme_hypothese(scene):
    analysis, events, tracks = scene
    ev = next(e for e in events if e["event_type"] == "red_light")
    details = json.loads(ev["details_json"])
    details["light_source"] = "simulé"
    e = xai.explain_event(dict(ev, details_json=json.dumps(details)), analysis, tracks)
    assert items(e)["Origine de l'état du feu"].kind == xai.ASSUMED
    assert "SIMULÉ" in e.conclusion


def test_donnees_absentes_jamais_inventees(scene):
    analysis, events, _ = scene
    ev = next(e for e in events if e["event_type"] == "red_light")
    e = xai.explain_event(dict(ev, details_json="{}"), dict(analysis, config_json="{}"), tracks={})
    it = items(e)
    assert it["Détection à cette image"].value.startswith("non retrouvée")
    assert "Boîte englobante à cette image" not in it
    assert it["Direction calculée"].value == xai.NOT_RECORDED
    assert it["Ligne d'arrêt"].value == xai.NOT_RECORDED
    assert "Position du point au sol" not in it


def test_explication_congestion():
    ev = {"id": 1, "analysis_id": 1, "event_type": "congestion", "track_id": None,
          "vehicle_class": None, "video_time_s": 12.0, "frame_index": 120, "speed_kmh": 3.0,
          "details_json": json.dumps({"start_s": 6.0, "duration_s": 6.0, "vehicle_count": 14,
                                      "speed_available": True})}
    analysis = {"id": 1, "video_path": "v.mp4", "calibration_status": "verified",
                "config_json": json.dumps({"calibration": {"x": 1}, "speed": {"calibration_status": "verified"},
                                           "congestion": {"high_threshold": 12, "slow_speed_kmh": 10,
                                                          "min_duration_s": 5, "zone": None}})}
    e = xai.explain_event(ev, analysis)
    it = items(e)
    assert it["Véhicules dans la zone"].value == "14" and it["Durée"].value == "6.00 s"
    assert it["Vitesse moyenne"].value == "3.0 km/h" and it["Zone surveillée"].value == "toute l'image"
    assert "pas une infraction" in e.conclusion


def test_rendu_texte_par_nature(scene):
    analysis, events, tracks = scene
    text = xai.explain_event(events[0], analysis, tracks).render()
    for title in ("Informations observées", "Valeurs calculées", "Paramètres de configuration",
                  "Règle déclenchée", "Conclusion", "Limites", "Données utilisées"):
        assert title in text
    assert all(i.kind in xai.KINDS for e in events for i in xai.explain_event(e, analysis, tracks).items)


# ---------------------------------------------------------------- visualisation
def test_image_explicative_depuis_la_video(scene, tmp_path):
    analysis, events, tracks = scene
    ev = next(e for e in events if e["event_type"] == "red_light")
    img, origin = xai.render_event_image(ev, analysis, tracks, tmp_path / "scene.mp4")
    assert origin == "image brute de la vidéo" and img.shape == (240, 320, 3)
    orange = np.all(img == (0, 165, 255), axis=2)
    assert orange[105:160, 218:222].any()                       # boîte du véhicule 2 (x1=220)
    assert np.all(img[150, 100] == (0, 0, 255)) or np.all(img[150, 300] == (0, 0, 255))  # ligne d'arrêt


def test_image_explicative_repli_et_absence(scene, tmp_path):
    analysis, events, tracks = scene
    ev = next(e for e in events if e["event_type"] == "red_light")
    from config import resolve_path
    img, origin = xai.render_event_image(ev, analysis, tracks, None, resolve_path(ev["snapshot_path"]))
    assert img is not None and origin.startswith("capture enregistrée")
    img, origin = xai.render_event_image(ev, analysis, tracks, None, None)
    assert img is None and "aucune image" in origin


# ---------------------------------------------------------------- carte d'occlusion
def test_carte_d_occlusion_avec_modele_simule():
    frame = np.zeros((120, 160, 3), np.uint8)
    frame[60:80, 90:110] = 255                    # « indice » visuel dans la boîte

    def predictor(images):                        # confiance qui chute si l'indice est masqué
        return [0.9 if (im[60:80, 90:110] == 255).mean() > 0.6 else 0.2 for im in images]
    res = xai.occlusion_map(None, frame, [40, 20, 140, 120], "car", grid=5, predictor=predictor)
    assert res["base"] == 0.9 and res["drops"].shape == (5, 5)
    gy, gx = np.unravel_index(int(np.argmax(res["drops"])), (5, 5))
    assert (gy, gx) == (2, 2) and res["drops"][2, 2] == pytest.approx(0.7)
    assert res["drops"][0, 0] == 0 and not res["lost"].any()
    assert res["overlay"].shape == frame.shape
    assert "pas une explication du raisonnement interne" in xai.occlusion_summary(res)
    with pytest.raises(ValueError):
        xai.occlusion_map(None, frame, [0, 0, 3, 3], "car", predictor=predictor)


MODEL = ROOT / "models" / "best.pt"
IMAGES = sorted((ROOT / "dataset" / "test" / "images").glob("*.jpg"))


@pytest.mark.skipif(not MODEL.exists() or not IMAGES, reason="best.pt ou images de test absents")
def test_carte_d_occlusion_vrai_modele():
    """Vrai best.pt sur une vraie image : la confiance de base retrouvée par la
    carte est celle de la détection du modèle (même boîte, même classe)."""
    pytest.importorskip("ultralytics")
    import cv2
    from ultralytics import YOLO
    model = YOLO(str(MODEL))
    for path in IMAGES[:10]:
        frame = cv2.imread(str(path))
        r = model.predict(frame, conf=0.25, verbose=False)[0]
        if len(r.boxes):
            break
    box = r.boxes.xyxy[0].tolist()
    cls = model.names[int(r.boxes.cls[0])]
    res = xai.occlusion_map(MODEL, frame, box, cls, grid=4)
    assert res["base"] == pytest.approx(float(r.boxes.conf[0]), abs=0.02)
    assert res["drops"].shape == (4, 4) and np.isfinite(res["drops"]).all()


# ---------- 26/12/2026 : le comptage est expliqué par la règle appliquée, pas par YOLO ----------
def test_comptage_explique_par_la_regle_ligne_sens_et_classe():
    rows = [{"track_id": 7, "frame": f, "time_s": f / 10, "class": "car", "confidence": 0.8,
             "bbox": [100, 80 + 10 * f, 160, 120 + 10 * f], "direction": "down", "speed_kmh": None,
             "counted": int(f == 3)} for f in range(6)]
    e = xai.track_summary(rows, "masked", {"line_y": 150})
    value = {i.label: i.value for i in e.items}["Comptage"]
    assert value.startswith("compté à l'image 3 (t = 0.30 s)")
    assert "classe car" in value and "y = 150 px" in value and "centre de la boîte" in value
    assert xai.DIRECTION_FR["down"] in value
    assert xai.SYSTEM_RULES_LIMIT in e.limits and "pas le raisonnement interne" in xai.SYSTEM_RULES_LIMIT
    event = {"event_type": "inconnu", "id": 1, "analysis_id": 1, "track_id": 7, "video_time_s": 0.3, "frame_index": 3}
    assert xai.SYSTEM_RULES_LIMIT in xai.explain_event(event, {"id": 1, "config_json": "{}"}, {}).limits
