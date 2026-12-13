# ATLAS test report

Environment: Python 3.12.3, Linux x86_64, stdlib only. No result below is
estimated; each was produced by running the command shown.

This document contains **two distinct executions**. They are not
interchangeable:

| Execution | Version | Date | Suite size | Status |
|---|---|---|---|---|
| **Current** | ATLAS 2.0.1 | 12 Dec 2026 | **67 tests** | **Current result** |
| Historical | ATLAS 1.0.0 | 12 Dec 2026 (earlier that day, tag `atlas-1.0`) | 33 tests | Superseded; kept for the record |

The 33-test figures further down describe ATLAS 1.0 only. They are **not**
the current suite size and must not be cited as the current result.

## Current execution — ATLAS 2.0.1, 12 Dec 2026, 67 tests

Command:

```bash
ATLAS_API_KEYS='test-admin:test,operator:test2' python3 -m unittest discover -s tests
```

Result: **67 tests ran, OK** (23.496 s in the recorded run). Composition:
original 33 (unchanged) + 27 ATLAS 2.0 regression tests
(`tests/test_atlas2_regressions.py`, covering audit defects A1–A5,
idempotency, semantic retrieval, verifiable agents, honest ok/LLM
labelling, SSE ordering) + 7 concurrent-idempotency tests
(`tests/test_idempotency_concurrency.py`, 10/50/100 callers in threads
and in separate processes).

The recorded output is `results/tests-67.txt` (sanitised: the ephemeral
test-server admin key line is redacted; see `results/REPRODUCE.md` for how
to reproduce without printing any credential, and for the distinction
between this stored record and an independent verification run).

Also executed on 12 Dec 2026 for ATLAS 2.0.1:

- `python3 scripts/e2e_demo.py` — PASSED (bug reproduced, approved fix,
  tests pass, second-process retrieval).
- `python3 scripts/evaluation_demo.py` — PASSED (120-query suite × 5
  repetitions; non-improving candidate rejected/reverted; protected
  parameter rejected and audit-logged).
- `python3 scripts/benchmark.py` — insert 4,474.1 ops/s; search
  541.5 ops/s, mean 1.84 ms; retrieval top-1 10/10. See
  `docs/BENCHMARK.md` / `results/benchmark.txt` (same recorded run).
- Benchmark-challenge protocol (2,030 memories, 110 queries, seed
  20261212): synonym P@1 1.00 (1.0: 0.50), overall P@1 0.909,
  contradictions 10/10, obsolete never returned, mean latency 2.81 ms.
- No LLM credentials in environment: live LLM path still unverified;
  no deterministic-vs-LLM comparison is claimed.

## Historical execution — ATLAS 1.0.0, 12 Dec 2026, 33 tests (superseded)

The following describes the original ATLAS 1.0 delivery (tag
`atlas-1.0`, commit `b2a039a`), before the ATLAS 2.0 audit fixes. It is
retained so the 1.0 → 2.0 progression is auditable. **None of the
figures in this section is a current result.**

Command:

```bash
python3 -m unittest discover -s tests -v
```

Result at that time: **33 tests ran, OK** (~1.8 s) after audit fixes and
the evaluation subsystem. Coverage by class:

- `TestMemory` (5): hybrid search ranking, kind validation, supersede history,
  contradiction detection, SQL-injection inertness.
- `TestKnowledgeGraph` (1): neighbours + BFS path + missing node.
- `TestPlanning` (3): topological order, cycle rejection, self-dependency.
- `TestToolsSecurity` (5): jail traversal blocked, destructive approval,
  unknown tool rejected, auth/roles, injection scan.
- `TestResearch` (2): insufficient evidence declared; sufficient with memory.
- `TestCodeIntel` (2): buggy example analysed; its tests really fail pre-fix.
- `TestOrchestrator` (2): general task completes + persists; code task on the
  buggy project detects the failing suite and is honestly marked failed.
- `TestConcurrencyAndRecovery` (2): 40 parallel writes/searches; database
  reopened in a new instance retrieves persisted memory.
- `TestAPIIntegration` (6): live HTTP server — public health, 401/403 auth and
  roles, memory→search→task flow, destructive-tool admin approval (operator
  cannot self-approve), terminal has no shell, static UI served.

### ATLAS 1.0 end-to-end acceptance scenario (historical)

Command:

```bash
python3 scripts/e2e_demo.py
```

Result at that time: **E2E PASSED, exit 0.** Checks, in order: seed → task
decomposed into 7 dependent steps → architect/reviewer/security executed →
testing agent detected the failing suite → task honestly failed → revision
request persisted (memory 5) → generated reproduction test failed before
the fix → correction applied through the approval mechanism (audit-logged)
→ all tests passed → verification task done → outcome retrieved by a
**second process** from the same database. Evidence file:
`workspace/e2e_report.md` (regenerated per run).

### ATLAS 1.0 benchmark (historical)

Command: `python3 scripts/benchmark.py` → `docs/BENCHMARK.md` as of 1.0
(measured insert/search throughput, latency, retrieval top-1 9/10,
precision@5 at its 0.2 maximum, parallel task timings, memory use).
Current benchmark figures are in the ATLAS 2.0.1 section above and in
`docs/BENCHMARK.md`.

### ATLAS 1.0 live server verification, manual curl (historical)

`ATLAS_PORT=8877 python3 -m atlas serve`, then real requests:
`/api/health` ok (deterministic mode), memory created (id 4), hybrid
search returned ranked results with FTS/TF-IDF scores, multi-agent task
created+run via API reached `done`, `/api/analyze` on the buggy example
returned AST metrics, UI HTML served with the ATLAS title. Server
stopped after verification.

### ATLAS 1.0 evaluation demo (historical)

Command: `python3 scripts/evaluation_demo.py` → **EVALUATION DEMO
PASSED.** Measured at that time: sequential vs parallel_levels both
success 1.0, precision@5 0.2, top-1 0.8 (wall 0.191 s vs 0.202 s in the
recorded run); worse candidate (`retrieval_limit=1`) precision@5
0.20 → 0.16, detected and automatically reverted with active config
unchanged; protected-parameter attempt rejected and present in the
audit log.

## Not tested (stated plainly, applies to both executions)

- LLM live path (no credentials in build environment).
- Docker image/compose (no Docker available).
- FastAPI/PostgreSQL/Redis adapters (documented designs, not shipped code).
- Browser-rendered UI interaction (HTML/JS served and API-verified; no
  headless browser in this environment).
