# ATLAS 2.0 remaining defects (challenge 2)

Challenge 1: 0 critical, 5 high, 11 medium, 8 low.
Challenge 2: **0 critical, 0 high, 4 medium, 6 low.**

All A1–A5 high defects and mediums M1–M11 are fixed or materially
mitigated (see REPORT.md). What remains:

## Medium

- **R1 — No TLS / session auth in stdlib server.** Rate limiting covers
  failed auth only, not general request volume. Internet exposure
  requires a reverse proxy. (Was part of A5/M7; credential and header
  parts fixed.)
- **R2 — Test execution is subprocess isolation, not a sandbox.**
  Running tests executes repository code with the operator's privileges
  (confined cwd, minimal env, group-kill, orphan registry). Containerise
  for untrusted repos; Docker files shipped but unverified here.
- **R3 — Live LLM path unverified.** No credentials in the environment;
  adapter reviewed by code, labelling honest, deterministic fallback
  declared — but no live comparison exists. Do not claim one.
- **R4 — Admin self-approval.** Destructive-tool approval tokens are
  bound to tool+args+approver, single-use, expiring — but one admin can
  approve their own request; no second-human rule. (M8 remainder.)

## Low

- **R5 — `server.py` monolith** remains the largest module; `_post`
  routing is long. Docstring coverage 18.9%, annotations 49.3%.
- **R6 — Search index rebuild O(N) after writes** (cached; 636 ms first
  search at 10k memories, warm 73–85 ms). Incremental indexing would
  remove the spike.
- **R7 — History/export endpoints limit-bounded, not cursor-paginated**
  (SSE gap fixed; audit/events/memory lists accept limits).
- **R8 — Research heuristics:** reliability scoring, excerpt selection,
  duplicate-source independence and global contradiction scope remain
  declared heuristics, not proofs. (B6 remainder.)
- **R9 — Task throughput lower than 1.0** (5–24 vs ~210 tasks/s)
  because agents do real verification work; warm tasks ~23 ms with
  analysis cache. Correctness/idempotency improved; raw speed traded.
- **R10 — Adapters unverified:** Docker/PostgreSQL/Redis/FastAPI/React
  files/docs shipped, not executed in this environment.

## Fixed since challenge 1 (for the record)

A1–A5 (high); M1 indexed candidates + cache, M2 contradictions cached
(1.39 s → 0.12 s), M3 four agents restructured, M4 honest ok, M5
idempotency + per-step prior results, M6 roles tightened, M7 headers/
sessionStorage/SSE tokens, M8 approval binding/cleanup, M9 SSE gap,
M10 experiment sandbox isolation + temp cleanup, M11 honest LLM labels;
B1 max_attempts persisted, B2 type validation + generic 500s, B5
corrupt/empty DB handling, B7 truncation flag + nested complexity.
