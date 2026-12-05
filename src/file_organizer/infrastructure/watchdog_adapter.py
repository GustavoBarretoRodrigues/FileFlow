from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)


class WatchdogFolderWatcher:
    """Adaptador fino sobre o Watchdog: so informa 'este arquivo mudou'.
    A decisao de quando organizar fica no MonitoringService."""

    def __init__(self, path: Path, recursive: bool, callback: Callable[[Path], None]):
        self._path = path
        self._recursive = recursive
        self._callback = callback
        self._observer = None

    def start(self) -> None:
        from watchdog.events import FileSystemEventHandler  # import tardio
        from watchdog.observers import Observer

        callback = self._callback

        class Handler(FileSystemEventHandler):
            def _emit(self, raw) -> None:
                try:
                    callback(Path(os.fsdecode(raw)))
                except Exception:
                    log.exception("Erro ao tratar evento do Watchdog")

            def on_created(self, event) -> None:
                if not event.is_directory:
                    self._emit(event.src_path)

            def on_modified(self, event) -> None:
                if not event.is_directory:
                    self._emit(event.src_path)

            def on_moved(self, event) -> None:  # download concluido: x.crdownload -> x.pdf
                if not event.is_directory:
                    self._emit(event.dest_path)

        observer = Observer()
        observer.daemon = True
        observer.schedule(Handler(), str(self._path), recursive=self._recursive)
        observer.start()
        self._observer = observer

    def stop(self) -> None:
        observer, self._observer = self._observer, None
        if observer is not None:
            observer.stop()
            observer.join(timeout=5)


def create_watcher(path: Path, recursive: bool, callback: Callable[[Path], None]) -> WatchdogFolderWatcher:
    return WatchdogFolderWatcher(path, recursive, callback)
