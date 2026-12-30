"""Entraînement suivi par MLflow et fichiers Docker (sans Docker ni MLflow)."""
from pathlib import Path

from tools.entrainer_mlflow import data_md5, main

ROOT = Path(__file__).resolve().parents[1]


def test_empreinte_change_avec_les_annotations(tmp_path):
    data = tmp_path / "data.yaml"
    data.write_text("nc: 1\n", encoding="utf-8")
    label = tmp_path / "train" / "a.txt"
    label.parent.mkdir()
    label.write_text("0 0.5 0.5 0.1 0.1\n", encoding="utf-8")
    avant = data_md5(data)
    assert data_md5(data) == avant
    (tmp_path / "train" / "labels.cache").write_bytes(b"cache")   # ignoré
    assert data_md5(data) == avant
    label.write_text("0 0.4 0.4 0.1 0.1\n", encoding="utf-8")
    assert data_md5(data) != avant


def test_jeu_de_donnees_absent(tmp_path, capsys):
    assert main(["--data", str(tmp_path / "absent.yaml")]) == 2
    assert "introuvable" in capsys.readouterr().err


def test_ports_publies_sur_ce_pc_seulement():
    compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")
    ports = [line for line in compose.splitlines() if line.strip().startswith('- "') and ":" in line]
    assert ports and all('"127.0.0.1:' in line for line in ports)
