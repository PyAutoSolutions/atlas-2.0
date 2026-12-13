# ATLAS changelog

## 2.0.2 — 12 Dec 2026 (branch `atlas-2.0`; closure fix, no new features)

- **Generated key no longer printed during tests.** One regression test
  started an ephemeral server with no configured keys, and `serve()`
  printed the generated one-time admin key to stderr, so suite output
  could contain a credential. `serve()` now takes
  `announce_generated_key=True` by default (interactive CLI: the operator
  sees the key once to store it); programmatic callers and tests pass
  `announce_generated_key=False`, and the key stays only in memory. A
  regression assertion verifies the generated key never reaches stderr
  in that mode. Authentication is unchanged: no default key, no weaker
  checks. Suite still 67 tests, all passing, with no printed key whether
  or not `ATLAS_API_KEYS` is set.

## 2.0.1 — 12 Dec 2026 (branch `atlas-2.0`; closure fix, no new features)

- **Concurrent idempotency defect (found by independent ZIP review).**
  Concurrent equivalent calls with the same `idempotency_key` (task
  creation) or `dedupe_key` (memory write) on separate connections raced
  check-then-insert outside a transaction; all but one caller failed with
  `sqlite3.IntegrityError: UNIQUE constraint failed`. Reproduced before the
  fix: 20 concurrent callers → 1 success, 19 IntegrityErrors, for both
  operations. Fix: existence check + insert now run inside one
  `BEGIN IMMEDIATE` transaction (writers serialise on SQLite's lock,
  `busy_timeout` raised to 30 s), with the UNIQUE constraint kept and an
  IntegrityError fallback that resolves to the winning record. Every
  equivalent caller now receives the same record; no duplicates.
- **Incompatible key reuse is an explicit conflict.** Reusing a key with
  different data (task: title/goal/kind/step plan; memory: kind, subject,
  title, body, source, confidence) raises `IdempotencyConflictError`,
  mapped to HTTP 409 by the API, which now also accepts
  `idempotency_key` / `dedupe_key` in POST bodies. Raw SQLite errors never
  leak as HTTP 500 for this path.
- **Regression tests** (`tests/test_idempotency_concurrency.py`, 7 tests):
  10/50/100 concurrent callers in threads and in separate processes for
  both operations (barrier-forced race, separate connections), one record,
  one ID, zero unexpected errors, `integrity_check` ok, FTS consistent,
  incompatible-payload conflict (sequential, concurrent and via API 409).
  Suite total: 67 tests (60 previous + 7 new), all passing.
- Reproducible delivery: `git bundle` with `atlas-2.0` + `atlas-1.0`,
  fixed ZIP and second-audit reports ZIP; see `CLOSURE_REPORT.md`.

## 2.0.0 — 12 Dec 2026 (branch `atlas-2.0`; 1.0 preserved as tag `atlas-1.0`)

Second generation driven by the independent ATLAS BENCHMARK CHALLENGE audit
(0 critical, 5 high, 11 medium, 8 low). All five high-severity defects are
fixed, each with regression tests in `tests/test_atlas2_regressions.py`
(27 new tests; original 33 unchanged and still passing; 60 total).

### High-severity fixes

- **A1 — applied optimisation lost on restart while reported active.**
  The persisted active config version is now reapplied to the live config
  at startup (`EvaluationEngine.apply_active_config`, called by `Atlas`).
  `current_config()` reports `effective_config` and
  `effective_matches_active` so divergence is visible, never silent.
- **A2 — memory + FTS writes not atomic.** `Database.transaction()`
  (BEGIN IMMEDIATE, nested blocks join the outer transaction, rollback on
  error). Memory add/supersede/retract, task creation, task finish +
  result memory, experiment/config-version writes are single transactions.
  Startup also repairs any legacy memory↔FTS divergence and audits it.
- **A3 — zombie task + orphan process after SIGKILL.** Startup recovery
  marks `running` tasks/steps `interrupted` (root cause
  `process_interrupted`); tasks resume explicitly without re-executing
  done steps. Test subprocesses run in their own process group, are
  registered in `child_processes`, are group-killed on timeout, and
  orphans left by a killed parent are killed at startup after a
  cmdline check (PID-reuse guard).
