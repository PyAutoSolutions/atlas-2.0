# ATLAS 2.0 — remaining-work plan (post challenge 2)

No high/critical defects remain. Suggested order if a 2.1/3.0 happens:

1. **Verify the LLM live path** once Gabriel supplies credentials:
   run the challenge-1 §9 comparison protocol (same tasks deterministic
   vs LLM-assisted Documentation), record figures, never extrapolate.
2. **TLS/reverse-proxy deployment guide + general request rate limiting**
   (R1) before any non-localhost exposure; verify Docker adapter (R10).
3. **Second-human approval option** for destructive tools (R4):
   approver must differ from requester when ≥2 admins configured.
4. **Incremental search index** (R6) to remove O(N) rebuild spikes;
   re-measure with the same retrieval protocol.
5. **Split `server.py`** routing by resource (R5) with the existing
   60-test suite as the safety net; raise docstring/annotation coverage.
6. **Cursor pagination** for history/export/audit (R7).
7. **Research quality:** dedupe sources by content hash, relevance-window
   excerpts, question-scoped contradictions (R8) — each measured before
   claiming improvement.
8. **Sandboxed test execution** (R2) via container when Docker is
   available; keep subprocess mode declared as isolation-only.
