# Independent verification from a clean clone — ATLAS 2.0

This document records **post-publication verification runs**: fresh
clones of the public repository, checked out at an exact published
commit, running the commands documented in `results/REPRODUCE.md`.
They are distinct from, and later than, the stored records of
12 Dec 2026 (`results/tests-67.txt`, `results/benchmark.txt`).

The **current** verification is the first one below: a fresh clone
checked out at the final code commit
`c4205ec6acd79acf0947245bd22b890ce0f5e766` (including the 2.0.2 fix
so tests never print a generated key), running the 67 tests **twice**
— with and without `ATLAS_API_KEYS` — plus the benchmark. Earlier
verifications are preserved after it, clearly marked historical.
Documentation-only commits after `c4205ec6…` change no code (proof
by `git diff` below), so this verification applies to the code as
published.

## Current verification — commit c4205ec6…, dual test run

### Run identification

- Date/time (UTC): 2026-12-13T04:51Z (benchmark 2026-12-13T04:52:06Z)
- Repository: https://github.com/PyAutoSolutions/atlas-2.0, cloned from
  scratch into a clean temporary directory
- Commit tested: `git rev-parse HEAD` after checkout returned exactly
  `c4205ec6acd79acf0947245bd22b890ce0f5e766`
- Environment: Linux 7.0.0-56-generic x86_64 (glibc 2.39),
  Python 3.12.3, 4 CPUs, 7.8 GiB RAM. Standard library only;
  no packages installed.

### Commands executed

```bash
git clone https://github.com/PyAutoSolutions/atlas-2.0
cd atlas-2.0
git checkout c4205ec6acd79acf0947245bd22b890ce0f5e766
git rev-parse HEAD
# c4205ec6acd79acf0947245bd22b890ce0f5e766

# (a) tests WITH a disposable test ATLAS_API_KEYS, stdout/stderr separate
ATLAS_API_KEYS='test-admin:test,operator:test2' \
  python3 -m unittest discover -s tests > run-a-stdout.txt 2> run-a-stderr.txt

# (b) tests WITHOUT ATLAS_API_KEYS in the environment
env -u ATLAS_API_KEYS \
  python3 -m unittest discover -s tests > run-b-stdout.txt 2> run-b-stderr.txt

grep -c "Generated one-time" run-a-stdout.txt run-a-stderr.txt \
                             run-b-stdout.txt run-b-stderr.txt
python3 scripts/benchmark.py
```

### Test run (a) — with ATLAS_API_KEYS (complete output)

stdout was empty; stderr (unittest writes there), exit code 0:

```
...................................................................
----------------------------------------------------------------------
Ran 67 tests in 25.487s

OK
```

### Test run (b) — without ATLAS_API_KEYS (complete output)

stdout was empty; stderr, exit code 0:

```
...................................................................
----------------------------------------------------------------------
Ran 67 tests in 26.174s

OK
```

### No generated key anywhere

`grep -c "Generated one-time"` returned **0** for all four captured
streams (run-a stdout, run-a stderr, run-b stdout, run-b stderr) and
**0** for the benchmark stdout/stderr. A recursive grep over the clone
after both runs found the phrase only in source code (the `print`
statement in `atlas/server.py`, gated by `announce_generated_key`)
and in documentation/stored records discussing the fix — no generated
credential in any output or generated record. The 2.0.2 fix works
with and without `ATLAS_API_KEYS` set.

### Benchmark output (complete, this run)

```
# ATLAS benchmark results

- Date: 2026-12-13T04:52:06+00:00
- Machine: Linux-7.0.0-56-generic-x86_64-with-glibc2.39 · x86_64 · Python 3.12.3
- Command: `python3 scripts/benchmark.py`
- Corpus: 500 filler memories + 10 known-topic facts; 10 queries with known expected answers.

| Metric | Measured value |
|---|---|
| insert_ops_per_sec | 4570.6 |
| search_ops_per_sec | 558.9 |
| search_latency_ms_mean | 1.79 |
| search_latency_ms_p95 | 0.64 |
| retrieval_top1 | 10/10 |
| retrieval_precision_at_5 | 0.2 |
| tasks_sequential_2_seconds | 1.02 |
| tasks_parallel_4_seconds | 0.89 |
| task_statuses | {'sequential': ['done', 'done'], 'parallel': ['done', 'done', 'done', 'done']} |
| tracemalloc_peak_mb | 6.73 |
| process_max_rss_mb | 49.1 |
```

Throughput differs from the stored 12 Dec 2026 record by normal
run-to-run variability; deterministic quality figures match
(top-1 10/10, precision@5 0.2). This run did not overwrite the
stored record.

### Documentation commits change no code (git diff proof)

The documentation commit after the verified code commit changed only
this evidence file. Executed in the clone:

```bash
$ git diff --stat c4205ec6acd79acf0947245bd22b890ce0f5e766 \
                  e75662dd203caa5786a9f8155bbab579f9c9204f
 results/INDEPENDENT_VERIFICATION.md | 120 ++++++++++++++++++++++++++++++++----
 1 file changed, 108 insertions(+), 12 deletions(-)

$ git diff --name-only c4205ec6acd79acf0947245bd22b890ce0f5e766 \
                       e75662dd203caa5786a9f8155bbab579f9c9204f
results/INDEPENDENT_VERIFICATION.md
```

