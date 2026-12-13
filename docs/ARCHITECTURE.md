# ATLAS architecture

## Principles

1. **Executable at all times.** Stdlib-only core; no build step; no required
   external service. Optional adapters never block the core.
2. **No simulated intelligence.** Deterministic computation is labelled as
   such; LLM output only comes from a real, operator-configured provider.
3. **State is explicit.** Everything durable lives in SQLite with provenance;
   every transition is an event; every sensitive action is audited.
4. **Least privilege.** Allowlisted tools, workspace jail, role-based API
   keys, human approval for destructive operations.

## Components

```mermaid
flowchart TB
    UI[Web UI SPA<br/>vanilla JS] -->|REST JSON + SSE| API[HTTP Server<br/>atlas/server.py]
    CLI[CLI<br/>python -m atlas] --> CORE
    API --> CORE[Core Engine<br/>atlas/core.py]
    CORE --> ORCH[Agent Orchestrator]
    CORE --> MEM[Memory Engine<br/>FTS5 + TF-IDF]
    CORE --> KG[Knowledge Graph]
    CORE --> RES[Research Engine]
    CORE --> TOOLS[Tool Engine<br/>allowlist + jail]
    CORE --> OBS[Observability<br/>events/metrics/audit]
    ORCH --> PLAN[Planning Engine<br/>DAG + cycles + retries]
    ORCH --> AGENTS[10 specialised agents]
    AGENTS --> MEM
    AGENTS --> RES
    AGENTS --> CODE[Code Intelligence<br/>ast + isolated tests]
    AGENTS --> LLM[LLM adapter<br/>optional, operator credentials]
    MEM --> DB[(SQLite WAL)]
    KG --> DB
    ORCH --> DB
    OBS --> DB
    TOOLS --> WS[(Workspace jail)]
    SEC[Security Engine<br/>auth/roles/injection guard] --> API
    SEC --> TOOLS
```

## Subsystem contracts

| Subsystem | Input | Output | Failure behaviour |
|---|---|---|---|
| Memory | typed records + provenance | hybrid-ranked results with scores | invalid kind/empty fields → `ValueError` |
| Knowledge | labels, typed relations | neighbours, BFS paths, export | unknown node → `KeyError` |
| Planning | goal + kind, or explicit steps | validated DAG | cycle/self-dep → `PlanError` before execution |
| Orchestrator | task id, optional target/URLs | task with per-step results + persisted synthesis | step failure retries ≤2, then task `failed`, error recorded |
| Research | question + optional authorised URLs | report with references + sufficiency flag | thin evidence → declared insufficient, no fabricated conclusion |
| Tools | allowlisted name + args + approval flag | tool result dict | unknown tool / jail escape / missing approval → `ToolError` |
| Code Intelligence | repo path | AST metrics + issues; test outcome | syntax errors reported as issues; test timeout reported |
| Security | API key, role, untrusted text | role or `AuthError`; injection pattern list | constant-time key comparison |
| LLM | system+user prompt | model text | unconfigured/unreachable → `LLMUnavailable`, surfaced |

## Task execution sequence

```mermaid
sequenceDiagram
    participant U as Operator (UI/CLI/API)
    participant O as Orchestrator
    participant P as Planning
    participant A as Agents
    participant M as Memory
    participant E as Events/Audit
    U->>O: create task (goal, kind)
    O->>P: plan_for(goal, kind) + validate DAG
    P-->>O: steps with dependencies
    U->>O: run task
    loop topological order
        O->>A: run step (prior results as context)
        A-->>O: AgentResult (summary, detail, data, ok)
        O->>E: step.finished event
        alt step failed and attempts < 2
            O->>A: retry
        else step failed
            O->>O: mark task failed, skip dependents
        end
    end
    O->>M: persist synthesis with provenance
    O-->>U: task + steps + memory_id
```

## Why SSE, not WebSockets

The Python standard library has no WebSocket server. Hand-rolling RFC 6455
framing would add unreviewed protocol code to a security-sensitive surface.
Server-Sent Events provide the one-way server→client updates ATLAS needs
(task/step/event notifications) over plain HTTP with automatic browser
reconnection. The documented FastAPI adapter can add WebSockets where that
stack is available; the event model does not change.

## Data model

SQLite (WAL, foreign keys, parameterised SQL only): `memories` (+ FTS5
virtual table), `nodes`, `edges`, `tasks`, `steps`, `events`, `audit`,
`research_reports`. Migrations: schema is created idempotently
(`CREATE TABLE IF NOT EXISTS`); a versioned migration runner is on the roadmap
before any schema change ships.

## Optional adapters (documented, not required)

- **FastAPI**: replace `atlas/server.py` transport; subsystem APIs unchanged.
- **PostgreSQL**: replace `atlas/db.py` connection/dialect; FTS5 → `tsvector`.
- **Redis/queue**: move `Orchestrator.run_task` to a worker; step state machine
  already persists every transition, so workers can resume.
- **Docker**: `Dockerfile`/`docker-compose.yml` shipped; not executed in the
  build environment (no Docker available) — see STATUS.md.

## Self-evaluation and continuous optimisation

`atlas/evaluation/` measures agent/task performance from real persisted
history (success, duration, retries, structured root causes), compares the
`sequential` and `parallel_levels` planning strategies on a fixed, versioned
evaluation suite, and runs reproducible experiments (seed + exact config
persisted) in isolated temporary instances. Optimisations apply only if the
acceptance criterion passes (protected metrics intact + real improvement);
otherwise the candidate is automatically reverted and logged. Security
parameters are on a protected list the optimiser can never modify — attempts
are rejected and audit-logged. See `scripts/evaluation_demo.py`.