from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path


class OperationStatus(str, Enum):
    PLANNED = "planned"
    MOVED = "moved"
    SKIPPED = "skipped"
    ERROR = "error"


class RunStatus(str, Enum):
    RUNNING = "running"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


@dataclass(frozen=True)
class FileItem:
    path: Path
    size_bytes: int
    modified_at: float = 0.0  # epoch (st_mtime)

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def extension(self) -> str:
        """Extensao em maiusculas, sem ponto. Vazio se nao houver."""
        return self.path.suffix.lstrip(".").upper()


@dataclass(frozen=True)
class FileProbe:
    """Estado de um arquivo observado pelo monitoramento."""
    exists: bool
    size: int = 0
    in_use: bool = False   # aberto para escrita por outro programa


@dataclass
class MoveOperation:
    item: FileItem
    destination_folder: str
    status: OperationStatus = OperationStatus.PLANNED
    new_path: Path | None = None
    error_message: str | None = None
    backup_path: Path | None = None
    rule_name: str = ""   # o que decidiu o destino (nome da regra / modo)


@dataclass
class OrganizationPlan:
    source: Path
    operations: list[MoveOperation] = field(default_factory=list)
    ignored: list[FileItem] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.operations)
