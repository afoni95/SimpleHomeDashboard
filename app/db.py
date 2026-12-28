"""SQLite-Datenbank: Schema, Migrationen, Einstellungen."""
import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("HOMEDASHBOARD_DATA", ROOT / "data"))

# Neue Version = neuer Eintrag am Ende. Bestehende Eintraege nie aendern.
MIGRATIONS = [
    """
    CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE users (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL UNIQUE COLLATE NOCASE,
        color TEXT NOT NULL,
        admin INTEGER NOT NULL DEFAULT 0,
        pin_salt BLOB NOT NULL,
        pin_hash BLOB NOT NULL
    );
    CREATE TABLE sessions (
        token_hash TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
        expires INTEGER NOT NULL
    );
    CREATE TABLE calendars (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL, url TEXT NOT NULL, color TEXT NOT NULL
    );
    CREATE TABLE todos (
        id INTEGER PRIMARY KEY, title TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE chores (
        id INTEGER PRIMARY KEY,
        title TEXT NOT NULL,
        points INTEGER NOT NULL,
        every INTEGER NOT NULL,
        unit TEXT NOT NULL,
        anchor TEXT NOT NULL,
        due TEXT NOT NULL
    );
    CREATE TABLE completions (
        id INTEGER PRIMARY KEY,
        chore_id INTEGER REFERENCES chores ON DELETE SET NULL,
        user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
        title TEXT NOT NULL,
        points INTEGER NOT NULL,
        due TEXT NOT NULL,
        done_at TEXT NOT NULL
    );
    CREATE INDEX completions_done_at ON completions (done_at);
    """,
    """
    CREATE TABLE meals (
        id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, ingredients TEXT NOT NULL
    );
    CREATE TABLE meal_plan (
        day TEXT NOT NULL, meal_id INTEGER NOT NULL REFERENCES meals ON DELETE CASCADE,
        PRIMARY KEY (day, meal_id)
    );
    CREATE TABLE shopping (
        id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0
    );
    """,
]


@contextmanager
def db():
    con = sqlite3.connect(DATA / "dashboard.db", timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        with con:
            yield con
    finally:
        con.close()


def init():
    DATA.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DATA / "dashboard.db", isolation_level=None)
    try:
        con.execute("PRAGMA journal_mode = WAL")
        version = con.execute("PRAGMA user_version").fetchone()[0]
        if 0 < version < len(MIGRATIONS):
            backup = DATA / f"backup-v{version}.db"
            backup.unlink(missing_ok=True)
            con.execute("VACUUM INTO ?", (str(backup),))
        for number, script in enumerate(MIGRATIONS[version:], version + 1):
            con.executescript(f"BEGIN; {script}; PRAGMA user_version = {number}; COMMIT;")
    finally:
        con.close()


def get_setting(key, default=None):
    with db() as con:
        row = con.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def set_setting(key, value):
    with db() as con:
        con.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, json.dumps(value)))
