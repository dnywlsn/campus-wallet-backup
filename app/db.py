import os
import sqlite3
import time
from datetime import datetime

DB_PATH = "/data/catalogue.db"
LEASE_SECONDS = int(os.environ.get("LEASE_SECONDS", "20"))


def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = connect()
    conn.execute(
        """CREATE TABLE IF NOT EXISTS files (
            id TEXT PRIMARY KEY,
            filename TEXT NOT NULL,
            size INTEGER NOT NULL,
            sha256 TEXT NOT NULL,
            original_key TEXT NOT NULL,
            backup_key TEXT,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL
        )"""
    )
    # lease columns (old databases do not have them yet)
    for column in ["lease_until REAL", "attempts INTEGER DEFAULT 0"]:
        try:
            conn.execute("ALTER TABLE files ADD COLUMN " + column)
        except sqlite3.OperationalError:
            pass
    conn.commit()
    conn.close()


def add_file(file_id, filename, size, sha256, key):
    conn = connect()
    conn.execute(
        "INSERT INTO files (id, filename, size, sha256, original_key, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (file_id, filename, size, sha256, key, "uploaded", datetime.utcnow().isoformat()),
    )
    conn.commit()
    conn.close()


def get_file(file_id):
    conn = connect()
    row = conn.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def list_files():
    conn = connect()
    rows = conn.execute("SELECT * FROM files ORDER BY created_at").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def claim_job():
    # a job can be taken if it is new, or if its worker died and the lease ran out
    now = time.time()
    where = "(status = 'uploaded' OR (status = 'backing_up' AND (lease_until IS NULL OR lease_until < ?)))"
    conn = connect()
    row = conn.execute(
        "SELECT id FROM files WHERE " + where + " ORDER BY created_at LIMIT 1", (now,)
    ).fetchone()
    if row is None:
        conn.close()
        return None
    cur = conn.execute(
        "UPDATE files SET status = 'backing_up', lease_until = ?, attempts = attempts + 1 "
        "WHERE id = ? AND " + where,
        (now + LEASE_SECONDS, row["id"], now),
    )
    conn.commit()
    conn.close()
    if cur.rowcount == 1:
        return get_file(row["id"])
    return None


def finish_backup(file_id, backup_key, status):
    conn = connect()
    conn.execute(
        "UPDATE files SET backup_key = ?, status = ? WHERE id = ?",
        (backup_key, status, file_id),
    )
    conn.commit()
    conn.close()


def set_status(file_id, status):
    conn = connect()
    conn.execute("UPDATE files SET status = ? WHERE id = ?", (status, file_id))
    conn.commit()
    conn.close()
