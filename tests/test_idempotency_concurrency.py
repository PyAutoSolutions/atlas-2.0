"""Concurrent idempotency regression tests (ATLAS 2.0 closure).

Defect reproduced before the fix: concurrent equivalent calls with the same
``idempotency_key`` (task creation) or ``dedupe_key`` (memory write), each on
its own connection, raced check-then-insert outside a transaction and all
but one caller failed with ``sqlite3.IntegrityError: UNIQUE constraint
failed``. These tests force that race with barriers, at 10/50/100 concurrent
callers, in threads and in separate processes.
"""
import json
import multiprocessing as mp
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from atlas.config import Config  # noqa: E402
from atlas.core import Atlas  # noqa: E402
from atlas.db import Database, IdempotencyConflictError  # noqa: E402
from atlas.memory import MemoryEngine  # noqa: E402
from atlas.orchestrator import Orchestrator  # noqa: E402
from atlas.server import serve  # noqa: E402


def _engines(db_path):
    db = Database(db_path)
    memory = MemoryEngine(db)
    orchestrator = Orchestrator(SimpleNamespace(db=db, memory=memory))
    return db, memory, orchestrator


def _call(kind, db_path, payload="same"):
    db, memory, orchestrator = _engines(db_path)
    try:
        if kind == "task":
            return orchestrator.create_task(
                "Concurrent", f"goal {payload}",
                idempotency_key="race-key")["id"]
        return memory.add("Title", f"body {payload}",
                          dedupe_key="race-key")["id"]
    finally:
        db.close()


def _process_worker(kind, db_path, barrier, queue):
    try:
        barrier.wait(timeout=60)
        queue.put(("ok", _call(kind, db_path)))
    except Exception as exc:  # reported, asserted in the parent
        queue.put(("error", f"{type(exc).__name__}: {exc}"))


class ConcurrentIdempotencyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="atlas-idem-"))
        self.db_path = str(self.tmp / "test.db")
        db, _, _ = _engines(self.db_path)  # create schema once
        db.close()

    def assert_consistent(self, kind):
        db, _, _ = _engines(self.db_path)
        try:
            table = "tasks" if kind == "task" else "memories"
            key = "idempotency_key" if kind == "task" else "dedupe_key"
            rows = db.query(
                f"SELECT id FROM {table} WHERE {key}='race-key'")
            self.assertEqual(len(rows), 1, f"duplicated {table} rows")
            self.assertEqual(
                db.query_one("PRAGMA integrity_check")["integrity_check"],
                "ok")
            if kind == "memory":
                fts = db.query("SELECT rowid FROM memories_fts")
                self.assertEqual(len(fts), 1, "FTS diverged from memories")
            else:
                steps = db.query("SELECT id FROM steps WHERE task_id=?",
                                 (rows[0]["id"],))
                self.assertGreater(len(steps), 0)
                events = db.query(
                    "SELECT id FROM events WHERE kind='task.created'")
                self.assertEqual(len(events), 1, "duplicate creation events")
            return rows[0]["id"]
        finally:
            db.close()

    def run_threads(self, kind, n):
        barrier = threading.Barrier(n)
        results, errors = [], []

        def worker():
            try:
                barrier.wait(timeout=60)
                results.append(_call(kind, self.db_path))
            except Exception as exc:  # collected, asserted below
                errors.append(f"{type(exc).__name__}: {exc}")

        threads = [threading.Thread(target=worker) for _ in range(n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=120)
        self.assertEqual(errors, [], f"{kind} x{n} threads raised")
        self.assertEqual(len(results), n)
        self.assertEqual(len(set(results)), 1,
                         f"{kind} x{n} threads got different ids")
        self.assertEqual(results[0], self.assert_consistent(kind))

    def run_processes(self, kind, n):
        ctx = mp.get_context("fork")
        barrier = ctx.Barrier(n)
        queue = ctx.Queue()
        procs = [ctx.Process(target=_process_worker,
                             args=(kind, self.db_path, barrier, queue))
                 for _ in range(n)]
        for p in procs:
            p.start()
        outcomes = [queue.get(timeout=120) for _ in range(n)]
        for p in procs:
            p.join(timeout=30)
            self.assertEqual(p.exitcode, 0)
        errors = [v for s, v in outcomes if s == "error"]
        ids = [v for s, v in outcomes if s == "ok"]
        self.assertEqual(errors, [], f"{kind} x{n} processes raised")
        self.assertEqual(len(set(ids)), 1,
                         f"{kind} x{n} processes got different ids")
        self.assertEqual(ids[0], self.assert_consistent(kind))

    def test_task_threads_10_50_100(self):
        for n in (10, 50, 100):
            with self.subTest(n=n):
                self.setUp()
                self.run_threads("task", n)

    def test_memory_threads_10_50_100(self):
        for n in (10, 50, 100):
            with self.subTest(n=n):
                self.setUp()
                self.run_threads("memory", n)

    def test_task_processes_10_50_100(self):
        for n in (10, 50, 100):
            with self.subTest(n=n):
                self.setUp()
                self.run_processes("task", n)

    def test_memory_processes_10_50_100(self):
        for n in (10, 50, 100):
            with self.subTest(n=n):
                self.setUp()
                self.run_processes("memory", n)

    def test_incompatible_key_reuse_conflicts(self):
        db, memory, orchestrator = _engines(self.db_path)
        try:
            orchestrator.create_task("T", "goal one",
                                     idempotency_key="k-task")
            with self.assertRaises(IdempotencyConflictError):
                orchestrator.create_task("T", "goal two",
                                         idempotency_key="k-task")
            memory.add("Title", "body one", dedupe_key="k-mem")
            with self.assertRaises(IdempotencyConflictError):
                memory.add("Title", "body two", dedupe_key="k-mem")
            # Equivalent retries still return the originals.
            self.assertEqual(
                orchestrator.create_task("T", "goal one",
                                         idempotency_key="k-task")["goal"],
                "goal one")
            self.assertEqual(
                memory.add("Title", "body one", dedupe_key="k-mem")["body"],
                "body one")
        finally:
            db.close()

    def test_concurrent_incompatible_payloads_one_wins_rest_conflict(self):
        for kind in ("task", "memory"):
            with self.subTest(kind=kind):
                self.setUp()
                n = 20
                barrier = threading.Barrier(n)
                results, conflicts, errors = [], [], []

                def worker(i):
                    try:
                        barrier.wait(timeout=60)
                        results.append(_call(kind, self.db_path,
                                             payload=f"variant-{i % 2}"))
                    except IdempotencyConflictError:
                        conflicts.append(i)
                    except Exception as exc:  # must never leak IntegrityError
                        errors.append(f"{type(exc).__name__}: {exc}")

                threads = [threading.Thread(target=worker, args=(i,))
                           for i in range(n)]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join(timeout=120)
                self.assertEqual(errors, [])
                self.assertEqual(len(set(results)), 1)
                self.assertEqual(len(results) + len(conflicts), n)
                self.assertGreater(len(conflicts), 0)
                self.assert_consistent(kind)


class ApiConflictTest(unittest.TestCase):
    def test_api_maps_conflict_to_409_and_accepts_keys(self):
        tmp = Path(tempfile.mkdtemp(prefix="atlas-idem-api-"))
        atlas = Atlas(Config(root=ROOT, db_path=tmp / "test.db",
                             workspace=tmp / "ws", port=0,
                             api_keys_raw="opkey:operator"))
        server = serve(atlas)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            def post(path, payload):
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}{path}",
                    data=json.dumps(payload).encode(), method="POST",
                    headers={"Content-Type": "application/json",
                             "Authorization": "Bearer opkey"})
                try:
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        return resp.status, json.loads(resp.read())
                except urllib.error.HTTPError as exc:
                    return exc.code, json.loads(exc.read())

            status, task = post("/api/tasks", {
                "title": "T", "goal": "goal one",
                "idempotency_key": "api-key"})
            self.assertEqual(status, 201)
            status, again = post("/api/tasks", {
                "title": "T", "goal": "goal one",
                "idempotency_key": "api-key"})
            self.assertEqual((status, again["id"]), (201, task["id"]))
            status, err = post("/api/tasks", {
                "title": "T", "goal": "goal two",
                "idempotency_key": "api-key"})
            self.assertEqual(status, 409)
            self.assertIn("idempotency_key", err["error"])

            status, mem = post("/api/memory", {
                "title": "T", "body": "one", "dedupe_key": "api-mem"})
            self.assertEqual(status, 201)
            status, err = post("/api/memory", {
                "title": "T", "body": "two", "dedupe_key": "api-mem"})
            self.assertEqual(status, 409)
            self.assertIn("dedupe_key", err["error"])
        finally:
            server.shutdown()
            server.server_close()
            atlas.close()


if __name__ == "__main__":
    unittest.main()
