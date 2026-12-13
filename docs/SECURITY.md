# ATLAS security model

## Threats considered

Untrusted content (fetched pages, workspace files, memory records) attempting
prompt injection; API callers exceeding their role; path traversal out of the
workspace; destructive operations without human approval; secret leakage via
API/logs; arbitrary command execution; SQL injection.

## Controls implemented

- **Authentication/authorisation:** API keys from `ATLAS_API_KEYS` env,
  constant-time comparison (`hmac.compare_digest`), ordered roles
  viewer < operator < admin enforced per route. Destructive tool approval
  additionally requires admin — an operator cannot self-approve.
- **No default key (2.0, A5):** if `ATLAS_API_KEYS` is unset the server
  generates a random admin key (`secrets.token_urlsafe(32)`), prints it
  once to stderr, and never persists or returns it via API. Failed
  authentication is rate-limited per IP (10 failures / 60 s → HTTP 429).
  All responses carry CSP/nosniff/frame-denial/no-referrer/no-store
  headers; the server version is not disclosed; 500s are generic.
  SSE uses one-time 60-second tokens (`POST /api/events/token`), never
  the API key in a query string; the UI stores the key in
  `sessionStorage`. Bind localhost (default) or put a TLS reverse proxy
  in front before wider exposure — there is no TLS in the stdlib server.
- **Tool allowlist + jail:** only named tools exist; there is no shell tool
  and the terminal has a fixed vocabulary. Every path is resolved and must
  stay inside the workspace root. `write_file`/`delete_file` require
  `approved: true` per call and are audit-logged.
- **Prompt injection:** fetched/read content is pattern-scanned
  (`scan_injection`), flagged in results, and fenced as untrusted data
  (`wrap_untrusted`) before any LLM use. Agents never execute instructions
  found in retrieved content.
- **SQL:** parameterised queries everywhere; the only interpolated identifier
  is a fixed internal table-name list in `Database.counts`.
- **Secrets:** read from environment only, never persisted, never returned by
  the API (`/api/config` exposes provider/model names only), never logged.
- **Resource bounds:** 1 MB request-body cap, 512 KB fetch cap, fetch/test
  timeouts, bounded step retries (≤2), DAG cycle rejection.
- **Audit:** task creation/runs, memory writes, graph writes, tool execution,
  terminal commands and research are audit-logged with actor role.

## Known limitations (stated, not hidden)

- Test execution is a subprocess with timeout + minimal env + confined cwd.
  It is **not** a sandbox against malicious code; only run tests from repos
  you trust, or containerise (Dockerfile shipped, unverified here).
- URL fetch blocks non-public addresses (loopback/private/link-local/
  metadata) and non-http(s) schemes, including after redirects.
- Injection scanning is heuristic pattern matching, not a proof.
- No TLS or session management (API keys only) in the stdlib server;
  rate limiting covers failed auth, not general request volume. An admin
  can still approve their own destructive-tool request (tokens are bound
  to tool+args+approver and single-use, but no second human is required).
- Contradiction detection is a declared heuristic for human review.

## Optimiser safety boundary

The evaluation/optimisation subsystem may only tune allowlisted parameters
(`retrieval_fts_weight`, `retrieval_limit`, `default_strategy`) and only
after isolated evaluation passes the acceptance criterion. Protected
parameters (API keys, roles, approval requirements, workspace jail, tool
allowlist, injection/SSRF guards, audit log, LLM key) are rejected by
construction and every attempt is audit-logged; a regression test verifies
this. Destructive API tools require a two-step, single-use approval token
bound to the exact tool+arguments+approver; a wrong-args attempt does
not consume the token, and expired tokens are cleaned up. Code/audit task execution via API requires
admin, because test execution runs repository code.