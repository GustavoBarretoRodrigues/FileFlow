"""Monta as dependencias (composition root) para o app e para o autoteste."""
from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path

from file_organizer.application.history_service import HistoryService
from file_organizer.application.monitoring import MonitoringService
from file_organizer.application.strategy_catalog import StrategyCatalog
from file_organizer.application.undo import UndoRunUseCase
from file_organizer.application.use_cases import OrganizeFolderUseCase, PreviewOrganizationUseCase
from file_organizer.domain.strategies import ByExtensionStrategy
from file_organizer.infrastructure.backup import LocalBackupService
from file_organizer.infrastructure.category_config import JsonCategoryConfig
from file_organizer.infrastructure.database import (
    Database, SqliteRuleRepository, SqliteRunRepository, SqliteSettingsRepository,
    SqliteWatchedFolderRepository,
)
from file_organizer.infrastructure.filesystem import LocalFileSystem
from file_organizer.infrastructure.logging_setup import app_data_dir
from file_organizer.infrastructure.startup import WindowsStartup
from file_organizer.infrastructure.watchdog_adapter import create_watcher


@dataclass
class AppContext:
    catalog: StrategyCatalog
    preview_uc: PreviewOrganizationUseCase
    organize_uc: OrganizeFolderUseCase
    history: HistoryService
    undo_uc: UndoRunUseCase
    settings_repo: SqliteSettingsRepository
    default_backup_dir: Path
    monitor: MonitoringService
    watched_repo: SqliteWatchedFolderRepository
    startup: WindowsStartup
    backup: LocalBackupService


def build_context() -> AppContext:
    data_dir = app_data_dir()
    fs = LocalFileSystem()
    strategy = ByExtensionStrategy()
    db = Database(data_dir / "data.db")
    repo = SqliteRunRepository(db)
    settings_repo = SqliteSettingsRepository(db)
    default_backup_dir = data_dir / "backups"
    backup = LocalBackupService(settings_repo.load, default_backup_dir)
    catalog = StrategyCatalog(JsonCategoryConfig(data_dir / "categories.json"), SqliteRuleRepository(db))
    operation_lock = threading.Lock()  # organizar (manual/automatico) e desfazer nunca em paralelo
    organize_uc = OrganizeFolderUseCase(fs, strategy, repo, backup, operation_lock)
    return AppContext(
        catalog=catalog,
        preview_uc=PreviewOrganizationUseCase(fs, strategy),
        organize_uc=organize_uc,
        history=HistoryService(repo),
        undo_uc=UndoRunUseCase(fs, repo, operation_lock),
        settings_repo=settings_repo,
        default_backup_dir=default_backup_dir,
        monitor=MonitoringService(fs, organize_uc, catalog, create_watcher),
        watched_repo=SqliteWatchedFolderRepository(db),
        startup=WindowsStartup(),
        backup=backup,
    )


def make_main_window(ctx: AppContext):
    from file_organizer.presentation.main_window import MainWindow  # importa Qt so aqui
    return MainWindow(ctx.catalog, ctx.preview_uc, ctx.organize_uc, ctx.history, ctx.undo_uc,
                      ctx.settings_repo, ctx.default_backup_dir, ctx.monitor,
                      ctx.watched_repo, ctx.startup)
