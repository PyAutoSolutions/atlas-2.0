#!/usr/bin/env python3
"""Reproducible self-evaluation / optimisation scenario (real execution).

Proves, with measured numbers:
1. Agent metrics and failure root causes from real execution history.
2. Sequential vs parallel_levels planning strategies on the same fixed suite.
3. A candidate that does not improve fixed-depth quality beyond statistical
   noise (retrieval_limit no longer games the metric) is rejected/reverted.
4. A protected security parameter cannot be modified by the optimiser;
   the attempt is rejected and audit-logged.

Usage: python3 scripts/evaluation_demo.py   (exit 0 only if all checks pass)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from atlas.config import Config  # noqa: E402
from atlas.core import Atlas  # noqa: E402
from atlas.evaluation import ProtectedParameterError  # noqa: E402


def check(label: str, condition: bool) -> None:
    print(f"[{'OK ' if condition else 'FAIL'}] {label}")
    if not condition:
        raise SystemExit(f"EVALUATION DEMO FAILED: {label}")


def main() -> int:
    import tempfile
    tmp = Path(tempfile.mkdtemp(prefix="atlas-eval-demo-"))
    atlas = Atlas(Config(root=ROOT, db_path=tmp / "eval_demo.db",
                         workspace=tmp / "ws", port=0))
    atlas.seed()

    # Real history: one general task (succeeds) + one code task on the buggy
    # example (testing step fails) so failure analysis has real causes.
    task = atlas.orchestrator.create_task(
        "Eval history general", "Summarise ATLAS architecture and security",
        kind="general")
    atlas.orchestrator.run_task(task["id"])
    buggy = atlas.orchestrator.create_task(
        "Eval history buggy", "Audit the buggy example and verify with tests",
        kind="code")
    atlas.orchestrator.run_task(buggy["id"],
                                target=ROOT / "examples" / "buggy_project")

    metrics = atlas.evaluation.agent_metrics()
    check(f"agent metrics computed for {len(metrics)} agent/kind pairs",
          len(metrics) >= 5)
    failures = atlas.evaluation.failure_analysis()
    print("Failure analysis:", json.dumps(failures["by_root_cause"]))
    check("failure root causes recorded (test_failure present)",
          failures["by_root_cause"].get("test_failure", 0) >= 1)

    comparison = atlas.evaluation.compare_strategies(seed=42)
    for name in ("sequential", "parallel_levels"):
        m = comparison[name]["metrics"]
        print(f"{name}: success={m['task_success_rate']} "
              f"precision@5={m['retrieval_precision_at_5']} "
              f"top1={m['retrieval_top1']} wall={m['wall_seconds']}s")
    check("both strategies executed the fixed suite",
          comparison["sequential"]["metrics"]["task_outcomes"]
          == comparison["parallel_levels"]["metrics"]["task_outcomes"])

    before = atlas.evaluation.current_config()
    result = atlas.evaluation.propose_optimization(
        {"retrieval_limit": 1}, seed=42, actor="evaluation_demo")
    print("Non-improving candidate verdict:", json.dumps(result["verdict"], indent=2))
    check("non-improving candidate rejected and automatically REVERTED",
          result["outcome"] == "reverted")
    after = atlas.evaluation.current_config()
    check("active configuration unchanged after revert",
          after["config"] == before["config"]
          and atlas.config.retrieval_limit == before["config"]["retrieval_limit"])

    try:
        atlas.evaluation.propose_optimization(
            {"approval_required": False}, actor="evaluation_demo")
        check("protected parameter modification rejected", False)
    except ProtectedParameterError:
        check("protected parameter modification rejected", True)
    audit = atlas.observability.audit_log(limit=20)
    check("protected attempt recorded in audit log",
          any(a["action"] == "optimization.protected_rejected" for a in audit))

    history = atlas.evaluation.history()
    check("version + experiment history persisted and queryable",
          len(history["experiments"]) >= 4 and len(history["config_versions"]) >= 1)
    atlas.close()
    print("\nEVALUATION DEMO PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
