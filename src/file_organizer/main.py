"""Ponto de entrada do FileFlow."""
from __future__ import annotations

import logging
import sys

from file_organizer import __version__
from file_organizer.branding import APP_NAME, APP_USER_MODEL_ID, INSTANCE_MUTEX


def _arg_value(flag: str) -> str | None:
    if flag in sys.argv:
        index = sys.argv.index(flag)
        if index + 1 < len(sys.argv):
            return sys.argv[index + 1]
    return None


def main() -> int:
    if "--selftest" in sys.argv:  # valida o executavel empacotado; nao abre a interface
        from file_organizer.selftest import run_selftest
        return run_selftest(_arg_value("--selftest-out"))

    from PySide6.QtCore import QLockFile
    from PySide6.QtWidgets import QApplication, QMessageBox

    from file_organizer.bootstrap import build_context, make_main_window
    from file_organizer.infrastructure.logging_setup import app_data_dir, setup_logging
    from file_organizer.infrastructure.windows_integration import (
        acquire_installer_mutex, set_app_user_model_id,
    )
    from file_organizer.presentation.icons import load_app_icon
    from file_organizer.presentation.styles import FileFlowStyle
    from file_organizer.presentation.theme import get_theme_manager

    setup_logging()
    log = logging.getLogger("fileflow")
    sys.excepthook = lambda t, v, tb: log.critical("Erro nao tratado", exc_info=(t, v, tb))
    log.info("Iniciando %s %s", APP_NAME, __version__)
    start_minimized = "--minimized" in sys.argv

    set_app_user_model_id(APP_USER_MODEL_ID)
    app = QApplication(sys.argv)
    style = FileFlowStyle()                 # Fusion + tooltips em 0,5 s
    app.setStyle(style)
    app._fileflow_style = style             # mantem a referencia viva
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setWindowIcon(load_app_icon())
    app.setQuitOnLastWindowClosed(False)  # a janela pode ir para a bandeja; closeEvent decide

    # instancia unica: dois monitores na mesma pasta processariam os arquivos em duplicidade
    instance_lock = QLockFile(str(app_data_dir() / "app.lock"))
    if not instance_lock.tryLock(300):
        QMessageBox.information(None, APP_NAME,
                                f"O {APP_NAME} já está em execução.\n"
                                "Procure o ícone na bandeja do sistema.")
        return 0
    acquire_installer_mutex(INSTANCE_MUTEX)

    ctx = build_context()
    get_theme_manager().set_mode(ctx.settings_repo.load().theme)   # claro / escuro / automatico
    try:  # limpeza automatica de backups antigos
        removed = ctx.backup.purge_older_than(ctx.settings_repo.load().backup_retention_days)
        if removed:
            log.info("%d backup(s) antigo(s) removido(s)", removed)
    except Exception:
        log.exception("Falha ao limpar backups antigos")

    window = make_main_window(ctx)
    window.start_monitoring()
    if not (start_minimized and window.has_tray):
        window.show()
    code = app.exec()
    ctx.monitor.stop_all()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
