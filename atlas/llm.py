"""Optional LLM provider adapter.

ATLAS never simulates intelligence. Without user-supplied credentials it runs
in a declared deterministic mode: agents do real computational work (search,
AST analysis, test execution, statistics, scans) and say so. When the operator
configures an OpenAI-compatible provider via environment variables, agents may
additionally call the real model through this single, auditable interface.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from .config import Config


class LLMUnavailable(RuntimeError):
    pass


class LLMProvider:
    def __init__(self, config: Config):
        self.config = config

    @property
    def configured(self) -> bool:
        c = self.config
        return bool(c.llm_provider and c.llm_base_url and c.llm_api_key and c.llm_model)

    def status(self) -> dict:
        """Public status — never includes the API key."""
        return {
            "configured": self.configured,
            "mode": "llm" if self.configured else "deterministic",
            "provider": self.config.llm_provider or None,
            "model": self.config.llm_model or None,
            "note": ("Real model calls enabled via operator credentials."
                     if self.configured else
                     "No LLM credentials configured: agents run deterministic "
                     "computation only and label their output as such."),
        }

    def complete(self, system: str, user: str, timeout: float = 60.0) -> str:
        if not self.configured:
            raise LLMUnavailable("LLM provider not configured (see docs/INSTALL.md)")
        base = self.config.llm_base_url.rstrip("/")
        if not (base.startswith("https://") or base.startswith(
                ("http://127.0.0.1", "http://localhost"))):
            raise LLMUnavailable("LLM base URL must be https (or loopback http); "
                                 "refusing to send the API key in clear text")
        url = base + "/chat/completions"
        payload = json.dumps({
            "model": self.config.llm_model,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
            "temperature": 0.2,
        }).encode("utf-8")
        request = urllib.request.Request(
            url, data=payload, method="POST",
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {self.config.llm_api_key}"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                data = json.loads(response.read(1_000_001).decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            raise LLMUnavailable(f"LLM request failed: {exc}") from exc
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMUnavailable(f"unexpected LLM response shape: {exc}") from exc
