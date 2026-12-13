"""Configuration for ATLAS, loaded from environment variables.

Secrets are read from the environment only and are never persisted or returned
by the API. See docs/SECURITY.md.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Config:
    """Runtime configuration with safe local defaults."""

    root: Path = field(default_factory=lambda: Path(__file__).resolve().parent.parent)
    db_path: Path | None = None
    workspace: Path | None = None
    host: str = "127.0.0.1"
    port: int = 8765
    # "key:role,key2:role2" — roles: viewer < operator < admin
    api_keys_raw: str = ""
    llm_provider: str = ""          # e.g. "openai-compatible"; empty = deterministic mode
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    tool_timeout: float = 30.0
    max_fetch_bytes: int = 512_000
    # Tunable (non-protected) parameters the evaluation subsystem may optimise.
    retrieval_fts_weight: float = 0.55
    retrieval_limit: int = 5
    default_strategy: str = "sequential"

    def __post_init__(self) -> None:
        self.root = Path(self.root)
        if self.db_path is None:
            self.db_path = self.root / "atlas.db"
        if self.workspace is None:
            self.workspace = self.root / "workspace"
        self.db_path = Path(self.db_path)
        self.workspace = Path(self.workspace)

    # Set by serve() when it generates a one-time admin key (A5).
    generated_admin_key: str = ""

    @property
    def api_keys(self) -> dict[str, str]:
        """Parse configured API keys.

        ATLAS 2.0: there is NO default/dev key. When ATLAS_API_KEYS is unset
        the server generates a random admin key at startup and shows it
        exactly once (see server.serve); until then no key authenticates.
        """
        keys: dict[str, str] = {}
        for part in self.api_keys_raw.split(","):
            part = part.strip()
            if not part:
                continue
            if ":" in part:
                key, role = part.rsplit(":", 1)
                role = role.strip().lower()
                if role not in ("viewer", "operator", "admin"):
                    raise ValueError(f"unknown role in ATLAS_API_KEYS: {role!r}")
                keys[key.strip()] = role
            else:
                keys[part] = "viewer"
        if self.generated_admin_key:
            keys[self.generated_admin_key] = "admin"
        return keys

    @property
    def using_default_key(self) -> bool:
        """Legacy name kept for API compatibility; always False in 2.0
        (there is no default key any more)."""
        return False

    @property
    def keys_configured(self) -> bool:
        return bool(self.api_keys_raw.strip() or self.generated_admin_key)

    @classmethod
    def from_env(cls) -> "Config":
        root = Path(os.environ.get("ATLAS_ROOT", Path(__file__).resolve().parent.parent))
        return cls(
            root=root,
            db_path=Path(os.environ["ATLAS_DB"]) if os.environ.get("ATLAS_DB") else None,
            workspace=Path(os.environ["ATLAS_WORKSPACE"]) if os.environ.get("ATLAS_WORKSPACE") else None,
            host=os.environ.get("ATLAS_HOST", "127.0.0.1"),
            port=int(os.environ.get("ATLAS_PORT", "8765")),
            api_keys_raw=os.environ.get("ATLAS_API_KEYS", ""),
            llm_provider=os.environ.get("ATLAS_LLM_PROVIDER", ""),
            llm_base_url=os.environ.get("ATLAS_LLM_BASE_URL", ""),
            llm_api_key=os.environ.get("ATLAS_LLM_API_KEY", ""),
            llm_model=os.environ.get("ATLAS_LLM_MODEL", ""),
            tool_timeout=float(os.environ.get("ATLAS_TOOL_TIMEOUT", "30")),
        )
