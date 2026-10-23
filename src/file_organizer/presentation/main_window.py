from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMainWindow, QMessageBox, QProgressBar, QPushButton, QSpinBox, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from file_organizer.application.history_service import HistoryService
from file_organizer.application.ports import SettingsPort
from file_organizer.application.strategy_catalog import (
    BY_CATEGORY, BY_EXTENSION, BY_RULES, KEEP, StrategyCatalog,
)
from file_organizer.application.undo import UndoRunUseCase
from file_organizer.application.use_cases import (
    OrganizeFolderUseCase, OrganizeRequest, PreviewOrganizationUseCase, ScanOptions,
)
from file_organizer.domain.errors import FileOrganizerError
from file_organizer.domain.report import OrganizationReport
from file_organizer.domain.strategies import OrganizationStrategy
from file_organizer.infrastructure.logging_setup import log_file_path
from .categories_dialog import CategoriesDialog
from .history_dialog import HistoryDialog
from .settings_dialog import SettingsDialog
from .undo_controller import UndoController
from .rules_dialog import RulesDialog
from .worker import OrganizeWorker


def _fmt_size(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} B"


class MainWindow(QMainWindow):
    def __init__(self, catalog: StrategyCatalog, preview_uc: PreviewOrganizationUseCase,
                 organize_uc: OrganizeFolderUseCase, history: HistoryService,
                 undo_uc: UndoRunUseCase, settings_repo: SettingsPort, default_backup_dir: Path):
        super().__init__()
        self._catalog = catalog
        self._history = history
        self._settings_repo = settings_repo
        self._settings = settings_repo.load()
        self._default_backup_dir = default_backup_dir
        self._undo_controller = UndoController(undo_uc, self)
        self._preview_uc = preview_uc
        self._organize_uc = organize_uc
        self._worker: OrganizeWorker | None = None
        self._running = False
        self.setWindowTitle("File Organizer")
        self.resize(820, 640)
        self._build_ui()
        self._build_menu()
        self._refresh_controls()

    # ---------- UI ----------
    def _build_ui(self) -> None:
        root = QWidget()
        layout = QVBoxLayout(root)

        layout.addWidget(QLabel("<b>Pasta a organizar</b>"))
        row = QHBoxLayout()
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("Selecione uma pasta...")
        self.btn_browse = QPushButton("Procurar...")
        self.btn_browse.clicked.connect(self._browse)
        row.addWidget(self.path_edit)
        row.addWidget(self.btn_browse)
        layout.addLayout(row)

        # modo de organizacao
        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("Modo:"))
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Por extensão (PDF, JPG...)", BY_EXTENSION)
        self.mode_combo.addItem("Por categoria (Documentos, Imagens...)", BY_CATEGORY)
        self.mode_combo.addItem("Por regras personalizadas", BY_RULES)
        self.btn_categories = QPushButton("Editar categorias...")
        self.btn_rules = QPushButton("Editar regras...")
        self.btn_categories.clicked.connect(self._edit_categories)
        self.btn_rules.clicked.connect(self._edit_rules)
        mode_row.addWidget(self.mode_combo, 1)
        mode_row.addWidget(self.btn_categories)
        mode_row.addWidget(self.btn_rules)
        layout.addLayout(mode_row)

        self.fallback_box = QWidget()
        fb = QHBoxLayout(self.fallback_box)
        fb.setContentsMargins(0, 0, 0, 0)
        fb.addWidget(QLabel("Arquivos sem regra:"))
        self.fallback_combo = QComboBox()
        self.fallback_combo.addItem("organizar por extensão", BY_EXTENSION)
        self.fallback_combo.addItem("organizar por categoria", BY_CATEGORY)
        self.fallback_combo.addItem("deixar onde estão", KEEP)
        fb.addWidget(self.fallback_combo, 1)
        layout.addWidget(self.fallback_box)

        self.chk_split = QCheckBox("Criar subpastas por extensão dentro de cada categoria (ex.: Documentos/PDF)")
        self.chk_split.setChecked(self._catalog.load_category_map().split_by_extension)
        self.chk_split.toggled.connect(self._on_split_toggled)
        layout.addWidget(self.chk_split)

        # subpastas
        sub_row = QHBoxLayout()
        self.chk_sub = QCheckBox("Incluir subpastas")
        self.spin_depth = QSpinBox()
        self.spin_depth.setRange(1, 10)
        self.spin_depth.setValue(5)
        self.spin_depth.setPrefix("até ")
        self.spin_depth.setSuffix(" nível(is)")
        self.chk_clean = QCheckBox("Remover pastas que ficarem vazias")
        sub_row.addWidget(self.chk_sub)
        sub_row.addWidget(self.spin_depth)
        sub_row.addWidget(self.chk_clean)
        sub_row.addStretch()
        layout.addLayout(sub_row)

        self.chk_dry = QCheckBox("Simular apenas (não move nenhum arquivo)")
        layout.addWidget(self.chk_dry)
        self.chk_backup = QCheckBox("Fazer backup dos arquivos antes de mover (permite restaurar mesmo se forem apagados)")
        self.chk_backup.setChecked(self._settings.backup_enabled)
        layout.addWidget(self.chk_backup)

        for widget_signal in (self.mode_combo.currentIndexChanged,
                              self.fallback_combo.currentIndexChanged,
                              self.chk_sub.toggled, self.spin_depth.valueChanged):
            widget_signal.connect(self._on_option_changed)

        buttons = QHBoxLayout()
        self.btn_analyze = QPushButton("Analisar")
        self.btn_run = QPushButton("Organizar agora")
        self.btn_cancel = QPushButton("Cancelar")
        self.btn_analyze.clicked.connect(lambda: self._analyze())
        self.btn_run.clicked.connect(self._run)
        self.btn_cancel.clicked.connect(self._cancel)
        for b in (self.btn_analyze, self.btn_run, self.btn_cancel):
            buttons.addWidget(b)
        layout.addLayout(buttons)

        layout.addWidget(QLabel("<b>Pré-visualização</b>"))
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Arquivo", "Destino", "Tamanho"])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)

        self.progress = QProgressBar()
        self.status = QLabel("Pronto.")
        layout.addWidget(self.progress)
        layout.addWidget(self.status)
        self.setCentralWidget(root)

    def _refresh_controls(self) -> None:
        mode = self.mode_combo.currentData()
        rules_mode = mode == BY_RULES
        idle = not self._running
        category_in_use = mode == BY_CATEGORY or (
            rules_mode and self.fallback_combo.currentData() == BY_CATEGORY)
        self.fallback_box.setVisible(rules_mode)
        self.chk_split.setVisible(category_in_use)
        self.chk_split.setEnabled(idle)
        self.btn_rules.setVisible(rules_mode)
        self.btn_categories.setEnabled(idle and category_in_use)
        self.btn_rules.setEnabled(idle and rules_mode)
        sub_on = idle and self.chk_sub.isChecked()
        self.spin_depth.setEnabled(sub_on)
        self.chk_clean.setEnabled(sub_on)
        for w in (self.btn_analyze, self.btn_run, self.btn_browse, self.chk_dry,
                  self.path_edit, self.chk_sub, self.mode_combo, self.fallback_combo, self.chk_backup):
            w.setEnabled(idle)
        self.btn_cancel.setEnabled(not idle)

    # ---------- configuracao atual ----------
    def _current_strategy(self) -> OrganizationStrategy:
        return self._catalog.get(self.mode_combo.currentData(), self.fallback_combo.currentData())

    def _scan_options(self) -> ScanOptions:
        return ScanOptions(self.chk_sub.isChecked(), self.spin_depth.value())

    def _selected_folder(self) -> Path | None:
        text = self.path_edit.text().strip()
        if not text:
            QMessageBox.information(self, "File Organizer", "Selecione uma pasta primeiro.")
            return None
        return Path(text)

    # ---------- acoes ----------
    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Escolha a pasta")
        if folder:
            self.path_edit.setText(folder)
            self._analyze(quiet=True)

    def _on_option_changed(self) -> None:
        self._refresh_controls()
        if self.path_edit.text().strip():
            self._analyze(quiet=True)

    def _build_menu(self) -> None:
        menu = self.menuBar().addMenu("&Ferramentas")
        history_action = menu.addAction("Histórico e desfazer...", self._open_history)
        history_action.setShortcut(QKeySequence("Ctrl+H"))
        settings_action = menu.addAction("Configurações...", self._open_settings)
        settings_action.setShortcut(QKeySequence("Ctrl+,"))

    def _refresh_preview_if_possible(self) -> None:
        if self.path_edit.text().strip():
            self._analyze(quiet=True)

    def _open_history(self) -> None:
        HistoryDialog(self._history, self._undo_controller, self).exec()
        self._refresh_preview_if_possible()

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self._settings, str(self._default_backup_dir), self)
        if dialog.exec() and dialog.result_settings is not None:
            try:
                self._settings_repo.save(dialog.result_settings)
            except Exception as exc:
                QMessageBox.critical(self, "Erro", f"Não foi possível salvar: {exc}")
                return
            self._settings = dialog.result_settings
            self.chk_backup.setChecked(self._settings.backup_enabled)

    def _undo_run(self, run_id: int) -> None:
        run = self._history.get_run(run_id)
        if run is not None and run.can_undo:
            self._undo_controller.start(run, on_finished=self._refresh_preview_if_possible)

    def _on_split_toggled(self, checked: bool) -> None:
        try:
            self._catalog.save_category_map(self._catalog.load_category_map().with_split(checked))
        except OSError as exc:
            QMessageBox.critical(self, "Erro", f"Não foi possível salvar: {exc}")
            return
        if self.path_edit.text().strip():
            self._analyze(quiet=True)

    def _edit_categories(self) -> None:
        dialog = CategoriesDialog(
            self._catalog.load_category_map(), self._catalog.default_category_map(), self)
        if dialog.exec() and dialog.result_map is not None:
            try:
                self._catalog.save_category_map(dialog.result_map)
            except OSError as exc:
                QMessageBox.critical(self, "Erro", f"Não foi possível salvar: {exc}")
                return
            if self.path_edit.text().strip():
                self._analyze(quiet=True)

    def _edit_rules(self) -> None:
        dialog = RulesDialog(self._catalog.load_rules(), self)
        if dialog.exec() and dialog.result_rules is not None:
            try:
                self._catalog.save_rules(dialog.result_rules)
            except Exception as exc:
                QMessageBox.critical(self, "Erro", f"Não foi possível salvar as regras: {exc}")
                return
            if self.path_edit.text().strip():
                self._analyze(quiet=True)

    def _analyze(self, quiet: bool = False) -> None:
        folder = self._selected_folder() if not quiet else Path(self.path_edit.text().strip())
        if not folder:
            return
        try:
            plan = self._preview_uc.execute(folder, self._current_strategy(), self._scan_options())
        except FileOrganizerError as exc:
            self.table.setRowCount(0)
            if quiet:
                self.status.setText(str(exc))
            else:
                QMessageBox.warning(self, "Pasta inválida", str(exc))
            return
        self.table.setRowCount(0)
        for op in plan.operations:
            r = self.table.rowCount()
            self.table.insertRow(r)
            try:
                shown = str(op.item.path.relative_to(folder))
            except ValueError:
                shown = op.item.name
            self.table.setItem(r, 0, QTableWidgetItem(shown))
            self.table.setItem(r, 1, QTableWidgetItem(op.destination_folder.replace("/", "\\") + "\\"))
            size_item = QTableWidgetItem(_fmt_size(op.item.size_bytes))
            size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(r, 2, size_item)
        self.status.setText(
            f"{plan.total} arquivo(s) a organizar, {len(plan.ignored)} ignorado(s) ou já no lugar.")
        if plan.total == 0 and not quiet:
            QMessageBox.information(self, "File Organizer", "Não há arquivos para organizar.")

    def _run(self) -> None:
        folder = self._selected_folder()
        if not folder:
            return
        strategy = self._current_strategy()
        if not self.chk_dry.isChecked():
            message = f"Mover os arquivos de:\n{folder}\n(modo: {self.mode_combo.currentText().lower()})?"
            if self.chk_sub.isChecked():
                message += ("\n\nATENÇÃO: as subpastas serão incluídas. Arquivos dentro de pastas de "
                            "projetos ou álbuns serão retirados delas. Use “Simular” antes se tiver dúvida.")
            answer = QMessageBox.question(self, "Confirmar", message)
            if answer != QMessageBox.StandardButton.Yes:
                return
        request = OrganizeRequest(
            source=folder, dry_run=self.chk_dry.isChecked(), strategy=strategy,
            scan=self._scan_options(),
            remove_empty_dirs=self.chk_sub.isChecked() and self.chk_clean.isChecked(),
            backup=self.chk_backup.isChecked() and not self.chk_dry.isChecked())
        self._running = True
        self._refresh_controls()
        self.progress.setValue(0)
        self._worker = OrganizeWorker(self._organize_uc, request)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_ok.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _cancel(self) -> None:
        if self._worker:
            self._worker.cancel()
            self.status.setText("Cancelando...")

    def _on_progress(self, current: int, total: int, name: str) -> None:
        self.progress.setMaximum(max(total, 1))
        self.progress.setValue(current)
        self.status.setText(f"Processando {name}...")

    def _on_failed(self, message: str) -> None:
        self._running = False
        self._refresh_controls()
        QMessageBox.critical(self, "Erro", message)
        self.status.setText("Falha na operação.")

    def _on_finished(self, report: OrganizationReport) -> None:
        self._running = False
        self._refresh_controls()
        self.status.setText("Concluído.")
        self._show_report(report)
        if report.dry_run:
            self._analyze(quiet=True)
        else:
            self.table.setRowCount(0)

    def _show_report(self, r: OrganizationReport) -> None:
        by_folder = " | ".join(f"{k} {v}" for k, v in sorted(r.by_folder.items())) or "-"
        mode = "SIMULAÇÃO" if r.dry_run else "Organização"
        done = len(r.operations) if r.dry_run else r.moved
        text = (
            f"{mode} ({r.status.value})\n\n"
            f"Total de arquivos: {r.total}\n"
            f"{'Previstos' if r.dry_run else 'Movidos'}: {done}\n"
            f"Ignorados/já no lugar: {r.skipped}\nErros: {r.errors}\n"
            f"Pastas vazias removidas: {len(r.removed_dirs)}\n"
            + (f"Backup em: {r.backup_dir}\n" if r.backup_dir else "") +
            f"Duração: {r.duration_seconds:.1f} s\n\nPor pasta: {by_folder}"
        )
        if r.errors:
            text += "\n\nErros:\n" + "\n".join(
                f"- {o.item.name}: {o.error_message}" for o in r.error_details[:10])
        box = QMessageBox(self)
        box.setWindowTitle("Relatório")
        box.setText(text)
        open_folder = box.addButton("Abrir pasta", QMessageBox.ButtonRole.ActionRole)
        open_log = box.addButton("Abrir log", QMessageBox.ButtonRole.ActionRole)
        undo_btn = None
        if not r.dry_run and r.moved > 0 and r.run_id:
            undo_btn = box.addButton("Desfazer", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Fechar", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if undo_btn is not None and clicked is undo_btn:
            self._undo_run(r.run_id)
        elif clicked is open_folder:
            os.startfile(str(r.source))  # type: ignore[attr-defined]  # Windows
        elif clicked is open_log:
            os.startfile(str(log_file_path()))  # type: ignore[attr-defined]
