"""Settings, read from environment variables. See .env.example for a description of each one."""
from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from schedule_copilot.db import DEFAULT_DB
from schedule_copilot.retriever import DEFAULT_DOCS

from programme_mcp.auth import ConfigError, Role, parse_role, parse_tokens

_ROOT = Path(__file__).resolve().parents[2]
# In a source checkout, the log goes to the project folder. Otherwise it goes to the current folder.
PROJECT_DIR = _ROOT if (_ROOT / "pyproject.toml").exists() else Path.cwd()
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


@dataclass(frozen=True)
class Settings:
    """Server settings. Tokens are left out of `repr`, so they cannot reach a log by accident."""

    db_path: Path = DEFAULT_DB
    docs_dir: Path = DEFAULT_DOCS
    audit_path: Path = PROJECT_DIR / "logs" / "audit.jsonl"
    tokens: Mapping[str, Role] = field(default_factory=dict, repr=False)
    stdio_role: Role = Role.PLANNER
    allowed_hosts: tuple[str, ...] = ()
    calls_per_minute: int = 60
    log_level: str = "INFO"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env
        level = (env.get("LOG_LEVEL") or cls.log_level).upper()
        if level not in LOG_LEVELS:
            raise ConfigError(f"LOG_LEVEL must be one of: {', '.join(LOG_LEVELS)}.")
        limit = env.get("MCP_CALLS_PER_MINUTE") or str(cls.calls_per_minute)
        if not limit.isdecimal() or int(limit) < 1:
            raise ConfigError("MCP_CALLS_PER_MINUTE must be a whole number, 1 or more.")
        hosts = tuple(h.strip() for h in (env.get("MCP_ALLOWED_HOSTS") or "").split(",") if h.strip())
        if any("/" in host for host in hosts):
            raise ConfigError("MCP_ALLOWED_HOSTS takes host names only, for example my-server.example.com.")
        return cls(
            db_path=Path(env.get("PROGRAMME_DB") or DEFAULT_DB),
            docs_dir=Path(env.get("PROGRAMME_DOCS") or DEFAULT_DOCS),
            audit_path=Path(env.get("AUDIT_LOG") or cls.audit_path),
            tokens=parse_tokens(env.get("MCP_TOKEN") or "", env.get("MCP_ROLE_TOKENS") or ""),
            stdio_role=parse_role(env.get("MCP_STDIO_ROLE") or Role.PLANNER),
            allowed_hosts=hosts,
            calls_per_minute=int(limit),
            log_level=level,
        )
