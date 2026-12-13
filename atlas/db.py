"""SQLite persistence layer (stdlib sqlite3, WAL, FTS5).

ATLAS 2.0 integrity contract: compound writes run inside
``Database.transaction()`` so a crash cannot leave half an operation
persisted; startup verifies integrity and repairs FTS divergence left by
older versions; a corrupt database fails loudly with recovery guidance and
an unexpectedly empty file is flagged, never silently treated as fresh.
All SQL is parameterised.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL CHECK (kind IN ('fact','hypothesis','conclusion','experience')),
    subject TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '',
    confidence REAL NOT NULL DEFAULT 0.5,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','superseded','retracted')),
    dedupe_key TEXT UNIQUE,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(title, body, subject);
CREATE TABLE IF NOT EXISTS nodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    label TEXT NOT NULL UNIQUE,
    type TEXT NOT NULL DEFAULT 'concept',
    props TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS edges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    src INTEGER NOT NULL REFERENCES nodes(id),
    dst INTEGER NOT NULL REFERENCES nodes(id),
    relation TEXT NOT NULL,
    props TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL,
    UNIQUE(src, dst, relation)
);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    goal TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'general',
    status TEXT NOT NULL DEFAULT 'pending',
    result TEXT NOT NULL DEFAULT '',
    idempotency_key TEXT UNIQUE,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL REFERENCES tasks(id),
    agent TEXT NOT NULL,
    action TEXT NOT NULL,
    depends_on TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'pending',
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 2,
    result TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    payload TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS child_processes (
    pid INTEGER PRIMARY KEY,
    command TEXT NOT NULL DEFAULT '',
    started_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS research_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    question TEXT NOT NULL,
    report TEXT NOT NULL,
    sources TEXT NOT NULL DEFAULT '[]',
    sufficient INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
"""


def now() -> float:
    return time.time()


_MIGRATIONS = {
    "memories": {"dedupe_key": "TEXT"},
    "tasks": {"idempotency_key": "TEXT"},
    "steps": {"duration_ms": "REAL DEFAULT 0", "root_cause": "TEXT DEFAULT ''",
              "max_attempts": "INTEGER NOT NULL DEFAULT 2"},
}
_UNIQUE_INDEXES = (
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_memories_dedupe"
    " ON memories(dedupe_key) WHERE dedupe_key IS NOT NULL",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_tasks_idempotency"
    " ON tasks(idempotency_key) WHERE idempotency_key IS NOT NULL",
)


class DatabaseError(RuntimeError):
    """Raised when the database cannot be opened safely."""


class IdempotencyConflictError(RuntimeError):
    """An idempotency/dedupe key was reused with incompatible data.

    Equivalent retries return the original record; reusing the key for a
    different payload is a client conflict (HTTP 409), never a silent
    return of the wrong record and never a leaked sqlite3.IntegrityError.
    """

    status = 409


