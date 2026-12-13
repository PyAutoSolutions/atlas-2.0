# Reproducing the ATLAS 2.0 test and benchmark results

## Stored records vs independent verification — read this first

The files in `results/` (`tests-67.txt`, `benchmark.txt`, `e2e-demo.txt`,
`agents.txt`, …) are **stored records** of executions performed by the
authors on **12 Dec 2026**. They are evidence of what was run then; they
are **not** an independent verification. An independent verification is
what you produce by running the commands below yourself, on your own
machine, from a fresh clone. If your numbers differ from the stored
records (timings and throughput will; test counts and pass/fail should
not), your run is the one to trust for your environment.

## Prerequisites

- Python 3.12 (developed and recorded on 3.12.3), standard library only.
  No packages to install, no network needed.
- A clone of this repository, or the source ZIP from the Release
  (`atlas-2.0-fixed.zip`), unpacked.

## Run the 67 tests

```bash
cd atlas-2.0            # repository root
ATLAS_API_KEYS='test-admin:test,operator:test2' \
  python3 -m unittest discover -s tests
```

Expected output (timing will vary):

```
...................................................................
----------------------------------------------------------------------
Ran 67 tests in ~24s

OK
```

**Credential warning.** If `ATLAS_API_KEYS` is not set, the test suite
starts an ephemeral local server which generates a one-time admin API
key in memory and prints it once to stdout. That key belongs to a
throwaway test instance and dies with the process, but you should still
never paste test output containing it anywhere. Setting
`ATLAS_API_KEYS` to disposable test values as above prevents generation
in the main test process, but **not** in every subprocess the suite
spawns: an independent verification run on 2026-12-13 (see
`results/INDEPENDENT_VERIFICATION.md`) still printed one ephemeral key
from a subprocess server started without that environment. Always
inspect and redact test output before sharing it. The stored record
`results/tests-67.txt` has that line redacted for exactly this reason.

Suite composition: 33 original ATLAS 1.0 tests + 27 ATLAS 2.0 regression
tests + 7 concurrent-idempotency tests = 67. See
`docs/TEST_REPORT.md` for which execution is current and which is
historical.

## Run the benchmark

```bash
python3 scripts/benchmark.py
```

This prints a Markdown table and rewrites `docs/BENCHMARK.md` with the
new measurements (so run it in a clone you do not mind modifying, or
check `git diff` afterwards). Recorded run of 12 Dec 2026
(`results/benchmark.txt`, identical to `docs/BENCHMARK.md` as published):
insert 4,474.1 ops/s; search 541.5 ops/s; mean search latency 1.84 ms;
retrieval top-1 10/10; process max RSS 44.06 MB. Your absolute numbers
will differ with hardware; the retrieval quality figures (top-1,
precision@5) should match, as they are deterministic.

## Run the demos

```bash
python3 scripts/e2e_demo.py          # expect: E2E PASSED
python3 scripts/evaluation_demo.py   # expect: EVALUATION DEMO PASSED
```

## Verify the Git history and the ATLAS 1.0 tag

The full Git history, including the `atlas-1.0` tag, is preserved in
`atlas-2.0.bundle` from the Release, not in this repository's refs.
Commands and recorded output: `audit/GIT_EVIDENCE.md`.
