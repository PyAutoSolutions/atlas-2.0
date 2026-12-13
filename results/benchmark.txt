# ATLAS benchmark results

- Date: 2026-12-13T04:22:17+00:00
- Machine: Linux-7.0.0-56-generic-x86_64-with-glibc2.39 · x86_64 · Python 3.12.3
- Command: `python3 scripts/benchmark.py`
- Corpus: 500 filler memories + 10 known-topic facts; 10 queries with known expected answers.

| Metric | Measured value |
|---|---|
| insert_ops_per_sec | 4474.1 |
| search_ops_per_sec | 541.5 |
| search_latency_ms_mean | 1.84 |
| search_latency_ms_p95 | 0.64 |
| retrieval_top1 | 10/10 |
| retrieval_precision_at_5 | 0.2 |
| tasks_sequential_2_seconds | 0.98 |
| tasks_parallel_4_seconds | 0.85 |
| task_statuses | {'sequential': ['done', 'done'], 'parallel': ['done', 'done', 'done', 'done']} |
| tracemalloc_peak_mb | 4.72 |
| process_max_rss_mb | 44.06 |

Notes: figures are raw measurements from the run above on this machine, not targets or estimates. Precision@5 has exactly one relevant document per query, so its maximum possible value is 0.2; retrieval_top1 is the stricter headline figure. Search is hybrid FTS5 + synonym-expanded TF-IDF over indexed candidates (ATLAS 2.0). Parallel tasks share one SQLite database guarded by a lock (WAL mode).
