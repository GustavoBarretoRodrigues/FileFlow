"""Autoteste do executavel: `FileFlow.exe --selftest --selftest-out resultado.txt`.

Exercita o que mais costuma quebrar em um app empacotado: recursos (icone), banco,
organizar/desfazer, Watchdog real e o Qt (plugin de plataforma, icone, janela).
Usa uma pasta de dados temporaria; nao toca nos dados do usuario."""
from __future__ import annotations

import os
import shutil
import tempfile
import threading
import time
import traceback
from dataclasses import dataclass
from pathlib import Path


@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str = ""


def _run(name: str, fn) -> CheckResult:
    try:
        return CheckResult(name, True, str(fn() or ""))
    except Exception as exc:
        return CheckResult(name, False, f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=3)}")


def check_version() -> str:
    from file_organizer import __version__
    from file_organizer.branding import APP_NAME
    return f"{APP_NAME} {__version__}"


def check_resources() -> str:
    from file_organizer.resources import resource_path
    for rel in ("assets/fileflow.ico", "assets/fileflow.png", "assets/ui/check.png",
                "assets/ui/chevron_down_light.png", "assets/ui/chevron_down_dark.png",
                "assets/ui/chevron_up_light.png", "assets/ui/chevron_up_dark.png"):
        path = resource_path(rel)
        if not path.is_file() or path.stat().st_size == 0:
            raise FileNotFoundError(f"recurso ausente no pacote: {rel} ({path})")
    return "icone e imagens encontrados"


def check_database(work: Path) -> str:
    import sqlite3
    from file_organizer.infrastructure.database import SCHEMA_VERSION, Database
    db_path = work / "selftest.db"
    Database(db_path)
    version = sqlite3.connect(db_path).execute("PRAGMA user_version").fetchone()[0]
    if version != SCHEMA_VERSION:
        raise AssertionError(f"versao do esquema {version} != {SCHEMA_VERSION}")
    return f"esquema v{version}"


def check_organize_and_undo(work: Path) -> str:
    from file_organizer.application.undo import UndoRunUseCase
    from file_organizer.application.use_cases import OrganizeFolderUseCase, OrganizeRequest
    from file_organizer.domain.strategies import ByExtensionStrategy
    from file_organizer.infrastructure.database import Database, SqliteRunRepository
    from file_organizer.infrastructure.filesystem import LocalFileSystem

    sample = work / "amostra"
    sample.mkdir()
    (sample / "a.pdf").write_text("A")
    (sample / "b.jpg").write_text("B")
    fs, repo = LocalFileSystem(), SqliteRunRepository(Database(work / "run.db"))
    report = OrganizeFolderUseCase(fs, ByExtensionStrategy(), repo).execute(OrganizeRequest(sample))
    if not ((sample / "PDF" / "a.pdf").exists() and (sample / "JPG" / "b.jpg").exists()):
        raise AssertionError("arquivos nao foram organizados")
    result = UndoRunUseCase(fs, repo).execute(report.run_id)
    if not ((sample / "a.pdf").read_text() == "A" and result.fully_undone):
        raise AssertionError("desfazer nao restaurou os arquivos")
    return "organizou e desfez 2 arquivos"


def check_watchdog(work: Path) -> str:
    from file_organizer.infrastructure.watchdog_adapter import create_watcher
    watched = work / "monitorada"
    watched.mkdir()
    got = threading.Event()
    watcher = create_watcher(watched, False, lambda path: got.set())
    watcher.start()
    try:
        time.sleep(0.5)
        (watched / "novo.txt").write_text("x")
        if not got.wait(8):
            raise TimeoutError("nenhum evento recebido em 8 s (Watchdog nao funciona no pacote?)")
    finally:
        watcher.stop()
    return "evento de arquivo recebido"


def core_checks(work: Path, include_watchdog: bool = True) -> list[CheckResult]:
    checks = [("versao", check_version), ("recursos", check_resources),
              ("banco de dados", lambda: check_database(work)),
              ("organizar e desfazer", lambda: check_organize_and_undo(work))]
    if include_watchdog:
        checks.append(("watchdog (monitoramento)", lambda: check_watchdog(work)))
    return [_run(name, fn) for name, fn in checks]


def check_qt(work: Path) -> str:
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication
    from file_organizer.bootstrap import build_context, make_main_window
    from file_organizer.presentation.icons import load_app_icon
    from file_organizer.presentation.styles import FileFlowStyle
    from file_organizer.presentation.theme import get_theme_manager

    app = QApplication.instance() or QApplication([])  # falha aqui = plugin de plataforma ausente
    style = FileFlowStyle()
    app.setStyle(style)
    app._fileflow_style = style
    icon = load_app_icon()
    if icon.isNull() or not icon.availableSizes():
        raise AssertionError("icone do app nao carregou (plugin de imagem ausente?)")
    app.setWindowIcon(icon)
    manager = get_theme_manager()
    for mode in ("dark", "light", "auto"):
        manager.set_mode(mode)  # aplica paleta + QSS dos dois temas
    ctx = build_context()
    window = make_main_window(ctx)
    assert isinstance(icon, QIcon) and window.windowTitle()
    ctx.monitor.stop_all()
    window.deleteLater()
    return f"QApplication, temas e janela principal criados; icone com {len(icon.availableSizes())} tamanhos"


