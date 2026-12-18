from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QObject, Qt
from PySide6.QtWidgets import QMessageBox, QProgressDialog, QWidget

from file_organizer.application.undo import UndoRunUseCase
from file_organizer.domain.history import RunRecord, UndoResult
from .widgets import confirm
from .worker import UndoWorker


class UndoController(QObject):
    """Conduz o desfazer: confirmacao, progresso cancelavel e resumo final.
    Usado pela tela de historico e pelo relatorio da janela principal."""

    def __init__(self, use_case: UndoRunUseCase, parent_widget: QWidget):
        super().__init__(parent_widget)
        self._use_case = use_case
        self._parent = parent_widget
        self._worker: UndoWorker | None = None
        self._progress: QProgressDialog | None = None
        self._on_finished: Callable[[], None] | None = None

    def start(self, run: RunRecord, on_finished: Callable[[], None] | None = None) -> None:
        if self._worker is not None:
            if self._worker.isRunning():
                return
            self._worker.wait()
        confirmed = confirm(
            self._parent, "Desfazer execução",
            f"Restaurar {run.pending_undo} arquivo(s) para os locais originais?\n\n"
            f"Pasta: {run.source_folder}\n"
            f"Execução de {run.started_at:%d/%m/%Y %H:%M}\n\n"
            "Arquivos nunca são sobrescritos: se o local original estiver ocupado, "
            "o arquivo volta com outro nome.", yes="Desfazer", no="Cancelar", default_no=True)
        if not confirmed:
            return
        self._on_finished = on_finished
        progress = QProgressDialog("Restaurando arquivos...", "Cancelar", 0,
                                   max(run.pending_undo, 1), self._parent)
        progress.setWindowTitle("Desfazer")
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        progress.setValue(0)
        worker = UndoWorker(self._use_case, run.id)
        progress.canceled.connect(worker.cancel)
        worker.progress.connect(self._on_progress)
        worker.finished_ok.connect(self._on_done)
        worker.failed.connect(self._on_failed)
        self._worker, self._progress = worker, progress
        worker.start()
        progress.show()

    def _on_progress(self, current: int, total: int, name: str) -> None:
        if self._progress:
            self._progress.setMaximum(max(total, 1))
            self._progress.setValue(current)
            self._progress.setLabelText(f"Restaurando {name}...")

    def _close_progress(self) -> None:
        if self._progress:
            self._progress.close()
            self._progress = None

    def _on_failed(self, message: str) -> None:
        self._close_progress()
        QMessageBox.warning(self._parent, "Desfazer", message)
        self._notify()

    def _on_done(self, result: UndoResult) -> None:
        self._close_progress()
        lines = [f"Arquivos restaurados: {result.restored}"]
        if result.renamed:
            lines.append(f"  • {result.renamed} com outro nome (o local original estava ocupado)")
        if result.from_backup:
            lines.append(f"  • {result.from_backup} recuperado(s) do backup")
        if result.missing:
            lines.append(f"Não encontrados (sem backup): {result.missing}")
        if result.errors:
            lines.append(f"Erros: {result.errors} (você pode tentar desfazer de novo)")
            for item in [i for i in result.items if i.detail and i.outcome.value == "error"][:5]:
                lines.append(f"  - {item.operation.original_path.name}: {item.detail}")
        if result.removed_dirs:
            lines.append(f"Pastas vazias removidas: {result.removed_dirs}")
        if result.cancelled:
            lines.append("\nOperação cancelada: restam arquivos para desfazer depois.")
        box = QMessageBox.warning if (result.errors or result.cancelled) else QMessageBox.information
        box(self._parent, "Desfazer", "\n".join(lines))
        self._notify()

    def _notify(self) -> None:
        callback, self._on_finished = self._on_finished, None
        if callback:
            callback()
