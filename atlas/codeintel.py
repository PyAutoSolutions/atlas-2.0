"""Code Intelligence Engine: repository analysis with the stdlib `ast`.

Reports real measurements: files, lines, functions/classes, approximate
cyclomatic complexity (branch count), long functions, bare excepts, TODOs and
security-pattern findings. Test execution runs in a subprocess with a timeout
and a minimal environment, inside the analysed directory only.
"""
from __future__ import annotations

import ast
import copy
import threading
import os
import signal
import subprocess
import sys
from pathlib import Path

from .security import scan_code_security

_SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", ".tox"}


def iter_python_files(root: Path, limit: int = 2000) -> list[Path]:
    files: list[Path] = []
    root_resolved = root.resolve()
    for path in sorted(root.rglob("*.py")):
        if any(part in _SKIP_DIRS for part in path.parts):
            continue
        resolved = path.resolve()
        if root_resolved not in resolved.parents and resolved != root_resolved:
            continue  # symlink escaping the analysed tree: do not read
        files.append(path)
        if len(files) >= limit:
            break
    return files


_BRANCHES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.With,
             ast.AsyncWith, ast.BoolOp, ast.comprehension, ast.IfExp)
_NESTED = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)


def _complexity(node: ast.AST) -> int:
    """Branch count of this function only; nested scopes counted separately
    (fixes B7: nested-function complexity no longer inflates the outer)."""
    count = 1
    stack = list(ast.iter_child_nodes(node))
    while stack:
        child = stack.pop()
        if isinstance(child, _NESTED):
            continue
        if isinstance(child, _BRANCHES):
            count += 1
        stack.extend(ast.iter_child_nodes(child))
    return count


def analyze_file(path: Path, root: Path) -> dict:
    source = path.read_text(encoding="utf-8", errors="replace")
    rel = str(path.relative_to(root)) if path.is_relative_to(root) else str(path)
    info: dict = {"path": rel, "lines": len(source.splitlines()),
                  "functions": [], "classes": [], "issues": []}
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        info["issues"].append({"line": exc.lineno or 0, "issue": f"syntax error: {exc.msg}"})
        return info
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            length = (node.end_lineno or node.lineno) - node.lineno + 1
            entry = {"name": node.name, "line": node.lineno, "length": length,
                     "complexity": _complexity(node),
                     "has_docstring": ast.get_docstring(node) is not None}
            info["functions"].append(entry)
            if length > 80:
                info["issues"].append({"line": node.lineno,
                                       "issue": f"long function {node.name} ({length} lines)"})
            if entry["complexity"] > 15:
                info["issues"].append({"line": node.lineno,
                                       "issue": f"high complexity {node.name} ({entry['complexity']})"})
        elif isinstance(node, ast.ClassDef):
            info["classes"].append({"name": node.name, "line": node.lineno})
        elif isinstance(node, ast.ExceptHandler) and node.type is None:
            info["issues"].append({"line": node.lineno, "issue": "bare except clause"})
    for lineno, line in enumerate(source.splitlines(), start=1):
        if "TODO" in line or "FIXME" in line:
            info["issues"].append({"line": lineno, "issue": "TODO/FIXME marker",
                                   "snippet": line.strip()[:160]})
    for finding in scan_code_security(source):
        info["issues"].append(finding)
    return info


_ANALYSIS_CACHE: dict[str, tuple[tuple, dict]] = {}
_ANALYSIS_LOCK = threading.Lock()


def analyze_repo(root: Path | str) -> dict:
    """Analyse a repo, cached by (path, mtime_ns, size) signature of its
    Python files: unchanged trees are not re-parsed on every agent step."""
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError(f"not a directory: {root}")
    py_paths = iter_python_files(root)
    try:
        signature = tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size)
                          for p in py_paths)
    except OSError:
        signature = ()
    with _ANALYSIS_LOCK:
        cached = _ANALYSIS_CACHE.get(str(root))
        if cached and signature and cached[0] == signature:
            return copy.deepcopy(cached[1])
    files = [analyze_file(p, root) for p in py_paths]
    all_files = [p for p in root.rglob("*") if p.is_file()
                 and not any(part in _SKIP_DIRS for part in p.parts)]
    result = {
        "root": str(root),
        "total_files": len(all_files),
        "python_files": len(files),
        "total_lines": sum(f["lines"] for f in files),
        "functions": sum(len(f["functions"]) for f in files),
        "classes": sum(len(f["classes"]) for f in files),
        "issues": sum(len(f["issues"]) for f in files),
        "python_files_truncated": len(py_paths) >= 2000,
        "files": files,
    }
    if signature:
        with _ANALYSIS_LOCK:
            _ANALYSIS_CACHE[str(root)] = (signature, copy.deepcopy(result))
    return result


def run_tests(root: Path | str, timeout: float = 120.0,
              on_child_start=None, on_child_end=None) -> dict:
    """Run unittest discovery in an isolated subprocess.

    Isolation: separate process group (``start_new_session``), timeout with
    whole-group termination so no orphan test processes survive (A3),
    minimal environment, working directory confined to the target repo.
    It is NOT a security sandbox against malicious code — see
    docs/SECURITY.md.
    """
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError(f"not a directory: {root}")
    env = {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": str(root),
           "PYTHONDONTWRITEBYTECODE": "1", "HOME": str(root)}
    proc = subprocess.Popen(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
        cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, start_new_session=True)
    if on_child_start is not None:
        try:
            on_child_start(proc.pid, "unittest discover -s tests")
        except Exception:
            pass  # registry is best-effort; never break the test run
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
        return {"returncode": proc.returncode, "passed": proc.returncode == 0,
                "stdout_tail": stdout[-4000:], "stderr_tail": stderr[-4000:]}
    except subprocess.TimeoutExpired:
        _kill_group(proc)
        stdout, stderr = proc.communicate()
        return {"returncode": None, "passed": False, "timeout": True,
                "stdout_tail": (stdout or "")[-2000:],
                "stderr_tail": f"test run exceeded {timeout}s; process group killed"}
    finally:
        if on_child_end is not None:
            try:
                on_child_end(proc.pid)
            except Exception:
                pass


def _kill_group(proc: subprocess.Popen) -> None:
    """Terminate the whole process group, escalating to SIGKILL."""
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        proc.terminate()
    try:
        proc.wait(timeout=3)
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        proc.kill()
