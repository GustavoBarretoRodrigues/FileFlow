from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QFileInfo, QSize, Qt
from PySide6.QtGui import QActionGroup, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFileIconProvider, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMainWindow, QMessageBox, QProgressBar, QPushButton, QSpinBox,
    QSystemTrayIcon, QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget,
)

from file_organizer import __version__
from file_organizer.application.history_service import HistoryService
from file_organizer.application.monitoring import MonitoringService
from file_organizer.application.ports import SettingsPort, WatchedFolderRepositoryPort
from file_organizer.application.strategy_catalog import (
    BY_CATEGORY, BY_EXTENSION, BY_RULES, KEEP, StrategyCatalog,
)
from file_organizer.application.undo import UndoRunUseCase
from file_organizer.application.use_cases import (
    OrganizeFolderUseCase, OrganizeRequest, PreviewOrganizationUseCase, ScanOptions,
)
from file_organizer.branding import APP_NAME
from file_organizer.domain.errors import FileOrganizerError
from file_organizer.domain.report import OrganizationReport
from file_organizer.domain.strategies import OrganizationStrategy
from file_organizer.domain.watched import WatchedFolder
from file_organizer.infrastructure.logging_setup import app_data_dir, log_file_path
from .categories_dialog import CategoriesDialog
from .history_dialog import HistoryDialog
from .monitor_bridge import MonitorBridge
from .monitor_dialog import MonitorDialog
from .path_utils import fmt_size
from .rules_dialog import RulesDialog
from .settings_dialog import SettingsDialog
from .theme import get_theme_manager
from .tray import TrayController
from .undo_controller import UndoController
from .widgets import Card, confirm, make_label, set_primary
from .worker import OrganizeWorker

_ADVANCED_LABEL = "Opções avançadas (incluir subpastas, backup...)"


