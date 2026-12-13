# Independent verification from a clean clone — ATLAS 2.0

This is a **post-publication verification run**, performed after the
stored records of 12 Dec 2026 (`results/tests-67.txt`,
`results/benchmark.txt`). It is not the original recorded execution:
it was run from a fresh clone of the public repository, checked out at
the exact published commit, using the commands documented in
`results/REPRODUCE.md`. Its purpose is to show that the published
commit itself passes, independently of the stored records.

## Run identification

- Date/time (UTC): 2026-12-13T04:41Z
- Repository: https://github.com/PyAutoSolutions/atlas-2.0
- Commit tested (`git rev-parse HEAD` after checkout):
  `b5edda98c3508b6a1f6bcc09370ae03451a0a0d2`
- Environment: Linux 7.0.0-56-generic x86_64, Python 3.12.3,
  4 CPUs, ~8 GB RAM. Standard library only; no packages installed.

## Commands executed

```bash
git clone https://github.com/PyAutoSolutions/atlas-2.0
cd atlas-2.0
git checkout b5edda98c3508b6a1f6bcc09370ae03451a0a0d2
git rev-parse HEAD
ATLAS_API_KEYS='test-admin:test,operator:test2' \
  python3 -m unittest discover -s tests
python3 scripts/benchmark.py
```

## Test output (complete, sanitized)

One line is redacted: despite `ATLAS_API_KEYS` being set for the test
process, one test spawns a subprocess server without that environment,
which generated and printed a one-time ephemeral admin key for its
throwaway instance. That key died with the subprocess and is redacted
here; `results/REPRODUCE.md` has been corrected to state this
accurately instead of claiming the environment variable prevents all
printing.

```
..............................................ATLAS: ATLAS_API_KEYS not set. Generated one-time admin API key: [redacted: ephemeral test-server key, process ended]
.....................
----------------------------------------------------------------------
Ran 67 tests in 25.774s

OK
```

Result: **67 tests, OK** (exit code 0), matching the stored record's
count and outcome.

## Benchmark output (complete, this run)

These figures are from this verification run only. They differ from
the stored 12 Dec 2026 record (`results/benchmark.txt`: insert
4,474.1 ops/s, search 541.5 ops/s) by normal run-to-run variability;
the stored record and `docs/BENCHMARK.md` were not overwritten with
these numbers. Deterministic quality figures match (top-1 10/10,
precision@5 0.2).

```
# ATLAS benchmark results

- Date: 2026-12-13T04:41:45+00:00
- Machine: Linux-7.0.0-56-generic-x86_64-with-glibc2.39 · x86_64 · Python 3.12.3
- Command: `python3 scripts/benchmark.py`
- Corpus: 500 filler memories + 10 known-topic facts; 10 queries with known expected answers.

| Metric | Measured value |
|---|---|
| insert_ops_per_sec | 4532.0 |
| search_ops_per_sec | 553.9 |
| search_latency_ms_mean | 1.8 |
| search_latency_ms_p95 | 0.6 |
| retrieval_top1 | 10/10 |
| retrieval_precision_at_5 | 0.2 |
| tasks_sequential_2_seconds | 1.02 |
| tasks_parallel_4_seconds | 0.55 |
| task_statuses | {'sequential': ['done', 'done'], 'parallel': ['done', 'done', 'done', 'done']} |
| tracemalloc_peak_mb | 4.72 |
| process_max_rss_mb | 41.64 |

Notes: figures are raw measurements from the run above on this machine, not targets or estimates. Precision@5 has exactly one relevant document per query, so its maximum possible value is 0.2; retrieval_top1 is the stricter headline figure. Search is hybrid FTS5 + synonym-expanded TF-IDF over indexed candidates (ATLAS 2.0). Parallel tasks share one SQLite database guarded by a lock (WAL mode).
```

## Conclusion

The published commit `b5edda98c3508b6a1f6bcc09370ae03451a0a0d2`,
cloned clean, passes all 67 tests and reproduces the benchmark
quality figures. This verification is distinct from, and later than,
the stored records of 12 Dec 2026.
