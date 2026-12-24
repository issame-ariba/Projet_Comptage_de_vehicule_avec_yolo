"""Stockage local SQLite de l'historique (membre 4, F09).

Seul module du projet qui manipule sqlite3. Une instance = une connexion :
créer une instance par thread (le thread d'analyse et l'interface ont chacun
la leur). Le mode WAL permet à l'interface de lire pendant l'analyse.

Tables :
- analyses : une ligne par vidéo analysée (paramètres, statut, totaux) ;
- vehicles : une ligne par véhicule suivi (catégorie, sens, comptage, vitesses) ;
- events   : alertes potentielles et événements (feu rouge, vitesse, congestion).
"""
import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS analyses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video_path TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL DEFAULT 'running',      -- running|completed|stopped|error
    error_message TEXT,
    fps REAL, frame_count INTEGER, frames_processed INTEGER DEFAULT 0,
    width INTEGER, height INTEGER,
    model_path TEXT, model_classes_json TEXT, config_json TEXT,
    calibration_status TEXT, light_mode TEXT,
    total_count INTEGER DEFAULT 0, by_class_json TEXT, by_direction_json TEXT,
    output_video TEXT, tracks_csv TEXT
);
CREATE TABLE IF NOT EXISTS vehicles (
    analysis_id INTEGER NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
    track_id INTEGER NOT NULL,
    vehicle_class TEXT, first_time_s REAL, last_time_s REAL, direction TEXT,
    counted INTEGER DEFAULT 0, counted_time_s REAL,
    last_speed_kmh REAL, max_speed_kmh REAL, median_speed_kmh REAL,
    n_speed_samples INTEGER DEFAULT 0,
    PRIMARY KEY (analysis_id, track_id)
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    analysis_id INTEGER NOT NULL REFERENCES analyses(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    track_id INTEGER, vehicle_class TEXT,
    video_time_s REAL NOT NULL, frame_index INTEGER,
    speed_kmh REAL, speed_limit_kmh REAL, light_state TEXT,
    confidence REAL, snapshot_path TEXT, details_json TEXT,
    review_status TEXT NOT NULL DEFAULT 'à vérifier',
    created_at TEXT NOT NULL
);
-- Pas de doublon : un seul événement d'un type donné par véhicule et par analyse
-- (les événements sans véhicule, ex. congestion, ont track_id NULL et ne sont
-- pas concernés par cette contrainte).
CREATE UNIQUE INDEX IF NOT EXISTS ux_event_vehicle
    ON events(analysis_id, event_type, track_id) WHERE track_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_events_analysis ON events(analysis_id, event_type);
"""

REVIEW_STATUSES = ("à vérifier", "confirmé", "rejeté")

ORPHAN_MESSAGE = ("Analyse interrompue : le processus qui la réalisait s'est arrêté sans la "
                  "clôturer (arrêt forcé, plantage ou disque plein). Statut corrigé le {now} ; "
                  "les données enregistrées jusqu'à l'image {frames} sont conservées.")


def _process_signature(pid=None):
    """« pid:heure de création » du processus, pour reconnaître le propriétaire
    d'une analyse même si Windows réattribue plus tard le même PID."""
    import psutil
    pid = os.getpid() if pid is None else pid
    return f"{pid}:{psutil.Process(pid).create_time():.3f}"


def _owner_alive(owner):
    """Vrai si le processus noté dans `owner` existe toujours (même PID et même
    heure de création). Une valeur absente (anciennes versions) compte comme morte."""
    if not owner:
        return False
    import psutil
    try:
        pid = int(str(owner).split(":", 1)[0])
        return _process_signature(pid) == owner
    except (ValueError, psutil.Error):
        return False


def _now():
    return datetime.now().isoformat(timespec="seconds")


class Database:
    def __init__(self, path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, timeout=10)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        if self.path != ":memory:":
            self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.executescript(SCHEMA)
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(analyses)")}
        if "owner_process" not in cols:            # base créée par une version antérieure
            self.conn.execute("ALTER TABLE analyses ADD COLUMN owner_process TEXT")
        self.conn.commit()
        self.closed_orphans = self.close_orphan_analyses()

    def close_orphan_analyses(self):
        """Clôt les analyses restées « running » alors que leur processus n'existe
        plus (sinon elles restent affichées « en cours » pour toujours). Rien n'est
        supprimé : statut « error » et message explicatif. Les analyses d'un
        processus vivant (y compris celui-ci) ne sont pas touchées."""
        closed = []
        for row in self.conn.execute(
                "SELECT id, owner_process, frames_processed FROM analyses "
                "WHERE status='running'").fetchall():
            if _owner_alive(row["owner_process"]):
                continue
            self.conn.execute(
                "UPDATE analyses SET status='error', error_message=? "
                "WHERE id=? AND status='running'",
                (ORPHAN_MESSAGE.format(now=_now(), frames=row["frames_processed"] or 0),
                 row["id"]))
            closed.append(row["id"])
        if closed:
            self.conn.commit()
        return closed

    # ---------- analyses ----------
    def create_analysis(self, video_path, fps=None, frame_count=None, width=None, height=None,
                        model_path=None, model_classes=None, config=None,
                        calibration_status=None, light_mode=None):
        cur = self.conn.execute(
            """INSERT INTO analyses (video_path, started_at, fps, frame_count, width, height,
               model_path, model_classes_json, config_json, calibration_status, light_mode,
               owner_process)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (str(video_path), _now(), fps, frame_count, width, height,
             None if model_path is None else str(model_path),
             json.dumps(model_classes, ensure_ascii=False) if model_classes is not None else None,
             json.dumps(config, ensure_ascii=False) if config is not None else None,
             calibration_status, light_mode, _process_signature()))
        self.conn.commit()
        return cur.lastrowid

    def update_progress(self, analysis_id, frames_processed):
        self.conn.execute("UPDATE analyses SET frames_processed=? WHERE id=?",
                          (frames_processed, analysis_id))
        self.conn.commit()

    def finish_analysis(self, analysis_id, status, summary=None, frames_processed=None,
                        error_message=None, output_video=None, tracks_csv=None):
        if status not in ("completed", "stopped", "error"):
            raise ValueError(f"Statut final invalide : {status}")
        summary = summary or {}
        self.conn.execute(
            """UPDATE analyses SET finished_at=?, status=?, error_message=?,
               frames_processed=COALESCE(?, frames_processed),
               total_count=?, by_class_json=?, by_direction_json=?,
               output_video=COALESCE(?, output_video), tracks_csv=COALESCE(?, tracks_csv)
               WHERE id=?""",
            (_now(), status, error_message, frames_processed, summary.get("total", 0),
             json.dumps(summary.get("by_class", {}), ensure_ascii=False),
             json.dumps(summary.get("by_direction", {}), ensure_ascii=False),
             None if output_video is None else str(output_video),
             None if tracks_csv is None else str(tracks_csv), analysis_id))
        self.conn.commit()

    def list_analyses(self):
        return [dict(r) for r in self.conn.execute("SELECT * FROM analyses ORDER BY id DESC")]

    def get_analysis(self, analysis_id):
        row = self.conn.execute("SELECT * FROM analyses WHERE id=?", (analysis_id,)).fetchone()
        return dict(row) if row else None

    # ---------- événements ----------
    def insert_event(self, analysis_id, event, snapshot_path=None):
        """event : dict (ViolationEvent.to_dict()). Retourne l'id, ou None si
        l'événement existe déjà (doublon)."""
        cur = self.conn.execute(
            """INSERT OR IGNORE INTO events (analysis_id, event_type, track_id, vehicle_class,
               video_time_s, frame_index, speed_kmh, speed_limit_kmh, light_state, confidence,
               snapshot_path, details_json, review_status, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (analysis_id, event["event_type"], event.get("track_id"), event.get("vehicle_class"),
             float(event["timestamp"]), event.get("frame"), event.get("speed_kmh"),
             event.get("speed_limit_kmh"), event.get("light_state"), event.get("confidence"),
             None if snapshot_path is None else str(snapshot_path),
             json.dumps(event.get("details") or {}, ensure_ascii=False),
             event.get("review_status") or REVIEW_STATUSES[0], _now()))
        self.conn.commit()
        return cur.lastrowid if cur.rowcount else None

    def list_events(self, analysis_id=None, event_type=None, vehicle_class=None,
                    review_status=None, t_min=None, t_max=None):
        sql, args = "SELECT * FROM events WHERE 1=1", []
        for column, value in (("analysis_id", analysis_id), ("event_type", event_type),
                              ("vehicle_class", vehicle_class), ("review_status", review_status)):
            if value is not None:
                sql += f" AND {column}=?"
                args.append(value)
        if t_min is not None:
            sql += " AND video_time_s>=?"
            args.append(t_min)
        if t_max is not None:
            sql += " AND video_time_s<?"
            args.append(t_max)
        sql += " ORDER BY analysis_id, video_time_s, id"
        return [dict(r) for r in self.conn.execute(sql, args)]

    def set_review_status(self, event_id, status):
        if status not in REVIEW_STATUSES:
            raise ValueError(f"Statut de vérification parmi {REVIEW_STATUSES}.")
        self.conn.execute("UPDATE events SET review_status=? WHERE id=?", (status, event_id))
        self.conn.commit()

    # ---------- véhicules ----------
    def save_vehicles(self, analysis_id, rows):
        self.conn.executemany(
            """INSERT OR REPLACE INTO vehicles (analysis_id, track_id, vehicle_class,
               first_time_s, last_time_s, direction, counted, counted_time_s,
               last_speed_kmh, max_speed_kmh, median_speed_kmh, n_speed_samples)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            [(analysis_id, r["track_id"], r["vehicle_class"], r["first_time_s"],
              r["last_time_s"], r["direction"], int(bool(r["counted"])), r["counted_time_s"],
              r["last_speed_kmh"], r["max_speed_kmh"], r["median_speed_kmh"],
              r["n_speed_samples"]) for r in rows])
        self.conn.commit()

    def list_vehicles(self, analysis_id, vehicle_class=None):
        sql, args = "SELECT * FROM vehicles WHERE analysis_id=?", [analysis_id]
        if vehicle_class is not None:
            sql += " AND vehicle_class=?"
            args.append(vehicle_class)
        return [dict(r) for r in self.conn.execute(sql + " ORDER BY track_id", args)]

    def close(self):
        self.conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
