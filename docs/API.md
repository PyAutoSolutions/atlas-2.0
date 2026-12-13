# ATLAS REST API

Base: `http://127.0.0.1:8765`. JSON everywhere. Auth: `X-API-Key` header
(or `Authorization: Bearer <key>`; SSE accepts `?api_key=` because
`EventSource` cannot set headers). Roles: `viewer` (read) < `operator`
(write/run) < `admin` (approve destructive tools, seed). Errors:
`{"error": "..."}` with 400/401/403/404/500 as appropriate.

## Endpoints

| Method | Path | Role | Description |
|---|---|---|---|
| GET | `/api/health` | public | status, version, mode, counts, uptime |
| GET | `/api/metrics` | viewer | real aggregates from SQLite |
| GET | `/api/agents` | viewer | 10 agents, roles, methods, mode |
| GET | `/api/config` | viewer | LLM status (no secrets), tools, workspace |
| GET | `/api/memory?kind=&limit=` | viewer | list memories |
| GET | `/api/memory/search?q=&limit=` | viewer | hybrid FTS5+TF-IDF search with scores |
| GET | `/api/memory/contradictions` | viewer | contradiction candidates |
| POST | `/api/memory` | operator | add memory `{title,body,kind,subject,source,confidence}` |
| POST | `/api/memory/supersede` | operator | replace outdated memory, keep history |
| GET | `/api/graph` | viewer | export nodes + edges |
| GET | `/api/graph/neighbors?label=` | viewer | incoming/outgoing relations |
| GET | `/api/graph/path?from=&to=` | viewer | BFS shortest path |
| POST | `/api/graph/nodes` | operator | add node `{label,type,props}` |
| POST | `/api/graph/edges` | operator | add edge `{src,dst,relation}` (creates nodes) |
| GET | `/api/tasks` | viewer | list tasks |
| GET | `/api/tasks/{id}` | viewer | task + steps + results |
| POST | `/api/tasks` | operator | create `{title,goal,kind,run,target,urls}` |
| POST | `/api/tasks/{id}/run` | operator | execute DAG `{target,urls}` |
| GET | `/api/research` | viewer | report index |
| POST | `/api/research` | operator | investigate `{question,urls}` → report + sufficiency |
| POST | `/api/analyze` | operator | AST analysis `{target}` (confined to project root) |
| POST | `/api/tools/execute` | operator/admin | `{tool,args,approved}`; destructive needs admin + `approved:true` |
| POST | `/api/terminal` | operator | controlled terminal `{command}` — fixed vocabulary |
| GET | `/api/files?path=` | viewer | list workspace directory (jailed) |
| GET | `/api/files/read?path=` | viewer | read workspace file (jailed, injection-scanned) |
| GET | `/api/events?limit=` | viewer | recent structured events |
| GET | `/api/events/stream` | viewer | SSE stream of events (25 s windows, auto-reconnect) |
| GET | `/api/audit` | viewer | audit log |
| POST | `/api/seed` | admin | idempotent seed of real ATLAS facts |

## Example

```bash
curl -H "X-API-Key: <your-api-key>" http://127.0.0.1:8765/api/health
curl -X POST -H "X-API-Key: <your-api-key>" -H "Content-Type: application/json" \
  -d '{"title":"Audit","goal":"Audit the example project","kind":"code",
       "target":"examples/buggy_project","run":true}' \
  http://127.0.0.1:8765/api/tasks
```

| GET | `/api/evaluation/agents` | viewer | per-agent/kind metrics from real history |
| GET | `/api/evaluation/failures` | viewer | failure analysis by root cause/agent/kind |
| GET | `/api/evaluation/history` | viewer | config versions, experiments, optimisation log, protected/tunable parameters |
| POST | `/api/evaluation/experiment` | operator | run fixed suite in isolation `{name,config,strategy,seed}` |
| POST | `/api/evaluation/compare-strategies` | operator | sequential vs parallel_levels, measured |
| POST | `/api/evaluation/optimize` | admin | propose tunable config; applied only if measured improvement, else auto-reverted; protected params → 403 + audit |
| POST | `/api/tools/approve` | admin | issue single-use approval token bound to tool+args |
| POST | `/api/memory/retract` | operator | retract a memory (kept for audit) |