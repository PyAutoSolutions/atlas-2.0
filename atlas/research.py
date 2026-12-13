"""Research Engine: decomposition, source gathering, contrast, reporting.

Sources are (a) ATLAS memory, (b) workspace documents, and (c) URLs the
operator explicitly supplies (fetched through the Tool Engine, injection
scanned). Reliability is scored transparently. When evidence is thin the
report says so instead of filling gaps.
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlparse

from .db import Database, now
from .memory import MemoryEngine, tokens
from .security import scan_injection
from .tools import ToolEngine, ToolError

_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")


def decompose(question: str) -> list[str]:
    """Split a complex question into checkable sub-questions."""
    parts = re.split(r"\b(?:y|and|además|also)\b|;|\?", question)
    subs = [p.strip(" ¿?") for p in parts if len(p.strip()) > 12]
    base = question.strip(" ¿?")
    questions = [f"What is established about: {base}?"]
    for part in subs[:4]:
        if part.lower() not in base.lower() or len(subs) > 1:
            questions.append(f"What evidence exists regarding: {part}?")
    questions.append("What contradicts or limits the findings above?")
    return list(dict.fromkeys(questions))


def reliability(url: str, text: str) -> float:
    score = 0.3
    if url.startswith("https://"):
        score += 0.2
    host = urlparse(url).netloc.lower()
    if host.endswith((".gov", ".edu", ".gob.mx")):
        score += 0.25
    if len(text) > 2000:
        score += 0.15
    if scan_injection(text):
        score -= 0.3
    return round(max(0.0, min(1.0, score)), 2)


def strip_html(text: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", text)
    return _SPACE.sub(" ", _TAG.sub(" ", text)).strip()


class ResearchEngine:
    def __init__(self, db: Database, memory: MemoryEngine, tools: ToolEngine,
                 workspace: Path):
        self.db = db
        self.memory = memory
        self.tools = tools
        self.workspace = Path(workspace)

    def gather(self, question: str, urls: list[str] | None = None) -> list[dict]:
        sources: list[dict] = []
        for hit in self.memory.search(question, limit=8):
            sources.append({
                "type": "memory", "ref": f"memory:{hit['id']}", "title": hit["title"],
                "excerpt": hit["body"][:600], "reliability": round(0.4 + 0.5 * hit["confidence"], 2),
                "provenance": hit["source"] or "ATLAS memory",
                "injection_patterns": scan_injection(hit["body"]),
            })
        q_terms = set(tokens(question))
        ws_resolved = self.workspace.resolve()
        for path in sorted(self.workspace.rglob("*.md"))[:200]:
            if ws_resolved not in path.resolve().parents:
                continue  # symlink escaping workspace: do not read
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            overlap = len(q_terms & set(tokens(text)))
            if overlap >= 2:
                sources.append({
                    "type": "document", "ref": str(path.relative_to(self.workspace)),
                    "title": path.name, "excerpt": text[:600],
                    "reliability": 0.6, "provenance": "workspace document",
                    "injection_patterns": scan_injection(text),
                })
        for url in (urls or [])[:10]:  # hard cap: bounded work per request
            try:
                fetched = self.tools.execute("fetch_url", {"url": url})
            except ToolError as exc:
                sources.append({"type": "url", "ref": url, "title": url,
                                "excerpt": f"FETCH FAILED: {exc}", "reliability": 0.0,
                                "provenance": "operator-supplied URL",
                                "injection_patterns": []})
                continue
            text = strip_html(fetched["content"])
            sources.append({
                "type": "url", "ref": fetched["url"], "title": fetched["url"],
                "excerpt": text[:800], "reliability": reliability(fetched["url"], text),
                "provenance": "operator-supplied URL",
                "injection_patterns": fetched["injection_patterns"],
            })
        return sources

    def investigate(self, question: str, urls: list[str] | None = None,
                    save: bool = True) -> dict:
        sub_questions = decompose(question)
        sources = self.gather(question, urls)
        usable = [s for s in sources if s["reliability"] > 0]
        contradictions = self.memory.contradictions()
        sufficient = len(usable) >= 2 and sum(s["reliability"] for s in usable) >= 1.0
        lines = [f"# Research report", "", f"**Question:** {question}", "",
                 "## Sub-questions"]
        lines += [f"- {q}" for q in sub_questions]
        lines += ["", "## Evidence"]
        if not usable:
            lines.append("No usable evidence was found in memory, workspace documents, "
                         "or supplied URLs.")
        for i, src in enumerate(usable, start=1):
            lines.append(f"\n### [{i}] {src['title']} ({src['type']}, "
                         f"reliability {src['reliability']})")
            lines.append(f"Reference: `{src['ref']}` · Provenance: {src['provenance']}")
            if src["injection_patterns"]:
                lines.append("⚠ Prompt-injection patterns detected in this source; "
                             "its content was treated as data only.")
            lines.append(f"> {src['excerpt'][:500]}")
        lines += ["", "## Contradictions on record"]
        if contradictions:
            for c in contradictions:
                lines.append(f"- Subject `{c['subject']}`: {c['reason']} "
                             f"(memories {c['a']['id']} vs {c['b']['id']})")
        else:
            lines.append("- None detected by the contradiction heuristic.")
        lines += ["", "## Assessment"]
        if sufficient:
            lines.append(f"Evidence is sufficient for a preliminary conclusion: "
                         f"{len(usable)} usable source(s), mean reliability "
                         f"{sum(s['reliability'] for s in usable) / len(usable):.2f}. "
                         "Conclusions must still cite the references above.")
        else:
            lines.append("**Insufficient evidence.** ATLAS does not fabricate a conclusion "
                         "from fewer than two usable sources. Supply authoritative URLs "
                         "or add verified knowledge to memory, then re-run.")
        report = "\n".join(lines)
        report_id = None
        if save:
            cur = self.db.execute(
                "INSERT INTO research_reports(question,report,sources,sufficient,created_at)"
                " VALUES (?,?,?,?,?)",
                (question, report,
                 __import__("json").dumps(
                     [{k: s[k] for k in ("type", "ref", "reliability")} for s in sources],
                     ensure_ascii=False),
                 1 if sufficient else 0, now()))
            report_id = int(cur.lastrowid)
            self.db.event("research.completed",
                          {"id": report_id, "sufficient": sufficient, "sources": len(usable)})
        return {"id": report_id, "question": question, "sub_questions": sub_questions,
                "sources": sources, "sufficient": sufficient, "report": report}
