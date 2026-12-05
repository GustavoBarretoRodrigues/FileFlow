from __future__ import annotations

import logging
import threading
from datetime import datetime
from pathlib import Path
from typing import Callable

from file_organizer.domain.errors import UndoError
from file_organizer.domain.history import OperationRecord, UndoItem, UndoOutcome, UndoResult
from .ports import FileSystemPort, RunRepositoryPort

log = logging.getLogger(__name__)


class UndoRunUseCase:
    """Desfaz uma execucao: devolve cada arquivo ao caminho original.

    - Processa em ordem inversa a da execucao.
    - Local original ocupado -> restaura com outro nome (nunca sobrescreve).
    - Arquivo movido sumiu -> tenta o backup; senao marca como nao encontrado.
    - Erros ficam pendentes e podem ser tentados de novo."""

    def __init__(self, fs: FileSystemPort, repo: RunRepositoryPort,
                 lock: "threading.Lock | None" = None):
        self._fs = fs
        self._repo = repo
        self._lock = lock

    def execute(self, run_id: int,
                on_progress: Callable[[int, int, str], None] | None = None,
                should_cancel: Callable[[], bool] | None = None) -> UndoResult:
        if self._lock is None:
            return self._execute(run_id, on_progress, should_cancel)
        with self._lock:
            return self._execute(run_id, on_progress, should_cancel)

    def _execute(self, run_id: int,
                 on_progress: Callable[[int, int, str], None] | None = None,
                 should_cancel: Callable[[], bool] | None = None) -> UndoResult:
        run = self._repo.get_run(run_id)
        if run is None:
            raise UndoError("Execução não encontrada no histórico.")
        if run.dry_run:
            raise UndoError("Simulações não movem arquivos; não há o que desfazer.")
        if run.undone_at is not None or run.pending_undo == 0:
            raise UndoError("Esta execução já foi desfeita.")

        pending = [o for o in self._repo.list_operations(run_id)
                   if o.status == "moved" and o.undo_status is None]
        pending.reverse()
        result = UndoResult(run_id=run_id)
        restored_parents: set[Path] = set()

        for index, op in enumerate(pending, start=1):
            if should_cancel and should_cancel():
                result.cancelled = True
                break
            item = self._undo_one(op)
            result.items.append(item)
            if item.outcome is not UndoOutcome.ERROR:
                self._repo.set_operation_undo(op.id, item.outcome.value)
                if op.new_path is not None and item.outcome is not UndoOutcome.MISSING:
                    restored_parents.add(op.new_path.parent)
            if on_progress:
                on_progress(index, len(pending), op.original_path.name)

        if restored_parents:
            try:
                removed = self._fs.remove_empty_dirs(restored_parents, run.source_folder)
                result.removed_dirs = len(removed)
            except Exception:
                log.exception("Falha ao remover pastas vazias apos desfazer")

        refreshed = self._repo.get_run(run_id)
        if refreshed is not None and refreshed.pending_undo == 0:
            self._repo.mark_run_undone(run_id, datetime.now())
            result.fully_undone = True
        log.info("Desfazer execucao %d: %d restaurados, %d ausentes, %d erros",
                 run_id, result.restored, result.missing, result.errors)
        return result

    def _undo_one(self, op: OperationRecord) -> UndoItem:
        try:
            if op.new_path is not None and self._fs.exists(op.new_path):
                _, renamed = self._fs.restore_file(op.new_path, op.original_path)
                return UndoItem(op, UndoOutcome.RESTORED_RENAMED if renamed else UndoOutcome.RESTORED)
            if op.backup_path is not None and self._fs.exists(op.backup_path):
                self._fs.restore_file(op.backup_path, op.original_path, copy=True)
                return UndoItem(op, UndoOutcome.RESTORED_FROM_BACKUP)
            return UndoItem(op, UndoOutcome.MISSING, "Arquivo não encontrado e sem backup.")
        except Exception as exc:
            log.error("Erro ao desfazer %s: %s", op.original_path, exc)
            return UndoItem(op, UndoOutcome.ERROR, f"{type(exc).__name__}: {exc}")
