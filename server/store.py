"""SQLite storage. One small file, no database server to install."""

import hashlib
import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

ENGINE = (Path(__file__).resolve().parent.parent / "engine" / "grasp_engine.py").read_bytes()
ENGINE_ID = hashlib.sha256(ENGINE).hexdigest()[:12]     # the same seed only gives the same viva on the same engine
DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"     # no look-alikes: 0/O, 1/I/L

SCHEMA = """
CREATE TABLE IF NOT EXISTS assignments (
  code TEXT PRIMARY KEY, key_hash TEXT NOT NULL, title TEXT NOT NULL, description TEXT NOT NULL,
  checks TEXT NOT NULL, seconds INTEGER NOT NULL, max_attempts INTEGER NOT NULL,
  sample INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS attempts (
  id TEXT PRIMARY KEY, token_hash TEXT NOT NULL,
  code TEXT NOT NULL REFERENCES assignments(code) ON DELETE CASCADE,
  name TEXT NOT NULL, roll TEXT NOT NULL, source TEXT NOT NULL, seed TEXT NOT NULL,
  engine TEXT NOT NULL,
  answers TEXT NOT NULL DEFAULT '{}', explanation TEXT NOT NULL DEFAULT '[]',
  claimed INTEGER, note TEXT NOT NULL DEFAULT '', reviewed INTEGER NOT NULL DEFAULT 0,
  created REAL NOT NULL, finished REAL
);
CREATE INDEX IF NOT EXISTS attempts_by_code ON attempts(code, roll);
CREATE TABLE IF NOT EXISTS usage (day TEXT, who TEXT, what TEXT, n INTEGER, PRIMARY KEY (day, who, what));
"""


def digest(secret):
    return hashlib.sha256(secret.encode()).hexdigest()


def matches(secret, stored):
    return secrets.compare_digest(digest(secret or ""), stored)


def new_code():
    return "".join(secrets.choice(ALPHABET) for _ in range(6))


@contextmanager
def db():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DATA_DIR / "truegrasp.db", timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        with con:
            yield con
    finally:
        con.close()


def init():
    with db() as con:
        con.execute("PRAGMA journal_mode = WAL")
        con.executescript(SCHEMA)


def add_assignment(con, title, description, checks, seconds, max_attempts, sample=False):
    key = secrets.token_urlsafe(18)
    while True:
        code = new_code()
        if not con.execute("SELECT 1 FROM assignments WHERE code = ?", (code,)).fetchone():
            break
    con.execute("INSERT INTO assignments VALUES (?,?,?,?,?,?,?,?,?)",
                (code, digest(key), title, description, checks, seconds, max_attempts, int(sample), time.time()))
    return code, key


def add_attempt(con, code, name, roll, source, seed=None, **extra):
    attempt, token = secrets.token_hex(8), secrets.token_urlsafe(18)
    row = {"id": attempt, "token_hash": digest(token), "code": code, "name": name, "roll": roll, "source": source,
           "seed": seed or secrets.token_hex(6), "engine": ENGINE_ID, "created": time.time(), **extra}
    con.execute("INSERT INTO attempts (%s) VALUES (%s)" % (", ".join(row), ", ".join("?" * len(row))), list(row.values()))
    return attempt, token, row["seed"]


def spend(con, who, what, limit):
    """Count one use today. False when `who` has already reached the limit."""
    day = time.strftime("%Y-%m-%d", time.gmtime())
    row = con.execute("SELECT n FROM usage WHERE day=? AND who=? AND what=?", (day, who, what)).fetchone()
    if row and row["n"] >= limit:
        return False
    con.execute("INSERT INTO usage VALUES (?,?,?,1) ON CONFLICT(day, who, what) DO UPDATE SET n = n + 1", (day, who, what))
    con.execute("DELETE FROM usage WHERE day < ?", (day,))
    return True


def attempt_json(row):
    return {"id": row["id"], "name": row["name"], "roll": row["roll"], "source": row["source"], "seed": row["seed"], "engine": row["engine"],
            "answers": json.loads(row["answers"]), "explanation": json.loads(row["explanation"]),
            "claimed": row["claimed"], "note": row["note"], "reviewed": bool(row["reviewed"]),
            "created": row["created"], "finished": row["finished"]}
