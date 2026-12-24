"""Local desktop metadata. Android remains authoritative for installed apps."""

from contextlib import closing
import os
from pathlib import Path
import sqlite3
import time


def database_path():
    base = Path(os.environ.get("XDG_DATA_HOME", ""))
    if not base.is_absolute():
        base = Path.home() / ".local" / "share"
    return base / "playdroid" / "library.sqlite3"


def library(path, *, apps=None, favorite=None, launched=None, note=None):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=2)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            db.execute("""CREATE TABLE apps (
                package TEXT PRIMARY KEY, label TEXT NOT NULL,
                favorite INTEGER NOT NULL DEFAULT 0, last_requested_at INTEGER,
                test_note TEXT, installed INTEGER NOT NULL DEFAULT 1
            )""")
            db.execute("PRAGMA user_version = 1")
        elif version != 1:
            raise sqlite3.DatabaseError("Unsupported library version")
        if apps is not None:
            db.execute("UPDATE apps SET installed = 0")
            db.executemany("""INSERT INTO apps (package, label) VALUES (:package, :label)
                ON CONFLICT(package) DO UPDATE SET label=excluded.label, installed=1""", apps)
        if favorite:
            db.execute("UPDATE apps SET favorite = NOT favorite WHERE package=?", (favorite,))
        if launched:
            db.execute("UPDATE apps SET last_requested_at=? WHERE package=?", (time.time_ns(), launched))
        if note is not None:
            package, text = note
            db.execute("UPDATE apps SET test_note=? WHERE package=?", (text or None, package))
        return [dict(row) for row in db.execute(
            "SELECT * FROM apps WHERE installed=1 ORDER BY label COLLATE NOCASE, package"
        )]
