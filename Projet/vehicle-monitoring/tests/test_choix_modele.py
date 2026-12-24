"""Choix du modèle de détection dans l'interface (src/app_settings.py)."""
import json

from src import app_settings


def test_par_defaut_le_modele_de_la_configuration(tmp_path):
    settings = app_settings.load(tmp_path / "absent.json")
    assert settings["detection_model"] == ""
    cfg = {"model_path": "models/best.pt"}
    assert app_settings.session_config(cfg, settings)["model_path"] == "models/best.pt"


def test_modele_choisi_applique_seulement_s_il_existe(tmp_path):
    model = tmp_path / "autre.pt"
    model.write_bytes(b"x")
    cfg = {"model_path": "models/best.pt"}
    out = app_settings.session_config(cfg, {"detection_model": str(model)})
    assert out["model_path"] == str(model)
    assert cfg["model_path"] == "models/best.pt"            # configuration non modifiée
    gone = app_settings.session_config(cfg, {"detection_model": str(tmp_path / "disparu.pt")})
    assert gone["model_path"] == "models/best.pt"


def test_preference_enregistree_et_relue(tmp_path):
    path = tmp_path / "s.json"
    app_settings.save({**app_settings.DEFAULTS, "detection_model": "models/best_5classes_v1.pt"}, path)
    assert app_settings.load(path)["detection_model"] == "models/best_5classes_v1.pt"
    path.write_text(json.dumps({"detection_model": 3}), encoding="utf-8")     # valeur invalide
    assert app_settings.load(path)["detection_model"] == ""


def test_liste_des_modeles_best_pt_en_premier(tmp_path):
    for name in ("zeta.pt", "best.pt", "best_5classes_v1.pt"):
        (tmp_path / name).write_bytes(b"x")
    (tmp_path / "best_5classes_v1.json").write_text(
        json.dumps({"label": "5 classes (dataset v2)", "classes_note": "bus, car, motorbike, truck, bicycle"}),
        encoding="utf-8")
    models = app_settings.available_models(tmp_path)
    assert [m[0].split("/")[-1].split("\\")[-1] for m in models] == ["best.pt", "best_5classes_v1.pt", "zeta.pt"]
    assert models[1][1] == "5 classes (dataset v2)"
    assert models[0][1] == "best.pt"


def test_note_des_classes_suit_le_modele(tmp_path):
    from src.interface import MODEL_CLASSES_NOTE, model_classes_note
    assert model_classes_note("models/best.pt") == MODEL_CLASSES_NOTE
    pt = tmp_path / "m5.pt"
    pt.write_bytes(b"x")
    (tmp_path / "m5.json").write_text(json.dumps({"classes_note": "5 classes dont bicycle"}), encoding="utf-8")
    assert model_classes_note(str(pt)) == "5 classes dont bicycle"
    assert "inconnu.pt" in model_classes_note(str(tmp_path / "inconnu.pt"))
