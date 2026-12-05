"""Composition root: monta as dependencias e inicia a GUI."""
from __future__ import annotations

import logging
import sys
import threading

from PySide6.QtCore import QLockFile
from PySide6.QtWidgets import QApplication, QMessageBox

from file_organizer.application.history_service import HistoryService
from file_organizer.application.monitoring import MonitoringService
from file_organizer.application.strategy_catalog import StrategyCatalog
from file_organizer.application.undo import UndoRunUseCase
from file_organizer.application.use_cases import (
    OrganizeFolderUseCase, PreviewOrganizationUseCase,
)
from file_organizer.domain.strategies import ByExtensionStrategy
from file_organizer.infrastructure.backup import LocalBackupService
from file_organizer.infrastructure.category_config import JsonCategoryConfig
from file_organizer.infrastructure.database import (
    Database, SqliteRuleRepository, SqliteRunRepository, SqliteSettingsRepository,
    SqliteWatchedFolderRepository,
)
from file_organizer.infrastructure.filesystem import LocalFileSystem
from file_organizer.infrastructure.logging_setup import app_data_dir, setup_logging
from file_organizer.infrastructure.startup import WindowsStartup
from file_organizer.infrastructure.watchdog_adapter import create_watcher
from file_organizer.presentation.main_window import MainWindow


def main() -> int:
    setup_logging()
    log = logging.getLogger("file_organizer")
    sys.excepthook = lambda t, v, tb: log.critical("Erro nao tratado", exc_info=(t, v, tb))
    start_minimized = "--minimized" in sys.argv

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)  # a janela pode ir para a bandeja; closeEvent decide

    # instancia unica: dois monitores na mesma pasta processariam os arquivos em duplicidade
    instance_lock = QLockFile(str(app_data_dir() / "app.lock"))
    if not instance_lock.tryLock(300):
        QMessageBox.information(None, "File Organizer",
                                "O File Organizer já está em execução.\n"
                                "Procure o ícone na bandeja do sistema.")
        return 0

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

    operation_lock = threading.Lock()  # organizar (manual/automatico) e desfazer nunca em paralelo
    organize_uc = OrganizeFolderUseCase(fs, strategy, repo, backup, operation_lock)
    undo_uc = UndoRunUseCase(fs, repo, operation_lock)
    monitor = MonitoringService(fs, organize_uc, catalog, create_watcher)
    watched_repo = SqliteWatchedFolderRepository(db)

    window = MainWindow(
        catalog,
        PreviewOrganizationUseCase(fs, strategy),
        organize_uc,
        HistoryService(repo),
        undo_uc,
        settings_repo,
        default_backup_dir,
        monitor,
        watched_repo,
        WindowsStartup(),
    )
    window.start_monitoring()
    if not (start_minimized and window.has_tray):
        window.show()
    code = app.exec()
    monitor.stop_all()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
