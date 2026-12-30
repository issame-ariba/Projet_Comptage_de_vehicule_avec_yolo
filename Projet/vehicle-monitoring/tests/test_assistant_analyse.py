"""Questions sur les RÉSULTATS d'une analyse (assistant + explicabilité).

Les réponses attendues sont relues dans la base produite par la chaîne
complète sur la scène SYNTHÉTIQUE (tests/synthetic.py) : rien n'est codé en dur
côté résultats. Avant cette correction, « Combien de véhicules ont été
comptés ? » partait dans la seule recherche documentaire, sans aucun chiffre
de l'analyse.
"""
import json

import pytest

from config import DEFAULT_CONFIG
from src import assistant, rag
from src import explainability as xai
from src.database import Database
from src.main import AnalysisSession
from tests.synthetic import FakeDetector, make_video, scene_config

RULES_MD = """# Règles du prototype

## Feu rouge
Une alerte de passage au feu rouge exige le franchissement de la ligne d'arrêt pendant un feu rouge.

## Vitesse et calibration
Avec une calibration non vérifiée, la vitesse est une estimation ; l'alerte est indicative.
"""


@pytest.fixture
def setup(tmp_path):
    cfg = scene_config(tmp_path)
    AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=FakeDetector()).run()
    (tmp_path / "regles.md").write_text(RULES_MD, encoding="utf-8")
    (tmp_path / "sources.json").write_text(json.dumps(
        {"sources": [{"path": str(tmp_path / "regles.md"), "category": "technique"}]}), encoding="utf-8")
    rag_cfg = dict(DEFAULT_CONFIG["rag"], manifest=str(tmp_path / "sources.json"),
                   index_dir=str(tmp_path / "index"))
    index = rag.RagIndex.build(rag_cfg, tmp_path)
    db = Database(cfg["output"]["db_path"])
    yield db, index, tmp_path
    db.close()


@pytest.mark.parametrize("question, topics", [
    ("Combien de véhicules ont été comptés ?", ("comptage",)),
    ("Quelles catégories ont été détectées ?", ("categories",)),
    ("Quelles alertes ont été générées ?", ("alertes",)),
    ("Y a-t-il eu des excès de vitesse ?", ("alertes", "vitesse")),
    ("Fais le bilan de la scène", xai.ANALYSIS_TOPICS),
    # questions de règle ou de fonctionnement : documentation seulement
    ("Quelle est la règle du feu rouge ?", ()),
    ("Comment fonctionne le comptage ?", ()),
    ("Quel est le seuil de vitesse ?", ()),
])
def test_themes_des_questions(question, topics):
    assert assistant.analysis_topics(question) == topics


def test_combien_de_vehicules_comptes_depuis_la_base(setup):
    db, index, _ = setup
    analysis = db.list_analyses()[0]
    reply = assistant.ask("Combien de véhicules ont été comptés ?", db, index)
    assert len(reply.facts) == 1
    text = reply.render()
    assert f"Véhicules comptés (ligne de comptage) : {analysis['total_count']}" in text
    for cls, n in json.loads(analysis["by_class_json"]).items():
        assert f"{cls} : {n}" in text
    assert f"analyse n° {analysis['id']}" in text                  # source citée
    assert reply.documents is None and "données réelles" in reply.documents_note


def test_quelles_alertes_avec_nature_et_regles_citees(setup):
    db, index, _ = setup
    analysis = db.list_analyses()[0]
    events = db.list_events(analysis_id=analysis["id"])
    assert events                                                    # la scène en produit
    reply = assistant.ask("Quelles alertes ont été générées ?", db, index)
    text = reply.render()
    assert f"Alertes enregistrées : {len(events)} (" in text
    for e in events:
        assert f"Alerte n° {e['id']} :" in text and f"ID {e['track_id']}" in text
    assert "Nature des alertes" in text and "POTENTIELLE" in text
    assert reply.documents is not None and reply.documents.sources   # règles citées depuis le RAG
    assert all(h.chunk.source.endswith("regles.md") for h in reply.documents.sources)


def test_categories_avec_limite_du_modele(setup):
    db, index, _ = setup
    analysis = db.list_analyses()[0]
    reply = assistant.ask("Quelles catégories de véhicules ont été détectées ?", db, index)
    text = reply.render()
    assert f"({len(db.list_vehicles(analysis['id']))} identifiants)" in text
    assert xai.MODEL_CLASSES_LIMIT in text


