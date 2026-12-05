from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .entities import MoveOperation, OperationStatus, RunStatus


@dataclass
class OrganizationReport:
    source: Path
    strategy: str
    dry_run: bool
    started_at: datetime
    finished_at: datetime | None = None
    status: RunStatus = RunStatus.RUNNING
    operations: list[MoveOperation] = field(default_factory=list)
    ignored_count: int = 0
    removed_dirs: list[Path] = field(default_factory=list)
    backup_dir: Path | None = None
    run_id: int | None = None
    trigger: str = "manual"   # 'manual' ou 'auto' (monitoramento)

    def _count(self, status: OperationStatus) -> int:
        return sum(1 for o in self.operations if o.status == status)

    @property
    def total(self) -> int:
        return len(self.operations) + self.ignored_count

    @property
    def moved(self) -> int:
        return self._count(OperationStatus.MOVED)

    @property
    def errors(self) -> int:
        return self._count(OperationStatus.ERROR)

    @property
    def skipped(self) -> int:
        return self._count(OperationStatus.SKIPPED) + self.ignored_count

    @property
    def duration_seconds(self) -> float:
        if not self.finished_at:
            return 0.0
        return (self.finished_at - self.started_at).total_seconds()

    @property
    def by_folder(self) -> dict[str, int]:
        ok = (OperationStatus.MOVED, OperationStatus.PLANNED)
        return dict(Counter(o.destination_folder for o in self.operations if o.status in ok))

    @property
    def error_details(self) -> list[MoveOperation]:
        return [o for o in self.operations if o.status == OperationStatus.ERROR]
