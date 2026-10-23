"""Composition root: monta as dependencias e inicia a GUI."""
from __future__ import annotations

import logging
import sys

from PySide6.QtWidgets import QApplication

from file_organizer.application.use_cases import (
    OrganizeFolderUseCase, PreviewOrganizationUseCase,
)
from file_organizer.application.history_service import HistoryService
from file_organizer.application.strategy_catalog import StrategyCatalog
from file_organizer.application.undo import UndoRunUseCase
from file_organizer.domain.strategies import ByExtensionStrategy
from file_organizer.infrastructure.backup import LocalBackupService
from file_organizer.infrastructure.category_config import JsonCategoryConfig
from file_organizer.infrastructure.database import (
    Database, SqliteRuleRepository, SqliteRunRepository, SqliteSettingsRepository,
)
from file_organizer.infrastructure.filesystem import LocalFileSystem
from file_organizer.infrastructure.logging_setup import app_data_dir, setup_logging
from file_organizer.presentation.main_window import MainWindow


def main() -> int:
    setup_logging()
    log = logging.getLogger("file_organizer")
    sys.excepthook = lambda t, v, tb: log.critical("Erro nao tratado", exc_info=(t, v, tb))

    fs = LocalFileSystem()
    strategy = ByExtensionStrategy()
    db = Database(app_data_dir() / "data.db")
    repo = SqliteRunRepository(db)
    settings_repo = SqliteSettingsRepository(db)
    default_backup_dir = app_data_dir() / "backups"
    backup = LocalBackupService(settings_repo.load, default_backup_dir)
    try:  # limpeza automatica de backups antigos
        removed = backup.purge_older_than(settings_repo.load().backup_retention_days)
        if removed:
            log.info("%d backup(s) antigo(s) removido(s)", removed)
    except Exception:
        log.exception("Falha ao limpar backups antigos")

    catalog = StrategyCatalog(
        JsonCategoryConfig(app_data_dir() / "categories.json"), SqliteRuleRepository(db))

    app = QApplication(sys.argv)
    window = MainWindow(
        catalog,
        PreviewOrganizationUseCase(fs, strategy),
        OrganizeFolderUseCase(fs, strategy, repo, backup),
        HistoryService(repo),
        UndoRunUseCase(fs, repo),
        settings_repo,
        default_backup_dir,
    )
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
