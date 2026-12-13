"""Observability Engine: events, metrics and traceability.

Every subsystem writes structured events to SQLite. Metrics are computed from
real records (counts, task outcomes, step attempts) — never fabricated.
"""
from __future__ import annotations

import json
import time

from .db import Database


class Observability:
    def __init__(self, db: Database, started_at: float | None = None):
        self.db = db
        self.started_at = started_at or time.time()

    def metrics(self) -> dict:
        counts = self.db.counts()
        task_status = {r["status"]: r["c"] for r in self.db.query(
            "SELECT status, COUNT(*) AS c FROM tasks GROUP BY status")}
        step_status = {r["status"]: r["c"] for r in self.db.query(
            "SELECT status, COUNT(*) AS c FROM steps GROUP BY status")}
        attempts = self.db.query_one("SELECT COALESCE(SUM(attempts),0) AS s FROM steps")
        memory_kinds = {r["kind"]: r["c"] for r in self.db.query(
            "SELECT kind, COUNT(*) AS c FROM memories WHERE status='active' GROUP BY kind")}
        return {
            "uptime_seconds": round(time.time() - self.started_at, 1),
            "counts": counts,
            "tasks_by_status": task_status,
            "steps_by_status": step_status,
            "total_step_attempts": int(attempts["s"]) if attempts else 0,
            "memories_by_kind": memory_kinds,
        }

    def recent_events(self, limit: int = 100, after_id: int = 0) -> list[dict]:
        # With after_id, return the NEXT events in order (no silent SSE gap,
        # M9); without it, return the most recent page.
        order = "ASC" if after_id else "DESC"
        rows = self.db.query(
            f"SELECT * FROM events WHERE id>? ORDER BY id {order} LIMIT ?",
            (after_id, limit))
        events = []
        for r in rows:
            item = dict(r)
            try:
                item["payload"] = json.loads(item["payload"])
            except ValueError:
                item["payload"] = {}
            events.append(item)
        return events

    def audit_log(self, limit: int = 100) -> list[dict]:
        return self.db.query("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,))
