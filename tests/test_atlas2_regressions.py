"""ATLAS 2.0 regression tests for Benchmark Challenge defects A1-A5 + M3-M5/M11.

Each test reproduces the original defect scenario and demonstrates the fix.
Run: python3 -m unittest discover -s tests -v
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from atlas import codeintel  # noqa: E402
from atlas.agents import (AGENTS, AgentContext, DocumentationAgent,  # noqa: E402
                          ProgrammerAgent, ProjectManagerAgent,
                          QualityAssuranceAgent, ResearchAgent, TestingAgent,
                          agent_catalog)
from atlas.config import Config  # noqa: E402
from atlas.core import Atlas  # noqa: E402
from atlas.db import Database, DatabaseError  # noqa: E402
from atlas.evaluation.engine import EvaluationEngine  # noqa: E402
from atlas.planning import plan_for  # noqa: E402
from atlas.security import AuthError, authenticate  # noqa: E402
from atlas.server import serve  # noqa: E402


def make_atlas(tmp: Path) -> Atlas:
    return Atlas(Config(root=ROOT, db_path=tmp / "test.db", workspace=tmp / "ws",
                        port=0,
                        api_keys_raw="viewkey:viewer,opkey:operator,adminkey:admin"))


class Atlas2TestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="atlas2-test-"))
        self.atlas = make_atlas(self.tmp)

    def tearDown(self):
        self.atlas.close()

    def reopen(self) -> Atlas:
        self.atlas.close()
        self.atlas = make_atlas(self.tmp)
        return self.atlas


class TestA1ConfigPersistence(Atlas2TestCase):
    def test_active_config_reapplied_after_restart(self):
        # Simulate an applied optimisation persisted in DB (the A1 scenario:
        # version active in DB, process using defaults after restart).
        self.atlas.db.execute(
            "INSERT INTO config_versions(version,config,metrics,status,reason,"
            "created_at) VALUES (1,?,?, 'active','test',?)",
            (json.dumps({"retrieval_fts_weight": 0.9, "retrieval_limit": 20,
                         "default_strategy": "parallel_levels"}),
             "{}", time.time()))
        reopened = self.reopen()
        current = reopened.evaluation.current_config()
        self.assertEqual(current["version"], 1)
        self.assertTrue(current["effective_matches_active"])
        self.assertEqual(reopened.config.retrieval_limit, 20)
        self.assertEqual(reopened.config.retrieval_fts_weight, 0.9)
        self.assertEqual(reopened.config.default_strategy, "parallel_levels")
        self.assertEqual(reopened.memory.fts_weight, 0.9)


class TestA2AtomicWrites(Atlas2TestCase):
    def test_rolled_back_transaction_leaves_no_memory_or_fts(self):
        with self.assertRaises(RuntimeError):
            with self.atlas.db.transaction():
                self.atlas.memory.add("Atomic", "must vanish on rollback",
                                      subject="atomic", source="test")
                raise RuntimeError("simulated crash inside compound write")
        self.assertEqual(self.atlas.db.counts()["memories"], 0)
        rows = self.atlas.db.query("SELECT COUNT(*) AS c FROM memories_fts")
        self.assertEqual(rows[0]["c"], 0)

    def test_fts_divergence_repaired_at_startup(self):
        item = self.atlas.memory.add("Orphan index", "body without fts row",
                                     subject="repair", source="test")
        # Recreate the ATLAS 1.0 crash artefact: memory without FTS row.
        self.atlas.db.execute("DELETE FROM memories_fts WHERE rowid=?",
                              (item["id"],))
        reopened = self.reopen()
        self.assertEqual(reopened.db.startup_report["fts_repaired"], 1)
        hits = reopened.memory.search("orphan index fts")
        self.assertTrue(hits and hits[0]["id"] == item["id"])

    def test_corrupt_database_fails_loudly_with_recovery_guidance(self):
        bad = self.tmp / "bad.db"
        bad.write_bytes(b"this is not a sqlite database" * 10)
        with self.assertRaises(DatabaseError) as ctx:
            Database(bad)
        self.assertIn("Recovery", str(ctx.exception))

    def test_empty_database_file_is_flagged(self):
        empty = self.tmp / "empty.db"
        empty.write_bytes(b"")
        db = Database(empty)
        try:
            self.assertTrue(db.startup_report["was_empty_file"])
        finally:
            db.close()


class TestA3Recovery(Atlas2TestCase):
    def test_running_task_marked_interrupted_and_resumable(self):
        self.atlas.seed()
        task = self.atlas.orchestrator.create_task(
            "Zombie", "Summarise ATLAS architecture", kind="general")
        # Simulate SIGKILL mid-task: task + first step left running, one
        # later step already done in a previous life.
        self.atlas.db.execute(
            "UPDATE tasks SET status='running' WHERE id=?", (task["id"],))
        self.atlas.db.execute(
            "UPDATE steps SET status='running', attempts=1 WHERE id=?",
            (task["steps"][0]["id"],))
        reopened = self.reopen()
        recovered = reopened.orchestrator.get_task(task["id"])
        self.assertEqual(recovered["status"], "interrupted")
        self.assertEqual(recovered["steps"][0]["status"], "interrupted")
        self.assertEqual(recovered["steps"][0]["root_cause"],
                         "process_interrupted")
        result = reopened.orchestrator.run_task(task["id"])
        self.assertEqual(result["status"], "done")

    def test_test_timeout_kills_whole_process_group(self):
        project = self.tmp / "slowproj"
        (project / "tests").mkdir(parents=True)
        pid_file = self.tmp / "child.pid"
        (project / "tests" / "test_slow.py").write_text(
            "import os, time, unittest\n"
            "class TestSlow(unittest.TestCase):\n"
            "    def test_sleep(self):\n"
            f"        open({str(pid_file)!r}, 'w').write(str(os.getpid()))\n"
            "        time.sleep(60)\n")
        outcome = codeintel.run_tests(project, timeout=2)
        self.assertTrue(outcome["timeout"])
        child_pid = int(pid_file.read_text())
        deadline = time.time() + 5
        while time.time() < deadline:
            try:
                os.kill(child_pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.1)
        else:
            self.fail(f"orphan test process {child_pid} survived timeout kill")


    def test_orphan_child_killed_at_startup(self):
        import subprocess
        child = subprocess.Popen(
            [sys.executable, "-c",
             "import time; time.sleep(60)  # unittest orphan simulation"],
            start_new_session=True)
        try:
            self.atlas.register_child(child.pid, "unittest discover -s tests")
            reopened = self.reopen()
            self.assertEqual(
                reopened.recovery_report["orphan_children_killed"], 1)
            child.wait(timeout=5)
            self.assertIsNotNone(child.poll())
        finally:
            if child.poll() is None:
                child.kill()


class TestA4StatisticalOptimisation(Atlas2TestCase):
    @staticmethod
    def _metrics(precision_runs, latency_runs):
        def agg(values):
            import statistics
            mean = statistics.mean(values)
            sd = statistics.stdev(values) if len(values) > 1 else 0.0
            return mean, sd
        pm, psd = agg(precision_runs)
        lm, lsd = agg(latency_runs)
        return {
            "retrieval_precision_at_5": pm, "retrieval_precision_at_5_mean": pm,
            "retrieval_precision_at_5_stdev": psd,
            "retrieval_precision_at_5_runs": precision_runs,
            "retrieval_top1": 0.9, "retrieval_top1_mean": 0.9,
            "retrieval_top1_runs": [0.9] * len(precision_runs),
            "task_success_rate": 1.0, "task_success_rate_mean": 1.0,
            "task_success_rate_runs": [1.0] * len(precision_runs),
            "search_latency_ms_mean": lm, "search_latency_ms_mean_mean": lm,
            "search_latency_ms_mean_stdev": lsd,
            "search_latency_ms_mean_runs": latency_runs,
            "wall_seconds": 1.0, "wall_seconds_mean": 1.0,
            "wall_seconds_runs": [1.0] * len(precision_runs),
        }

    def test_identical_configuration_never_accepted(self):
        m = self._metrics([0.18] * 5, [10.0, 9.0, 11.0, 10.5, 9.5])
        verdict = EvaluationEngine._compare_metrics(m, dict(m))
        self.assertFalse(verdict["accepted"])

    def test_single_run_cannot_prove_improvement(self):
        baseline = self._metrics([0.10], [20.0])
        candidate = self._metrics([0.20], [5.0])
        verdict = EvaluationEngine._compare_metrics(baseline, candidate)
        self.assertFalse(verdict["accepted"])

    def test_noisy_latency_gain_not_accepted(self):
        baseline = self._metrics([0.18] * 5, [10, 20, 5, 15, 10])
        candidate = self._metrics([0.18] * 5, [9, 18, 4, 14, 9])  # ~10% mean
        verdict = EvaluationEngine._compare_metrics(baseline, candidate)
        self.assertFalse(verdict["accepted"])

    def test_real_quality_improvement_accepted(self):
        baseline = self._metrics([0.10, 0.10, 0.11, 0.10, 0.11], [10] * 5)
        candidate = self._metrics([0.18, 0.18, 0.19, 0.18, 0.19], [10] * 5)
        verdict = EvaluationEngine._compare_metrics(baseline, candidate)
        self.assertTrue(verdict["accepted"], verdict["reasons"])

    def test_evaluation_corpus_at_least_100_queries(self):
        from atlas.evaluation.engine import EVAL_QUERIES
        self.assertGreaterEqual(len(EVAL_QUERIES), 100)


class TestA5ExposureSecurity(Atlas2TestCase):
    def test_no_default_key_exists(self):
        self.assertEqual(Config().api_keys, {})
        with self.assertRaises(AuthError):
            authenticate(Config().api_keys, "atlas-dev-admin")

    def test_generated_key_authenticates_dev_key_does_not(self):
        atlas = Atlas(Config(root=ROOT, db_path=self.tmp / "gen.db",
                             workspace=self.tmp / "ws2", port=0))
        # Regression: with announce_generated_key=False (the mode tests and
        # other programmatic callers use) no credential may reach stderr,
        # so suite output/logs never contain a generated key.
        captured = io.StringIO()
        with contextlib.redirect_stderr(captured):
            server = serve(atlas, announce_generated_key=False)
        try:
            generated = atlas.config.generated_admin_key
            self.assertTrue(generated)
            self.assertNotIn(generated, captured.getvalue())
            self.assertNotIn("Generated one-time", captured.getvalue())
            self.assertNotEqual(generated, "atlas-dev-admin")
            self.assertEqual(authenticate(atlas.config.api_keys, generated),
                             "admin")
            with self.assertRaises(AuthError):
                authenticate(atlas.config.api_keys, "atlas-dev-admin")
        finally:
            server.server_close()
            atlas.close()

    def test_rate_limiting_and_security_headers(self):
        server = serve(self.atlas)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            statuses = []
            headers = {}
            for _ in range(12):
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/metrics",
                    headers={"X-API-Key": "wrong-key"})
                try:
                    with urllib.request.urlopen(req, timeout=10) as resp:
                        statuses.append(resp.status)
                        headers = dict(resp.headers)
                except urllib.error.HTTPError as exc:
                    statuses.append(exc.code)
                    headers = dict(exc.headers)
            self.assertIn(429, statuses)
            self.assertEqual(statuses[-1], 429)
            self.assertIn("Content-Security-Policy", headers)
            self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
            self.assertNotIn("Python", headers.get("Server", ""))
        finally:
            server.shutdown()
            server.server_close()


class TestIdempotency(Atlas2TestCase):
    def test_create_task_idempotency_key(self):
        first = self.atlas.orchestrator.create_task(
            "Once", "Summarise ATLAS architecture", kind="general",
            idempotency_key="req-123")
        second = self.atlas.orchestrator.create_task(
            "Once", "Summarise ATLAS architecture", kind="general",
            idempotency_key="req-123")
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(self.atlas.orchestrator.list_tasks()), 1)

    def test_rerunning_terminal_task_does_not_duplicate_memory(self):
        self.atlas.seed()
        task = self.atlas.orchestrator.create_task(
            "Once", "Summarise ATLAS architecture", kind="general")
        result = self.atlas.orchestrator.run_task(task["id"])
        self.assertEqual(result["status"], "done")
        before = self.atlas.db.counts()["memories"]
        replay = self.atlas.orchestrator.run_task(task["id"])
        self.assertTrue(replay.get("idempotent_replay"))
        self.assertEqual(self.atlas.db.counts()["memories"], before)


class TestSemanticRetrieval(Atlas2TestCase):
    def test_synonym_query_finds_document(self):
        self.atlas.memory.add("Ocean calibration",
                              "The ocean entity operates valves during "
                              "inspection cycle seven.",
                              kind="fact", subject="ocean", source="test")
        self.atlas.memory.add("Mountain calibration",
                              "The mountain entity operates valves during "
                              "inspection cycle seven.",
                              kind="fact", subject="mountain", source="test")
        hits = self.atlas.memory.search("sea entity inspection valves")
        self.assertTrue(hits)
        self.assertEqual(hits[0]["title"], "Ocean calibration")

    def test_spanish_synonym_query(self):
        self.atlas.memory.add("Seguridad del sistema",
                              "La seguridad protege las claves de acceso.",
                              kind="fact", subject="seguridad", source="test")
        self.atlas.memory.add("Cocina", "El arroz necesita agua y una olla.",
                              kind="fact", subject="cocina", source="test")
        hits = self.atlas.memory.search("security password protection")
        self.assertTrue(hits)
        self.assertEqual(hits[0]["title"], "Seguridad del sistema")


class TestVerifiableAgents(Atlas2TestCase):
    def test_project_manager_plan_depends_on_goal(self):
        a = [s.action for s in plan_for("Improve database migration safety",
                                        "general")]
        b = [s.action for s in plan_for("Design a music recommendation engine",
                                        "general")]
        self.assertNotEqual(a, b)
        ctx = AgentContext(atlas=self.atlas,
                           goal="Improve database migration safety without downtime",
                           kind="general")
        result = ProjectManagerAgent().run(ctx)
        self.assertIn("database", result.data["focus_terms"])
        self.assertTrue(result.data["constraints"])

    def test_programmer_generates_verified_diff(self):
        project = self.tmp / "proj"
        project.mkdir()
        (project / "bad.py").write_text(
            "def f(x):\n    try:\n        return eval(x)\n"
            "    except:\n        return None\n")
        ctx = AgentContext(atlas=self.atlas, goal="fix bad code",
                           kind="code", target=project)
        result = ProgrammerAgent().run(ctx)
        self.assertEqual(len(result.data["patches"]), 1)
        patch = result.data["patches"][0]
        self.assertTrue(patch["verified"])
        self.assertIn("ast.literal_eval", patch["diff"])
        self.assertIn("except Exception", patch["diff"])
        # Original file untouched: patches are proposals, never auto-applied.
        self.assertIn("eval(x)", (project / "bad.py").read_text())

    def test_research_insufficient_is_not_success(self):
        ctx = AgentContext(atlas=self.atlas,
                           goal="quantum chromodynamics lattice results 2099",
                           kind="research")
        result = ResearchAgent().run(ctx)
        self.assertFalse(result.data["sufficient"])
        self.assertFalse(result.ok)

    def test_testing_without_tests_is_not_success(self):
        project = self.tmp / "notests"
        project.mkdir()
        (project / "mod.py").write_text("x = 1\n")
        ctx = AgentContext(atlas=self.atlas, goal="test it", kind="code",
                           target=project)
        result = TestingAgent().run(ctx)
        self.assertFalse(result.ok)
        self.assertIsNone(result.data["passed"])

    def test_qa_checks_evidence_and_reanalysis(self):
        project = self.tmp / "qaproj"
        project.mkdir()
        (project / "mod.py").write_text("def f():\n    return 1\n")
        (project / "README.md").write_text("# QA project\n")
        ctx = AgentContext(
            atlas=self.atlas, goal="audit mod", kind="code", target=project,
            prior={"code_reviewer": "[code_reviewer] Code review: 0 finding(s) "
                                    "across 1 files\nmod.py:1 checked",
                   "testing": "[testing] Tests PASSED (return code 0)\n"
                              "Return code: 0"})
        result = QualityAssuranceAgent().run(ctx)
        self.assertTrue(result.ok, result.detail)
        self.assertTrue(result.data["evidence_refs"])

    def test_documentation_references_and_honest_llm_label(self):
        ctx = AgentContext(
            atlas=self.atlas, goal="document", kind="general",
            prior={"research": "[research] report id 3, memory:7 cited"})
        result = DocumentationAgent().run(ctx)
        self.assertIn("Evidence references", result.detail)
        self.assertFalse(result.data["llm_used"])  # no credentials in tests
        catalog = {a["name"]: a for a in agent_catalog(llm_configured=True)}
        self.assertEqual(catalog["documentation"]["mode"], "llm-assisted")
        for name, entry in catalog.items():
            if name != "documentation":
                self.assertEqual(entry["mode"], "deterministic", name)
        self.assertTrue(all(a["uses_llm"] == (a["name"] == "documentation")
                            for a in catalog.values()))


class TestSseGap(Atlas2TestCase):
    def test_recent_events_after_id_returns_next_in_order(self):
        for i in range(60):
            self.atlas.db.event("test.event", {"i": i})
        events = self.atlas.observability.recent_events(limit=50, after_id=1)
        ids = [e["id"] for e in events]
        self.assertEqual(ids, list(range(2, 52)))


if __name__ == "__main__":
    unittest.main()
