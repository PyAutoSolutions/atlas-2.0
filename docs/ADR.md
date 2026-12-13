# Architecture Decision Records

## ADR-1: Stdlib-only core instead of FastAPI/PostgreSQL/Redis

**Context.** The build environment has Python 3.12 and Node 24, but no Docker,
PostgreSQL, Redis, FastAPI or pytest, and the product must run offline.
**Alternatives.** (a) FastAPI + PostgreSQL + Redis + React build chain —
professional but unverifiable here and heavy to install; (b) stdlib core with
documented adapters.
**Decision.** (b). `sqlite3`/FTS5, `http.server`, `unittest`, `ast`,
`subprocess`; vanilla SPA with no build step. Every claim in this repo was
executed in this environment. Adapters are documented with the exact seams
(`db.py`, `server.py`, orchestrator worker) so migration is mechanical.
**Consequence.** No TLS/rate-limit/WebSockets in the core server; SSE instead
of WebSockets (ADR-3). SQLite write concurrency is lock-serialised (measured
in BENCHMARK.md).

## ADR-2: Deterministic agents + optional real LLM, never simulated intelligence

**Alternatives.** (a) Canned template "reasoning"; (b) LLM-only agents
(unusable without credentials, untestable); (c) deterministic computation per
agent with an optional real-model adapter.
**Decision.** (c). Each of the 10 agents does verifiable work (search, AST,
test runs, scans, statistics) and labels its method and mode. The LLM adapter
is a single OpenAI-compatible interface; absence/failure is surfaced.

## ADR-3: SSE instead of WebSockets

Stdlib has no WebSocket server; hand-rolled RFC 6455 is unreviewed protocol
code on a security surface. SSE covers one-way event streaming with browser
auto-reconnect. Revisit under the FastAPI adapter.

## ADR-4: Hybrid FTS5 + TF-IDF retrieval instead of embeddings

Embeddings need an external service or a heavy local model, breaking the
offline/zero-install rule. FTS5 BM25 + pure-Python TF-IDF cosine is fully
local, explainable (both scores exposed), and measured (precision@5 in
BENCHMARK.md). An embedding leg can replace TF-IDF behind `MemoryEngine.search`
when a provider is configured.

## ADR-5: DAG planning with bounded retries

Free-form agent loops risk infinite cycles and un-auditable state. Plans are
explicit DAGs, validated before execution, topologically ordered, each step
retrying at most twice, dependents of a failed step skipped and recorded.

## ADR-6: Approval-gated destructive tools, no shell

Agents propose; humans dispose. `write_file`/`delete_file` need per-call
approval and admin role via API. There is deliberately no arbitrary-command
tool; the terminal vocabulary is fixed. Test execution is subprocess-isolated
with timeout/minimal env, with its non-sandbox nature documented.

## ADR-7: Typed memory with provenance and contradiction states

Facts, hypotheses, conclusions and experiences are distinct kinds; superseded
and retracted records are kept for audit; contradiction candidates are
reported for human review rather than auto-resolved.

## ADR-7: ATLAS 2.0 persistence and recovery model

**Decision:** compound writes are single SQLite transactions
(`Database.transaction`, BEGIN IMMEDIATE); startup runs integrity_check,
repairs legacy memory↔FTS divergence, marks running work `interrupted`,
and kills registered orphan child processes after a cmdline check.
Terminal-task reruns are idempotent replays; creation accepts
idempotency keys.
**Alternatives:** write-ahead intent log (more machinery than SQLite
transactions need); auto-resume interrupted tasks (rejected: side
effects must not repeat silently — resume is explicit).
**Consequence:** SIGKILL leaves honest, resumable state, never zombies
or silent divergence.

## ADR-8: Statistically-gated auto-optimisation

**Decision:** 120-query versioned suite, 5 isolated repetitions,
fixed-depth retrieval metrics, acceptance only when improvement exceeds
max(minimum effect, 2× paired standard error). Active config is
reapplied at startup; divergence is reported, not hidden.
**Alternatives:** single-run comparison (1.0; accepted noise — defect
A4); external stats library (rejected: stdlib-only core).
**Consequence:** optimisation is slower (~seconds) but decisions are
evidence-based; identical configurations are never accepted.

## ADR-9: Semantic retrieval without embeddings service

**Decision:** curated ES/EN synonym expansion + light stemming +
stopword filtering + cached inverted-index TF-IDF + coordination-level
coverage + corrected bm25 normalisation. Stdlib only, offline.
**Alternatives:** hand-rolled LSA/SVD (viable but heavier and harder to
explain); character n-grams (not needed once synonyms+coverage reached
P@1 1.00 on the audit protocol; discarded, documented in CHANGELOG).
**Consequence:** synonym P@1 0.50 → 1.00, latency ~70 ms → ~2.8 ms at
2,030 memories; vocabulary coverage is bounded by the curated groups.

## ADR-10: No default credentials

**Decision:** no built-in API key. Unconfigured installs get a random
admin key shown once at startup; failed auth is rate-limited; SSE uses
one-time tokens.
**Alternatives:** documented dev key restricted to loopback (1.0;
still a known credential — defect A5).
**Consequence:** first run requires copying the generated key or
setting `ATLAS_API_KEYS`; nothing known ever authenticates.

## ADR-11: Concurrent idempotency via writer serialisation

**Decision:** idempotent creation (`tasks.idempotency_key`,
`memories.dedupe_key`) performs check + insert inside a single
`BEGIN IMMEDIATE` transaction. SQLite serialises writers across threads
and processes; `busy_timeout=30000` lets equivalent concurrent callers
queue and then observe the winner's committed record. The UNIQUE
constraints remain the integrity guarantee; an IntegrityError fallback
resolves to the winner instead of leaking. Reusing a key with
incompatible payload is `IdempotencyConflictError` (HTTP 409), defined
field-by-field in `atlas/orchestrator.py` and `atlas/memory.py`.
**Alternatives:** application-level locks (do not span processes);
`INSERT ... ON CONFLICT DO NOTHING` + re-read (equivalent outcome but
hides which writer created the row and complicates the compound
task+steps / memory+FTS+event writes, which must stay atomic);
retry loops on IntegrityError (works, but spins under 100-way contention
and still needs the conflict semantics).
**Consequence:** 10/50/100 concurrent equivalent callers in threads and
processes all receive the same ID with one persisted record; throughput
of same-key creation is serial by design, different keys still contend
only on SQLite's single-writer lock, as before.
