from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from file_organizer.domain.entities import FileProbe
from file_organizer.domain.errors import MonitorConfigError
from file_organizer.domain.report import OrganizationReport
from file_organizer.domain.watched import WatchedFolder
from .ports import FileSystemPort, WatcherFactory
from .strategy_catalog import StrategyCatalog
from .use_cases import OrganizeFolderUseCase, OrganizeRequest, ScanOptions

log = logging.getLogger(__name__)

Clock = Callable[[], float]
Probe = Callable[[Path], FileProbe]


@dataclass
class _Pending:
    first_seen: float
    last_event: float
    size: int | None = None


class SettleTracker:
    """Espera um arquivo 'assentar' antes de organiza-lo.

    Um arquivo so fica pronto quando (1) nao houve eventos por `settle_seconds`,
    (2) ele nao esta aberto para escrita por outro programa e (3) o tamanho nao
    mudou entre as verificacoes. Qualquer novo evento reinicia a espera."""

    def __init__(self, settle_seconds: float, max_pending_seconds: float = 6 * 3600):
        self._settle = settle_seconds
        self._max_pending = max_pending_seconds
        self._pending: dict[Path, _Pending] = {}

    def __len__(self) -> int:
        return len(self._pending)

    def touch(self, path: Path, now: float) -> None:
        entry = self._pending.get(path)
        if entry is None:
            self._pending[path] = _Pending(first_seen=now, last_event=now)
        else:
            entry.last_event = now

    def pop_ready(self, now: float, probe: Probe) -> list[Path]:
        ready: list[Path] = []
        for path, entry in list(self._pending.items()):
            if now - entry.last_event < self._settle:
                continue
            if now - entry.first_seen > self._max_pending:
                log.warning("Desistindo de %s: nunca ficou estavel", path)
                del self._pending[path]
                continue
            state = probe(path)
            if not state.exists:
                del self._pending[path]
                continue
            if state.in_use or (entry.size is not None and state.size != entry.size):
                entry.size = state.size
                entry.last_event = now  # ainda sendo escrito: espera mais uma janela
                continue
            del self._pending[path]
            ready.append(path)
        return ready


@dataclass
class _Watch:
    folder: WatchedFolder
    watcher: object
    tracker: SettleTracker


class MonitoringService:
    """Observa pastas e organiza arquivos novos quando ficam estaveis.

    O adaptador de eventos (Watchdog) so informa 'este caminho mudou'; toda a
    decisao fica aqui e e testavel sem Watchdog (use process_pending())."""

    def __init__(self, fs: FileSystemPort, organize_uc: OrganizeFolderUseCase,
                 catalog: StrategyCatalog, watcher_factory: WatcherFactory,
                 clock: Clock = time.monotonic, poll_interval: float = 1.0):
        self._fs = fs
        self._organize = organize_uc
        self._catalog = catalog
        self._factory = watcher_factory
        self._clock = clock
        self._poll = poll_interval
        self._watches: dict[int, _Watch] = {}
        self._guard = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.on_organized: Callable[[WatchedFolder, OrganizationReport], None] | None = None
        self.on_error: Callable[[WatchedFolder, str], None] | None = None

    # ---------- controle ----------
    def active_ids(self) -> set[int]:
        with self._guard:
            return set(self._watches)

    def is_active(self, folder_id: int | None) -> bool:
        return folder_id is not None and folder_id in self.active_ids()

    def start_folder(self, folder: WatchedFolder) -> None:
        if folder.id is None:
            raise MonitorConfigError("Salve a pasta antes de monitorá-la.")
        self.stop_folder(folder.id)
        self._fs.validate_folder(folder.path)  # levanta erro se invalida/protegida
        tracker = SettleTracker(folder.settle_seconds)
        folder_id = folder.id
        watcher = self._factory(folder.path, folder.include_subfolders,
                                lambda path, fid=folder_id: self._on_event(fid, path))
        watcher.start()
        with self._guard:
            self._watches[folder_id] = _Watch(folder, watcher, tracker)
        self._ensure_thread()
        log.info("Monitorando %s", folder.path)

    def stop_folder(self, folder_id: int) -> None:
        with self._guard:
            watch = self._watches.pop(folder_id, None)
        if watch:
            try:
                watch.watcher.stop()
            except Exception:
                log.exception("Falha ao parar monitor de %s", watch.folder.path)
            log.info("Monitoramento encerrado: %s", watch.folder.path)

    def stop_all(self) -> None:
        for folder_id in list(self.active_ids()):
            self.stop_folder(folder_id)
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=5)

    def start_enabled(self, folders: list[WatchedFolder]) -> list[tuple[WatchedFolder, str]]:
        """Inicia as pastas habilitadas; devolve as que falharam (com o motivo)."""
        failures = []
        for folder in folders:
            if folder.enabled:
                try:
                    self.start_folder(folder)
                except Exception as exc:
                    log.error("Nao foi possivel monitorar %s: %s", folder.path, exc)
                    failures.append((folder, str(exc)))
        return failures

    # ---------- processamento ----------
    def _on_event(self, folder_id: int, path: Path) -> None:
        with self._guard:
            watch = self._watches.get(folder_id)
        if watch is not None:
            watch.tracker.touch(path, self._clock())

    def process_pending(self) -> int:
        """Organiza o que ja assentou. Devolve quantas pastas tiveram lote processado."""
        with self._guard:
            watches = list(self._watches.values())
        batches = 0
        now = self._clock()
        for watch in watches:
            ready = watch.tracker.pop_ready(now, self._fs.probe)
            if ready:
                batches += 1
                self._organize_batch(watch.folder, ready)
        return batches

    def _organize_batch(self, folder: WatchedFolder, files: list[Path]) -> None:
        try:
            request = OrganizeRequest(
                source=folder.path,
                strategy=self._catalog.get(folder.mode, folder.rules_fallback),
                scan=ScanOptions(include_subfolders=folder.include_subfolders),
                backup=folder.backup,
                only_files=frozenset(files),
                trigger="auto",
            )
            report = self._organize.execute(request)
        except Exception as exc:
            log.exception("Falha na organizacao automatica de %s", folder.path)
            if self.on_error:
                self.on_error(folder, str(exc))
            return
        if (report.moved or report.errors) and self.on_organized:
            self.on_organized(folder, report)

    def _ensure_thread(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="folder-monitor", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        stop = self._stop
        while not stop.wait(self._poll):
            try:
                self.process_pending()
            except Exception:
                log.exception("Erro no ciclo de monitoramento")
