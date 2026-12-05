from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

MIN_SETTLE_SECONDS = 2
MAX_SETTLE_SECONDS = 120


@dataclass(frozen=True)
class WatchedFolder:
    """Pasta monitorada: novos arquivos sao organizados automaticamente."""

    path: Path
    mode: str = "by_extension"            # by_extension | by_category | by_rules
    rules_fallback: str = "by_extension"  # reserva do modo by_rules
    include_subfolders: bool = False
    backup: bool = False
    enabled: bool = True
    settle_seconds: int = 5               # tempo "quieto" antes de organizar
    id: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "path", Path(self.path))
        clamped = max(MIN_SETTLE_SECONDS, min(int(self.settle_seconds), MAX_SETTLE_SECONDS))
        object.__setattr__(self, "settle_seconds", clamped)
