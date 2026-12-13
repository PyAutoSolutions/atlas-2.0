"""ATLAS command-line interface.

Usage:
    python -m atlas serve [--host H] [--port P]
    python -m atlas init
    python -m atlas task "goal" [--kind research|code|audit|general] [--target PATH]
    python -m atlas memory add "title" "body" [--kind fact] [--subject S] [--source SRC]
    python -m atlas memory search "query"
    python -m atlas research "question" [--url URL ...]
    python -m atlas analyze [PATH]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import codeintel
from .config import Config
from .core import Atlas
from .server import serve


def _atlas() -> Atlas:
    return Atlas(Config.from_env())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="atlas", description="ATLAS platform CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="start the API + web UI server")
    p_serve.add_argument("--host")
    p_serve.add_argument("--port", type=int)

    sub.add_parser("init", help="create the database and seed real ATLAS facts")

    p_task = sub.add_parser("task", help="create and run a multi-agent task")
    p_task.add_argument("goal")
    p_task.add_argument("--kind", default="general",
                        choices=["general", "research", "code", "audit"])
    p_task.add_argument("--target", help="repository path relative to project root")
    p_task.add_argument("--url", action="append", default=[])

    p_memory = sub.add_parser("memory", help="memory operations")
    mem_sub = p_memory.add_subparsers(dest="memory_command", required=True)
    p_add = mem_sub.add_parser("add")
    p_add.add_argument("title")
    p_add.add_argument("body")
    p_add.add_argument("--kind", default="fact")
    p_add.add_argument("--subject", default="")
    p_add.add_argument("--source", default="cli")
    p_search = mem_sub.add_parser("search")
    p_search.add_argument("query")

    p_research = sub.add_parser("research", help="run a research investigation")
    p_research.add_argument("question")
    p_research.add_argument("--url", action="append", default=[])

    p_analyze = sub.add_parser("analyze", help="analyse a repository (default: ATLAS itself)")
    p_analyze.add_argument("path", nargs="?")

    args = parser.parse_args(argv)
    atlas = _atlas()
    try:
        if args.command == "serve":
            if args.host:
                atlas.config.host = args.host
            if args.port:
                atlas.config.port = args.port
            atlas.seed()
            server = serve(atlas)
            print(f"ATLAS serving on http://{atlas.config.host}:{atlas.config.port} "
                  f"(mode: {atlas.llm.status()['mode']})")
            if not atlas.config.api_keys_raw.strip():
                print("ATLAS_API_KEYS not set: a random admin key was generated "
                      "and shown once above. Set ATLAS_API_KEYS for a stable key.")
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                print("\nATLAS stopped.")
            return 0
        if args.command == "init":
            print(json.dumps(atlas.seed(), indent=2))
            print(json.dumps(atlas.health(), indent=2))
            return 0
        if args.command == "task":
            atlas.seed()
            task = atlas.orchestrator.create_task(args.goal[:80], args.goal, kind=args.kind)
            target = None
            if args.target:
                target = (Path(atlas.config.root) / args.target).resolve()
            result = atlas.orchestrator.run_task(task["id"], target=target, urls=args.url)
            print(result["result"])
            print(f"\nTask {result['id']} status: {result['status']} "
                  f"(persisted as memory {result['memory_id']})")
            return 0 if result["status"] == "done" else 1
        if args.command == "memory":
            if args.memory_command == "add":
                item = atlas.memory.add(args.title, args.body, kind=args.kind,
                                        subject=args.subject, source=args.source)
                print(json.dumps(item, indent=2, ensure_ascii=False))
            else:
                for hit in atlas.memory.search(args.query):
                    print(f"[{hit['id']}] score={hit['score']} {hit['title']}")
            return 0
        if args.command == "research":
            atlas.seed()
            report = atlas.research.investigate(args.question, urls=args.url)
            print(report["report"])
            return 0
        if args.command == "analyze":
            target = Path(args.path).resolve() if args.path else Path(atlas.config.root)
            analysis = codeintel.analyze_repo(target)
            summary = {k: analysis[k] for k in
                       ("root", "total_files", "python_files", "total_lines",
                        "functions", "classes", "issues")}
            print(json.dumps(summary, indent=2))
            for f in analysis["files"]:
                for issue in f["issues"]:
                    print(f"{f['path']}:{issue['line']} — {issue['issue']}")
            return 0
        return 2
    finally:
        atlas.close()


if __name__ == "__main__":
    sys.exit(main())
