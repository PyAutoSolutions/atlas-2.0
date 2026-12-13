# Independent audit — findings and disposition

An independent reviewer (separate from the builder) read all source, UI,
scripts, tests and docs, and ran the suite (28 tests OK at audit time).
Findings below are theirs; the disposition column is the builder's response,
with fixes verified by the expanded 33-test suite, E2E and evaluation demos.

| # | Severity | Finding | Disposition |
|---|---|---|---|
| 1 | Critical (Docker w/o compose) | Default admin key + `0.0.0.0` bind in Dockerfile | **Fixed:** server refuses non-loopback bind with default key; compose already required `ATLAS_API_KEYS` |
| 2 | High | Operator could trigger repo test execution (arbitrary code) | **Fixed:** API requires admin for `code`/`audit` tasks or any target; documented non-sandbox remains |
| 3 | High | SSRF to private addresses via fetch/research URLs | **Fixed:** DNS resolution check blocks private/loopback/link-local/reserved/multicast, re-checked on redirects; residual DNS-rebinding risk documented; `ATLAS_ALLOW_PRIVATE_FETCH=1` is explicit operator opt-in |
| 4 | High | `/api/analyze` leaked secret snippets | **Fixed:** security snippets redacted to `[redacted]` everywhere |
| 5 | Medium-High | Symlink escape in research/codeintel reads | **Fixed:** resolved paths must stay inside workspace/analysed tree |
| 6 | Medium | `wrap_untrusted` declared but never called | **Fixed:** LLM summary input is fenced via `wrap_untrusted` |
| 7 | Medium | `?api_key=` accepted on all routes | **Fixed:** query key only on SSE route |
| 8 | Medium | Negative Content-Length bypassed body cap; no socket timeout | **Fixed:** negative rejected; handler timeout 30 s |
| 9 | Medium | Unbounded URLs/limits; full-corpus TF-IDF | **Fixed:** URL cap 10, limits clamped 1–500/1–100. Full-corpus TF-IDF remains (measured; FTS pruning on roadmap) |
| 10 | Medium | LLM response unbounded; http base URL leaks key | **Fixed:** 1 MB read cap; https required except loopback |
| 11 | Medium | SSE live UI never updated; replay duplicates | **Fixed:** unnamed SSE events with `id:` + `Last-Event-ID` resume |
| 12 | Medium | Audit incomplete, viewer-readable, raw terminal commands | **Partly fixed:** auth denials audited; `/api/audit`+`/api/config` need operator; terminal audit stores command name only. Actor is still role-level |
| 13 | Medium | Approval was same-request self-approval | **Fixed:** two-step approval token bound to tool+args hash, 5 min expiry, single-use, admin-only |
| 14 | Medium-Low | 500s on bad types; non-atomic composite writes | **Partly fixed:** type validation + error mapping on GET/POST. Per-statement commits remain (documented limitation) |
| 15 | Low | Failure skipped independent branches; retries repeated side effects; shared agent state | **Fixed:** only transitive dependents skip; retries only on exceptions; fresh agent instance per step; per-task run lock |
| 16 | Low | Key without role defaulted to operator; health exposed counts | **Fixed:** default viewer, unknown role = startup error, health minimal |
| 17 | Low | Dead code (`retract`, `wrap_untrusted`), tautological test, fixed test port, pip package-data | **Fixed:** retract endpoint added, wrap_untrusted wired, test fixed, ephemeral port, `package-data` declared |

## Verified good by the auditor

Parameterised SQL throughout (no injection found); direct jail/static/target
traversal closed; constant-time key comparison; operator cannot self-approve
destructive tools; terminal has no shell; SPA escapes all text data (no XSS
found); LLM key never persisted/returned; deterministic mode honestly
declared; principal limitations documented rather than hidden.

## Residual risks (accepted, documented)

DNS-rebinding TOCTOU in fetch; test execution is not a sandbox; no TLS/rate
limiting in stdlib server; heuristic injection/contradiction detection;
SQLite write serialisation; per-statement commits. See SECURITY.md/STATUS.md.
No grave finding remains uncorrected; ATLAS is declared complete with these
stated limitations.
