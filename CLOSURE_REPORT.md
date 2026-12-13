# ATLAS 2.0 — Closure report (concurrent idempotency defect)

Date: 12 Dec 2026. Branch `atlas-2.0`; tag `atlas-1.0` → `b2a039a`
(original, untouched). No ATLAS 3.0, no new features: this closes a
reproducible defect found in independent review of the delivered ZIP.

## Defect and root cause

`Orchestrator.create_task(idempotency_key=...)` and
`MemoryEngine.add(dedupe_key=...)` did check-then-insert: SELECT for the
key **outside** any transaction, then INSERT inside one. The in-process
`threading.RLock` in `Database` does not span separate connections or
processes, so concurrent equivalent callers all observed "no existing
record", all inserted, and the UNIQUE constraint rejected all but one
with a raw `sqlite3.IntegrityError` (HTTP 500 through the API).

## Evidence before the fix

Reproduction script: 20 threads, each with its own `Atlas`/connection to
the same DB file, released simultaneously with a barrier, same key.

```
task ids= [1] ok= 1 errors= 19
  IntegrityError: UNIQUE constraint failed: tasks.idempotency_key
memory ids= [1] ok= 1 errors= 19
  IntegrityError: UNIQUE constraint failed: memories.dedupe_key
```

## Fix

- Existence check + insert moved inside one `BEGIN IMMEDIATE`
  transaction (`atlas/orchestrator.py`, `atlas/memory.py`). SQLite
  serialises writers across threads and processes; queued callers then
  observe the winner's committed record and return it.
- `busy_timeout` 10 s → 30 s (and connect timeout 30 s) so 100-way
  contention queues instead of failing (`atlas/db.py`).
- UNIQUE constraints unchanged. An `IntegrityError` fallback resolves to
  the winning record instead of leaking the raw SQLite error.
- Incompatible key reuse is an explicit conflict,
  `IdempotencyConflictError` (HTTP 409):
  - task: different title, goal, kind or step plan;
  - memory: different kind, subject, title, body, source or confidence.
  Equivalent retries return the original record. Non-string keys are
  rejected with `ValueError`.
- API (`atlas/server.py`): POST `/api/tasks` accepts `idempotency_key`,
  POST `/api/memory` accepts `dedupe_key`; conflicts map to HTTP 409,
  never a generic 500.
- Decision recorded as ADR-11 in `docs/ADR.md`; CHANGELOG 2.0.1 entry.

## Evidence after the fix

Same reproduction script:

```
task ids= [1] ok= 20 errors= 0
memory ids= [1] ok= 20 errors= 0
```

New regression suite `tests/test_idempotency_concurrency.py` (7 tests,
barrier-forced races, separate connection per caller):

- tasks: 10 / 50 / 100 threads and 10 / 50 / 100 processes, same
  `idempotency_key` → one task, one ID for all, zero errors, one
  `task.created` event, steps present, `integrity_check` ok.
- memories: 10 / 50 / 100 threads and 10 / 50 / 100 processes, same
  `dedupe_key` → one memory, one ID for all, zero errors, FTS row count
  equals memory count, `integrity_check` ok.
- incompatible payloads: sequential conflict, concurrent two-variant
  race (one variant wins, the rest get `IdempotencyConflictError`, no
  `IntegrityError` ever), and API mapping (201 equivalent retry with
  same ID, 409 on incompatible reuse for both endpoints).

Full suite: **67 tests OK** (60 previous + 7 new) in ~25 s
(`python3 -m unittest discover -s tests`).

## Demos and benchmark (re-run after the fix)

- `scripts/e2e_demo.py` — E2E PASSED (bug detected, task honestly
  failed, correction verified, second process retrieved outcome).
- `scripts/evaluation_demo.py` — EVALUATION DEMO PASSED (non-improving
  candidate rejected and reverted, protected parameter rejected).
- `scripts/benchmark.py` — insert 4,474.1 ops/s, search 541.5 ops/s,
  mean search latency 1.84 ms, retrieval top-1 10/10, precision@5 0.2
  (maximum possible with one relevant doc per query), RSS 44.06 MB.
  Full table written to `docs/BENCHMARK.md` by the script.

## Changes vs previous commit (`5a3b328`)

`atlas/db.py`, `atlas/memory.py`, `atlas/orchestrator.py`,
`atlas/server.py` (fix), `tests/test_idempotency_concurrency.py` (new),
`CHANGELOG.md`, `docs/ADR.md`, `docs/BENCHMARK.md` (regenerated),
`CLOSURE_REPORT.md` (this file). Exact `git diff --stat` for the closure
commit is reproduced in the delivery message and verifiable from the
bundle with `git show --stat atlas-2.0`.

## Git evidence (verifiable from the bundle)

```
git bundle verify atlas-2.0.bundle
git clone atlas-2.0.bundle atlas-check && cd atlas-check
git tag -l                 # atlas-1.0
git rev-list -n 1 atlas-1.0   # b2a039a... (original 1.0 commit)
git branch -a              # atlas-2.0 present
git log --oneline atlas-1.0..atlas-2.0
```

Delivery artefacts (sizes and SHA-256 in the delivery message):
`atlas-2.0.bundle` (branches + tags), `atlas-2.0-fixed.zip` (source,
tests, docs; no `.git`, no DBs, no `__pycache__`),
`atlas-audit-2-reports.zip` (second-audit REPORT/DEFECTS/
CORRECTION_PLAN + scripts + results, separate from the code ZIP).

## Remaining known limitations (unchanged, documented)

From the second audit: 4 medium (no TLS in stdlib server, subprocess
isolation is not a sandbox, live LLM unverified without credentials,
admin self-approval) and 6 low. None were in scope for this closure;
no functionality was removed and no security mechanism was weakened.
