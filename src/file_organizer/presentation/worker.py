from __future__ import annotations

from PySide6.QtCore import QThread, Signal

from file_organizer.application.use_cases import OrganizeFolderUseCase, OrganizeRequest


class OrganizeWorker(QThread):
    progress = Signal(int, int, str)
    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(self, use_case: OrganizeFolderUseCase, request: OrganizeRequest):
        super().__init__()
        self._use_case = use_case
        self._request = request
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        try:
            report = self._use_case.execute(
                self._request,
                on_progress=lambda i, t, n: self.progress.emit(i, t, n),
                should_cancel=lambda: self._cancel,
            )
            self.finished_ok.emit(report)
        except Exception as exc:
            self.failed.emit(str(exc))


class UndoWorker(QThread):
    progress = Signal(int, int, str)
    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(self, use_case, run_id: int):
        super().__init__()
        self._use_case = use_case
        self._run_id = run_id
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        try:
            result = self._use_case.execute(
                self._run_id,
                on_progress=lambda i, t, n: self.progress.emit(i, t, n),
                should_cancel=lambda: self._cancel,
            )
            self.finished_ok.emit(result)
        except Exception as exc:
            self.failed.emit(str(exc))
