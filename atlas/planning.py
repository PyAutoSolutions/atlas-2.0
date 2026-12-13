"""Planning Engine: task decomposition as a DAG.

A plan is a list of steps, each assigned to an agent, with explicit
dependencies. Cycles are rejected at plan time, execution order is a
topological sort, and every step has a bounded retry budget — together these
prevent infinite agent loops.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Step:
    agent: str
    action: str
    depends_on: list[int] = field(default_factory=list)  # indices into the plan
    max_attempts: int = 2


class PlanError(ValueError):
    pass


def validate_plan(steps: list[Step]) -> None:
    n = len(steps)
    for i, step in enumerate(steps):
        for dep in step.depends_on:
            if dep < 0 or dep >= n:
                raise PlanError(f"step {i} depends on missing step {dep}")
            if dep == i:
                raise PlanError(f"step {i} depends on itself")
    order = topological_order(steps)  # raises on cycle
    if len(order) != n:
        raise PlanError("plan contains a dependency cycle")


def topological_order(steps: list[Step]) -> list[int]:
    """Kahn's algorithm; raises PlanError if the graph has a cycle."""
    indegree = [0] * len(steps)
    children: dict[int, list[int]] = {i: [] for i in range(len(steps))}
    for i, step in enumerate(steps):
        for dep in step.depends_on:
            children[dep].append(i)
            indegree[i] += 1
    ready = sorted(i for i, d in enumerate(indegree) if d == 0)
    order: list[int] = []
    while ready:
        node = ready.pop(0)
        order.append(node)
        for child in sorted(children[node]):
            indegree[child] -= 1
            if indegree[child] == 0:
                ready.append(child)
        ready.sort()
    if len(order) != len(steps):
        raise PlanError("plan contains a dependency cycle")
    return order


def _focus_terms(goal: str, limit: int = 6) -> list[str]:
    """Content terms extracted from the goal; plans are goal-derived."""
    stop = {"the", "a", "an", "and", "or", "of", "to", "in", "for", "with",
            "what", "how", "does", "about", "summarise", "summarize",
            "audit", "analyse", "analyze", "el", "la", "los", "las", "de",
            "en", "y", "o", "que", "una", "un", "para", "con"}
    terms = []
    for raw in goal.replace("?", " ").replace(",", " ").split():
        term = raw.strip(".:;()[]").lower()
        if len(term) > 3 and term not in stop and term not in terms:
            terms.append(term)
    return terms[:limit]


def plan_for(goal: str, kind: str) -> list[Step]:
    """Goal-derived decomposition: step actions name the actual focus terms
    and constraints extracted from this goal, so different goals produce
    materially different plans (M3). Routing logic, not simulated reasoning.
    """
    kind = (kind or "general").lower()
    focus = ", ".join(_focus_terms(goal)) or "the stated goal"
    goal_excerpt = goal.strip()[:120]
    if kind == "research":
        return [
            Step("project_manager", f"Decompose research goal [{goal_excerpt}] focus: {focus}"),
            Step("research", f"Gather and contrast sources about {focus}", depends_on=[0]),
            Step("data_analyst", f"Quantify evidence on {focus} and source reliability", depends_on=[1]),
            Step("documentation", "Write the structured report with references", depends_on=[1, 2]),
            Step("quality_assurance", "Verify report completeness and citations", depends_on=[3]),
        ]
    if kind == "code":
        return [
            Step("software_architect", f"Analyse repository structure for [{goal_excerpt}] focus: {focus}"),
            Step("code_reviewer", "Review code quality with AST analysis", depends_on=[0]),
            Step("security_auditor", "Audit code for security patterns", depends_on=[0]),
            Step("programmer", f"Generate verified diffs for findings about {focus}", depends_on=[1, 2]),
            Step("testing", "Execute the test suite in isolation", depends_on=[3]),
            Step("documentation", "Document findings and proposed changes", depends_on=[4]),
            Step("quality_assurance", "Verify acceptance criteria", depends_on=[5]),
        ]
    if kind == "audit":
        return [
            Step("security_auditor", f"Scan workspace for security issues relevant to {focus}"),
            Step("code_reviewer", "Review code quality", depends_on=[0]),
            Step("quality_assurance", "Summarise risks and verify coverage", depends_on=[0, 1]),
        ]
    return [
        Step("project_manager", f"Decompose goal [{goal_excerpt}] focus: {focus}"),
        Step("research", f"Gather knowledge about {focus} from memory and sources", depends_on=[0]),
        Step("data_analyst", f"Analyse available data about {focus}", depends_on=[1]),
        Step("documentation", "Produce a structured summary", depends_on=[1, 2]),
        Step("quality_assurance", "Verify the result against acceptance criteria", depends_on=[3]),
    ]
