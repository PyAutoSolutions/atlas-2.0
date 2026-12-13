#!/usr/bin/env python3
"""Reproducible ATLAS benchmark. Measures this machine; invents nothing.

Reports: memory insert/search throughput, retrieval precision@5 on a known
corpus, concurrent multi-agent task execution, and process memory use.
Writes docs/BENCHMARK.md with date, machine, exact command and raw figures.

Usage:  python3 scripts/benchmark.py
"""
from __future__ import annotations

import datetime
import platform
import resource
import statistics
import sys
import tempfile
import time
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from atlas.config import Config  # noqa: E402
from atlas.core import Atlas  # noqa: E402

TOPICS = [
    ("photosynthesis", "Photosynthesis converts sunlight water and carbon dioxide into glucose and oxygen in chloroplasts."),
    ("gravity", "Gravity is the attraction between masses; near Earth objects accelerate at 9.8 metres per second squared."),
    ("tcp", "TCP provides reliable ordered byte streams with acknowledgements retransmission and congestion control."),
    ("sqlite", "SQLite is an embedded relational database using a single file with ACID transactions and WAL journalling."),
    ("volcano", "Volcanoes erupt when magma rises through the crust releasing lava ash and gases at the surface."),
    ("dna", "DNA stores genetic information in sequences of adenine thymine cytosine and guanine bases."),
    ("inflation", "Inflation is the general rise in prices that reduces purchasing power over time."),
    ("telescope", "Telescopes collect light with lenses or mirrors to observe distant astronomical objects."),
    ("antibiotic", "Antibiotics kill or inhibit bacteria but have no effect against viral infections."),
    ("glacier", "Glaciers are slow-moving masses of ice formed from compacted snow over many years."),
]
QUERIES = [
    ("how do plants make glucose from sunlight", "photosynthesis"),
    ("acceleration of falling objects near Earth", "gravity"),
    ("reliable ordered network byte stream acknowledgements", "tcp"),
    ("embedded database single file transactions", "sqlite"),
    ("magma lava ash eruption crust", "volcano"),
    ("genetic information adenine thymine bases", "dna"),
    ("rising prices purchasing power", "inflation"),
    ("observe distant stars lenses mirrors", "telescope"),
    ("medicine against bacteria not viruses", "antibiotic"),
    ("slow moving ice compacted snow", "glacier"),
]


def main() -> int:
    tracemalloc.start()
    tmp = Path(tempfile.mkdtemp(prefix="atlas-bench-"))
    atlas = Atlas(Config(root=ROOT, db_path=tmp / "bench.db", workspace=tmp / "ws"))
    results: dict[str, object] = {}

    # Corpus + insert throughput (bulk filler + known topics)
    start = time.perf_counter()
    for i in range(500):
        atlas.memory.add(f"Filler record {i}",
                         f"Operational note number {i} about routine system maintenance "
                         f"and scheduled checks batch {i % 25}.",
                         kind="experience", subject="filler", source="benchmark")
    topic_ids = {}
    for name, body in TOPICS:
        topic_ids[name] = atlas.memory.add(
            f"Knowledge: {name}", body, kind="fact", subject=name,
            source="benchmark corpus")["id"]
    insert_elapsed = time.perf_counter() - start
    results["insert_ops_per_sec"] = round(510 / insert_elapsed, 1)

    # Search throughput + latency
    latencies = []
    start = time.perf_counter()
    rounds = 100
    for i in range(rounds):
        q = QUERIES[i % len(QUERIES)][0]
        t0 = time.perf_counter()
        atlas.memory.search(q, limit=5)
        latencies.append((time.perf_counter() - t0) * 1000)
    search_elapsed = time.perf_counter() - start
    results["search_ops_per_sec"] = round(rounds / search_elapsed, 1)
    results["search_latency_ms_mean"] = round(statistics.mean(latencies), 2)
    results["search_latency_ms_p95"] = round(sorted(latencies)[int(0.95 * rounds) - 1], 2)

    # Retrieval precision@5 and top-1 accuracy on known answers
    top1 = 0
    precision_sum = 0.0
    for query, expected in QUERIES:
        hits = atlas.memory.search(query, limit=5)
        ids = [h["id"] for h in hits]
        if ids and ids[0] == topic_ids[expected]:
            top1 += 1
        precision_sum += (1.0 / 5) if topic_ids[expected] in ids else 0.0
    results["retrieval_top1"] = f"{top1}/{len(QUERIES)}"
    results["retrieval_precision_at_5"] = round(precision_sum / len(QUERIES), 3)

    # Concurrent multi-agent tasks (separate tasks, shared Atlas/SQLite)
    def run_one(n: int) -> str:
        task = atlas.orchestrator.create_task(
            f"Benchmark task {n}",
            "Summarise what ATLAS memory knows about databases and gravity",
            kind="general")
        return atlas.orchestrator.run_task(task["id"])["status"]

    start = time.perf_counter()
    sequential = [run_one(i) for i in range(2)]
    seq_elapsed = time.perf_counter() - start
    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=4) as pool:
        parallel = list(pool.map(run_one, range(4)))
    par_elapsed = time.perf_counter() - start
    results["tasks_sequential_2_seconds"] = round(seq_elapsed, 2)
    results["tasks_parallel_4_seconds"] = round(par_elapsed, 2)
    results["task_statuses"] = {"sequential": sequential, "parallel": parallel}

    _, peak = tracemalloc.get_traced_memory()
    results["tracemalloc_peak_mb"] = round(peak / 1_048_576, 2)
    results["process_max_rss_mb"] = round(
        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 2)
    atlas.close()

    date = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    lines = ["# ATLAS benchmark results", "",
             f"- Date: {date}",
             f"- Machine: {platform.platform()} · {platform.machine()} · "
             f"Python {platform.python_version()}",
             "- Command: `python3 scripts/benchmark.py`",
             "- Corpus: 500 filler memories + 10 known-topic facts; "
             "10 queries with known expected answers.",
             "", "| Metric | Measured value |", "|---|---|"]
    for key, value in results.items():
        lines.append(f"| {key} | {value} |")
    lines += ["",
              "Notes: figures are raw measurements from the run above on this "
              "machine, not targets or estimates. Precision@5 has exactly one "
              "relevant document per query, so its maximum possible value is "
              "0.2; retrieval_top1 is the stricter headline figure. Search is hybrid FTS5 + "
              "synonym-expanded TF-IDF over indexed candidates (ATLAS 2.0). Parallel tasks share one "
              "SQLite database guarded by a lock (WAL mode)."]
    out = ROOT / "docs" / "BENCHMARK.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"\nWritten to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
