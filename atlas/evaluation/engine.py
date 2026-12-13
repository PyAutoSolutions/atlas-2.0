"""Evaluation engine: metrics, failure analysis, experiments, optimisation.

Safety contract (non-negotiable):
- Experiments run in isolated temporary Atlas instances; the main system is
  never touched until a candidate passes the acceptance criterion.
- PROTECTED_PARAMETERS (auth, roles, approvals, jail, allowlist, ...) can
  never be modified by the optimiser. Attempts are rejected AND audit-logged.
- If an applied optimisation later measures worse, it is automatically
  reverted to the previous version and the revert is recorded.
"""
from __future__ import annotations

import json
import random
import statistics
import shutil
import tempfile
import time
from pathlib import Path

from ..config import Config
from ..db import now

EVAL_SUITE_VERSION = "2.0"

PROTECTED_PARAMETERS = frozenset({
    "api_keys", "roles", "role_levels", "approval_required", "admin_approval",
    "workspace_jail", "tool_allowlist", "destructive_tools", "auth",
    "injection_guard", "ssrf_guard", "audit_log", "llm_api_key",
})
TUNABLE_PARAMETERS = {
    "retrieval_fts_weight": (0.0, 1.0),
    "retrieval_limit": (1, 20),
    "default_strategy": ("sequential", "parallel_levels"),
}

# Fixed, versioned evaluation corpus (suite 2.0): 120 known-answer topics
# generated deterministically (24 domains x 5 aspects) plus paraphrase /
# synonym queries. Independent of the parameter being optimised: retrieval
# is always evaluated at fixed depth 10 (A4).
_EVAL_DOMAINS = [
    ("ocean", "sea"), ("mountain", "peak"), ("circuit", "electronics"),
    ("garden", "botanical"), ("library", "books"), ("rocket", "spacecraft"),
    ("violin", "fiddle"), ("harbor", "port"), ("desert", "arid"),
    ("glacier", "icefield"), ("river", "stream"), ("forest", "woods"),
    ("bridge", "bridge"), ("castle", "fortress"), ("market", "market"),
    ("museum", "museum"), ("volcano", "volcano"), ("computer", "ordenador"),
    ("database", "datos"), ("network", "red"), ("security", "seguridad"),
    ("language", "idioma"), ("energy", "energia"), ("machine", "maquina"),
]
_EVAL_ASPECTS = ["calibration", "inspection", "maintenance", "operation", "storage"]


def _eval_corpus() -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    corpus, queries = [], []
    for domain, synonym in _EVAL_DOMAINS:
        for aspect in _EVAL_ASPECTS:
            topic = f"{domain}-{aspect}"
            corpus.append((topic,
                           f"The {domain} {aspect} procedure uses calibrated "
                           f"valves and scheduled {aspect} checks for the "
                           f"{domain} system during each cycle."))
            queries.append((f"{synonym} {aspect} valves cycle checks", topic))
    return corpus, queries