class MainWindow(QMainWindow):
    def __init__(self, catalog: StrategyCatalog, preview_uc: PreviewOrganizationUseCase,
                 organize_uc: OrganizeFolderUseCase, history: HistoryService,
                 undo_uc: UndoRunUseCase, settings_repo: SettingsPort, default_backup_dir: Path,
                 monitor: MonitoringService, watched_repo: WatchedFolderRepositoryPort, startup):
        super().__init__()
        self._monitor = monitor
        self._watched_repo = watched_repo
        self._startup = startup
        self._tray: TrayController | None = None
        self._quitting = False
        self._tray_hint_shown = False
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
        self._icon_provider = QFileIconProvider()
        self._icon_cache: dict[str, QIcon] = {}
        self.setWindowTitle(APP_NAME)
        self.resize(980, 780)
        self.setMinimumSize(860, 640)
        self._build_ui()
        self._build_menu()
        self._refresh_controls()
        self._setup_monitoring_ui()

    # ---------- UI ----------
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 12, 16, 8)
        layout.setSpacing(12)

        # ---- card 1: pasta a organizar ----
        folder_card = Card("Pasta a organizar", "📁")
        row = QHBoxLayout()
        row.setSpacing(8)
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("Selecione a pasta que deseja organizar...")
        self.path_edit.setToolTip("Pasta cujos arquivos serão organizados. Você também pode colar o caminho aqui.")
        self.btn_browse = QPushButton("📁  Procurar...")
        self.btn_browse.setToolTip("Escolher a pasta a organizar.")
        self.btn_browse.clicked.connect(self._browse)
        row.addWidget(self.path_edit, 1)
        row.addWidget(self.btn_browse)
        folder_card.body().addLayout(row)
        layout.addWidget(folder_card)

        # ---- card 2: modo ----
        mode_card = Card("Modo", "⚙")
        body = mode_card.body()
        mode_row = QHBoxLayout()
        mode_row.setSpacing(8)
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Por extensão (PDF, JPG...)", BY_EXTENSION)
        self.mode_combo.addItem("Por categoria (Documentos, Imagens...)", BY_CATEGORY)
        self.mode_combo.addItem("Por regras personalizadas", BY_RULES)
        self.mode_combo.setToolTip(
            "Por extensão: uma pasta para cada tipo (PDF, JPG...).\n"
            "Por categoria: agrupa tipos parecidos (Documentos, Imagens, Vídeos...).\n"
            "Por regras personalizadas: você define as condições e o destino.")
        self.btn_context = QPushButton("Editar categorias...")   # vira "Editar regras..." conforme o modo
        self.btn_context.clicked.connect(self._on_context_clicked)
        mode_row.addWidget(self.mode_combo, 1)
        mode_row.addWidget(self.btn_context)
        body.addLayout(mode_row)

        self.fallback_box = QWidget()
        fb = QHBoxLayout(self.fallback_box)
        fb.setContentsMargins(0, 0, 0, 0)
        fb.setSpacing(8)
        fb.addWidget(QLabel("Arquivos sem regra:"))
        self.fallback_combo = QComboBox()
        self.fallback_combo.addItem("organizar por extensão", BY_EXTENSION)
        self.fallback_combo.addItem("organizar por categoria", BY_CATEGORY)
        self.fallback_combo.addItem("deixar onde estão", KEEP)
        self.fallback_combo.setToolTip("O que fazer com os arquivos que nenhuma regra alcançar.")
        self.btn_fallback_categories = QPushButton("Editar categorias...")
        self.btn_fallback_categories.setToolTip("Define quais extensões pertencem a cada categoria.")
        self.btn_fallback_categories.clicked.connect(self._edit_categories)
        fb.addWidget(self.fallback_combo, 1)
        fb.addWidget(self.btn_fallback_categories)
        body.addWidget(self.fallback_box)

        self.chk_split = QCheckBox("Criar subpastas por extensão dentro de cada categoria (ex.: Documentos/PDF)")
        self.chk_split.setChecked(self._catalog.load_category_map().split_by_extension)
        self.chk_split.setToolTip("Dentro de cada categoria, separa também por tipo de arquivo (Documentos/PDF, Imagens/JPG...).")
        self.chk_split.toggled.connect(self._on_split_toggled)
        body.addWidget(self.chk_split)

        # opcoes avancadas (retratil, recolhido por padrao)
        self.btn_advanced = QToolButton()
        self.btn_advanced.setProperty("role", "disclosure")
        self.btn_advanced.setCheckable(True)
        self.btn_advanced.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.btn_advanced.setToolTip("Mostra ou esconde as opções avançadas.")
        self.btn_advanced.toggled.connect(self._toggle_advanced)
        body.addWidget(self.btn_advanced)

        self.advanced_box = QWidget()
        adv = QVBoxLayout(self.advanced_box)
        adv.setContentsMargins(18, 0, 0, 0)
        adv.setSpacing(8)
        sub_row = QHBoxLayout()
        sub_row.setSpacing(12)
        self.chk_sub = QCheckBox("Incluir subpastas")
        self.chk_sub.setToolTip("Também organiza os arquivos que estão dentro das subpastas (use “Simular” antes).")
        self.spin_depth = QSpinBox()
        self.spin_depth.setRange(1, 10)
        self.spin_depth.setValue(5)
        self.spin_depth.setPrefix("até ")
        self.spin_depth.setSuffix(" nível(is)")
        self.spin_depth.setToolTip("Quantos níveis de subpastas abaixo da pasta escolhida serão incluídos.")
        self.chk_clean = QCheckBox("Remover pastas que ficarem vazias")
        self.chk_clean.setToolTip("Apaga as subpastas que ficarem vazias por causa da organização (nunca as que já eram vazias).")
        sub_row.addWidget(self.chk_sub)
        sub_row.addWidget(self.spin_depth)
        sub_row.addWidget(self.chk_clean)
        sub_row.addStretch()
        adv.addLayout(sub_row)
        self.chk_backup = QCheckBox("Fazer backup dos arquivos antes de mover (permite restaurar mesmo se forem apagados)")
        self.chk_backup.setChecked(self._settings.backup_enabled)
        self.chk_backup.setToolTip("Copia cada arquivo para a pasta de backups antes de movê-lo. Se a cópia falhar, o arquivo não é movido.")
        adv.addWidget(self.chk_backup)
        self.advanced_box.setVisible(False)
        body.addWidget(self.advanced_box)
        layout.addWidget(mode_card)

        for widget_signal in (self.mode_combo.currentIndexChanged, self.fallback_combo.currentIndexChanged,
                              self.chk_sub.toggled, self.spin_depth.valueChanged):
            widget_signal.connect(self._on_option_changed)
        for widget_signal in (self.chk_sub.toggled, self.chk_clean.toggled, self.chk_backup.toggled):
            widget_signal.connect(lambda *_: self._update_advanced_label())

        # ---- card 3: pre-visualizacao ----
        preview_card = Card()
        pbody = preview_card.body()
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(make_label("Pré-visualização", "title"))
        top.addStretch()
        self.btn_simulate = QPushButton("👁  Simular")
        self.btn_simulate.setToolTip(
            "Mostra na tabela o que seria feito, sem mover nenhum arquivo. Use antes de organizar para conferir.")
        self.btn_run = QPushButton("▶  Organizar agora")
        self.btn_run.setToolTip("Move os arquivos de verdade, conforme o modo escolhido. Dá para desfazer pelo Histórico.")
        set_primary(self.btn_run)
        self.btn_cancel = QPushButton("Cancelar")
        self.btn_cancel.setToolTip("Interrompe a organização em andamento (os arquivos já movidos continuam, e podem ser desfeitos).")
        self.btn_simulate.clicked.connect(lambda: self._analyze())
        self.btn_run.clicked.connect(self._run)
        self.btn_cancel.clicked.connect(self._cancel)
        for b in (self.btn_simulate, self.btn_run, self.btn_cancel):
            top.addWidget(b)
        pbody.addLayout(top)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Arquivo", "Destino", "Tamanho", "Regra aplicada"])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setIconSize(QSize(20, 20))
        self.table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(32)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setToolTip("Prévia do que será feito: arquivo, pasta de destino, tamanho e a regra que decidiu.")
        pbody.addWidget(self.table, 1)

        self.progress = QProgressBar()
        self.progress.setVisible(False)
        pbody.addWidget(self.progress)
        layout.addWidget(preview_card, 1)
        self.setCentralWidget(root)

        self.status = QLabel("Pronto.")
        self.statusBar().addWidget(self.status, 1)
        self._update_advanced_label()

    # ---------- opcoes avancadas ----------
    def _toggle_advanced(self, expanded: bool) -> None:
        self.advanced_box.setVisible(expanded)
        self._update_advanced_label()

    def _update_advanced_label(self) -> None:
        expanded = self.btn_advanced.isChecked()
        active = []
        if self.chk_sub.isChecked():
            active.append("subpastas")
            if self.chk_clean.isChecked():
                active.append("remover pastas vazias")
        if self.chk_backup.isChecked():
            active.append("backup")
        text = f"{'▾' if expanded else '▸'}  {_ADVANCED_LABEL}"
        if active and not expanded:
            text += f"  —  ativas: {', '.join(active)}"   # evita opcao escondida ligada sem o usuario notar
        self.btn_advanced.setText(text)

    # ---------- estado dos controles ----------
    def _refresh_controls(self) -> None:
        mode = self.mode_combo.currentData()
        fallback = self.fallback_combo.currentData()
        rules_mode = mode == BY_RULES
        category_mode = mode == BY_CATEGORY
        category_in_use = category_mode or (rules_mode and fallback == BY_CATEGORY)
        idle = not self._running

        # controles contextuais: so aparecem quando fazem sentido para o modo
        self.btn_context.setVisible(mode != BY_EXTENSION)
        self.btn_context.setText("Editar categorias..." if category_mode else "Editar regras...")
        self.btn_context.setToolTip(
            "Define quais extensões pertencem a cada categoria." if category_mode
            else "Cria e organiza as regras personalizadas (condições e destinos).")
        self.fallback_box.setVisible(rules_mode)
        self.btn_fallback_categories.setVisible(rules_mode and fallback == BY_CATEGORY)
        self.chk_split.setVisible(category_in_use)

        sub_on = idle and self.chk_sub.isChecked()
        self.spin_depth.setEnabled(sub_on)
        self.chk_clean.setEnabled(sub_on)
        for w in (self.btn_simulate, self.btn_run, self.btn_browse, self.path_edit, self.mode_combo,
                  self.btn_context, self.fallback_combo, self.btn_fallback_categories, self.chk_split,
                  self.chk_sub, self.chk_backup, self.btn_advanced):
            w.setEnabled(idle)
        self.btn_cancel.setVisible(not idle)     # so existe durante o processamento
        self.btn_cancel.setEnabled(not idle)
        self.progress.setVisible(not idle)

    # ---------- configuracao atual ----------
    def _current_strategy(self) -> OrganizationStrategy:
        return self._catalog.get(self.mode_combo.currentData(), self.fallback_combo.currentData())

    def _scan_options(self) -> ScanOptions:
        return ScanOptions(self.chk_sub.isChecked(), self.spin_depth.value())

    def _selected_folder(self) -> Path | None:
        text = self.path_edit.text().strip()
        if not text:
            QMessageBox.information(self, APP_NAME, "Selecione uma pasta primeiro.")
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

    def _on_context_clicked(self) -> None:
        if self.mode_combo.currentData() == BY_CATEGORY:
            self._edit_categories()
        else:
            self._edit_rules()

    def _build_menu(self) -> None:
        menu = self.menuBar().addMenu("&Ferramentas")
        history_action = menu.addAction("Histórico e desfazer...", self._open_history)
        history_action.setShortcut(QKeySequence("Ctrl+H"))
        settings_action = menu.addAction("Configurações...", self._open_settings)
        settings_action.setShortcut(QKeySequence("Ctrl+,"))
        monitor_action = menu.addAction("Monitoramento de pastas...", self._open_monitor)
        monitor_action.setShortcut(QKeySequence("Ctrl+M"))
        menu.addSeparator()
        theme_menu = menu.addMenu("Tema")
        group = QActionGroup(self)
        group.setExclusive(True)
        for mode, label in (("auto", "Automático (segue o Windows)"), ("light", "Claro"), ("dark", "Escuro")):
            action = theme_menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(self._settings.theme == mode)
            group.addAction(action)
            action.triggered.connect(lambda _checked=False, m=mode: self._set_theme(m))
        help_menu = self.menuBar().addMenu("A&juda")
        help_menu.addAction("Abrir pasta de dados e logs", self._open_data_dir)
        help_menu.addAction(f"Sobre o {APP_NAME}", self._about)

    def _set_theme(self, mode: str) -> None:
        self._settings = replace(self._settings, theme=mode)
        try:
            self._settings_repo.save(self._settings)
        except Exception as exc:
            QMessageBox.warning(self, APP_NAME, f"Não foi possível gravar o tema: {exc}")
        get_theme_manager().set_mode(mode)

    def _refresh_preview_if_possible(self) -> None:
        if self.path_edit.text().strip():
            self._analyze(quiet=True)

    def _open_history(self) -> None:
        HistoryDialog(self._history, self._undo_controller, self).exec()
        self._refresh_preview_if_possible()

    def _open_settings(self) -> None:
        dialog = SettingsDialog(
            self._settings, str(self._default_backup_dir), self,
            startup_available=self._startup.available, startup_enabled=self._startup.is_enabled())
        if dialog.exec() and dialog.result_settings is not None:
            try:
                self._settings_repo.save(dialog.result_settings)
            except Exception as exc:
                QMessageBox.critical(self, "Erro", f"Não foi possível salvar: {exc}")
                return
            self._settings = dialog.result_settings
            self.chk_backup.setChecked(self._settings.backup_enabled)
            if self._startup.available and dialog.result_startup != self._startup.is_enabled():
                try:
                    self._startup.set_enabled(dialog.result_startup)
                except OSError as exc:
                    QMessageBox.warning(self, "Iniciar com o Windows",
                                        f"Não foi possível alterar a inicialização automática:\n{exc}")

    # ---------- monitoramento em tempo real ----------
    def _setup_monitoring_ui(self) -> None:
        self._bridge = MonitorBridge(self)
        self._bridge.organized.connect(self._on_auto_organized)
        self._bridge.failed.connect(self._on_auto_failed)
        self._monitor.on_organized = lambda folder, report: self._bridge.organized.emit(folder, report)
        self._monitor.on_error = lambda folder, message: self._bridge.failed.emit(folder, message)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self._tray = TrayController(
                self, self.show_from_tray, self._on_tray_monitoring_toggled, self._quit_app)

    @property
    def has_tray(self) -> bool:
        return self._tray is not None

    def start_monitoring(self) -> None:
        failures = self._monitor.start_enabled(self._watched_repo.list_all())
        for folder, message in failures:
            self._notify(f"Não foi possível monitorar {folder.path.name}: {message}", warning=True)
        self._sync_tray_state()

    def _sync_tray_state(self) -> None:
        if self._tray:
            self._tray.set_monitoring(bool(self._monitor.active_ids()))

    def _notify(self, text: str, warning: bool = False) -> None:
        self.status.setText(text)
        if self._tray and (warning or self._settings.notify_on_auto):
            self._tray.notify(text, warning)

    def _on_tray_monitoring_toggled(self, active: bool) -> None:
        if active:
            self.start_monitoring()
        else:
            self._monitor.stop_all()
            self._notify("Monitoramento pausado.")

    def _open_monitor(self) -> None:
        MonitorDialog(self._monitor, self._watched_repo, self).exec()
        self._sync_tray_state()

    def _on_auto_organized(self, folder: WatchedFolder, report: OrganizationReport) -> None:
        text = f"Automático: {report.moved} arquivo(s) organizado(s) em {folder.path.name}"
        if report.errors:
            text += f" ({report.errors} com erro)"
        self._notify(text, warning=bool(report.errors))
        if self.path_edit.text().strip() and Path(self.path_edit.text().strip()) == folder.path \
                and not self._running:
            self._analyze(quiet=True)

    def _on_auto_failed(self, folder: WatchedFolder, message: str) -> None:
        self._notify(f"Falha ao organizar {folder.path.name}: {message}", warning=True)

    def show_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _quit_app(self) -> None:
        self._quitting = True
        self.close()

    def closeEvent(self, event) -> None:  # noqa: N802 (nome do Qt)
        keep_in_tray = (not self._quitting and self._tray is not None
                        and self._settings.close_to_tray and bool(self._monitor.active_ids()))
        if keep_in_tray:
            event.ignore()
            self.hide()
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                self._tray.notify("O FileFlow continua monitorando em segundo plano. "
                                  "Use o ícone da bandeja para abrir ou sair.")
            return
        self._monitor.stop_all()
        event.accept()
        QApplication.quit()

    def _open_data_dir(self) -> None:
        try:
            os.startfile(str(app_data_dir()))  # type: ignore[attr-defined]  # Windows
        except (OSError, AttributeError):
            QMessageBox.information(self, APP_NAME, f"Pasta de dados:\n{app_data_dir()}")

    def _about(self) -> None:
        QMessageBox.about(
            self, f"Sobre o {APP_NAME}",
            f"<h3>{APP_NAME} {__version__}</h3>"
            "<p>Organiza seus arquivos automaticamente, com histórico, desfazer e backup.</p>"
            f"<p><small>Dados e logs: {app_data_dir()}</small></p>")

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

    def _file_icon(self, name: str) -> QIcon:
        """Icone do Windows para o tipo do arquivo (em cache por extensao)."""
        ext = Path(name).suffix.lower()
        icon = self._icon_cache.get(ext)
        if icon is None:
            icon = self._icon_provider.icon(QFileInfo(f"arquivo{ext}"))
            if icon.isNull():
                icon = self._icon_provider.icon(QFileIconProvider.IconType.File)
            self._icon_cache[ext] = icon
        return icon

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
        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(plan.operations))
        for r, op in enumerate(plan.operations):
            try:
                shown = str(op.item.path.relative_to(folder))
            except ValueError:
                shown = op.item.name
            destination = op.destination_folder.replace("/", "\\") + "\\"
            file_item = QTableWidgetItem(self._file_icon(op.item.name), shown)
            dest_item = QTableWidgetItem(destination)
            size_item = QTableWidgetItem(fmt_size(op.item.size_bytes))
            size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            rule_item = QTableWidgetItem(op.rule_name)
            file_item.setToolTip(str(op.item.path))
            dest_item.setToolTip(destination)     # caminho completo, mesmo quando a celula o abrevia
            rule_item.setToolTip(op.rule_name)
            for col, item in enumerate((file_item, dest_item, size_item, rule_item)):
                self.table.setItem(r, col, item)
        self.table.setUpdatesEnabled(True)
        self.status.setText(
            f"{plan.total} arquivo(s) a organizar, {len(plan.ignored)} ignorado(s) ou já no lugar.")
        if plan.total == 0 and not quiet:
            QMessageBox.information(self, APP_NAME, "Não há arquivos para organizar.")

    def _run(self) -> None:
        folder = self._selected_folder()
        if not folder:
            return
        if self.chk_sub.isChecked() and not confirm(
                self, "Incluir subpastas",
                "As subpastas serão incluídas: arquivos dentro de pastas de projetos ou álbuns serão "
                "retirados delas.\n\nDica: use “Simular” antes para conferir. Dá para desfazer depois, "
                "pelo Histórico.\n\nOrganizar agora?", yes="Organizar", no="Cancelar", default_no=True):
            return
        request = OrganizeRequest(
            source=folder, strategy=self._current_strategy(), scan=self._scan_options(),
            remove_empty_dirs=self.chk_sub.isChecked() and self.chk_clean.isChecked(),
            backup=self.chk_backup.isChecked())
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
        self.table.setRowCount(0)
        self._show_report(report)

    def _show_report(self, r: OrganizationReport) -> None:
        by_folder = " | ".join(f"{k} {v}" for k, v in sorted(r.by_folder.items())) or "-"
        text = (
            f"Organização concluída ({r.status.value})\n\n"
            f"Total de arquivos: {r.total}\n"
            f"Movidos: {r.moved}\n"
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
        if r.moved > 0 and r.run_id:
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
