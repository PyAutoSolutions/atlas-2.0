# ATLAS status (honest, per phase)

Updated during the build; final figures come from TEST_REPORT.md,
BENCHMARK.md and AUDIT.md in this directory.

| Phase | State | Evidence |
|---|---|---|
| 1 Research, requirements, architecture | Done | docs/ARCHITECTURE.md, docs/ADR.md |
| 2 Data design and contracts | Done | atlas/db.py schema; contracts in ARCHITECTURE.md |
| 3 Core construction | Done | atlas/core.py, config, db, security, observability |
| 4 Multi-agent system | Done | 10 agents, DAG orchestrator, retries, cycle rejection |
| 5 Memory and knowledge | Done | typed memory, hybrid retrieval, contradictions, graph |
| 6 Research and programming | Done | research engine; code intelligence; buggy-example loop |
| 7 Complete interface | Done | SPA: dashboard, agents, memory, graph, research, tasks, terminal, files, metrics, history, config |
| 8 Security and infrastructure | Done with limits | auth/roles/audit/jail/approval; Docker files shipped but **not executed** (no Docker in build env) |
| 9 Integration and tests | Done | unittest suite + E2E scenario; see TEST_REPORT.md |
| 10 Optimisation, docs, audit | Done | BENCHMARK.md measured; AUDIT.md independent pass with fixes |
| 11 Self-evaluation & continuous optimisation | Done | atlas/evaluation/: agent metrics, root causes, strategy comparison, reproducible experiments, auto-revert demonstrated, protected-parameter rejection tested |

## What works (verified by execution)

- Offline, zero-install core on Python 3.12 stdlib; SQLite WAL + FTS5.
- Multi-agent DAG tasks with dependencies, retries, honest failure states.
- Memory with provenance, supersede/retract, contradiction candidates,
  hybrid FTS5+TF-IDF search.
- Knowledge graph with neighbours and BFS paths; interactive SVG UI.
- Research with reliability scoring and declared insufficient evidence.
- Code analysis (AST) and isolated test execution; approval-gated writes.
- REST API + SSE, role-based API keys, audit log, controlled terminal.
- E2E: buggy project detected → reproduction test fails → approved fix →
  tests pass → persisted → retrieved in a second process.

## Limitations (real, not hidden)

- **No LLM credentials in the build environment**: deterministic mode only
  was verified. The LLM adapter is implemented but its live path is
  unverified until the operator supplies credentials.
- **Docker/PostgreSQL/Redis/FastAPI not verified**: files/docs shipped as
  adapters; the build environment lacks them. React/TypeScript was replaced
  by a no-build vanilla SPA for the same reason (ADR-1).
- Test execution is subprocess isolation, **not** a security sandbox.
- No TLS or session auth in the stdlib server; bind localhost or use a
  reverse proxy. (2.0: rate limiting, security headers, no default key.)
- Injection/contradiction detection are declared heuristics.
- SQLite serialises writes through a lock; measured in BENCHMARK.md.
- Research web access only via operator-supplied URLs; no crawler.

## ATLAS 2.0 status (12 Dec 2026)

Branch `atlas-2.0`; 1.0 preserved as tag `atlas-1.0`. All five
high-severity audit defects (A1–A5) fixed with regression tests
(67 tests total: original 33 + 27 ATLAS 2.0 regressions + 7 concurrency). Semantic retrieval synonym
P@1 0.50 → 1.00 on the audit protocol; search latency ~70 ms → ~2.8 ms
at 2,030 memories. Full record: `CHANGELOG.md`; re-audit:
`~/workspace/atlas-benchmark-challenge-2/`.

Remaining limitations after 2.0 (honest): live LLM path unverified
without credentials; Docker/PostgreSQL/Redis/FastAPI adapters
unverified; subprocess isolation is not a sandbox; no TLS (reverse
proxy beyond localhost); admin can still self-approve destructive
tools (approval is bound to tool+args+approver, but a second human is
not required); search index rebuild after writes is O(N) once, then
cached; research reliability/excerpt heuristics remain declared
heuristics; history/export endpoints are limit-bounded but not
cursor-paginated; `server.py` is still the largest module.
