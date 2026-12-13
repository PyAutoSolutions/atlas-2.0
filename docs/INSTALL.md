# Installing and operating ATLAS

## Requirements

Python 3.11+ (developed/tested on 3.12.3). Nothing else for the core.
Node is not required (frontend has no build step).

## Install and run

```bash
cd atlas
python3 -m atlas init     # creates atlas.db, workspace/, seeds real facts
python3 -m atlas serve    # http://127.0.0.1:8765  (UI + API)
```

## Configuration

Environment variables only (see `.env.example`); secrets are never written to
disk by ATLAS.

```bash
export ATLAS_API_KEYS="s3cret-view:viewer,s3cret-op:operator,s3cret-admin:admin"
export ATLAS_HOST=127.0.0.1 ATLAS_PORT=8765
# Optional real LLM (OpenAI-compatible):
export ATLAS_LLM_PROVIDER=openai-compatible
export ATLAS_LLM_BASE_URL=https://api.openai.com/v1
export ATLAS_LLM_API_KEY=...        # operator-supplied; never committed
export ATLAS_LLM_MODEL=gpt-4o-mini  # example; use a model you have access to
python3 -m atlas serve
```

Without LLM variables ATLAS runs in declared deterministic mode.

## Verify

```bash
python3 -m unittest discover -s tests -v
python3 scripts/e2e_demo.py
python3 scripts/benchmark.py
```

## Optional deployment adapters (not verified in build environment)

- **Docker:** `docker compose up --build` using the shipped `Dockerfile` /
  `docker-compose.yml` (state in a named volume). Set `ATLAS_API_KEYS` in the
  environment; do not bake secrets into the image.
- **FastAPI/PostgreSQL/Redis:** replace `atlas/server.py` transport and
  `atlas/db.py` dialect; move `Orchestrator.run_task` to a queue worker. The
  subsystem contracts in ARCHITECTURE.md are the seams. These adapters are
  documented designs, not shipped code — STATUS.md says so plainly.

## Administration

- Back up `atlas.db` (SQLite; use `sqlite3 atlas.db ".backup backup.db"`).
- Rotate API keys by changing `ATLAS_API_KEYS` and restarting.
- Audit trail: `GET /api/audit`; events: `GET /api/events`.
- Troubleshooting: port in use → set `ATLAS_PORT`; 401 → check `X-API-Key`;
  403 on writes → your role is viewer; destructive tool 403 → needs admin +
  `"approved": true`.
