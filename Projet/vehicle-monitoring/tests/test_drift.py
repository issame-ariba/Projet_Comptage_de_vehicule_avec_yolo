"""Surveillance du modèle : dérive des images reçues et package."""
import json
from pathlib import Path

from src.drift import REFERENCE, drift_report
from src.monitoring import RequestStats, log_analysis

ROOT = Path(__file__).resolve().parents[1]


def test_derive_signalee(tmp_path):
    reference = json.loads(REFERENCE.read_text(encoding="utf-8"))
    normal = {k: reference[k]["mean"] for k in ("luminosite", "contraste", "nettete")}
    nuit = {**normal, "luminosite": 20.0}
    assert not any(r["drift"] for r in drift_report(reference, [normal]).values())
    assert drift_report(reference, [nuit])["luminosite"]["drift"]


def test_journal_et_compteurs(tmp_path):
    log_analysis({"total": 3}, tmp_path / "a.jsonl")
    assert json.loads((tmp_path / "a.jsonl").read_text(encoding="utf-8"))["total"] == 3
    stats = RequestStats()
    stats.record(500, 10)
    assert stats.summary()["errors"] == 1


def test_fiche_du_modele():
    fiche = (ROOT / "docs" / "model_card.md").read_text(encoding="utf-8")
    for titre in ("Usage prévu", "Données", "Performances", "Limites"):
        assert f"## {titre}" in fiche
