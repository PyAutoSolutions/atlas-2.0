"""Tool Execution Engine: allowlisted tools inside a workspace jail.

Rules enforced here, not by convention:
- Only named, allowlisted tools exist. There is no arbitrary shell.
- Every filesystem path must resolve inside the workspace root.
- Destructive tools (write/delete) require explicit human approval per call.
- Network fetch is size- and time-bounded and its output is injection-scanned.
"""
from __future__ import annotations

import ipaddress
import os
import socket
import urllib.error
import urllib.request
from urllib.parse import urlparse
from pathlib import Path

from .config import Config
from .security import scan_injection

DESTRUCTIVE = {"write_file", "delete_file"}


class ToolError(RuntimeError):
    pass


class ApprovalRequired(ToolError):
    pass


class ToolEngine:
    def __init__(self, config: Config):
        self.config = config
        self.root = Path(config.workspace).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._tools = {
            "list_dir": self._list_dir,
            "read_file": self._read_file,
            "write_file": self._write_file,
            "delete_file": self._delete_file,
            "fetch_url": self._fetch_url,
        }

    def catalog(self) -> list[dict]:
        return [{"name": name, "destructive": name in DESTRUCTIVE,
                 "requires_approval": name in DESTRUCTIVE}
                for name in sorted(self._tools)]

    def execute(self, name: str, args: dict | None = None, approved: bool = False) -> dict:
        if name not in self._tools:
            raise ToolError(f"tool {name!r} is not allowlisted")
        if name in DESTRUCTIVE and not approved:
            raise ApprovalRequired(f"tool {name!r} is destructive and requires human approval")
        return self._tools[name](args or {})

    # -- jail --------------------------------------------------------------------
    def _resolve(self, rel: str) -> Path:
        if not rel or "\x00" in rel:
            raise ToolError("invalid path")
        candidate = (self.root / rel).resolve()
        if candidate != self.root and self.root not in candidate.parents:
            raise ToolError("path escapes the workspace jail")
        return candidate

    # -- tools ---------------------------------------------------------------------
    def _list_dir(self, args: dict) -> dict:
        path = self._resolve(args.get("path", "."))
        if not path.is_dir():
            raise ToolError("not a directory")
        entries = []
        for child in sorted(path.iterdir(), key=lambda p: (not p.is_dir(), p.name)):
            entries.append({"name": child.name, "dir": child.is_dir(),
                            "size": child.stat().st_size if child.is_file() else None})
        return {"path": str(path.relative_to(self.root)) if path != self.root else ".",
                "entries": entries}

    def _read_file(self, args: dict) -> dict:
        path = self._resolve(args.get("path", ""))
        if not path.is_file():
            raise ToolError("not a file")
        if path.stat().st_size > 1_000_000:
            raise ToolError("file too large to read (1 MB limit)")
        text = path.read_text(encoding="utf-8", errors="replace")
        return {"path": args.get("path"), "content": text,
                "injection_patterns": scan_injection(text)}

    def _write_file(self, args: dict) -> dict:
        path = self._resolve(args.get("path", ""))
        content = args.get("content", "")
        if not isinstance(content, str):
            raise ToolError("content must be a string")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return {"path": args.get("path"), "bytes_written": len(content.encode("utf-8"))}

    def _delete_file(self, args: dict) -> dict:
        path = self._resolve(args.get("path", ""))
        if not path.is_file():
            raise ToolError("not a file")
        path.unlink()
        return {"path": args.get("path"), "deleted": True}

    @staticmethod
    def _assert_public_url(url: str) -> None:
        """SSRF guard: block private/loopback/link-local/reserved targets.

        Residual risk: DNS rebinding between resolution and connect is not
        fully eliminated by stdlib urllib; documented in docs/SECURITY.md.
        Operators may set ATLAS_ALLOW_PRIVATE_FETCH=1 for local research.
        """
        if os.environ.get("ATLAS_ALLOW_PRIVATE_FETCH") == "1":
            return
        host = urlparse(url).hostname or ""
        try:
            infos = socket.getaddrinfo(host, None)
        except socket.gaierror as exc:
            raise ToolError(f"cannot resolve host {host!r}: {exc}") from exc
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                raise ToolError(f"fetch to non-public address blocked: {host} -> {ip}")

    def _fetch_url(self, args: dict) -> dict:
        url = str(args.get("url", ""))
        if not url.startswith(("https://", "http://")):
            raise ToolError("only http(s) URLs may be fetched")
        self._assert_public_url(url)

        class _GuardedRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                ToolEngine._assert_public_url(newurl)
                return super().redirect_request(req, fp, code, msg, headers, newurl)

        opener = urllib.request.build_opener(_GuardedRedirect)
        request = urllib.request.Request(url, headers={"User-Agent": "ATLAS/1.0 research"})
        try:
            with opener.open(request, timeout=self.config.tool_timeout) as resp:
                raw = resp.read(self.config.max_fetch_bytes + 1)
                status = resp.status
                final_url = resp.geturl()
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            raise ToolError(f"fetch failed: {exc}") from exc
        truncated = len(raw) > self.config.max_fetch_bytes
        text = raw[: self.config.max_fetch_bytes].decode("utf-8", errors="replace")
        return {"url": final_url, "status": status, "truncated": truncated,
                "content": text, "injection_patterns": scan_injection(text)}
