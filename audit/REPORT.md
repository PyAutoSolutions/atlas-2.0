# ATLAS BENCHMARK CHALLENGE 2 — re-audit of ATLAS 2.0

Date: 12 Dec 2026. Target: `~/workspace/atlas` branch `atlas-2.0`
(1.0 preserved as tag `atlas-1.0` @ `b2a039a`). Same seven audit scripts
as challenge 1, adapted only where 2.0 changed the contract (SSE token
note). Raw outputs in `results/`. No LLM credentials in environment:
the deterministic-vs-LLM comparison remains unexecuted, not invented.

## Verdict

**All five high-severity defects from challenge 1 are fixed with
evidence. 0 critical, 0 high remaining.** ATLAS 2.0 is a considerably
more robust local platform: atomic persistence, honest crash recovery,
idempotency, statistically-gated self-optimisation, no known credential,
semantic retrieval at P@1 1.00 on the audit protocol. It is still not a
production internet-facing service (no TLS, subprocess test isolation,
unverified adapters/LLM live path).

Scores (challenge 1 → 2): declared functionality 8→9, agents 6→8,
memory 7→9, concurrency 6→7, recovery 4→9, security 7→9,
architecture 6→7, self-evaluation 5→8, documentation 8→9.

## High defects: before → after (evidence)

| ID | Challenge 1 | Challenge 2 | Evidence |
|---|---|---|---|
| A1 config lost on restart | active version reported, defaults in memory | active config reapplied at startup; `effective_matches_active` reported | regression test `test_active_config_reapplied_after_restart`; extra_probes `divergence: false` |
| A2 memory+FTS non-atomic | SIGKILL mid-write: 1/8,182 memories without FTS | 0/8,923 divergence; transactions + startup FTS repair | recovery.json `memories_without_fts: 0`; rollback + repair regression tests |
| A3 zombie + orphan | task/step stuck `running`, unittest orphan alive | task/step `interrupted`, resume works, orphans killed at startup (0 unittest processes after run), timeout group-kill | recovery.json; 3 regression tests incl. orphan kill |
| A4 optimisation accepts noise | 10-query corpus, single run, metric gameable by `retrieval_limit` | 120 queries × 5 repetitions, fixed-depth metrics, >max(min effect, 2×paired SE); identical/single-run/noisy candidates rejected | 5 statistical regression tests; evaluation_demo PASSED; extra_probes outcome `reverted` |
| A5 dev key + no rate limit | `atlas-dev-admin` known; 50 wrong keys → 50×401 | no default key (random one-time key); 50 wrong keys → 10×401 + 40×429; CSP/nosniff/frame headers present; SSE one-time tokens; sessionStorage | security + extra_probes; regression tests |

## Figure-by-figure comparison

### Retrieval (2,030 memories, 110 queries, seed 20261212 — identical protocol)
- Overall P@1 **0.818 → 0.909**; MRR 0.864 → 0.909; Recall@10 0.909 both
  (the 10 misses are the by-design obsolete-old-code category; excluding
  it P@1 0.90 → **1.00**).
- Synonyms P@1 **0.50 → 1.00**, MRR 0.75 → 1.00.
- Exact/paraphrase/negation/obsolete-new P@1 1.00 (paraphrase was 1.00
  in challenge 1 and remains 1.00 after fixing an interim regression).
- Mean latency **70.05 ms → 2.72 ms**; p95 74.95 → 2.68 ms.
- Contradictions planted/detected 10/10 both; obsolete old id returned
  in top-10: 0 both. Insert 7,122 → 6,460 ops/s (transactional writes).

### Concurrency
- 1/4/16/64 tasks: no errors both. Throughput 160–216 → 5–24 tasks/s:
  **slower by design** — Documentation/QA now really analyse the repo
  and verify evidence instead of checking a README exists; analysis is
  cached by file signature (warm general task ~23 ms). Correctness
  improved: rerunning a finished task memories 1→2 (1.0, duplicate)
  vs **1→1 (2.0, idempotent)**; same-task concurrent runs still
  correctly rejected.
- 320 shared writes: 0 errors both (~0.08 s). 160 separate-connection
  writes: 0 errors, integrity ok (0.32 s → 0.95 s, transactional).

### Recovery
- SIGKILL mid-write: integrity ok both; FTS divergence 1 → **0**.
- SIGKILL mid-task: `running` zombie → **`interrupted`**; rerun reaches
  honest `failed` (buggy example) in 4.0 s both; no orphan processes.
- Corrupt DB: raw `DatabaseError` → refusal with recovery guidance,
  file never overwritten. Empty DB file: silently initialised →
  flagged in startup report + audit.

### Security (35+ probes)
All challenge-1 blocks still hold (auth/roles/SQLi/traversal/symlink/
SSRF/terminal/approval/protected parameter). Improvements: viewer now
403 on audit/config/files; wrong-args approval attempt no longer
consumes the token (write then succeeds with correct args, replay
403); URL type confusion → clean 400; headers present (HSTS absent —
correctly, no TLS); Server header no longer discloses Python.
Admin self-approval remains possible (documented limitation).

### Agents
- PM plan goal-independent: true → **false** (goal-derived).
- Programmer: text proposals only → **AST-verified unified diffs**,
  nothing auto-applied.
- Documentation: concatenation → structured report from verified state
  with evidence references (+ optional LLM summary, honestly labelled;
  only Documentation can be `llm-assisted`).
- QA with failed prior: heuristic pass → **ok=False, 2/4 checks** with
  evidence. Research insufficient: ok=True → **ok=False**. Testing
  without tests: ok=True → **ok=False, passed=null**.

### Code / architecture
- 26 → 27 Python files, 3,704 → 5,075 lines (incl. 400-line regression
  suite), 188 → 249 functions. Docstring coverage 13.3% → 18.9%;
  annotation coverage 53.4% → 49.3% (new test code). Bare excepts: 0 in
  product code (1 textual hit is a test fixture string). 0 TODOs in
  product code. `server.py` remains the largest module — accepted,
  documented.
- Search scaling (extra_probes): first search after writes rebuilds the
  cached index O(N) (636 ms at 10k), warm searches 73–85 ms at 10k vs
  361 ms every search in 1.0. Contradictions 400 same-subject:
  1.39 s → 0.12 s.

### Tests / metrics verification
- Suite: 33 tests (~1.8 s) → **60 tests OK (~18 s)**; original 33
  unchanged. E2E PASSED. Evaluation demo PASSED.
- Benchmark script: insert 4,530 ops/s; search mean 1.83 ms (1.0 ~67);
  top-1 **10/10** (1.0 9/10); RSS 44.6 MB (1.0 ~38–39).

## Remaining defects

See `DEFECTS.md`: 0 critical, 0 high, 4 medium, 6 low — all documented
limitations rather than silent defects.


> Nota 2026-12-12: este informe es histórico (suite de 60 pruebas en su momento). La suite vigente es de 67 pruebas tras añadir las 7 de idempotencia concurrente; ver results/tests-67.txt.