class Database:
    """Thread-safe SQLite wrapper with the ATLAS schema and transactions."""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        existed = self.path.exists()
        was_empty = existed and self.path.stat().st_size == 0
        self._lock = threading.RLock()
        self._txn_depth = 0
        self.startup_report: dict[str, Any] = {
            "existed": existed, "was_empty_file": was_empty,
            "fts_repaired": 0, "fts_orphans_removed": 0, "integrity": "unknown"}
        try:
            self._conn = sqlite3.connect(str(self.path), check_same_thread=False,
                                         timeout=30.0)
            self._conn.row_factory = sqlite3.Row
            with self._lock:
                self._conn.execute("PRAGMA journal_mode=WAL")
                self._conn.execute("PRAGMA foreign_keys=ON")
                # Writers serialise on BEGIN IMMEDIATE; a generous busy
                # timeout lets 100 concurrent equivalent requests queue
                # instead of failing with "database is locked".
                self._conn.execute("PRAGMA busy_timeout=30000")
                self._conn.execute("PRAGMA synchronous=NORMAL")
                if existed and not was_empty:
                    rows = [r[0] for r in self._conn.execute("PRAGMA integrity_check")]
                    self.startup_report["integrity"] = rows[0] if rows else "unknown"
                    if rows != ["ok"]:
                        raise sqlite3.DatabaseError(
                            "integrity_check failed: " + "; ".join(rows[:5]))
                self._conn.executescript(SCHEMA)
                for table, columns in _MIGRATIONS.items():
                    existing = {r[1] for r in
                                self._conn.execute(f"PRAGMA table_info({table})")}
                    for column, decl in columns.items():
                        if column not in existing:
                            self._conn.execute(
                                f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
                for statement in _UNIQUE_INDEXES:
                    self._conn.execute(statement)
                self._conn.commit()
                self._repair_fts_locked()
        except sqlite3.DatabaseError as exc:
            raise DatabaseError(
                f"ATLAS database at {self.path} is corrupt or unreadable ({exc}). "
                "Refusing to start and refusing to overwrite it. Recovery: restore "
                "a backup copy over this file, or move the file aside and start "
                "again to create a fresh database (the moved file remains "
                "available for forensic recovery with sqlite3 .recover).") from exc

    def _repair_fts_locked(self) -> None:
        """Repair memory/FTS divergence (ATLAS 1.0 crash artefact A2)."""
        missing = self._conn.execute(
            "SELECT m.id, m.title, m.body, m.subject FROM memories m"
            " LEFT JOIN memories_fts f ON f.rowid = m.id WHERE f.rowid IS NULL"
        ).fetchall()
        orphans = self._conn.execute(
            "SELECT f.rowid FROM memories_fts f"
            " LEFT JOIN memories m ON m.id = f.rowid WHERE m.id IS NULL").fetchall()
        if missing or orphans:
            try:
                self._conn.execute("BEGIN IMMEDIATE")
                for row in missing:
                    self._conn.execute(
                        "INSERT INTO memories_fts(rowid,title,body,subject)"
                        " VALUES (?,?,?,?)", (row[0], row[1], row[2], row[3]))
                for row in orphans:
                    self._conn.execute(
                        "DELETE FROM memories_fts WHERE rowid=?", (row[0],))
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise
        self.startup_report["fts_repaired"] = len(missing)
        self.startup_report["fts_orphans_removed"] = len(orphans)

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Atomic compound write. Nested blocks join the outer transaction."""
        with self._lock:
            if self._txn_depth == 0:
                self._conn.execute("BEGIN IMMEDIATE")
            self._txn_depth += 1
            try:
                yield
            except Exception:
                self._txn_depth -= 1
                if self._txn_depth == 0:
                    self._conn.rollback()
                raise
            else:
                self._txn_depth -= 1
                if self._txn_depth == 0:
                    self._conn.commit()

    @property
    def in_transaction(self) -> bool:
        return self._txn_depth > 0

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, params)
            if self._txn_depth == 0:
                self._conn.commit()
            return cur

    def query(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def query_one(self, sql: str, params: tuple = ()) -> dict[str, Any] | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- cross-cutting records -------------------------------------------------
    def event(self, kind: str, payload: dict | None = None) -> int:
        cur = self.execute(
            "INSERT INTO events(kind, payload, created_at) VALUES (?,?,?)",
            (kind, json.dumps(payload or {}, ensure_ascii=False), now()),
        )
        return int(cur.lastrowid)

    def audit(self, actor: str, action: str, detail: str = "") -> int:
        cur = self.execute(
            "INSERT INTO audit(actor, action, detail, created_at) VALUES (?,?,?,?)",
            (actor, action, detail[:2000], now()),
        )
        return int(cur.lastrowid)

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for table in ("memories", "nodes", "edges", "tasks", "steps",
                      "events", "audit", "research_reports"):
            row = self.query_one(f"SELECT COUNT(*) AS c FROM {table}")
            out[table] = int(row["c"]) if row else 0
        return out
