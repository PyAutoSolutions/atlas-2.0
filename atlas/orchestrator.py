"""Agent Orchestrator: task lifecycle, DAG execution, retries, persistence.

Execution strategies (compared by the evaluation subsystem):
- ``sequential``: steps in topological order, one at a time.
- ``parallel_levels``: steps grouped by DAG level; each level runs
  concurrently in a thread pool. Dependencies are still honoured exactly.

Failure semantics: a failed step skips only its transitive dependents;
independent branches continue. Retries apply to raised exceptions only
(re-running a deterministic failure would just repeat side effects), bounded
by the step budget. Every step records duration and a structured root cause.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .agents import AGENTS, AgentContext
from .db import Database, IdempotencyConflictError, now
from .planning import Step, plan_for, topological_order, validate_plan

STRATEGIES = ("sequential", "parallel_levels")


def classify_root_cause(status: str, result_text: str) -> str:
    """Structured root-cause category for a finished step."""
    if status == "done":
        return ""
    if status == "skipped":
        return "dependency_failed"
    if status == "interrupted":
        return "process_interrupted"
    text = result_text.lower()
    if "tests failed" in text:
        return "test_failure"
    if "exceeded" in text or "'timeout': true" in text:
        return "timeout"
    if "unknown agent" in text:
        return "unknown_agent"
    if "insufficient evidence" in text:
        return "insufficient_evidence"
    if "qa:" in text and "checks pass" in text:
        return "qa_criteria_not_met"
    if "error:" in text:
        return "exception"
    return "agent_reported_failure"


class Orchestrator:
    def __init__(self, atlas):
        self.atlas = atlas
        self.db: Database = atlas.db
        self._running: set[int] = set()
        self._running_lock = threading.Lock()

    # -- task CRUD ---------------------------------------------------------------
    def create_task(self, title: str, goal: str, kind: str = "general",
                    steps: list[Step] | None = None,
                    idempotency_key: str | None = None) -> dict:
        """Create a task and its steps atomically (A2).

        With ``idempotency_key``, repeating the call returns the existing
        task instead of creating a duplicate. The existence check and the
        insert run inside one ``BEGIN IMMEDIATE`` transaction, so concurrent
        equivalent calls (threads or processes, separate connections)
        serialise on SQLite's writer lock and every caller receives the
        same task. Reusing the key with incompatible data (different title,
        goal, kind or step plan) raises :class:`IdempotencyConflictError`.
        """
        if not isinstance(goal, str) or not goal.strip():
            raise ValueError("goal is required")
        if idempotency_key is not None and not isinstance(idempotency_key, str):
            raise ValueError("idempotency_key must be a string")
        plan = steps if steps is not None else plan_for(goal, kind)
        validate_plan(plan)
        title_norm = (title or goal[:80]).strip()
        goal_norm = goal.strip()
        plan_sig = [(s.agent, s.action, list(s.depends_on),
                     max(1, int(s.max_attempts))) for s in plan]

        def compatible(existing: dict) -> dict:
            differing = [f for f, v in (("title", title_norm),
                                         ("goal", goal_norm),
                                         ("kind", kind))
                         if existing[f] != v]
            stored = self.db.query(
                "SELECT agent,action,depends_on,max_attempts FROM steps"
                " WHERE task_id=? ORDER BY id", (existing["id"],))
            stored_sig = [(r["agent"], r["action"], json.loads(r["depends_on"]),
                           int(r["max_attempts"])) for r in stored]
            if stored_sig != plan_sig:
                differing.append("steps")
            if differing:
                raise IdempotencyConflictError(
                    f"idempotency_key {idempotency_key!r} already exists with "
                    f"different {', '.join(differing)}; refusing to return a "
                    "different task for the same key")
            return self.get_task(int(existing["id"]))  # type: ignore[return-value]

        ts = now()
        with self.db.transaction():
            if idempotency_key:
                existing = self.db.query_one(
                    "SELECT * FROM tasks WHERE idempotency_key=?",
                    (idempotency_key,))
                if existing:
                    return compatible(existing)
            try:
                cur = self.db.execute(
                    "INSERT INTO tasks(title,goal,kind,status,idempotency_key,"
                    "created_at,updated_at) VALUES (?,?,?,'pending',?,?,?)",
                    (title_norm, goal_norm, kind, idempotency_key, ts, ts))
            except sqlite3.IntegrityError:
                # Belt and braces: a writer outside this transaction won
                # the race. The UNIQUE constraint held; resolve to the
                # winner instead of leaking the raw SQLite error.
                if not idempotency_key:
                    raise
                existing = self.db.query_one(
                    "SELECT * FROM tasks WHERE idempotency_key=?",
                    (idempotency_key,))
                if not existing:
                    raise
                return compatible(existing)
            task_id = int(cur.lastrowid)
            for step in plan:
                self.db.execute(
                    "INSERT INTO steps(task_id,agent,action,depends_on,status,"
                    "max_attempts,created_at,updated_at)"
                    " VALUES (?,?,?,?,'pending',?,?,?)",
                    (task_id, step.agent, step.action, json.dumps(step.depends_on),
                     max(1, int(step.max_attempts)), ts, ts))
            self.db.event("task.created",
                          {"id": task_id, "kind": kind, "steps": len(plan)})
        return self.get_task(task_id)  # type: ignore[return-value]

    def recover_interrupted(self) -> dict:
        """Mark work left ``running`` by a dead process as interrupted (A3).

        Called once at startup, before any new work is accepted. Steps that
        were mid-execution and their tasks become ``interrupted`` (honest
        terminal-for-now state; the task may be resumed explicitly, and
        already-done steps are not re-executed on resume).
        """
        orphans_killed = self._kill_orphan_children()
        with self.db.transaction():
            steps = self.db.execute(
                "UPDATE steps SET status='interrupted',"
                " root_cause='process_interrupted', updated_at=?"
                " WHERE status='running'", (now(),)).rowcount
            tasks = self.db.execute(
                "UPDATE tasks SET status='interrupted', updated_at=?"
                " WHERE status='running'", (now(),)).rowcount
            if steps or tasks:
                self.db.event("recovery.interrupted",
                              {"tasks": tasks, "steps": steps})
                self.db.audit("system", "recovery.interrupted",
                              f"tasks={tasks} steps={steps}")
        return {"tasks_interrupted": tasks, "steps_interrupted": steps,
                "orphan_children_killed": orphans_killed}

    def _kill_orphan_children(self) -> int:
        """Kill test subprocesses orphaned by a SIGKILLed parent (A3).

        PIDs come from the child_processes registry written when each child
        was spawned. A PID is only signalled if its live cmdline still
        looks like our unittest child (guards against PID reuse).
        """
        import os
        import signal
        import time as _time
        try:
            rows = self.db.query("SELECT pid FROM child_processes")
        except Exception:
            return 0
        killed = 0
        for row in rows:
            pid = int(row["pid"])
            try:
                cmdline = Path(f"/proc/{pid}/cmdline").read_bytes()
            except OSError:
                cmdline = b""
            if b"unittest" in cmdline:
                try:
                    os.killpg(os.getpgid(pid), signal.SIGTERM)
                except (ProcessLookupError, PermissionError, OSError):
                    try:
                        os.kill(pid, signal.SIGTERM)
                    except OSError:
                        pass
                deadline = _time.time() + 3
                while _time.time() < deadline:
                    try:
                        os.kill(pid, 0)
                    except OSError:
                        break
                    _time.sleep(0.05)
                else:
                    try:
                        os.killpg(os.getpgid(pid), signal.SIGKILL)
                    except OSError:
                        pass
                killed += 1
            self.db.execute("DELETE FROM child_processes WHERE pid=?", (pid,))
        if killed:
            self.db.audit("system", "recovery.orphans_killed",
                          f"orphan_children_killed={killed}")
        return killed

    def get_task(self, task_id: int) -> dict | None:
        task = self.db.query_one("SELECT * FROM tasks WHERE id=?", (task_id,))
        if not task:
            return None
        steps = self.db.query("SELECT * FROM steps WHERE task_id=? ORDER BY id", (task_id,))
        for step in steps:
            step["depends_on"] = json.loads(step["depends_on"])
        task["steps"] = steps
        return task

    def list_tasks(self, limit: int = 50) -> list[dict]:
        limit = max(1, min(500, int(limit)))
        return self.db.query("SELECT * FROM tasks ORDER BY id DESC LIMIT ?", (limit,))

    # -- execution -----------------------------------------------------------------
    def run_task(self, task_id: int, target: Path | None = None,
                 urls: list[str] | None = None, strategy: str = "sequential") -> dict:
        if strategy not in STRATEGIES:
            raise ValueError(f"unknown strategy {strategy!r}; expected {STRATEGIES}")
        with self._running_lock:
            if task_id in self._running:
                raise RuntimeError(f"task {task_id} is already running")
            self._running.add(task_id)
        try:
            existing = self.get_task(task_id)
            if existing and existing["status"] in ("done", "failed"):
                # Idempotent: re-running a terminal task returns the recorded
                # outcome; it never duplicates steps, memory or side effects.
                mem = self.db.query_one(
                    "SELECT id FROM memories WHERE dedupe_key=?",
                    (f"task-result:{task_id}",))
                if mem:
                    existing["memory_id"] = int(mem["id"])
                existing["idempotent_replay"] = True
                return existing
            return self._run(task_id, target, urls or [], strategy)
        finally:
            with self._running_lock:
                self._running.discard(task_id)

    def _run(self, task_id, target, urls, strategy) -> dict:
        task = self.get_task(task_id)
        if not task:
            raise KeyError(f"task {task_id} not found")
        steps = task["steps"]
        plan = [Step(s["agent"], s["action"], list(s["depends_on"]),
                     max_attempts=int(s.get("max_attempts") or 2)) for s in steps]
        validate_plan(plan)
        claimed = self.db.execute(
            "UPDATE tasks SET status='running', updated_at=? WHERE id=?"
            " AND status IN ('pending','interrupted')", (now(), task_id)).rowcount
        if not claimed:
            current = self.get_task(task_id)
            raise RuntimeError(
                f"task {task_id} cannot run from status "
                f"{current['status'] if current else 'missing'!r}")
        self.db.event("task.started", {"id": task_id, "strategy": strategy})
        prior: dict[str, str] = {}
        prior_by_step: dict[int, str] = {}
        statuses: dict[int, str] = {}
        # Resume after interruption: keep done steps, never re-execute them.
        for index, step in enumerate(steps):
            if step["status"] == "done":
                statuses[index] = "done"
                prior_by_step[index] = step["result"]
                prior[step["agent"]] = step["result"]
        if strategy == "parallel_levels":
            levels = self._levels(plan)
            for level in levels:
                runnable, skipped = [], []
                for index in level:
                    if index in statuses:
                        continue
                    if all(statuses.get(d) == "done" for d in plan[index].depends_on):
                        runnable.append(index)
                    else:
                        skipped.append(index)
                for index in skipped:
                    self._finish_step(task_id, steps[index], "skipped",
                                      "Skipped: dependency did not succeed.", 0, 0.0)
                    statuses[index] = "skipped"
                    prior_by_step[index] = "Skipped: dependency did not succeed."
                if runnable:
                    with ThreadPoolExecutor(max_workers=min(4, len(runnable))) as pool:
                        outcomes = list(pool.map(
                            lambda i: self._execute_step(task, steps[i], target, urls,
                                                         dict(prior)), runnable))
                    for index, (status, text) in zip(runnable, outcomes):
                        statuses[index] = status
                        prior_by_step[index] = text
                        prior[steps[index]["agent"]] = text
        else:
            for index in topological_order(plan):
                if index in statuses:
                    continue
                if not all(statuses.get(d) == "done" for d in plan[index].depends_on):
                    self._finish_step(task_id, steps[index], "skipped",
                                      "Skipped: dependency did not succeed.", 0, 0.0)
                    statuses[index] = "skipped"
                    prior_by_step[index] = "Skipped: dependency did not succeed."
                    continue
                status, text = self._execute_step(task, steps[index], target, urls, dict(prior))
                statuses[index] = status
                prior_by_step[index] = text
                prior[steps[index]["agent"]] = text
        failed = any(s != "done" for s in statuses.values())
        synthesis = self._synthesise(task, steps, prior_by_step, failed, strategy)
        with self.db.transaction():
            self.db.execute(
                "UPDATE tasks SET status=?, result=?, updated_at=? WHERE id=?",
                ("failed" if failed else "done", synthesis, now(), task_id))
            memory = self.atlas.memory.add(
                title=f"Task {task_id} result: {task['title']}",
                body=synthesis[:8000], kind="experience", subject=f"task:{task_id}",
                source=f"orchestrator task {task_id} strategy={strategy}",
                confidence=0.9 if not failed else 0.5,
                dedupe_key=f"task-result:{task_id}")
            self.db.event("task.finished",
                          {"id": task_id, "status": "failed" if failed else "done",
                           "memory_id": memory["id"], "strategy": strategy})
        final = self.get_task(task_id)
        final["memory_id"] = memory["id"]  # type: ignore[index]
        return final  # type: ignore[return-value]

    @staticmethod
    def _levels(plan: list[Step]) -> list[list[int]]:
        depth = [0] * len(plan)
        for index in topological_order(plan):
            if plan[index].depends_on:
                depth[index] = 1 + max(depth[d] for d in plan[index].depends_on)
        levels: dict[int, list[int]] = {}
        for i, d in enumerate(depth):
            levels.setdefault(d, []).append(i)
        return [levels[d] for d in sorted(levels)]

    def _execute_step(self, task, step, target, urls, prior) -> tuple[str, str]:
        agent = AGENTS.get(step["agent"])
        if agent is None:
            text = f"Unknown agent {step['agent']!r}"
            self._finish_step(task["id"], step, "failed", text, 0, 0.0)
            return "failed", text
        # Fresh instance per execution: no shared mutable agent state.
        agent = type(agent)()
        # Honest labelling (M11): only agents that actually call the LLM
        # adapter may claim llm-assisted mode, and only when configured.
        agent._mode = ("llm-assisted" if (self.atlas.llm.configured
                                         and getattr(agent, "uses_llm", False))
                       else "deterministic")
        ctx = AgentContext(atlas=self.atlas, goal=task["goal"], kind=task["kind"],
                           target=target, prior=prior, urls=urls)
        started = time.perf_counter()
        attempts = 0
        while True:
            attempts += 1
            self.db.execute(
                "UPDATE steps SET status='running', attempts=?, updated_at=? WHERE id=?",
                (attempts, now(), step["id"]))
            try:
                result = agent.run(ctx)
                status = "done" if result.ok else "failed"
                text = result.text()
                break
            except Exception as exc:  # recorded; retry only exceptions, bounded
                text = f"[{step['agent']}] ERROR: {type(exc).__name__}: {exc}"
                status = "failed"
                self.db.event("step.error",
                              {"task": task["id"], "step": step["id"], "error": str(exc)})
                if attempts >= max(1, int(step.get("max_attempts") or 2)):
                    break
                self.db.event("step.retry",
                              {"task": task["id"], "step": step["id"], "attempt": attempts})
        duration_ms = (time.perf_counter() - started) * 1000
        self._finish_step(task["id"], step, status, text, attempts, duration_ms)
        return status, text

    def _finish_step(self, task_id, step, status, text, attempts, duration_ms) -> None:
        root_cause = classify_root_cause(status, text)
        self.db.execute(
            "UPDATE steps SET status=?, result=?, attempts=?, duration_ms=?,"
            " root_cause=?, updated_at=? WHERE id=?",
            (status, text[:20000], attempts, round(duration_ms, 2), root_cause,
             now(), step["id"]))
        self.db.event("step.finished",
                      {"task": task_id, "step": step["id"], "agent": step["agent"],
                       "status": status, "attempts": attempts,
                       "duration_ms": round(duration_ms, 2), "root_cause": root_cause})

    def _synthesise(self, task, steps, prior_by_step, failed, strategy) -> str:
        llm_agents = [s["agent"] for s in steps
                      if getattr(AGENTS.get(s["agent"]), "uses_llm", False)]
        mode = ("deterministic agents"
                + (f"; llm-assisted: {', '.join(sorted(set(llm_agents)))}"
                   if llm_agents and self.atlas.llm.configured else ""))
        lines = [f"# Task {task['id']}: {task['title']}",
                 f"Goal: {task['goal']}",
                 f"Outcome: {'FAILED — see step results' if failed else 'completed'}",
                 f"Mode: {mode}",
                 f"Strategy: {strategy}", ""]
        for index, step in enumerate(steps):
            if index in prior_by_step:
                lines.append(f"## step {index}: {step['agent']}\n"
                             f"{prior_by_step[index][:2500]}\n")
        return "\n".join(lines)

    def _set_task_status(self, task_id: int, status: str) -> None:
        self.db.execute("UPDATE tasks SET status=?, updated_at=? WHERE id=?",
                        (status, now(), task_id))
