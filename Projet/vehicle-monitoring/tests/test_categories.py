"""Catégorie unique d'un véhicule (src/categories.py) et mode « vélos comptés à
part » (24/12/2026).

Constat réel : la classe de best.pt change d'une image à l'autre pour un même
ID (A40, E18, San Francisco) ; la vidéo et les alertes montraient la classe de
l'image courante, le tableau et la base celle du comptage. Données
SYNTHÉTIQUES (tests/synthetic.py) : elles vérifient la logique, pas le modèle."""
import csv
import json
import sqlite3

import numpy as np
import pytest

from config import ConfigError, load_config
from src.categories import BICYCLE_CATEGORY, counted_by_class, resolve_category
from src.main import AnalysisSession, annotate
from src.tracking_count import VehicleTrackerCounter
from src.two_wheelers import BICYCLE, TwoWheelerCheck
from tests.synthetic import FakeDetector, make_video, scene_config


# ------------------------------------------------------------------ règles
def test_resolution_de_la_categorie():
    assert resolve_category("motorbike", BICYCLE, bicycle_mode=False) == "motorbike"   # mode inactif
    assert resolve_category("motorbike", BICYCLE, bicycle_mode=True) == BICYCLE_CATEGORY
    assert resolve_category("motorbike", "moto confirmee", True) == "motorbike"
    assert resolve_category("motorbike", None, True) == "motorbike"                    # pas d'avis
    assert resolve_category("car", BICYCLE, True) == "car"          # jamais une voiture -> vélo


def test_comptage_velo_sans_double_compte():
    by_class = {"car": 3, "motorbike": 2}
    out = counted_by_class(by_class, {1: "car", 5: BICYCLE_CATEGORY, 6: "motorbike"})
    assert out == {"car": 3, "motorbike": 1, BICYCLE_CATEGORY: 1}
    assert sum(out.values()) == sum(by_class.values())             # le total ne change jamais
    assert counted_by_class(by_class, {1: "car"}) == by_class


def test_option_velo_validee(tmp_path):
    assert load_config()["two_wheeler_check"]["count_bicycles_separately"] is False   # défaut
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"two_wheeler_check": {"count_bicycles_separately": True}}), encoding="utf-8")
    with pytest.raises(ConfigError, match="exige enabled"):
        load_config(p)
    p.write_text(json.dumps({"two_wheeler_check": {"enabled": True, "count_bicycles_separately": "oui"}}),
                 encoding="utf-8")
    with pytest.raises(ConfigError, match="true ou false"):
        load_config(p)


# ------------------------------------------------------- analyse complète
class _FlickeringTruck(FakeDetector):
    """Le véhicule 2 (un camion) est classé « truck » et « car » en alternance,
    comme les camions de l'A40 et de l'E18 avec best.pt."""

    def track_frame(self, frame, confidence=0.1):
        out = super().track_frame(frame, confidence)
        return [{**d, "class": ("car" if self.i % 3 == 0 else "truck")} if d["id"] == 2 else d
                for d in out]


def _run(tmp_path, detector, **kw):
    cfg = scene_config(tmp_path, output={"save_video": True, "save_captures": True})
    states = []
    result = AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=detector,
                             db_path=tmp_path / "hist.db", **kw).run(
        on_frame=lambda _img, s: states.append(s))
    return result, states


def test_une_seule_categorie_par_vehicule_partout(tmp_path):
    result, states = _run(tmp_path, _FlickeringTruck())
    with open(result["tracks_csv"], encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r["track_id"] == "2"]
    assert {r["class"] for r in rows} == {"car", "truck"}         # brut par image : conservé
    crossing = next(r["class"] for r in rows if r["counted"] == "1")
    con = sqlite3.connect(tmp_path / "hist.db")
    try:
        (saved,) = con.execute("SELECT vehicle_class FROM vehicles WHERE analysis_id=? AND track_id=2",
                               (result["analysis_id"],)).fetchone()
        events = con.execute("SELECT DISTINCT vehicle_class FROM events WHERE analysis_id=? AND track_id=2",
                             (result["analysis_id"],)).fetchall()
        by_class = json.loads(con.execute("SELECT by_class_json FROM analyses WHERE id=?",
                                          (result["analysis_id"],)).fetchone()[0])
    finally:
        con.close()
    assert saved == crossing and result["by_class"].get(crossing) == 1 == by_class.get(crossing)
    assert events and {e[0] for e in events} == {crossing}          # alertes : même catégorie
    # affichage : après le comptage, la catégorie du tableau ne bouge plus
    after = [v["vehicle_class"] for s in states for v in s["vehicles"]
             if v["track_id"] == 2 and v["counted"]]
    assert after and set(after) == {crossing}
    # avant le comptage : catégorie la plus fréquente (pas la classe de l'image)
    before = [(v["vehicle_class"], v["detected_class"]) for s in states for v in s["vehicles"]
              if v["track_id"] == 2 and not v["counted"]]
    assert before and all(c == "truck" for c, _ in before[2:])
    assert any(d == "car" for _, d in before)


