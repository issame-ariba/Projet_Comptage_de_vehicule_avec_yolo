"""Non-régression : une analyse interrompue par une erreur d'écriture (disque
plein, constaté le 24/12/2026 pendant le parcours réel de l'interface) doit
être close « error » dans l'historique, avec son message, et ne jamais rester
« running ».

Données SYNTHÉTIQUES (tests/synthetic.py) ; l'erreur disque est simulée."""
import errno

import pytest

from src import main
from src.database import Database
from src.main import AnalysisSession
from tests.synthetic import FakeDetector, make_video, scene_config

DISK_FULL = OSError(errno.ENOSPC, "No space left on device")


class _FailingClose:
    """Fichier dont la fermeture échoue comme sur un disque plein (le vrai
    fichier est quand même fermé, pour ne laisser aucune ressource ouverte)."""

    def __init__(self, f):
        self._f = f

    def __getattr__(self, name):
        return getattr(self._f, name)

    def close(self):
        self._f.close()
        raise DISK_FULL


def _failing_open(*args, **kwargs):
    return _FailingClose(open(*args, **kwargs))


class _DiskFullDetector(FakeDetector):
    def __init__(self, fail_at):
        super().__init__()
        self.fail_at, self.n = fail_at, 0

    def track_frame(self, frame, confidence=0.1):
        self.n += 1
        if self.n == self.fail_at:
            raise DISK_FULL
        return super().track_frame(frame, confidence)


def _status(cfg, analysis_id):
    with Database(cfg["output"]["db_path"]) as db:
        return db.get_analysis(analysis_id)


def test_erreur_puis_fermeture_impossible_analyse_close_en_erreur(tmp_path, monkeypatch):
    cfg = scene_config(tmp_path, output={"save_video": False})
    monkeypatch.setattr(main, "open", _failing_open, raising=False)
    session = AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=_DiskFullDetector(6))
    with pytest.raises(OSError) as info:
        session.run()
    assert info.value.errno == errno.ENOSPC            # l'erreur d'origine est propagée
    row = _status(cfg, session.analysis_id)
    assert row["status"] == "error"                    # et non « running »
    assert "No space left" in row["error_message"]
    assert row["frames_processed"] == 5


def test_seule_la_fermeture_echoue_resultat_en_erreur(tmp_path, monkeypatch):
    cfg = scene_config(tmp_path, output={"save_video": False})
    monkeypatch.setattr(main, "open", _failing_open, raising=False)
    session = AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=FakeDetector())
    result = session.run()
    assert result["status"] == "error"                 # pas « completed » : tracks.csv incomplet
    row = _status(cfg, result["analysis_id"])
    assert row["status"] == "error" and "No space left" in row["error_message"]


def test_enregistrement_des_vehicules_impossible_analyse_close(tmp_path, monkeypatch):
    cfg = scene_config(tmp_path, output={"save_video": False})

    def refuse(self, analysis_id, rows):
        raise DISK_FULL
    monkeypatch.setattr(Database, "save_vehicles", refuse)
    session = AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=FakeDetector())
    result = session.run()
    assert result["status"] == "error"
    row = _status(cfg, result["analysis_id"])
    assert row["status"] == "error" and "No space left" in row["error_message"]


def test_analyse_normale_toujours_terminee(tmp_path):
    cfg = scene_config(tmp_path, output={"save_video": False})
    result = AnalysisSession(make_video(tmp_path / "scene.mp4"), cfg, detector=FakeDetector()).run()
    row = _status(cfg, result["analysis_id"])
    assert result["status"] == row["status"] == "completed" and row["error_message"] is None