- **A4 — auto-optimisation accepted noise.** Evaluation suite v2.0:
  120 known-answer queries (was 10), 5 repetitions per configuration in
  isolated sandboxes, mean/stdev/SEM reported, acceptance requires a
  quality gain exceeding max(minimum effect, 2× paired standard error)
  or a ≥15% latency gain exceeding 2× paired SE. Retrieval is measured
  at fixed depth 10, so `retrieval_limit` can no longer game the metric.
  A single repetition can never prove improvement. Auto-revert and the
  protected-parameter list are unchanged and tested.
- **A5 — known default dev key, no rate limiting.** There is no default
  key. With `ATLAS_API_KEYS` unset the server generates a random admin
  key, prints it once to stderr, and never persists it. Failed auth is
  rate-limited per IP (10 failures / 60 s → HTTP 429). Security headers
  (CSP, nosniff, frame denial, no-referrer, no-store) on all responses;
  server version not disclosed; generic 500s; SSE uses one-time 60 s
  tokens instead of the API key in the query string; the UI keeps the
  key in `sessionStorage`, not `localStorage`.

### Persistence, recovery, idempotency

- Startup `PRAGMA integrity_check`; a corrupt database refuses to start
  with recovery guidance and is never overwritten. An unexpectedly empty
  DB file is flagged in the startup report and audit log.
- Idempotency: `create_task(idempotency_key=...)`, memory `dedupe_key`,
  and re-running a terminal task returns the recorded outcome
  (`idempotent_replay`) without duplicating memory or effects.
- `steps.max_attempts` is persisted and honoured (was ignored, B1).

### Semantic retrieval (stdlib only)

- Curated ES/EN synonym expansion (~100 groups, synonym weight 0.65),
  light ES/EN stemming, stopword filtering, cached inverted index +
  TF-IDF vectors (candidates only, no corpus rescan), title weighting,
  coordination-level coverage, and a corrected bm25 normalisation
  (1.0 rewarded weak FTS matches). Measured with the benchmark-challenge
  protocol (2,030 memories, 110 queries, seed 20261212): synonym P@1
  **0.50 → 1.00**, overall P@1 0.818 → 0.909 (1.00 excluding the
  by-design obsolete-old-code category), mean search latency
  ~70 ms → ~2.8 ms at 2k memories.

### Agents: verifiable results, honest success

- Project Manager: plan actions/criteria derived from the goal's focus
  terms and detected constraints; different goals produce different
  plans; DAG validated.
- Programmer: generates real unified diffs for mechanical findings
  (bare except, eval, shell=True, os.system), AST-verifies each patch,
  never auto-applies; judgement calls are reported as proposals.
- Documentation: structured report from verified target state and prior
  results with extracted evidence references; optional LLM summary only
  when credentials are configured, with declared deterministic fallback.
- QA: executed checks (evidence references, failure surfacing, reviewer
  count vs re-analysis, explicit testing outcome); `ok` only if all pass.
- Research with insufficient evidence and Testing with no tests now
  report `ok=False` (was false success, M4).
- Honest LLM labelling: only Documentation calls the LLM adapter and
  only it can be labelled `llm-assisted` (M11).

### Other medium/low fixes

Roles tightened (audit/config/files/evaluation history operator+;
experiments admin), approval tokens bound to tool+args+approver with
expiry cleanup and wrong-args not consuming the token, SSE event-gap
fixed (M9), experiments isolated in temp sandboxes that no longer read
the real codebase or leak temp dirs (M10), contradictions cached with
precomputed token sets (400 same-subject: 1.39 s → 0.12 s), repo
analysis cached by file signature and nested-function complexity no
longer inflates outer functions (B7), `analyze_repo` reports truncation,
API type validation with clean error messages (B2).

### Known remaining limitations

See `docs/STATUS.md`. Headlines: no live LLM verification without
credentials; Docker/PostgreSQL/Redis/FastAPI adapters unverified; test
execution is subprocess isolation, not a sandbox; no TLS in the stdlib
server (reverse proxy required beyond localhost); `server.py` remains
the largest module; search index rebuild is O(N) after writes (amortised
by caching); research reliability remains a declared heuristic.

## 1.0.0 — 12 Dec 2026 (tag `atlas-1.0`, commit `b2a039a`)

Initial delivery: stdlib core, 10 agents, memory/knowledge/research/
planning/tools/code-intelligence/security/observability, evaluation
subsystem with auto-revert, SPA + REST API + SSE, 33 tests, E2E and
benchmark. Independent audit found 5 high / 11 medium / 8 low defects,
addressed in 2.0 above.
