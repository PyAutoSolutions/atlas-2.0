# ATLAS — Autonomous Thinking, Learning and Agent System

ATLAS is a modular, autonomous platform for research, assisted reasoning,
knowledge management, programming and complex task execution. It is real,
working software — not a demo: every subsystem below executes, persists state
in SQLite, and is covered by tests that actually run.

**Design decision that shapes everything:** the core is 100% Python standard
library (`sqlite3` with FTS5, `http.server`, `unittest`, `ast`, `subprocess`).
It runs offline on any machine with Python 3.11+, with **zero installation**.
FastAPI / PostgreSQL / Redis / Docker adapters are documented and shipped as
deployment files, but are not required and were not verified in the build
environment (see `docs/STATUS.md` — limitations are stated, not hidden).

**Honesty rule:** ATLAS never simulates intelligence. Without operator-supplied
LLM credentials it runs in a *declared deterministic mode*: agents perform real
computation (hybrid search, AST analysis, test execution, security scans,
statistics) and label their methods. With credentials configured, agents may
additionally call a real OpenAI-compatible model through one auditable adapter.

## Quick start

```bash
cd atlas
python3 -m atlas init          # create DB + seed real facts about ATLAS
python3 -m atlas serve         # API + web UI on http://127.0.0.1:8765
```

Open the UI. There is **no default API key** (ATLAS 2.0): if
`ATLAS_API_KEYS` is unset, the server generates a random admin key and
prints it **once** to stderr at startup — store it then. Prefer setting
`ATLAS_API_KEYS="key:role,..."` explicitly; see `docs/SECURITY.md`.

```bash
python3 -m atlas task "Audit the example project and verify with tests" \
    --kind code --target examples/buggy_project
python3 -m atlas research "How does ATLAS memory retrieval work?"
python3 -m atlas memory search "security model"
python3 -m atlas analyze .
python3 -m unittest discover -s tests -v     # full test suite
python3 scripts/e2e_demo.py                  # end-to-end acceptance scenario
python3 scripts/benchmark.py                 # measured performance report
python3 scripts/evaluation_demo.py           # self-evaluation + auto-revert proof
```

## Subsystems

| Subsystem | Module | What it really does |
|---|---|---|
| Core Engine | `atlas/core.py` | Assembles all subsystems behind one facade |
| Agent Orchestrator | `atlas/orchestrator.py` | DAG execution, dependencies, retries, events, persistence |
| Agents (×10) | `atlas/agents.py` | Research, Architect, Programmer, Reviewer, Testing, Data Analyst, Security Auditor, Documentation, Project Manager, QA |
| Memory Engine | `atlas/memory.py` | Typed memory (fact/hypothesis/conclusion/experience), provenance, contradictions, hybrid FTS5 + synonym-expanded TF-IDF retrieval over a cached inverted index |
| Knowledge Engine | `atlas/knowledge.py` | Concept graph: nodes, typed edges, neighbours, BFS paths |
| Research Engine | `atlas/research.py` | Decomposition, source gathering/contrast, reliability scoring, honest insufficient-evidence reports |
| Planning Engine | `atlas/planning.py` | DAG plans, cycle rejection, topological order, retry budgets |
| Tool Execution | `atlas/tools.py` | Allowlisted tools, workspace jail, approval for destructive ops |
| Code Intelligence | `atlas/codeintel.py` | AST metrics/issues, isolated test execution |
| Security Engine | `atlas/security.py` | API-key auth, roles, audit log, prompt-injection guard |
| Observability | `atlas/observability.py` | Structured events, real metrics, SSE stream |
| Evaluation | `atlas/evaluation/` | Agent metrics, root-cause failure analysis, strategy comparison, reproducible experiments (120 queries × 5 repetitions), statistically-gated optimisation with auto-revert and protected security parameters |

**ATLAS 2.0** (branch `atlas-2.0`, 1.0 preserved as tag `atlas-1.0`) fixes
all five high-severity defects from the independent benchmark-challenge
audit: atomic persistence, startup recovery with orphan cleanup,
idempotency, rigorous auto-optimisation, no default key + rate limiting,
semantic retrieval (synonym P@1 0.50 → 1.00 on the audit protocol), and
verifiable agents with honest success/LLM labelling. See `CHANGELOG.md`.

## Interface

Professional SPA (vanilla HTML/CSS/JS, no build step) served by the backend:
dashboard, agent centre, memory explorer, interactive SVG knowledge graph,
research centre, projects/tasks, controlled terminal (fixed vocabulary, never
a shell), workspace file explorer, metrics, history/audit, provider config.
REST JSON API documented in `docs/API.md`; real-time updates via SSE
(rationale in `docs/ARCHITECTURE.md`).

## Documentation

- `docs/ARCHITECTURE.md` — components, contracts, Mermaid diagrams
- `docs/API.md` — REST endpoints, auth, errors
- `docs/SECURITY.md` — threat model and controls
- `docs/ADR.md` — architecture decision records (alternatives compared)
- `docs/INSTALL.md` — installation, configuration, optional adapters
- `docs/ROADMAP.md` — what is next, in order
- `docs/STATUS.md` — honest per-phase status and limitations
- `docs/TEST_REPORT.md` — real test results with commands
- `docs/BENCHMARK.md` — measured performance on the build machine
- `docs/AUDIT.md` — independent quality/security audit findings

## Configuration (environment only; secrets never persisted)

| Variable | Purpose |
|---|---|
| `ATLAS_API_KEYS` | `key:role,...` roles: viewer/operator/admin |
| `ATLAS_HOST`, `ATLAS_PORT` | bind address (default 127.0.0.1:8765) |
| `ATLAS_DB`, `ATLAS_WORKSPACE`, `ATLAS_ROOT` | state locations |
| `ATLAS_LLM_PROVIDER`, `ATLAS_LLM_BASE_URL`, `ATLAS_LLM_API_KEY`, `ATLAS_LLM_MODEL` | optional real LLM (OpenAI-compatible) |

## Licence / status

Personal research project. See `docs/STATUS.md` for exactly what works, what
does not, and what was not verified.