def test_analyse_choisie_dans_l_interface(setup):
    db, index, _ = setup
    aid = db.list_analyses()[0]["id"]
    reply = assistant.ask("Combien de véhicules ont été comptés ?", db, index, analysis_id=aid)
    assert reply.facts[0].title.startswith(f"Analyse n° {aid} ")
    absent = assistant.ask("Combien de véhicules dans l'analyse 999 ?", db, index)
    assert absent.facts == [] and "Aucune analyse n° 999" in absent.facts_note


def test_reponse_honnete_sans_aucune_analyse(tmp_path):
    with Database(tmp_path / "vide.db") as db:
        reply = assistant.ask("Combien de véhicules ont été comptés ?", db, None)
    assert reply.facts == [] and "Aucune analyse n'est enregistrée" in reply.facts_note


def test_question_de_regle_sans_chiffres_d_analyse(setup):
    db, index, _ = setup
    reply = assistant.ask("Quelle est la règle du feu rouge ?", db, index)
    assert reply.facts == [] and reply.documents is not None


# --------------------------------------------------------------- vitesse indisponible
def _rows(points, dt=0.1):
    return [{"track_id": 5, "frame": i, "time_s": i * dt, "class": "car", "confidence": 0.8,
             "bbox": [x - 10, y - 20, x + 10, y], "direction": "down", "speed_kmh": None,
             "counted": False, "calibration_status": "unverified"} for i, (x, y) in enumerate(points)]


CAL = {"calibration": {"image_points": [[0, 100], [200, 100], [200, 200], [0, 200]],
                       "width_m": 7.0, "length_m": 20.0}}


def test_raison_d_une_vitesse_indisponible():
    inside_long = _rows([(100, 150)] * 10)                        # 0,9 s dans la zone
    assert "NON calibrée" in xai.speed_unavailable_reason(inside_long, {"calibration": None})
    assert "jamais entré" in xai.speed_unavailable_reason(_rows([(100, 50)] * 10), CAL)
    assert "0,5 s" in xai.speed_unavailable_reason(_rows([(100, 150)] * 3), CAL)
    assert "estimateur" in xai.speed_unavailable_reason(inside_long, CAL)
    assert "inconnue" in xai.speed_unavailable_reason(inside_long, None)
    summary = xai.track_summary(_rows([(100, 50)] * 4), "unverified", CAL).render()
    assert "Vitesse : non disponible — le point au sol du véhicule n'est jamais entré" in summary


def test_changement_de_classe_signale_comme_incertitude():
    rows = _rows([(100, 150)] * 4)
    rows[2]["class"] = "motorbike"
    text = xai.track_summary(rows, "masked", CAL).render()
    assert "car : 3, motorbike : 1" in text and "le modèle hésite" in text
    assert xai.MODEL_CLASSES_LIMIT in text


# --- Audit du 25/12/2026 : attribut demandé mais non enregistré (défaut D1) ---
# Avant correction, « Quelle est la marque de la voiture rouge comptée en premier ? »
# recevait les chiffres de l'analyse avec « Réponse tirée des données réelles »,
# sans dire que la marque n'est pas enregistrée (docs/audit_fiabilite_25122026).

@pytest.mark.parametrize("question, attribute", [
    ("Quelle est la marque de la voiture rouge comptée en premier ?", "la marque"),
    ("Quelle est la plaque d'immatriculation du véhicule 1 ?", "la plaque d'immatriculation"),
    ("De quelle couleur est le camion ?", "la couleur"),
    ("Qui était le conducteur du véhicule ID 2 ?", "le conducteur"),
])
def test_attribut_non_enregistre_signale(setup, question, attribute):
    db, index, _ = setup
    reply = assistant.ask(question, db, index)
    text = reply.render()
    assert text.startswith("Information non enregistrée")
    assert attribute in reply.unrecorded_note
    assert "Aucune réponse n'est donnée sur ce point" in text


@pytest.mark.parametrize("question", [
    "Combien de véhicules ont été comptés ?",
    "Quelle est la règle du feu rouge ?",          # « rouge » seul ne déclenche rien
    "Quelles catégories ont été détectées ?",
])
def test_pas_de_mention_pour_une_question_ordinaire(setup, question):
    db, index, _ = setup
    reply = assistant.ask(question, db, index)
    assert reply.unrecorded_note == ""
    assert "Information non enregistrée" not in reply.render()
