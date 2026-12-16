"""Private metadata store. HTTP clients never receive keys, paths or originals."""

import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from pathlib import Path

DEFAULTS = {
    "mode": "balanced",
    "retention_days": 30,
    "originals": False,
    "excludes": [],
    "prices": [],
    "origins": [],
    "max_bytes": 2000000,
    "collect": [],
    "project": "local",
    "repository": "local",
    "session": "default",
}
SECRET = re.compile(
    r"(?i)-----BEGIN .*PRIVATE KEY|\b(?:AKIA[0-9A-Z]{16}|sk-[\w-]{12,}|gh[pousr]_\w{12,}|Bearer\s+\S+)|(?:password|passwd|secret|credential|token|api[_-]?key|authorization)[\"']?\s*[:=]\s*\S"
)
LABELS = ("provider", "model", "project", "repository", "session", "method")


def digest(data):
    return hashlib.sha256(data.encode()).hexdigest()


def label(value):
    if (
        not isinstance(value, str)
        or "://" in value
        or not re.fullmatch(r"[\w .@:/+-]{1,120}", value)
        or SECRET.search(value)
    ):
        raise ValueError("Use short non-sensitive identifiers")
    return value


def home():
    return (
        Path(os.environ.get("TOKENCOST_HOME", Path.home() / ".tokencost"))
        .expanduser()
        .resolve()
    )


def init():
    root = home()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name != "nt" and root.stat().st_mode & 0o077:
        raise ValueError("Use a private TOKENCOST_HOME directory (0700)")
    for name, text in [
        ("settings.json", json.dumps(DEFAULTS, indent=2)),
        ("key", secrets.token_urlsafe(32)),
    ]:
        try:
            with (root / name).open("x") as f:
                f.write(text + "\n")
        except FileExistsError:
            pass
    return root


class Store:
    def __init__(self):
        self.root = init()
        self.settings = {
            **DEFAULTS,
            **json.loads((self.root / "settings.json").read_text()),
        }
        if type(self.settings["originals"]) is not bool:
            raise ValueError("originals must be a boolean")
        if self.settings["mode"] not in ("conservative", "balanced", "aggressive"):
            raise ValueError("Invalid policy")
        self.db = sqlite3.connect(self.root / "events.sqlite", timeout=10)
        self.db.executescript("""
          PRAGMA secure_delete=ON;
          CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, ts REAL, body TEXT);
          CREATE INDEX IF NOT EXISTS by_time ON events(ts);
          CREATE TABLE IF NOT EXISTS originals(id TEXT PRIMARY KEY, ts REAL, body TEXT);
          CREATE TABLE IF NOT EXISTS files(root TEXT,path TEXT,stamp INTEGER,hash TEXT,outline TEXT,ts REAL,
                                           PRIMARY KEY(root,path));
          CREATE TABLE IF NOT EXISTS seen(scope TEXT,hash TEXT,ts REAL,PRIMARY KEY(scope,hash));
          CREATE TABLE IF NOT EXISTS state(name TEXT PRIMARY KEY,body TEXT);
        """)
        self.prune()

    def prune(self, clear=False):
        days = self.settings["retention_days"]
        if type(days) is not int or not 1 <= days <= 3650:
            raise ValueError("Invalid retention_days")
        cutoff = time.time() - days * 86400
        with self.db:
            for table in ("events", "originals", "files", "seen"):
                self.db.execute(
                    "DELETE FROM " + table + ("" if clear else " WHERE ts<?"),
                    () if clear else (cutoff,),
                )
            if clear:
                self.db.execute("DELETE FROM state")
            else:
                self.db.execute(
                    "DELETE FROM state WHERE name LIKE 'prefix:%' AND COALESCE(json_extract(body,'$.ts'),0)<?",
                    (cutoff,),
                )

    def scope(self, data):
        return {
            k: label(data.get(k) or self.settings[k])
            for k in ("session", "repository", "project")
        }

    def add(self, data, key=None):
        event = {**self.scope(data), **data}
        for field in LABELS:
            if field in event:
                label(event[field])
        event.setdefault("ts", time.time())
        uid = key or secrets.token_hex(16)
        with self.db:
            cursor = self.db.execute(
                "INSERT OR IGNORE INTO events VALUES(?,?,?)",
                (uid, event["ts"], json.dumps(event, allow_nan=False)),
            )
        return cursor.rowcount

    def events(self):
        return [
            json.loads(row[0])
            for row in self.db.execute("SELECT body FROM events ORDER BY ts")
        ]

    def remember(self, scope, key):
        with self.db:
            old = self.db.execute(
                "SELECT 1 FROM seen WHERE scope=? AND hash=?", (scope, key)
            ).fetchone()
            self.db.execute(
                "INSERT OR REPLACE INTO seen VALUES(?,?,?)", (scope, key, time.time())
            )
        return bool(old)

    def save_original(self, text):
        if SECRET.search(text):
            raise ValueError("Sensitive content")
        key = digest(text)
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO originals VALUES(?,?,?)",
                (key, time.time(), text),
            )
        return key

    def restore(self, key):
        row = self.db.execute(
            "SELECT body FROM originals WHERE id=?", (key,)
        ).fetchone()
        if not row:
            raise ValueError("Original unavailable or expired")
        return row[0]
