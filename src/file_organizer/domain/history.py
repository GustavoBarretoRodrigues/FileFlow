from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path


@dataclass(frozen=True)
class RunRecord:
    id: int
    source_folder: Path
    strategy: str
    dry_run: bool
    started_at: datetime
    finished_at: datetime | None
    total_files: int
    moved: int
    skipped: int
    errors: int
    status: str
    undone_at: datetime | None = None
    backup_dir: Path | None = None
    pending_undo: int = 0   # movimentos ainda nao desfeitos
    trigger: str = "manual"

    @property
    def can_undo(self) -> bool:
        return (not self.dry_run and self.moved > 0 and self.pending_undo > 0
                and self.undone_at is None)

    @property
    def situation(self) -> str:
        if self.dry_run:
            return "Simulação"
        if self.undone_at is not None:
            return "Desfeita"
        if self.moved > 0 and self.pending_undo < self.moved:
            return "Parcialmente desfeita"
        return {"completed": "Concluída", "cancelled": "Cancelada",
                "failed": "Falhou"}.get(self.status, self.status)


@dataclass(frozen=True)
class OperationRecord:
    id: int
    run_id: int
    original_path: Path
    new_path: Path | None
    backup_path: Path | None
    extension: str | None
    size_bytes: int | None
    status: str
    error_msg: str | None
    undo_status: str | None


class UndoOutcome(str, Enum):
    RESTORED = "restored"
    RESTORED_RENAMED = "restored_renamed"      # o local original estava ocupado
    RESTORED_FROM_BACKUP = "restored_backup"   # arquivo movido sumiu; veio do backup
    MISSING = "missing"                        # nao ha mais o que restaurar
    ERROR = "error"                            # pode ser tentado de novo


@dataclass
class UndoItem:
    operation: OperationRecord
    outcome: UndoOutcome
    detail: str | None = None


@dataclass
class UndoResult:
    run_id: int
    items: list[UndoItem] = field(default_factory=list)
    cancelled: bool = False
    removed_dirs: int = 0
    fully_undone: bool = False

    def _n(self, outcome: UndoOutcome) -> int:
        return sum(1 for i in self.items if i.outcome is outcome)

    @property
    def restored(self) -> int:
        return (self._n(UndoOutcome.RESTORED) + self._n(UndoOutcome.RESTORED_RENAMED)
                + self._n(UndoOutcome.RESTORED_FROM_BACKUP))

    @property
    def renamed(self) -> int:
        return self._n(UndoOutcome.RESTORED_RENAMED)

    @property
    def from_backup(self) -> int:
        return self._n(UndoOutcome.RESTORED_FROM_BACKUP)

    @property
    def missing(self) -> int:
        return self._n(UndoOutcome.MISSING)

    @property
    def errors(self) -> int:
        return self._n(UndoOutcome.ERROR)
