"""Analyses restées « running » après la mort de leur processus (analyses 15 et
20 de results/tests_nouvelles_videos : processus arrêtés pendant que le disque
était plein). Elles doivent être closes à la réouverture de la base, sans rien
perdre, et ne plus apparaître « en cours »."""
import sqlite3
import subprocess
import sys

from src import database
from src.database import Database, _process_signature
from src.explainability import explain_analysis
from src.interface import analysis_status_fr


def _orphan(db, owner, frames=351):
    aid = db.create_analysis("video.mp4", fps=25, frame_count=913)
    db.update_progress(aid, frames)
    db.conn.execute("UPDATE analyses SET owner_process=? WHERE id=?", (owner, aid))
    db.save_vehicles(aid, [{"track_id": 3, "vehicle_class": "car", "first_time_s": 0.5,
                            "last_time_s": 2.0, "direction": "down", "counted": 1,
                            "counted_time_s": 1.0, "last_speed_kmh": None, "max_speed_kmh": None,
                            "median_speed_kmh": None, "n_speed_samples": 0}])
    db.insert_event(aid, {"event_type": "speeding", "track_id": 3, "timestamp": 1.0})
    db.conn.commit()
    return aid


def test_analyse_du_processus_courant_reste_en_cours(tmp_path):
    path = tmp_path / "h.db"
    with Database(path) as db:
        aid = db.create_analysis("video.mp4")
    with Database(path) as db:
        assert db.closed_orphans == []
        assert db.get_analysis(aid)["status"] == "running"


def test_analyse_sans_proprietaire_est_close_sans_perte(tmp_path):
    path = tmp_path / "h.db"
    with Database(path) as db:
        aid = _orphan(db, None)
    with Database(path) as db:
        assert db.closed_orphans == [aid]
        a = db.get_analysis(aid)
        assert a["status"] == "error"
        assert a["error_message"].startswith("Analyse interrompue")
        assert "351" in a["error_message"]
        assert a["frames_processed"] == 351
        assert a["finished_at"] is None              # fin réelle inconnue : pas inventée
        assert len(db.list_vehicles(aid)) == 1
        assert len(db.list_events(aid)) == 1
        assert analysis_status_fr(a) == "interrompue"


def test_processus_termine_et_pid_reutilise(tmp_path):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        dead_owner = _process_signature(child.pid)
    finally:
        child.kill()
        child.wait()
    path = tmp_path / "h.db"
    with Database(path) as db:
        dead = _orphan(db, dead_owner)
        # même PID que ce processus mais autre heure de création : PID réattribué
        reused = _orphan(db, f"{_process_signature().split(':')[0]}:1.000")
        alive = _orphan(db, _process_signature())
    with Database(path) as db:
        assert sorted(db.closed_orphans) == sorted([dead, reused])
        assert db.get_analysis(alive)["status"] == "running"


def test_ancienne_base_sans_colonne_est_migree(tmp_path):
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    old_schema = database.SCHEMA  # le schéma actuel ne contient pas owner_process
    assert "owner_process" not in old_schema
    con.executescript(old_schema)
    con.execute("INSERT INTO analyses (video_path, started_at, status, frames_processed) "
                "VALUES ('v.mp4', '2026-12-24T13:43:45', 'running', 601)")
    con.commit()
    con.close()
    with Database(path) as db:
        a = db.get_analysis(1)
        assert "owner_process" in a
        assert a["status"] == "error" and "601" in a["error_message"]


def test_analyses_terminees_non_modifiees(tmp_path):
    path = tmp_path / "h.db"
    with Database(path) as db:
        aid = db.create_analysis("video.mp4")
        db.finish_analysis(aid, "completed", {"total": 4})
        db.conn.execute("UPDATE analyses SET owner_process=NULL WHERE id=?", (aid,))
        db.conn.commit()
    with Database(path) as db:
        assert db.closed_orphans == []
        assert db.get_analysis(aid)["status"] == "completed"


def test_explication_signale_une_analyse_interrompue(tmp_path):
    with Database(tmp_path / "h.db") as db:
        aid = _orphan(db, None)
    with Database(tmp_path / "h.db") as db:
        e = explain_analysis(db.get_analysis(aid), [], [])
    text = e.render()
    assert "interrompue" in text
    assert "pas traité toute la vidéo" in text