The commit that publishes this updated verification likewise touches
only `results/INDEPENDENT_VERIFICATION.md`; the code it documents is
byte-identical to the verified commit `c4205ec6…`.

## Previous verification — commit c4205ec6… (single run, superseded by the dual run above)

### Run identification

- Date/time (UTC): 2026-12-13T04:49Z
- Repository: https://github.com/PyAutoSolutions/atlas-2.0
- Commit tested: `git rev-parse HEAD` after checkout returned exactly
  `c4205ec6acd79acf0947245bd22b890ce0f5e766`
- Environment: Linux 7.0.0-56-generic x86_64, Python 3.12.3,
  4 CPUs, ~7.8 GB RAM. Standard library only; no packages installed.

### Commands executed

```bash
git clone https://github.com/PyAutoSolutions/atlas-2.0
cd atlas-2.0
git checkout c4205ec6acd79acf0947245bd22b890ce0f5e766
git rev-parse HEAD
# c4205ec6acd79acf0947245bd22b890ce0f5e766
ATLAS_API_KEYS='test-admin:test,operator:test2' \
  python3 -m unittest discover -s tests
python3 scripts/benchmark.py
```

### Test output (complete)

No credential was printed: `grep -c "Generated one-time"` over the
captured test and benchmark output returned **0** for both. This is
the 2.0.2 fix working as intended (`serve()` prints a generated key
only when `announce_generated_key=True`; the suite passes `False`).

```
...................................................................
----------------------------------------------------------------------
Ran 67 tests in 25.116s

OK
```

Result: **67 tests, OK** (exit code 0).

### Benchmark output (complete, this run)

Figures from this run only; they differ from the stored 12 Dec 2026
record (`results/benchmark.txt`: insert 4,474.1 ops/s, search
541.5 ops/s) by normal run-to-run variability, and did not overwrite
it. Deterministic quality figures match (top-1 10/10,
precision@5 0.2).

```
# ATLAS benchmark results

- Date: 2026-12-13T04:49:36+00:00
- Machine: Linux-7.0.0-56-generic-x86_64-with-glibc2.39 · x86_64 · Python 3.12.3
- Command: `python3 scripts/benchmark.py`
- Corpus: 500 filler memories + 10 known-topic facts; 10 queries with known expected answers.

| Metric | Measured value |
|---|---|
| insert_ops_per_sec | 4532.6 |
| search_ops_per_sec | 553.3 |
| search_latency_ms_mean | 1.8 |
| search_latency_ms_p95 | 0.66 |
| retrieval_top1 | 10/10 |
| retrieval_precision_at_5 | 0.2 |
| tasks_sequential_2_seconds | 1.01 |
| tasks_parallel_4_seconds | 0.74 |
| task_statuses | {'sequential': ['done', 'done'], 'parallel': ['done', 'done', 'done', 'done']} |
| tracemalloc_peak_mb | 4.74 |
| process_max_rss_mb | 44.14 |

Notes: figures are raw measurements from the run above on this machine, not targets or estimates. Precision@5 has exactly one relevant document per query, so its maximum possible value is 0.2; retrieval_top1 is the stricter headline figure. Search is hybrid FTS5 + synonym-expanded TF-IDF over indexed candidates (ATLAS 2.0). Parallel tasks share one SQLite database guarded by a lock (WAL mode).
```

### Conclusion (current)

The final code commit `c4205ec6acd79acf0947245bd22b890ce0f5e766`,
cloned clean, passes all 67 tests with no generated key printed, and
reproduces the benchmark quality figures.

---

## Historical verification — commit b5edda98… (superseded)

> **Historical, not current.** The run below was performed on the
> earlier published commit
> `b5edda98c3508b6a1f6bcc09370ae03451a0a0d2`, before the 2.0.2
> key-printing fix. It is preserved as a record; cite the current
> verification above for the final code.

### Run identification

- Date/time (UTC): 2026-12-13T04:41Z
- Repository: https://github.com/PyAutoSolutions/atlas-2.0
- Commit tested (`git rev-parse HEAD` after checkout):
  `b5edda98c3508b6a1f6bcc09370ae03451a0a0d2`
- Environment: Linux 7.0.0-56-generic x86_64, Python 3.12.3,
  4 CPUs, ~8 GB RAM. Standard library only; no packages installed.

### Commands executed

```bash
git clone https://github.com/PyAutoSolutions/atlas-2.0
cd atlas-2.0
git checkout b5edda98c3508b6a1f6bcc09370ae03451a0a0d2
git rev-parse HEAD
ATLAS_API_KEYS='test-admin:test,operator:test2' \
  python3 -m unittest discover -s tests
python3 scripts/benchmark.py
```

### Test output (complete, sanitized)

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

### Benchmark output (complete, this run)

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

### Conclusion

The published commit `b5edda98c3508b6a1f6bcc09370ae03451a0a0d2`,
cloned clean, passes all 67 tests and reproduces the benchmark
quality figures. This verification is distinct from, and later than,
the stored records of 12 Dec 2026.