def check_main_window_flow(work: Path) -> str:
    """Usa a janela principal por codigo: modos, painel avancado, pre-visualizacao (Simular)."""
    from file_organizer.bootstrap import build_context, make_main_window

    sample = work / "qt_amostra"
    sample.mkdir()
    (sample / "Roteiro 3.pdf").write_text("x")
    (sample / "foto.jpg").write_text("x")
    ctx = build_context()
    window = make_main_window(ctx)
    try:
        assert window.advanced_box.isHidden(), "opcoes avancadas deveriam iniciar recolhidas"
        window.btn_advanced.setChecked(True)
        assert not window.advanced_box.isHidden()
        window.btn_advanced.setChecked(False)
        assert window.btn_context.isHidden() and window.fallback_box.isHidden()     # modo: por extensao
        window.mode_combo.setCurrentIndex(1)
        assert not window.btn_context.isHidden() and window.btn_context.text() == "Editar categorias..."
        window.mode_combo.setCurrentIndex(2)
        assert window.btn_context.text() == "Editar regras..." and not window.fallback_box.isHidden()
        window.mode_combo.setCurrentIndex(0)
        window.path_edit.setText(str(sample))
        window._analyze(quiet=True)                       # = botao "Simular"
        assert window.table.columnCount() == 4 and window.table.rowCount() == 2
        assert not window.table.item(0, 0).icon().isNull(), "icone do tipo de arquivo ausente"
        assert window.table.item(0, 3).text() == "Por extensão"
        assert window.btn_cancel.isHidden(), "Cancelar so deve aparecer durante o processamento"
        assert (sample / "foto.jpg").exists() and not (sample / "JPG").exists(), "Simular nao pode mover arquivos"
    finally:
        ctx.monitor.stop_all()
        window.deleteLater()
    return "janela principal: modos, painel avancado e Simular ok (nenhum arquivo movido)"


def check_dialogs(work: Path) -> str:
    """Abre (sem exibir) Regras e Configuracoes, edita por codigo e salva."""
    from PySide6.QtWidgets import QApplication
    from file_organizer.domain.rules import (
        Condition, Connector, Field, Operator, Rule, RuleAction,
    )
    from file_organizer.domain.settings import AppSettings
    from file_organizer.presentation.rules_dialog import RulesDialog
    from file_organizer.presentation.settings_dialog import SettingsDialog

    QApplication.instance() or QApplication([])
    existing = Rule("Trabalho", (Condition(Field.NAME, Operator.CONTAINS, "Roteiro"),
                                 Condition(Field.NAME, Operator.STARTS_WITH, "Trabalho", Connector.OR)),
                    RuleAction.MOVE, "D:/Meus Arquivos/Trabalho/{ano}")
    dialog = RulesDialog([existing])
    assert dialog.table.rowCount() == 1 and dialog.cond_table.rowCount() == 2
    assert dialog.dest_edit.text() == "D:\\Meus Arquivos\\Trabalho\\{ano}"
    dialog._new_rule()
    dialog.name_edit.setText("Notas")
    dialog.cond_table.cellWidget(0, 4).setText("nota")
    dialog._add_condition_row()
    dialog.cond_table.cellWidget(1, 1).setCurrentIndex(dialog.cond_table.cellWidget(1, 1).findData("or"))
    dialog.cond_table.cellWidget(1, 4).setText("recibo")
    dialog.dest_edit.setText("Notas/{ano}")
    dialog._move(-1)                                      # sobe a nova regra
    dialog._on_save()
    assert dialog.result_rules is not None and [r.name for r in dialog.result_rules] == ["Notas", "Trabalho"]
    assert dialog.result_rules[0].conditions[1].connector is Connector.OR

    settings = SettingsDialog(AppSettings(theme="dark"), str(work / "bk"), startup_available=False)
    settings._on_save()
    assert settings.result_settings is not None and settings.result_settings.theme == "dark"
    return "Regras (mestre-detalhe) e Configuracoes: abrir, editar e salvar ok"


def run_selftest(out_path: str | None) -> int:
    work = Path(tempfile.mkdtemp(prefix="fileflow-selftest-"))
    os.environ["FILEFLOW_DATA_DIR"] = str(work / "dados")  # nunca usa os dados reais
    out = Path(out_path) if out_path else work / "selftest.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    failures = 0
    with open(out, "w", encoding="utf-8") as fh:
        def emit(result: CheckResult) -> None:
            nonlocal failures
            failures += 0 if result.ok else 1
            fh.write(f"[{'OK' if result.ok else 'FALHA'}] {result.name}: {result.detail}\n")
            fh.flush()  # se o processo morrer em seguida, o arquivo mostra ate onde chegou

        fh.write("FileFlow autoteste\n")
        fh.flush()
        for result in core_checks(work):
            emit(result)
        fh.write("[..] iniciando teste do Qt (se parar aqui, o plugin de plataforma falhou)\n")
        fh.flush()
        emit(_run("interface Qt", lambda: check_qt(work)))
        emit(_run("janela principal", lambda: check_main_window_flow(work)))
        emit(_run("telas Regras e Configuracoes", lambda: check_dialogs(work)))
        fh.write("RESULTADO: " + ("TUDO OK\n" if failures == 0 else f"{failures} FALHA(S)\n"))
    shutil.rmtree(work, ignore_errors=True)
    return 0 if failures == 0 else 1
