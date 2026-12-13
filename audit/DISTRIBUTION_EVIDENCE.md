# Distribution evidence — atlas-2.0-final-c4205ec6.zip

Generated 2026-12-13. This document lets any reviewer verify, without
trusting the publisher, that the downloadable ZIP contains exactly the
tree of the verified commit, and inspect the individual benchmark
latencies behind the published mean/p95.

- ZIP: `atlas-2.0-final-c4205ec6.zip`, 186,275 bytes
- ZIP SHA-256: `84444cf937cdaaa03ada8b848c7cd48b7dea0e428a0818e65a97699f40b987e7`
- Source commit: `c4205ec6acd79acf0947245bd22b890ce0f5e766`
  (repository https://github.com/PyAutoSolutions/atlas-2.0)
- The ZIP was produced with `git archive` from that commit with the
  prefix `atlas-2.0-final/`.

## 1. Complete ZIP listing (79 files, prefix removed, sorted)

```text
CHANGELOG.md
CLOSURE_REPORT.md
README.md
atlas/__init__.py
atlas/__main__.py
atlas/agents.py
atlas/cli.py
atlas/codeintel.py
atlas/config.py
atlas/core.py
atlas/db.py
atlas/evaluation/__init__.py
atlas/evaluation/engine.py
atlas/knowledge.py
atlas/llm.py
atlas/memory.py
atlas/observability.py
atlas/orchestrator.py
atlas/planning.py
atlas/research.py
atlas/security.py
atlas/server.py
atlas/static/app.js
atlas/static/index.html
atlas/static/style.css
atlas/tools.py
audit/CORRECTION_PLAN.md
audit/DEFECTS.md
audit/GIT_EVIDENCE.md
audit/REPORT.md
audit/SECRET_SCAN.md
audit/scripts/agents_verify.py
audit/scripts/code_review.py
audit/scripts/concurrency.py
audit/scripts/extra_probes.py
audit/scripts/recovery.py
audit/scripts/retrieval_bench.py
audit/scripts/security_probe.py
audit/scripts/sse_probe.py
docs/ADR.md
docs/API.md
docs/ARCHITECTURE.md
docs/AUDIT.md
docs/BENCHMARK.md
docs/INSTALL.md
docs/ROADMAP.md
docs/SECURITY.md
docs/STATUS.md
docs/TEST_REPORT.md
examples/buggy_project/README.md
examples/buggy_project/stats.py
examples/buggy_project/tests/test_stats.py
results/INDEPENDENT_VERIFICATION.md
results/REPRODUCE.md
results/agents.json
results/agents.txt
results/agents_verify.txt
results/benchmark.txt
results/code_review.json
results/code_review.txt
results/concurrency.json
results/concurrency.txt
results/e2e-demo.txt
results/extra_probes.json
results/extra_probes.txt
results/recovery.json
results/recovery.txt
results/retrieval.json
results/retrieval_bench.txt
results/security.json
results/security.txt
results/security_probe.txt
results/tests-67.txt
scripts/benchmark.py
scripts/e2e_demo.py
scripts/evaluation_demo.py
tests/test_atlas.py
tests/test_atlas2_regressions.py
tests/test_idempotency_concurrency.py
```

## 2. Automatic comparison against the Git tree of c4205ec6

Reproduce it yourself (download the ZIP from the Release first):

```bash
git clone https://github.com/PyAutoSolutions/atlas-2.0
cd atlas-2.0
git checkout c4205ec6acd79acf0947245bd22b890ce0f5e766
python3 - <<'EOF'
import zipfile, hashlib, subprocess
commit = "c4205ec6acd79acf0947245bd22b890ce0f5e766"
tree = subprocess.check_output(["git", "ls-tree", "-r", commit], text=True)
git_files = {}
for line in tree.splitlines():
    meta, path = line.split("\t")
    git_files[path] = meta.split()[2]          # git blob hash
z = zipfile.ZipFile("../atlas-2.0-final-c4205ec6.zip")
zip_files = {}
for n in z.namelist():
    if n.endswith("/"):
        continue
    data = z.read(n)
    blob = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
    zip_files[n[len("atlas-2.0-final/"):]] = blob
print("git:", len(git_files), "zip:", len(zip_files))
print("only-git:", sorted(set(git_files) - set(zip_files)))
print("only-zip:", sorted(set(zip_files) - set(git_files)))
print("hash-differ:", [p for p in git_files
      if p in zip_files and git_files[p] != zip_files[p]])
print("identical:", sum(1 for p in git_files
      if zip_files.get(p) == git_files[p]), "/", len(git_files))
EOF
```

Real output of executing exactly that comparison on 2026-12-13 against
the local ZIP (whose SHA-256 matches the Release asset) and a fresh
clone checked out at the commit (`git rev-parse HEAD` returned
`c4205ec6acd79acf0947245bd22b890ce0f5e766`):

```text
git: 79 zip: 79
only-git: []
only-zip: []
hash-differ: []
identical: 79 / 79
```

79/79 identical paths, 0 content differences: every file in the ZIP
has the same git blob hash as in the verified commit's tree.

## 3. Individual benchmark latencies (100 searches)

`scripts/benchmark.py` runs 100 searches (`rounds = 100`, cycling the
10 known queries over 500 filler + 10 topic memories), records each
latency in ms, and reports `mean` and
`p95 = sorted(latencies)[int(0.95*100)-1]` (the 95th smallest). It
does not print the individual values, so this run replicated its loop
exactly — same corpus construction, same queries, same timing calls —
importing `TOPICS`/`QUERIES` from the published script in a clean
clone of `c4205ec6...`, only adding capture/printing of the list. The
published code was not modified.

- Run date: 2026-12-13T05:01:43+00:00 (distinct from the 2026-12-12 records and from
  the dual-verification run; figures vary between runs)
- Environment: Linux-7.0.0-56-generic-x86_64-with-glibc2.39, Python 3.12.3

The 100 latencies in ms, in execution order (10 per row):

```text
32.375 0.324 0.371 0.412 0.208 0.297 0.260 0.204 0.303 0.233
0.363 0.255 0.326 0.325 0.193 0.228 0.224 0.210 0.205 0.361
0.735 0.589 0.460 0.337 0.213 0.251 0.501 0.266 0.287 0.240
0.297 0.273 0.321 0.315 0.204 0.243 0.224 0.198 0.362 0.345
0.324 0.268 0.475 0.540 0.473 0.314 0.272 0.228 0.196 0.212
0.300 0.255 0.313 0.309 0.203 0.378 0.296 0.243 0.257 0.228
0.292 0.255 0.335 0.311 0.188 0.239 0.239 0.197 0.193 0.221
0.296 0.236 0.305 0.374 0.528 0.336 0.448 0.269 0.296 0.250
0.294 0.240 0.341 0.310 0.187 0.224 0.232 0.205 0.187 0.206
0.290 0.247 0.306 0.303 0.195 0.237 0.220 0.193 0.189 0.217
```

Statistics computed from that same list, with the benchmark's own
formulas: mean **0.61 ms**, p95 **0.5 ms**,
median 0.27 ms, min 0.187 ms, max 32.375 ms.

Why the mean can exceed the p95 (as in the earlier run, mean 1.79 ms
vs p95 0.64 ms): the first search is a cold start — here 32.375 ms,
over 60x the p95 — while the remaining 99 searches are all under
0.74 ms. A single extreme value in the top 5% raises the arithmetic
mean substantially but does not move the 95th smallest value at all.
Mean > p95 is therefore expected for this workload, not an error.
