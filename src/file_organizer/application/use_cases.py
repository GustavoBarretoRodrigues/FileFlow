from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable

from file_organizer.domain.entities import (
    MoveOperation, OperationStatus, OrganizationPlan, RunStatus,
)
from file_organizer.domain.errors import FileOrganizerError, ProtectedFolderError
from file_organizer.domain.report import OrganizationReport
from file_organizer.domain.strategies import OrganizationStrategy
from .ports import BackupPort, FileSystemPort, RunRepositoryPort

log = logging.getLogger(__name__)

ProgressCallback = Callable[[int, int, str], None]
CancelCheck = Callable[[], bool]


@dataclass(frozen=True)
class ScanOptions:
    include_subfolders: bool = False
    max_depth: int = 5  # niveis de subpasta abaixo da pasta escolhida


@dataclass(frozen=True)
class OrganizeRequest:
    source: Path
    dry_run: bool = False
    strategy: OrganizationStrategy | None = None  # None = estrategia padrao do caso de uso
    scan: ScanOptions = field(default_factory=ScanOptions)
    remove_empty_dirs: bool = False
    backup: bool = False   # copia cada arquivo para a pasta de backup antes de mover
    only_files: frozenset[Path] | None = None  # None = pasta toda; senao, so estes arquivos
    trigger: str = "manual"                     # 'auto' quando vem do monitoramento


class PreviewOrganizationUseCase:
    def __init__(self, fs: FileSystemPort, strategy: OrganizationStrategy):
        self._fs = fs
        self._strategy = strategy

    def execute(self, source: Path, strategy: OrganizationStrategy | None = None,
                scan: ScanOptions | None = None,
                only_files: Iterable[Path] | None = None) -> OrganizationPlan:
        strategy = strategy or self._strategy
        scan = scan or ScanOptions()
        self._fs.validate_folder(source)
        plan = OrganizationPlan(source=source)
        if only_files is None:
            items: Iterable = self._fs.list_files(source, scan.include_subfolders, scan.max_depth)
        else:
            items = self._selected_items(source, only_files, scan)
        for item in items:
            if self._fs.is_ignored(item):
                plan.ignored.append(item)
                continue
            destination = strategy.destination_for(item)
            if destination is None or item.path.is_relative_to(source / destination):
                plan.ignored.append(item)  # filtrado por regra ou ja no lugar certo
                continue
            plan.operations.append(MoveOperation(
                item=item, destination_folder=destination, rule_name=strategy.rule_name_for(item)))
        return plan


    def _selected_items(self, source: Path, paths: Iterable[Path], scan: ScanOptions):
        for path in paths:
            item = self._fs.stat_file(path, source)
            if item is None or not item.path.is_relative_to(source):
                continue
            depth = len(item.path.relative_to(source).parts) - 1  # 0 = direto na pasta
            if depth > (scan.max_depth if scan.include_subfolders else 0):
                continue
            yield item


class OrganizeFolderUseCase:
    def __init__(self, fs: FileSystemPort, strategy: OrganizationStrategy,
                 repository: RunRepositoryPort | None = None,
                 backup: BackupPort | None = None,
                 lock: "threading.Lock | None" = None):
        self._lock = lock  # serializa organizacoes manuais, automaticas e desfazer
        self._fs = fs
        self._strategy = strategy
        self._repo = repository
        self._backup = backup
        self._preview = PreviewOrganizationUseCase(fs, strategy)

    def execute(self, request: OrganizeRequest,
                on_progress: ProgressCallback | None = None,
                should_cancel: CancelCheck | None = None) -> OrganizationReport:
        if self._lock is None:
            return self._execute(request, on_progress, should_cancel)
        with self._lock:
            return self._execute(request, on_progress, should_cancel)

    def _execute(self, request: OrganizeRequest,
                 on_progress: ProgressCallback | None = None,
                 should_cancel: CancelCheck | None = None) -> OrganizationReport:
        strategy = request.strategy or self._strategy
        plan = self._preview.execute(request.source, strategy, request.scan, request.only_files)
        report = OrganizationReport(
            source=request.source, strategy=strategy.name,
            dry_run=request.dry_run, started_at=datetime.now(), trigger=request.trigger,
            operations=plan.operations, ignored_count=len(plan.ignored),
        )
        log.info("Iniciando organizacao de %s (%d arquivos, dry_run=%s, subpastas=%s)",
                 request.source, plan.total, request.dry_run, request.scan.include_subfolders)

        backup_dir = None
        if request.backup and not request.dry_run and plan.total > 0:
            if self._backup is None:
                raise FileOrganizerError("Backup solicitado, mas não está configurado.")
            self._backup.ensure_capacity(sum(o.item.size_bytes for o in plan.operations))
            backup_dir = self._backup.begin(report.started_at)
            report.backup_dir = backup_dir

        total = plan.total
        report.status = RunStatus.COMPLETED
        for index, op in enumerate(plan.operations, start=1):
            if should_cancel and should_cancel():
                report.status = RunStatus.CANCELLED
                log.warning("Operacao cancelada pelo usuario")
                break
            if not request.dry_run:
                self._move(op, request, backup_dir)
            if on_progress:
                on_progress(index, total, op.item.name)

        if request.remove_empty_dirs and not request.dry_run:
            self._cleanup_empty_dirs(request, report)

        report.finished_at = datetime.now()
        # execucoes automaticas vazias (ex.: evento do nosso proprio movimento) nao poluem o historico
        keep = bool(report.operations) or request.trigger != "auto"
        if self._repo is not None and keep:
            try:
                report.run_id = self._repo.save(report)
            except Exception:  # persistencia nao deve derrubar o resultado
                log.exception("Falha ao gravar execucao no banco")
        log.info("Concluido: %d movidos, %d erros", report.moved, report.errors)
        return report

    def _move(self, op: MoveOperation, request: OrganizeRequest, backup_dir: Path | None) -> None:
        dest_dir = request.source / op.destination_folder
        try:
            if Path(op.destination_folder).is_absolute():
                self._fs.validate_destination(dest_dir)  # destino escolhido pelo usuario: so bloqueia sistema/raiz
            elif not dest_dir.resolve().is_relative_to(request.source.resolve()):
                raise ProtectedFolderError("Destino fora da pasta escolhida.")
            if backup_dir is not None and self._backup is not None:
                # se o backup falhar, o arquivo NAO e movido
                op.backup_path = self._backup.backup_file(op.item.path, request.source, backup_dir)
            op.new_path = self._fs.move_safely(op.item.path, dest_dir)
            op.status = OperationStatus.MOVED
            log.info("Movido: %s -> %s", op.item.path, op.new_path)
        except Exception as exc:  # erro por arquivo nao interrompe o lote
            op.status = OperationStatus.ERROR
            op.error_message = f"{type(exc).__name__}: {exc}"
            log.error("Erro ao mover %s: %s", op.item.path, exc)

    def _cleanup_empty_dirs(self, request: OrganizeRequest, report: OrganizationReport) -> None:
        parents = {o.item.path.parent for o in report.operations
                   if o.status == OperationStatus.MOVED and o.item.path.parent != request.source}
        try:
            report.removed_dirs = self._fs.remove_empty_dirs(parents, request.source)
            for d in report.removed_dirs:
                log.info("Pasta vazia removida: %s", d)
        except Exception:
            log.exception("Falha ao remover pastas vazias")
