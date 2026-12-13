"""Knowledge Engine: a concept graph stored in SQLite.

Nodes are concepts/entities, edges are typed relations. Supports neighbour
queries, breadth-first path finding and full export for the interactive SVG
graph in the UI.
"""
from __future__ import annotations

import json
from collections import deque

from .db import Database, now


class KnowledgeGraph:
    def __init__(self, db: Database):
        self.db = db

    def add_node(self, label: str, type: str = "concept", props: dict | None = None) -> dict:
        if not isinstance(label, str):
            raise ValueError("label must be a string")
        label = label.strip()
        if not label:
            raise ValueError("label is required")
        existing = self.db.query_one("SELECT * FROM nodes WHERE label=?", (label,))
        if existing:
            return self._node(existing)
        cur = self.db.execute(
            "INSERT INTO nodes(label,type,props,created_at) VALUES (?,?,?,?)",
            (label, type, json.dumps(props or {}, ensure_ascii=False), now()))
        self.db.event("graph.node_added", {"label": label})
        return self.get_node(int(cur.lastrowid))  # type: ignore[return-value]

    def get_node(self, nid: int) -> dict | None:
        row = self.db.query_one("SELECT * FROM nodes WHERE id=?", (nid,))
        return self._node(row) if row else None

    def find_node(self, label: str) -> dict | None:
        row = self.db.query_one("SELECT * FROM nodes WHERE label=?", (label.strip(),))
        return self._node(row) if row else None

    def add_edge(self, src_label: str, dst_label: str, relation: str,
                 props: dict | None = None) -> dict:
        src = self.add_node(src_label)
        dst = self.add_node(dst_label)
        self.db.execute(
            "INSERT OR IGNORE INTO edges(src,dst,relation,props,created_at) VALUES (?,?,?,?,?)",
            (src["id"], dst["id"], relation.strip() or "related",
             json.dumps(props or {}, ensure_ascii=False), now()))
        self.db.event("graph.edge_added",
                      {"src": src_label, "dst": dst_label, "relation": relation})
        return {"src": src, "dst": dst, "relation": relation}

    def neighbors(self, label: str) -> dict:
        node = self.find_node(label)
        if not node:
            raise KeyError(f"node {label!r} not found")
        out = self.db.query(
            "SELECT e.relation, n.* FROM edges e JOIN nodes n ON n.id=e.dst WHERE e.src=?",
            (node["id"],))
        inc = self.db.query(
            "SELECT e.relation, n.* FROM edges e JOIN nodes n ON n.id=e.src WHERE e.dst=?",
            (node["id"],))
        return {"node": node,
                "outgoing": [{"relation": r["relation"], "node": self._node(r)} for r in out],
                "incoming": [{"relation": r["relation"], "node": self._node(r)} for r in inc]}

    def path(self, start_label: str, goal_label: str, max_depth: int = 6) -> list[dict] | None:
        """Breadth-first shortest path over undirected edges."""
        start, goal = self.find_node(start_label), self.find_node(goal_label)
        if not start or not goal:
            return None
        adjacency: dict[int, list[tuple[int, str]]] = {}
        for e in self.db.query("SELECT * FROM edges"):
            adjacency.setdefault(e["src"], []).append((e["dst"], e["relation"]))
            adjacency.setdefault(e["dst"], []).append((e["src"], e["relation"] + " (inverse)"))
        queue: deque[tuple[int, list[dict]]] = deque([(start["id"], [])])
        seen = {start["id"]}
        while queue:
            nid, trail = queue.popleft()
            if nid == goal["id"]:
                return trail
            if len(trail) >= max_depth:
                continue
            for nxt, rel in adjacency.get(nid, []):
                if nxt not in seen:
                    seen.add(nxt)
                    node = self.get_node(nxt)
                    queue.append((nxt, trail + [{"from": nid, "to": nxt, "relation": rel,
                                                  "label": node["label"] if node else str(nxt)}]))
        return None

    def export(self) -> dict:
        nodes = [self._node(r) for r in self.db.query("SELECT * FROM nodes ORDER BY id")]
        edges = self.db.query("SELECT id,src,dst,relation FROM edges ORDER BY id")
        return {"nodes": nodes, "edges": edges}

    @staticmethod
    def _node(row: dict) -> dict:
        out = dict(row)
        try:
            out["props"] = json.loads(out.get("props") or "{}")
        except (ValueError, TypeError):
            out["props"] = {}
        out.pop("relation", None)
        return out
