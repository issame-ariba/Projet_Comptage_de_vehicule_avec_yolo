"""Notions des TP qui n'avaient pas encore de test (vérification du 30/12/2026) :
TP3 (interface Streamlit), TP4 (package Python), TP5 (reçus DVC)."""
import hashlib
import importlib
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------- TP3 : Streamlit
def test_interface_streamlit_s_affiche_sans_lancer_d_analyse(monkeypatch):
    # 31/12 : l'analyse locale est passée de la barre latérale au mode « Locale » de
    # l'onglet Prédiction (la barre latérale sert désormais à la connexion à l'API).
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("VEHICULES_API_URL", "http://127.0.0.1:9")   # aucune API : port fermé
    app = AppTest.from_file(str(ROOT / "ui" / "app.py"), default_timeout=120).run()
    assert not app.exception
    assert app.title[0].value == "Comptage de véhicules avec YOLO"
    assert "result" not in app.session_state  # rien n'a été lancé (les formulaires ont un état)
    app.segmented_control[0].set_value("Locale").run()
    assert not app.exception
    assert "Lancer l'analyse" in [b.label for b in app.button]
    app.radio[0].set_value("Ma vidéo").run()
    assert not app.exception
    lancer = next(b for b in app.button if b.label == "Lancer l'analyse")
    assert lancer.disabled                                          # aucune vidéo envoyée


# ---------------------------------------------------------------- TP4 : package
def test_package_declare_version_commande_et_extras():
    meta = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = meta["project"]
    attr = meta["tool"]["setuptools"]["dynamic"]["version"]["attr"]        # src.__version__
    module, name = attr.rsplit(".", 1)
    version = getattr(importlib.import_module(module), name)
    assert version.count(".") == 2 and all(p.isdigit() for p in version.split("."))
    target = project["scripts"]["comptage-vehicules"]                     # src.main:main
    module, func = target.split(":")
    assert callable(getattr(importlib.import_module(module), func))
    assert set(project["optional-dependencies"]) >= {"api", "ui", "mlops", "dev"}
    assert any(d.startswith("fastapi") for d in project["optional-dependencies"]["api"])
    assert any(d.startswith("mlflow") for d in project["optional-dependencies"]["mlops"])
    # 31/12 : « ui » ajouté, le client de l'API (ui/client.py) est livré avec la roue
    assert meta["tool"]["setuptools"]["packages"]["find"]["include"] == ["src*", "api*", "ui*"]


# ---------------------------------------------------------------- TP5 : DVC
RECEIPTS = sorted(list((ROOT / "data").glob("*.dvc")) + list((ROOT / "models").glob("*.dvc")))


def test_les_donnees_suivies_par_dvc_sont_hors_de_git():
    assert RECEIPTS, "aucun reçu DVC"
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "models/*.pt" in ignored and "data/*" in ignored and "!data/*.dvc" in ignored
    for receipt in RECEIPTS:
        out = yaml.safe_load(receipt.read_text(encoding="utf-8"))["outs"][0]
        assert out["hash"] == "md5" and len(out["md5"].removesuffix(".dir")) == 32
        assert out["path"] == receipt.name.removesuffix(".dvc")


def test_le_recu_dvc_du_modele_correspond_au_fichier():
    receipt = ROOT / "models" / "best_5classes_v1.pt.dvc"
    model = receipt.with_suffix("")
    if not model.exists():
        pytest.skip("modèle absent (clone neuf : dvc pull)")
    out = yaml.safe_load(receipt.read_text(encoding="utf-8"))["outs"][0]
    assert hashlib.md5(model.read_bytes()).hexdigest() == out["md5"]
    assert model.stat().st_size == out["size"]