def test_etiquette_video_suit_la_categorie_et_non_l_image(monkeypatch):
    from src import main
    labels = []
    real = main.cv2.putText
    monkeypatch.setattr(main.cv2, "putText", lambda img, t, *a, **k: labels.append(t) or real(img, t, *a, **k))
    v = {"id": 4, "class": "truck", "detected_class": "car", "confidence": 0.6,
         "bbox": [100, 100, 160, 200], "centroid": (130, 150), "direction": None, "speed_kmh": None,
         "speed_smoothed_kmh": None}
    annotate(np.zeros((300, 300, 3), np.uint8), [v], VehicleTrackerCounter(line_y=20), None, None, "off",
             {"level": "fluide", "congested": False, "count_in_zone": 0}, set(), False, 0, 0.0)
    assert any(t.startswith("#4 truck") for t in labels) and not any(t.startswith("#4 car") for t in labels)


class _Predictor:
    def __init__(self, answer):
        self.answer, self.calls = answer, 0

    def __call__(self, crop):
        self.calls += 1
        return dict(self.answer)


class _TruckIsMotorbike(FakeDetector):
    def track_frame(self, frame, confidence=0.1):
        return [{**d, "class": "motorbike"} if d["id"] == 2 else d
                for d in super().track_frame(frame, confidence)]


@pytest.mark.parametrize("mode", [False, True])
def test_mode_velo_compte_le_velo_une_seule_fois(tmp_path, mode):
    cfg = scene_config(tmp_path, output={"save_video": False},
                       two_wheeler_check={"enabled": True, "count_bicycles_separately": mode})
    check = TwoWheelerCheck(_Predictor({"bicycle": 0.7}), max_checks=4, every_n_frames=3)
    result = AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=_TruckIsMotorbike(),
                             db_path=tmp_path / "hist.db", two_wheeler_check=check).run()
    assert result["total"] == 2                                      # jamais de double compte
    expected = {"car": 1, BICYCLE_CATEGORY: 1} if mode else {"car": 1, "motorbike": 1}
    assert result["by_class"] == expected
    assert result["quality"]["bicycle_mode"] is mode
    con = sqlite3.connect(tmp_path / "hist.db")
    try:
        (saved,) = con.execute("SELECT vehicle_class FROM vehicles WHERE track_id=2").fetchone()
        (by_class,) = con.execute("SELECT by_class_json FROM analyses").fetchone()
    finally:
        con.close()
    assert saved == (BICYCLE_CATEGORY if mode else "motorbike")
    assert json.loads(by_class) == expected                          # base = résultat = RAG
    with open(result["tracks_csv"], encoding="utf-8") as fh:
        assert {r["class"] for r in csv.DictReader(fh) if r["track_id"] == "2"} == {"motorbike"}


def test_mode_velo_sans_modele_externe_ne_change_rien(tmp_path):
    """Modèle externe absent : la vérification est désactivée (statut affiché),
    donc aucun vélo ne peut être compté à part."""
    cfg = scene_config(tmp_path, output={"save_video": False},
                       two_wheeler_check={"enabled": True, "model_path": "absent.pt",
                                          "count_bicycles_separately": True})
    result = AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=_TruckIsMotorbike(),
                             db_path=tmp_path / "hist.db").run()
    assert result["by_class"] == {"car": 1, "motorbike": 1}
    assert result["quality"]["bicycle_mode"] is False
    assert "absent" in result["quality"]["two_wheeler_check"]


def test_explication_et_rag_attribuent_le_velo_au_modele_externe(tmp_path):
    """Les réponses sur une analyse (assistant RAG, explicabilité) lisent la base :
    une catégorie « bicycle » y est attribuée au modèle externe, jamais à best.pt."""
    from src.database import Database
    from src.explainability import BICYCLE_MODE_LIMIT, CATEGORY_RULE, explain_analysis
    cfg = scene_config(tmp_path, output={"save_video": False},
                       two_wheeler_check={"enabled": True, "count_bicycles_separately": True})
    check = TwoWheelerCheck(_Predictor({"bicycle": 0.7}), max_checks=4, every_n_frames=3)
    result = AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=_TruckIsMotorbike(),
                             db_path=tmp_path / "hist.db", two_wheeler_check=check).run()
    db = Database(tmp_path / "hist.db")
    try:
        aid = result["analysis_id"]
        text = explain_analysis(db.get_analysis(aid), db.list_events(aid), db.list_vehicles(aid),
                                topics=("categories",)).render()
    finally:
        db.close()
    assert "bicycle : 1" in text or "bicycle: 1" in text, text
    assert BICYCLE_MODE_LIMIT.split(" : ")[0] in text and "EXTERNE" in text
    assert CATEGORY_RULE[:40] in text


def test_velo_suivi_non_compte_attribue_au_modele_externe():
    """Constaté au parcours réel (San Francisco, cycliste #354 non compté) : la
    liste des véhicules suivis affichait « bicycle » avec la source « YOLO
    best.pt ». Un vélo non compté doit aussi être attribué au modèle externe."""
    from src.explainability import BICYCLE_MODE_LIMIT, explain_analysis
    analysis = {"id": 1, "status": "completed", "frames_processed": 10, "total_frames": 10,
                "total_count": 1, "by_class_json": '{"car": 1}', "by_direction_json": '{"down": 1}',
                "video_path": "v.mp4", "config_json": "{}"}
    vehicles = [{"track_id": 1, "vehicle_class": "car", "counted": 1},
                {"track_id": 2, "vehicle_class": "bicycle", "counted": 0}]
    text = explain_analysis(analysis, [], vehicles, topics=("categories",)).render()
    line = next(ln for ln in text.splitlines() if "Véhicules suivis par catégorie" in ln)
    assert "bicycle : 1" in line and "modèle EXTERNE" in line
    assert text.count(BICYCLE_MODE_LIMIT[:60]) == 1
