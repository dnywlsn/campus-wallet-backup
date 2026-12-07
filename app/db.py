import sqlite3
from datetime import datetime

DB_PATH = "/data/catalogue.db"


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