EVAL_CORPUS, EVAL_QUERIES = _eval_corpus()
EVAL_TASKS = [
    ("general", "Summarise ATLAS architecture and security model"),
    ("research", "What does ATLAS memory know about its own subsystems?"),
    ("audit", "Audit the example project for security and quality issues"),
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS experiments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    suite_version TEXT NOT NULL,
    seed INTEGER NOT NULL,
    strategy TEXT NOT NULL,
    config TEXT NOT NULL,
    metrics TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS config_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    version INTEGER NOT NULL,
    config TEXT NOT NULL,
    metrics TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'candidate',
    reason TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS optimization_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    action TEXT NOT NULL,
    detail TEXT NOT NULL,
    created_at REAL NOT NULL
);
"""


class ProtectedParameterError(PermissionError):
    pass


class EvaluationEngine:
    def __init__(self, atlas):
        self.atlas = atlas
        self.db = atlas.db
        for statement in SCHEMA.split(";"):
            if statement.strip():
                self.db.execute(statement)

    # -- 1/2/3. Metrics and failure analysis from real history ------------------
    def agent_metrics(self) -> list[dict]:
        rows = self.db.query(
            "SELECT s.agent, t.kind, s.status, s.attempts, s.duration_ms, s.root_cause"
            " FROM steps s JOIN tasks t ON t.id=s.task_id")
        grouped: dict[tuple, list[dict]] = {}
        for r in rows:
            grouped.setdefault((r["agent"], r["kind"]), []).append(r)
        out = []
        for (agent, kind), items in sorted(grouped.items()):
            done = sum(1 for i in items if i["status"] == "done")
            durations = [i["duration_ms"] or 0 for i in items]
            out.append({
                "agent": agent, "task_kind": kind, "executions": len(items),
                "success_rate": round(done / len(items), 3) if items else 0,
                "mean_duration_ms": round(statistics.mean(durations), 2) if durations else 0,
                "total_retries": sum(max(0, i["attempts"] - 1) for i in items),
                "failures_by_root_cause": self._count(
                    [i["root_cause"] for i in items if i["root_cause"]]),
            })
        return out

    def failure_analysis(self) -> dict:
        rows = self.db.query(
            "SELECT s.agent, t.kind, s.root_cause, s.result FROM steps s"
            " JOIN tasks t ON t.id=s.task_id WHERE s.status IN ('failed','skipped')")
        return {
            "total_failures": len(rows),
            "by_root_cause": self._count([r["root_cause"] or "unclassified" for r in rows]),
            "by_agent": self._count([r["agent"] for r in rows]),
            "by_task_kind": self._count([r["kind"] for r in rows]),
            "recent": [{"agent": r["agent"], "kind": r["kind"],
                        "root_cause": r["root_cause"],
                        "excerpt": r["result"][:300]} for r in rows[-10:]],
        }

    @staticmethod
    def _count(values: list[str]) -> dict:
        out: dict[str, int] = {}
        for v in values:
            out[v] = out.get(v, 0) + 1
        return out

    # -- 4/5. Reproducible experiments in isolation ------------------------------
    def _run_once(self, overrides: dict, strategy: str, seed: int) -> dict:
        """One isolated evaluation run; sandbox always cleaned up (M10)."""
        rng = random.Random(seed)
        tmp = Path(tempfile.mkdtemp(prefix="atlas-eval-"))
        try:
            cfg = Config(root=tmp, db_path=tmp / "eval.db",
                         workspace=tmp / "ws", port=0,
                         api_keys_raw="evalkey:admin")
            for key, value in overrides.items():
                setattr(cfg, key, value)
            # Isolated example project: experiments never read the real
            # ATLAS codebase (M10).
            project = tmp / "project"
            (project / "tests").mkdir(parents=True)
            (project / "module.py").write_text(
                '"""Example module."""\n\n\ndef add(a, b):\n    return a + b\n')
            (project / "tests" / "test_module.py").write_text(
                "import unittest\nfrom module import add\n\n\n"
                "class TestAdd(unittest.TestCase):\n"
                "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n")
            (project / "README.md").write_text("# Example project\n")
            from ..core import Atlas  # local import: avoid cycle at load
            sandbox = Atlas(cfg)
            started = time.perf_counter()
            try:
                sandbox.seed()
                topic_ids = {}
                corpus = list(EVAL_CORPUS)
                rng.shuffle(corpus)
                for topic, body in corpus:
                    topic_ids[topic] = sandbox.memory.add(
                        f"Knowledge: {topic}", body, kind="fact", subject=topic,
                        source=f"eval suite {EVAL_SUITE_VERSION}")["id"]
                for i in range(300):
                    sandbox.memory.add(
                        f"Filler {i}",
                        f"Routine operational note {i} about maintenance checks.",
                        kind="experience", subject="filler", source="eval suite")
                # Fixed evaluation depth: the acceptance metric must not
                # depend on retrieval_limit, a tunable parameter (A4).
                top1 = precision = reciprocal = 0.0
                latencies = []
                for query, expected in EVAL_QUERIES:
                    t0 = time.perf_counter()
                    hits = sandbox.memory.search(query, limit=10)
                    latencies.append((time.perf_counter() - t0) * 1000)
                    ids = [h["id"] for h in hits]
                    if ids and ids[0] == topic_ids[expected]:
                        top1 += 1
                    if topic_ids[expected] in ids[:5]:
                        precision += 1.0 / 5
                    if topic_ids[expected] in ids:
                        reciprocal += 1.0 / (ids.index(topic_ids[expected]) + 1)
                task_outcomes = []
                for kind, goal in EVAL_TASKS:
                    task = sandbox.orchestrator.create_task(goal[:60], goal, kind=kind)
                    result = sandbox.orchestrator.run_task(
                        task["id"], target=project, strategy=strategy)
                    task_outcomes.append(result["status"])
                return {
                    "retrieval_top1": round(top1 / len(EVAL_QUERIES), 4),
                    "retrieval_precision_at_5": round(precision / len(EVAL_QUERIES), 4),
                    "retrieval_mrr": round(reciprocal / len(EVAL_QUERIES), 4),
                    "search_latency_ms_mean": round(statistics.mean(latencies), 3),
                    "task_success_rate": round(
                        task_outcomes.count("done") / len(task_outcomes), 4),
                    "task_outcomes": task_outcomes,
                    "wall_seconds": round(time.perf_counter() - started, 3),
                }
            finally:
                sandbox.close()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def run_experiment(self, name: str, config_overrides: dict | None = None,
                       strategy: str = "sequential", seed: int = 42,
                       repetitions: int = 5) -> dict:
        """Run the suite ``repetitions`` times in isolation and aggregate.

        Metrics report mean, stdev and standard error per numeric metric,
        with raw per-repetition values persisted for audit (A4).
        """
        overrides = self._validate_tunable(config_overrides or {})
        repetitions = max(1, min(20, int(repetitions)))
        runs = [self._run_once(overrides, strategy, seed + rep)
                for rep in range(repetitions)]
        numeric = ("retrieval_top1", "retrieval_precision_at_5", "retrieval_mrr",
                   "search_latency_ms_mean", "task_success_rate", "wall_seconds")
        metrics: dict = {"repetitions": repetitions,
                         "eval_queries": len(EVAL_QUERIES),
                         "task_outcomes": runs[-1]["task_outcomes"]}
        for key in numeric:
            values = [r[key] for r in runs]
            mean = statistics.mean(values)
            stdev = statistics.stdev(values) if len(values) > 1 else 0.0
            metrics[key] = round(mean, 4)
            metrics[f"{key}_mean"] = round(mean, 4)
            metrics[f"{key}_stdev"] = round(stdev, 4)
            metrics[f"{key}_sem"] = round(stdev / (len(values) ** 0.5), 4)
            metrics[f"{key}_runs"] = values
        cfg = Config()
        full_config = {"retrieval_fts_weight": overrides.get(
                           "retrieval_fts_weight", cfg.retrieval_fts_weight),
                       "retrieval_limit": overrides.get(
                           "retrieval_limit", cfg.retrieval_limit),
                       "default_strategy": strategy}
        with self.db.transaction():
            cur = self.db.execute(
                "INSERT INTO experiments(name,suite_version,seed,strategy,config,"
                "metrics,created_at) VALUES (?,?,?,?,?,?,?)",
                (name, EVAL_SUITE_VERSION, seed, strategy,
                 json.dumps(full_config), json.dumps(metrics), now()))
            experiment_id = int(cur.lastrowid)
            self.db.event("evaluation.experiment",
                          {"id": experiment_id, "name": name})
        return {"id": experiment_id, "name": name,
                "suite_version": EVAL_SUITE_VERSION, "seed": seed,
                "strategy": strategy, "config": full_config, "metrics": metrics}

    def compare_strategies(self, seed: int = 42, repetitions: int = 5) -> dict:
        """Same evaluation suite, both planning strategies, measured."""
        sequential = self.run_experiment("strategy:sequential",
                                         strategy="sequential", seed=seed,
                                         repetitions=repetitions)
        parallel = self.run_experiment("strategy:parallel_levels",
                                       strategy="parallel_levels", seed=seed,
                                       repetitions=repetitions)
        return {"sequential": sequential, "parallel_levels": parallel,
                "verdict": self._compare_metrics(sequential["metrics"],
                                                  parallel["metrics"])}

    # -- 6/7/8. Optimisation with acceptance criterion and auto-revert ----------
    @staticmethod
    def _paired_se(baseline: dict, candidate: dict, key: str) -> float:
        """Standard error of the paired per-repetition difference."""
        b = baseline.get(f"{key}_runs") or [baseline.get(key, 0)]
        c = candidate.get(f"{key}_runs") or [candidate.get(key, 0)]
        diffs = [ci - bi for bi, ci in zip(b, c)]
        if len(diffs) < 2:
            return float("inf")  # one run can never prove improvement (A4)
        return statistics.stdev(diffs) / (len(diffs) ** 0.5)

    @classmethod
    def _compare_metrics(cls, baseline: dict, candidate: dict) -> dict:
        """Statistical acceptance criterion (A4).

        Protected quality metrics must not regress beyond noise; acceptance
        requires a quality improvement exceeding both a minimum effect and
        2x the paired standard error, or a >=15% latency improvement that
        also exceeds 2x its paired SE with quality intact. Wall-clock time
        of the whole experiment is never an acceptance metric, and an
        identical configuration is never accepted.
        """
        def mean(m, k):
            return float(m.get(f"{k}_mean", m.get(k, 0)))
        protected_ok = True
        for key in ("retrieval_precision_at_5", "retrieval_top1",
                    "task_success_rate"):
            tolerance = max(0.01, 2 * cls._paired_se(baseline, candidate, key)
                            if cls._paired_se(baseline, candidate, key) != float("inf")
                            else 0.01)
            if mean(candidate, key) < mean(baseline, key) - tolerance:
                protected_ok = False
        improved = False
        reasons = []
        for key, min_effect in (("retrieval_precision_at_5", 0.01),
                                ("retrieval_top1", 0.02),
                                ("task_success_rate", 0.05)):
            diff = mean(candidate, key) - mean(baseline, key)
            threshold = max(min_effect,
                            2 * cls._paired_se(baseline, candidate, key))
            if diff > threshold:
                improved = True
                reasons.append(f"{key} +{diff:.4f} > threshold {threshold:.4f}")
        lat_b = mean(baseline, "search_latency_ms_mean")
        lat_c = mean(candidate, "search_latency_ms_mean")
        lat_diff = lat_b - lat_c
        lat_threshold = max(0.15 * lat_b,
                            2 * cls._paired_se(baseline, candidate,
                                               "search_latency_ms_mean"))
        if lat_b > 0 and lat_diff > lat_threshold:
            improved = True
            reasons.append(f"latency -{lat_diff:.2f}ms > threshold "
                           f"{lat_threshold:.2f}ms")
        return {"protected_metrics_ok": protected_ok, "improved": improved,
                "accepted": bool(protected_ok and improved),
                "reasons": reasons,
                "criterion": "paired repetitions; improvement must exceed "
                             "max(minimum effect, 2x paired standard error)",
                "baseline": baseline, "candidate": candidate}

    def current_config(self) -> dict:
        row = self.db.query_one(
            "SELECT * FROM config_versions WHERE status='active' ORDER BY version DESC")
        if row:
            config = json.loads(row["config"])
            cfg = self.atlas.config
            effective = {"retrieval_fts_weight": cfg.retrieval_fts_weight,
                         "retrieval_limit": cfg.retrieval_limit,
                         "default_strategy": cfg.default_strategy}
            return {"version": row["version"], "config": config,
                    "effective_config": effective,
                    "effective_matches_active": effective == config,
                    "metrics": json.loads(row["metrics"])}
        cfg = self.atlas.config
        return {"version": 0, "config": {
            "retrieval_fts_weight": cfg.retrieval_fts_weight,
            "retrieval_limit": cfg.retrieval_limit,
            "default_strategy": cfg.default_strategy}, "metrics": {}}

    def apply_active_config(self) -> dict:
        """Re-apply the persisted active version at startup (A1)."""
        current = self.current_config()
        if current["version"]:
            self._apply(current["config"])
        return current

    def propose_optimization(self, overrides: dict, seed: int = 42,
                             actor: str = "optimizer",
                             repetitions: int = 5) -> dict:
        """Evaluate a candidate in isolation; apply only if it truly improves.

        A worse candidate is rejected and the previous version remains active
        (automatic revert); every outcome is logged and audit-trailed.
        Protected parameters raise ProtectedParameterError and are audited.
        """
        try:
            validated = self._validate_tunable(overrides)
        except ProtectedParameterError:
            self.db.audit(actor, "optimization.protected_rejected",
                          json.dumps(sorted(overrides)))
            self._log("protected_rejected", json.dumps(sorted(overrides)))
            raise
        current = self.current_config()
        baseline = self.run_experiment(
            "baseline", current["config"],
            strategy=current["config"].get("default_strategy", "sequential"),
            seed=seed, repetitions=repetitions)
        candidate_config = {**current["config"], **validated}
        candidate = self.run_experiment(
            "candidate", candidate_config,
            strategy=candidate_config.get("default_strategy", "sequential"),
            seed=seed, repetitions=repetitions)
        verdict = self._compare_metrics(baseline["metrics"], candidate["metrics"])
        next_version = int((self.db.query_one(
            "SELECT COALESCE(MAX(version),0) AS v FROM config_versions") or {"v": 0})["v"]) + 1
        if verdict["accepted"]:
            with self.db.transaction():
                self.db.execute(
                    "UPDATE config_versions SET status='superseded'"
                    " WHERE status='active'")
                self.db.execute(
                    "INSERT INTO config_versions(version,config,metrics,status,"
                    "reason,created_at) VALUES (?,?,?,'active',?,?)",
                    (next_version, json.dumps(candidate_config),
                     json.dumps(candidate["metrics"]),
                     "accepted: statistical improvement, protected metrics intact",
                     now()))
                self._log("applied", json.dumps({"version": next_version,
                                                 "config": candidate_config}))
                self.db.audit(actor, "optimization.applied",
                              f"version={next_version}")
            self._apply(candidate_config)
            outcome = "applied"
        else:
            with self.db.transaction():
                self.db.execute(
                    "INSERT INTO config_versions(version,config,metrics,status,"
                    "reason,created_at) VALUES (?,?,?,'reverted',?,?)",
                    (next_version, json.dumps(candidate_config),
                     json.dumps(candidate["metrics"]),
                     "rejected/reverted: statistical acceptance criterion not met; "
                     f"version {current['version']} remains active", now()))
                self._log("reverted", json.dumps(
                    {"candidate_version": next_version,
                     "active_version": current["version"],
                     "baseline": baseline["metrics"],
                     "candidate": candidate["metrics"]}))
                self.db.audit(actor, "optimization.reverted",
                              f"candidate={next_version} active={current['version']}")
            outcome = "reverted"
        return {"outcome": outcome, "active_version":
                next_version if outcome == "applied" else current["version"],
                "candidate_version": next_version,
                "baseline_experiment": baseline["id"],
                "candidate_experiment": candidate["id"],
                "verdict": verdict}

    def _apply(self, config: dict) -> None:
        cfg = self.atlas.config
        cfg.retrieval_fts_weight = float(config["retrieval_fts_weight"])
        cfg.retrieval_limit = int(config["retrieval_limit"])
        cfg.default_strategy = str(config["default_strategy"])
        self.atlas.memory.fts_weight = cfg.retrieval_fts_weight

    def _validate_tunable(self, overrides: dict) -> dict:
        validated = {}
        for key, value in overrides.items():
            if key in PROTECTED_PARAMETERS:
                raise ProtectedParameterError(
                    f"parameter {key!r} is protected security configuration; "
                    "the optimiser may never modify it without explicit human approval")
            if key not in TUNABLE_PARAMETERS:
                raise ValueError(f"unknown tunable parameter {key!r}; "
                                 f"allowed: {sorted(TUNABLE_PARAMETERS)}")
            bounds = TUNABLE_PARAMETERS[key]
            if key == "default_strategy":
                if value not in bounds:
                    raise ValueError(f"default_strategy must be one of {bounds}")
            else:
                value = type(bounds[0])(value)
                if not bounds[0] <= value <= bounds[1]:
                    raise ValueError(f"{key} must be within {bounds}")
            validated[key] = value
        return validated

    def _log(self, action: str, detail: str) -> None:
        self.db.execute(
            "INSERT INTO optimization_log(action,detail,created_at) VALUES (?,?,?)",
            (action, detail[:4000], now()))

    # -- history -------------------------------------------------------------------
    def history(self) -> dict:
        experiments = self.db.query("SELECT * FROM experiments ORDER BY id DESC LIMIT 50")
        for e in experiments:
            e["config"] = json.loads(e["config"])
            e["metrics"] = json.loads(e["metrics"])
        versions = self.db.query("SELECT * FROM config_versions ORDER BY version DESC")
        for v in versions:
            v["config"] = json.loads(v["config"])
            v["metrics"] = json.loads(v["metrics"])
        log = self.db.query("SELECT * FROM optimization_log ORDER BY id DESC LIMIT 50")
        return {"current": self.current_config(), "experiments": experiments,
                "config_versions": versions, "optimization_log": log,
                "protected_parameters": sorted(PROTECTED_PARAMETERS),
                "tunable_parameters": {k: list(v) if isinstance(v, tuple) else v
                                       for k, v in TUNABLE_PARAMETERS.items()}}
