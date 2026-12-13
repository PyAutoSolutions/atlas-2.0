"""HTTP server: REST JSON API, SSE event stream, static SPA hosting.

Why SSE and not WebSockets: the stdlib has no WebSocket server; implementing
RFC 6455 framing by hand would add unreviewed protocol code. Server-Sent
Events give one-way real-time updates (all ATLAS needs: task/step/event
notifications) over plain HTTP with automatic browser reconnection. The
FastAPI adapter documented in docs/ARCHITECTURE.md can add WebSockets where
that stack is available.
"""
from __future__ import annotations

import hashlib
import json
import mimetypes
import secrets
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import codeintel
from .agents import agent_catalog
from .core import Atlas
from .db import IdempotencyConflictError
from .planning import PlanError
from .security import AuthError, authenticate, require_role
from .tools import ApprovalRequired, ToolError

STATIC = Path(__file__).resolve().parent / "static"
MAX_BODY = 1_000_000


def make_handler(atlas: Atlas):
    # token -> (tool+args digest, expiry, approver key fingerprint)
    approvals: dict[str, tuple[str, float, str]] = {}
    sse_tokens: dict[str, tuple[str, float]] = {}  # one-time, short-lived
    auth_failures: dict[str, list[float]] = {}
    auth_lock = threading.Lock()
    MAX_AUTH_FAILURES = 10
    AUTH_WINDOW = 60.0
    AUTH_BLOCK = 60.0

    class Handler(BaseHTTPRequestHandler):
        server_version = "ATLAS"
        sys_version = ""
        protocol_version = "HTTP/1.1"
        timeout = 30

        # -- plumbing ------------------------------------------------------------
        def log_message(self, fmt, *args):  # keep stdout clean; audit log is the record
            pass

        def _security_headers(self) -> None:
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; script-src 'self'; "
                             "style-src 'self'; img-src 'self' data:; "
                             "connect-src 'self'; frame-ancestors 'none'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")

        def _send_json(self, status: int, payload: dict) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self._security_headers()
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if length < 0:
                raise ValueError("invalid Content-Length")
            if length > MAX_BODY:
                raise ValueError("request body too large")
            if length == 0:
                return {}
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("JSON body must be an object")
            return data

        def _presented_key(self) -> str:
            presented = self.headers.get("X-API-Key") or ""
            if not presented:
                auth = self.headers.get("Authorization", "")
                if auth.lower().startswith("bearer "):
                    presented = auth[7:].strip()
            return presented

        def _actor_fingerprint(self) -> str:
            return hashlib.sha256(self._presented_key().encode()).hexdigest()[:16]

        def _check_rate_limit(self) -> None:
            ip = self.client_address[0] if self.client_address else "?"
            cutoff = time.time() - AUTH_WINDOW
            with auth_lock:
                failures = [t for t in auth_failures.get(ip, []) if t > cutoff]
                auth_failures[ip] = failures
                if len(failures) >= MAX_AUTH_FAILURES:
                    raise AuthError(
                        "too many failed authentication attempts; "
                        f"retry in {int(AUTH_BLOCK)} seconds", status=429)

        def _record_auth_failure(self) -> None:
            ip = self.client_address[0] if self.client_address else "?"
            with auth_lock:
                auth_failures.setdefault(ip, []).append(time.time())

        def _role(self, minimum: str = "viewer") -> str:
            self._check_rate_limit()
            presented = self._presented_key()
            if not presented and urlparse(self.path).path == "/api/events/stream":
                # One-time SSE token (never the API key in a URL, M7).
                token = parse_qs(urlparse(self.path).query).get("token", [""])[0]
                entry = sse_tokens.pop(token, None)
                if entry and entry[1] >= time.time():
                    require_role(entry[0], minimum)
                    return entry[0]
                self._record_auth_failure()
                raise AuthError("invalid or expired SSE token")
            try:
                role = authenticate(atlas.config.api_keys, presented or None)
            except AuthError:
                self._record_auth_failure()
                raise
            require_role(role, minimum)
            return role

        def _audit(self, role: str, action: str, detail: str = "") -> None:
            atlas.db.audit(role, action, detail)

        # -- routing ---------------------------------------------------------------
        def do_GET(self):
            try:
                self._route("GET")
            except AuthError as exc:
                atlas.db.audit("anonymous", "auth.denied", f"GET {self.path.split('?')[0]}")
                self._send_json(exc.status, {"error": str(exc)})
            except IdempotencyConflictError as exc:
                self._send_json(409, {"error": str(exc)})
            except (ValueError, KeyError, PlanError, ToolError) as exc:
                self._send_json(400, {"error": str(exc)})
            except Exception as exc:
                atlas.db.audit("system", "server.error",
                               f"{type(exc).__name__}: {exc}"[:500])
                self._send_json(500, {"error": "internal server error"})

        def do_POST(self):
            try:
                self._route("POST")
            except AuthError as exc:
                atlas.db.audit("anonymous", "auth.denied", f"POST {self.path.split('?')[0]}")
                self._send_json(exc.status, {"error": str(exc)})
            except IdempotencyConflictError as exc:
                self._send_json(409, {"error": str(exc)})
            except (ValueError, KeyError, PlanError, ToolError) as exc:
                status = 403 if isinstance(exc, ApprovalRequired) else 400
                self._send_json(status, {"error": str(exc)})
            except Exception as exc:
                atlas.db.audit("system", "server.error",
                               f"{type(exc).__name__}: {exc}"[:500])
                self._send_json(500, {"error": "internal server error"})

        def _route(self, method: str) -> None:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            query = {k: v[0] for k, v in parse_qs(parsed.query).items()}

            if method == "GET" and not path.startswith("/api"):
                return self._static(path)
            if path == "/api/health":
                return self._send_json(200, atlas.health())

            if method == "GET" and path == "/api/events/stream":
                self._role("viewer")
                return self._sse()

            if method == "GET":
                operator_paths = ("/api/audit", "/api/config", "/api/files",
                                  "/api/files/read", "/api/evaluation/history",
                                  "/api/evaluation/failures")
                self._role("operator" if path in operator_paths else "viewer")
                return self._get(path, query)
            role = self._role("operator")
            body = self._read_json()
            return self._post(path, body, role)

        def _get(self, path: str, query: dict) -> None:
            if path == "/api/metrics":
                return self._send_json(200, atlas.observability.metrics())
            if path == "/api/agents":
                return self._send_json(200, {"agents": agent_catalog(atlas.llm.configured)})
            if path == "/api/config":
                return self._send_json(200, {
                    "llm": atlas.llm.status(),
                    "workspace": str(atlas.config.workspace),
                    "using_default_key": False,
                    "keys_configured": atlas.config.keys_configured,
                    "tools": atlas.tools.catalog()})
            if path == "/api/memory":
                limit = max(1, min(500, self._as_int(query.get("limit", 100), "limit")))
                return self._send_json(200, {"memories": atlas.memory.list(
                    kind=query.get("kind"), limit=limit)})
            if path == "/api/memory/search":
                return self._send_json(200, {"results": atlas.memory.search(
                    query.get("q", ""), limit=max(1, min(100, self._as_int(query.get("limit", 10), "limit"))))})
            if path == "/api/memory/contradictions":
                return self._send_json(200, {"contradictions": atlas.memory.contradictions()})
            if path == "/api/graph":
                return self._send_json(200, atlas.knowledge.export())
            if path == "/api/graph/neighbors":
                try:
                    return self._send_json(200, atlas.knowledge.neighbors(query.get("label", "")))
                except KeyError as exc:
                    return self._send_json(404, {"error": str(exc)})
            if path == "/api/graph/path":
                found = atlas.knowledge.path(query.get("from", ""), query.get("to", ""))
                return self._send_json(200, {"path": found})
            if path == "/api/tasks":
                return self._send_json(200, {"tasks": atlas.orchestrator.list_tasks()})
            if path.startswith("/api/tasks/"):
                task = atlas.orchestrator.get_task(self._as_int(path.rsplit("/", 1)[1], "task id"))
                if not task:
                    return self._send_json(404, {"error": "task not found"})
                return self._send_json(200, task)
            if path == "/api/events":
                limit = max(1, min(500, self._as_int(query.get("limit", 100), "limit")))
                return self._send_json(200, {"events":
                    atlas.observability.recent_events(limit=limit)})
            if path == "/api/audit":
                return self._send_json(200, {"audit": atlas.observability.audit_log()})
            if path == "/api/files":
                return self._send_json(200, atlas.tools.execute(
                    "list_dir", {"path": query.get("path", ".")}))
            if path == "/api/files/read":
                return self._send_json(200, atlas.tools.execute(
                    "read_file", {"path": query.get("path", "")}))
            if path == "/api/evaluation/agents":
                return self._send_json(200, {"agents": atlas.evaluation.agent_metrics()})
            if path == "/api/evaluation/failures":
                return self._send_json(200, atlas.evaluation.failure_analysis())
            if path == "/api/evaluation/history":
                return self._send_json(200, atlas.evaluation.history())
            if path == "/api/research":
                rows = atlas.db.query(
                    "SELECT id,question,sufficient,created_at FROM research_reports"
                    " ORDER BY id DESC LIMIT 50")
                return self._send_json(200, {"reports": rows})
            return self._send_json(404, {"error": f"no route GET {path}"})

        def _post(self, path: str, body: dict, role: str) -> None:
            if path == "/api/memory":
                item = atlas.memory.add(
                    title=body.get("title", ""), body=body.get("body", ""),
                    kind=body.get("kind", "fact"), subject=body.get("subject", ""),
                    source=body.get("source", "api"),
                    confidence=self._as_float(body.get("confidence", 0.5), "confidence"),
                    dedupe_key=body.get("dedupe_key") or None)
                self._audit(role, "memory.add", f"id={item['id']}")
                return self._send_json(201, item)
            if path == "/api/memory/supersede":
                item = atlas.memory.supersede(
                    self._as_int(body["old_id"], "old_id"), body.get("title", ""), body.get("body", ""),
                    source=body.get("source", "api"))
                self._audit(role, "memory.supersede", f"old={body['old_id']} new={item['id']}")
                return self._send_json(201, item)
            if path == "/api/memory/retract":
                item = atlas.memory.retract(self._as_int(body["id"], "id"))
                self._audit(role, "memory.retract", f"id={item['id']}")
                return self._send_json(200, item)
            if path == "/api/graph/nodes":
                node = atlas.knowledge.add_node(body.get("label", ""),
                                                body.get("type", "concept"),
                                                body.get("props"))
                self._audit(role, "graph.node", node["label"])
                return self._send_json(201, node)
            if path == "/api/graph/edges":
                edge = atlas.knowledge.add_edge(body.get("src", ""), body.get("dst", ""),
                                                body.get("relation", "related"),
                                                body.get("props"))
                self._audit(role, "graph.edge",
                            f"{body.get('src')} -{body.get('relation')}-> {body.get('dst')}")
                return self._send_json(201, edge)
            if path == "/api/tasks":
                task = atlas.orchestrator.create_task(
                    title=body.get("title", ""), goal=body.get("goal", ""),
                    kind=body.get("kind", "general"),
                    idempotency_key=body.get("idempotency_key") or None)
                self._audit(role, "task.create", f"id={task['id']} kind={task['kind']}")
                if body.get("run"):
                    if task["kind"] in ("code", "audit") or body.get("target"):
                        require_role(role, "admin")  # test execution runs repo code
                    task = atlas.orchestrator.run_task(
                        task["id"], target=self._target(body), urls=self._urls(body),
                        strategy=body.get("strategy", atlas.config.default_strategy))
                    self._audit(role, "task.run", f"id={task['id']} status={task['status']}")
                return self._send_json(201, task)
            if path.startswith("/api/tasks/") and path.endswith("/run"):
                task_id = self._as_int(path.split("/")[3], "task id")
                existing = atlas.orchestrator.get_task(task_id)
                if existing and (existing["kind"] in ("code", "audit") or body.get("target")):
                    require_role(role, "admin")
                task = atlas.orchestrator.run_task(
                    task_id, target=self._target(body), urls=self._urls(body),
                    strategy=body.get("strategy", atlas.config.default_strategy))
                self._audit(role, "task.run", f"id={task_id} status={task['status']}")
                return self._send_json(200, task)
            if path == "/api/research":
                report = atlas.research.investigate(
                    body.get("question", ""), urls=self._urls(body))
                self._audit(role, "research", f"id={report['id']}")
                return self._send_json(201, report)
            if path == "/api/analyze":
                target = self._target(body) or Path(atlas.config.root)
                analysis = codeintel.analyze_repo(target)
                self._audit(role, "analyze", str(target))
                return self._send_json(200, analysis)
            if path == "/api/tools/approve":
                require_role(role, "admin")
                token = secrets.token_urlsafe(32)
                digest = hashlib.sha256(json.dumps(
                    {"tool": body.get("tool"), "args": body.get("args") or {}},
                    sort_keys=True).encode()).hexdigest()
                now_ts = time.time()
                for stale in [t for t, e in approvals.items() if e[1] < now_ts]:
                    approvals.pop(stale, None)
                approvals[token] = (digest, now_ts + 300, self._actor_fingerprint())
                self._audit(role, "tool.approve", str(body.get("tool")))
                return self._send_json(201, {"approval_token": token, "expires_in": 300})
            if path == "/api/tools/execute":
                name = body.get("tool", "")
                approved = False
                if name in ("write_file", "delete_file"):
                    require_role(role, "admin")
                    digest = hashlib.sha256(json.dumps(
                        {"tool": name, "args": body.get("args") or {}},
                        sort_keys=True).encode()).hexdigest()
                    token = str(body.get("approval_token", ""))
                    entry = approvals.get(token)
                    if (not entry or entry[1] < time.time()
                            or entry[2] != self._actor_fingerprint()):
                        approvals.pop(token, None)
                        raise ApprovalRequired(
                            "destructive tool needs a fresh approval token from "
                            "POST /api/tools/approve bound to tool+args+approver")
                    if entry[0] != digest:
                        # Wrong args do not consume the token (M8).
                        raise ApprovalRequired(
                            "approval token does not match tool+args")
                    approvals.pop(token, None)  # single use
                    approved = True
                result = atlas.tools.execute(name, body.get("args") or {}, approved=approved)
                self._audit(role, f"tool.{name}", f"approved={approved}")
                return self._send_json(200, result)
            if path == "/api/terminal":
                return self._send_json(200, self._terminal(body.get("command", ""), role))
            if path == "/api/events/token":
                token = secrets.token_urlsafe(32)
                sse_tokens[token] = (role, time.time() + 60)
                return self._send_json(201, {"token": token, "expires_in": 60})
            if path == "/api/evaluation/experiment":
                require_role(role, "admin")
                experiment = atlas.evaluation.run_experiment(
                    body.get("name", "experiment"), body.get("config") or {},
                    strategy=body.get("strategy", "sequential"),
                    seed=self._as_int(body.get("seed", 42), "seed"))
                self._audit(role, "evaluation.experiment", f"id={experiment['id']}")
                return self._send_json(201, experiment)
            if path == "/api/evaluation/compare-strategies":
                require_role(role, "admin")
                result = atlas.evaluation.compare_strategies(seed=self._as_int(body.get("seed", 42), "seed"))
                self._audit(role, "evaluation.compare_strategies", "")
                return self._send_json(200, result)
            if path == "/api/evaluation/optimize":
                require_role(role, "admin")
                from .evaluation import ProtectedParameterError
                try:
                    result = atlas.evaluation.propose_optimization(
                        body.get("config") or {}, seed=self._as_int(body.get("seed", 42), "seed"),
                        actor=role)
                except ProtectedParameterError as exc:
                    return self._send_json(403, {"error": str(exc)})
                self._audit(role, "evaluation.optimize", result["outcome"])
                return self._send_json(200, result)
            if path == "/api/seed":
                require_role(role, "admin")
                return self._send_json(200, atlas.seed())
            return self._send_json(404, {"error": f"no route POST {path}"})

        @staticmethod
        def _as_int(value, name: str) -> int:
            try:
                return int(value)
            except (TypeError, ValueError):
                raise ValueError(f"{name} must be an integer") from None

        @staticmethod
        def _as_float(value, name: str) -> float:
            try:
                return float(value)
            except (TypeError, ValueError):
                raise ValueError(f"{name} must be a number") from None

        @staticmethod
        def _urls(body: dict) -> list[str]:
            urls = body.get("urls") or []
            if not isinstance(urls, list) or not all(
                    isinstance(u, str) for u in urls):
                raise ValueError("urls must be a list of strings")
            return urls

        def _target(self, body: dict) -> Path | None:
            """Resolve an analysis target confined to the project root/workspace."""
            raw = body.get("target")
            if not raw:
                return None
            root = Path(atlas.config.root).resolve()
            candidate = (root / str(raw)).resolve()
            if candidate != root and root not in candidate.parents:
                raise ValueError("target escapes the project root")
            if not candidate.is_dir():
                raise ValueError("target is not a directory")
            return candidate

        def _terminal(self, command: str, role: str) -> dict:
            """Controlled terminal: a fixed command vocabulary, never a shell."""
            parts = command.strip().split()
            if not parts:
                return {"output": "Commands: help, ls [path], cat <path>, analyze [path], "
                                  "memory <query>, metrics, agents, tasks"}
            cmd, args = parts[0].lower(), parts[1:]
            self._audit(role, "terminal", parts[0][:40])
            if cmd == "help":
                return {"output": "Commands: help, ls [path], cat <path>, analyze [path], "
                                  "memory <query>, metrics, agents, tasks"}
            if cmd == "ls":
                result = atlas.tools.execute("list_dir", {"path": args[0] if args else "."})
                return {"output": "\n".join(
                    ("[dir] " if e["dir"] else "      ") + e["name"] for e in result["entries"])
                    or "(empty)"}
            if cmd == "cat" and args:
                return {"output": atlas.tools.execute("read_file", {"path": args[0]})["content"]}
            if cmd == "analyze":
                target = self._target({"target": args[0]}) if args else Path(atlas.config.root)
                a = codeintel.analyze_repo(target)
                return {"output": f"{a['python_files']} Python files, {a['total_lines']} lines, "
                                  f"{a['functions']} functions, {a['classes']} classes, "
                                  f"{a['issues']} issue(s)"}
            if cmd == "memory" and args:
                hits = atlas.memory.search(" ".join(args), limit=5)
                return {"output": "\n".join(
                    f"[{h['id']}] ({h['score']}) {h['title']}" for h in hits) or "No matches."}
            if cmd == "metrics":
                return {"output": json.dumps(atlas.observability.metrics(), indent=2)}
            if cmd == "agents":
                return {"output": "\n".join(
                    f"{a['name']}: {a['role']}" for a in agent_catalog(atlas.llm.configured))}
            if cmd == "tasks":
                return {"output": "\n".join(
                    f"#{t['id']} [{t['status']}] {t['title']}"
                    for t in atlas.orchestrator.list_tasks(20)) or "No tasks."}
            return {"output": f"Unknown command {cmd!r}. Type 'help'. "
                              "Arbitrary shell execution is not available by design."}

        # -- static + SSE ------------------------------------------------------------
        def _static(self, path: str) -> None:
            name = "index.html" if path in ("/", "") else path.lstrip("/")
            candidate = (STATIC / name).resolve()
            if STATIC.resolve() not in candidate.parents and candidate != STATIC.resolve():
                return self._send_json(403, {"error": "forbidden"})
            if not candidate.is_file():
                candidate = STATIC / "index.html"  # SPA fallback
            body = candidate.read_bytes()
            content_type = mimetypes.guess_type(candidate.name)[0] or "text/html"
            self.send_response(200)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self._security_headers()
            self.end_headers()
            self.wfile.write(body)

        def _sse(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self._security_headers()
            self.end_headers()
            try:
                last_id = int(self.headers.get("Last-Event-ID") or 0)
            except ValueError:
                last_id = 0
            deadline = time.time() + 25  # bounded; EventSource reconnects automatically
            try:
                while time.time() < deadline:
                    events = atlas.observability.recent_events(limit=50, after_id=last_id)
                    for event in events:
                        last_id = max(last_id, event["id"])
                        payload = json.dumps(event, ensure_ascii=False)
                        self.wfile.write(f"id: {event['id']}\ndata: {payload}\n\n"
                                         .encode("utf-8"))
                    self.wfile.flush()
                    if not events:
                        self.wfile.write(b": heartbeat\n\n")
                        self.wfile.flush()
                        time.sleep(1.0)
            except (BrokenPipeError, ConnectionResetError):
                pass

    return Handler


def serve(atlas: Atlas, announce_generated_key: bool = True) -> ThreadingHTTPServer:
    """Start the HTTP server.

    A5: there is no default API key. If ATLAS_API_KEYS is unset, a random
    admin key is generated; it is never persisted or returned by the API.
    It is printed exactly once to stderr only when
    ``announce_generated_key`` is true (the CLI default, so an operator
    starting the server interactively can store it). Programmatic callers
    such as tests pass ``announce_generated_key=False`` so no credential
    ever reaches test output or logs; the key remains available in memory
    via ``atlas.config.generated_admin_key``.
    """
    if not atlas.config.keys_configured:
        atlas.config.generated_admin_key = secrets.token_urlsafe(32)
        if announce_generated_key:
            print("ATLAS: ATLAS_API_KEYS not set. Generated one-time admin "
                  "API key (shown once, store it now): "
                  f"{atlas.config.generated_admin_key}", file=sys.stderr)
    server = ThreadingHTTPServer((atlas.config.host, atlas.config.port),
                                 make_handler(atlas))
    server.daemon_threads = True
    return server
