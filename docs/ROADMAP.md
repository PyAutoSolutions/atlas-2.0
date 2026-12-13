# ATLAS roadmap

Ordered by dependency and risk, not by glamour.

1. **Versioned DB migrations** before the first schema change (runner +
   `schema_version` table + migration tests).
2. **FastAPI adapter** with WebSockets, TLS termination guidance, rate
   limiting and session auth; keep stdlib server as the zero-install path.
3. **PostgreSQL adapter** (`tsvector` full-text) + Redis-backed task queue
   with resumable workers (step state machine already persists transitions).
4. **Embedding retrieval leg** behind `MemoryEngine.search` when a provider
   is configured; benchmark against the TF-IDF baseline before enabling.
5. **Sandboxed test/code execution** (container or microVM) replacing the
   documented non-sandbox subprocess for untrusted repos.
6. **Agent evaluation harness**: golden tasks with expected evidence, scored
   automatically in CI; regression gate for agent changes.
7. **Research source connectors** (authorised APIs with keys, robots-aware
   fetching, SSRF guard for private address ranges).
8. **Programmer agent patch application**: unified-diff proposals applied only
   through the approval flow, with before/after test comparison automated
   (the E2E scenario already proves the loop manually).
9. **Multi-user workspaces** with per-workspace jails and audit separation.
10. **Performance**: FTS-first candidate pruning for very large corpora;
    measured before/after with `scripts/benchmark.py`.
