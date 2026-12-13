"""Core Engine: assembles every ATLAS subsystem behind one facade.

Subsystem contracts (see docs/ARCHITECTURE.md):
- memory:      MemoryEngine      — typed persistent memory, hybrid retrieval
- knowledge:   KnowledgeGraph    — concept graph, neighbours, paths
- research:    ResearchEngine    — evidence gathering and honest reporting
- tools:       ToolEngine        — allowlisted, jailed, approval-gated tools
- llm:         LLMProvider       — optional real model, declared deterministic mode
- observability: Observability   — events, metrics, audit
- orchestrator: Orchestrator     — multi-agent DAG task execution
"""
from __future__ import annotations

import time
from pathlib import Path

from .config import Config
from .db import Database
from .evaluation import EvaluationEngine
from .knowledge import KnowledgeGraph
from .llm import LLMProvider
from .memory import MemoryEngine
from .observability import Observability
from .orchestrator import Orchestrator
from .research import ResearchEngine
from .tools import ToolEngine


class Atlas:
    """The ATLAS platform instance. One per process; state lives in SQLite."""

    def __init__(self, config: Config | None = None):
        self.config = config or Config.from_env()
        self.started_at = time.time()
        Path(self.config.workspace).mkdir(parents=True, exist_ok=True)
        self.db = Database(self.config.db_path)
        self.memory = MemoryEngine(self.db, fts_weight=self.config.retrieval_fts_weight)
        self.knowledge = KnowledgeGraph(self.db)
        self.tools = ToolEngine(self.config)
        self.llm = LLMProvider(self.config)
        self.observability = Observability(self.db, self.started_at)
        self.research = ResearchEngine(self.db, self.memory, self.tools,
                                       Path(self.config.workspace))
        self.orchestrator = Orchestrator(self)
        # Startup recovery (A3): work left running by a dead process is
        # marked interrupted before any new work is accepted.
        self.recovery_report = self.orchestrator.recover_interrupted()
        if self.db.startup_report.get("was_empty_file"):
            self.db.audit("system", "startup.empty_database_file",
                          "database file existed but was empty; initialised fresh")
            self.db.event("startup.empty_database_file", {})
        if (self.db.startup_report.get("fts_repaired")
                or self.db.startup_report.get("fts_orphans_removed")):
            self.db.audit("system", "startup.fts_repaired",
                          str(self.db.startup_report))
        self.evaluation = EvaluationEngine(self)
        # A1: re-apply the persisted active optimisation so reported state
        # and effective state can never diverge across restarts.
        self.evaluation.apply_active_config()

    def register_child(self, pid: int, command: str) -> None:
        """Record a spawned child so startup recovery can kill orphans (A3)."""
        import time as _time
        self.db.execute(
            "INSERT OR REPLACE INTO child_processes(pid,command,started_at)"
            " VALUES (?,?,?)", (pid, command, _time.time()))

    def unregister_child(self, pid: int) -> None:
        self.db.execute("DELETE FROM child_processes WHERE pid=?", (pid,))

    def seed(self) -> dict:
        """Register real facts about ATLAS itself. Idempotent; no fake data."""
        if self.db.query_one("SELECT id FROM memories WHERE subject='atlas' AND title='ATLAS architecture subsystems'"):
            return {"seeded": False, "reason": "already seeded"}
        facts = [
            ("ATLAS architecture subsystems",
             "ATLAS is composed of core, orchestrator, memory, knowledge graph, "
             "research, planning, tools, code intelligence, security and "
             "observability subsystems, implemented with the Python standard "
             "library only (sqlite3/FTS5, http.server, unittest, ast).",
             "atlas/core.py"),
            ("ATLAS deterministic mode",
             "Without operator-supplied LLM credentials ATLAS runs in declared "
             "deterministic mode: agents perform real computation and label "
             "their methods; ATLAS never simulates intelligence with canned text.",
             "atlas/llm.py"),
            ("ATLAS security model",
             "Tools are allowlisted and jailed to the workspace; destructive "
             "operations require explicit human approval; API access uses "
             "role-based API keys (viewer/operator/admin).",
             "atlas/tools.py, atlas/security.py"),
        ]
        ids = []
        for title, body, source in facts:
            ids.append(self.memory.add(title, body, kind="fact", subject="atlas",
                                       source=source, confidence=1.0)["id"])
        for src, dst, rel in [
            ("ATLAS", "Memory Engine", "contains"),
            ("ATLAS", "Agent Orchestrator", "contains"),
            ("Agent Orchestrator", "Planning Engine", "uses"),
            ("Memory Engine", "Knowledge Graph", "complements"),
            ("Research Engine", "Memory Engine", "queries"),
            ("Tool Engine", "Security Engine", "enforced by"),
            ("Code Intelligence", "Testing Agent", "feeds"),
        ]:
            self.knowledge.add_edge(src, dst, rel)
        self.db.event("atlas.seeded", {"memory_ids": ids})
        return {"seeded": True, "memory_ids": ids}

    def health(self) -> dict:
        return {"status": "ok", "version": __import__("atlas").__version__,
                "mode": self.llm.status()["mode"],
                "recovery": self.recovery_report}

    def close(self) -> None:
        self.db.close()
