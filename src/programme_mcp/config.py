"""Settings, read from environment variables."""
from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from schedule_copilot.db import DEFAULT_DB
from schedule_copilot.retriever import DEFAULT_DOCS


@dataclass(frozen=True)
class Settings:
    """Where the data is. The defaults point at the sample data in schedule-copilot."""

    db_path: Path = DEFAULT_DB
    docs_dir: Path = DEFAULT_DOCS

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env
        return cls(
            db_path=Path(env.get("PROGRAMME_DB") or DEFAULT_DB),
            docs_dir=Path(env.get("PROGRAMME_DOCS") or DEFAULT_DOCS),
        )
