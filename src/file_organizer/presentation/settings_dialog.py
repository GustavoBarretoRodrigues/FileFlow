from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDoubleSpinBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from file_organizer.domain.settings import AppSettings
from .widgets import Card, make_button_box, make_label, open_in_explorer


class SettingsDialog(QDialog):
    def __init__(self, settings: AppSettings, default_backup_dir: str, parent: QWidget | None = None,
                 *, startup_available: bool = False, startup_enabled: bool = False):
        super().__init__(parent)
        self.setWindowTitle("Configurações")
        self.resize(780, 560)
        self.result_settings: AppSettings | None = None
        self.result_startup: bool = startup_enabled
        self._theme = settings.theme            # preservado: o tema e trocado pelo menu, nao aqui
        self._default_dir = default_backup_dir

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 14)
        root.setSpacing(12)

        # ---- Card: backup ----
        backup = Card("Backup antes de organizar", "🕘")
        body = backup.body()
        self.chk_backup = QCheckBox("Marcar “Fazer backup” por padrão")
        self.chk_backup.setChecked(settings.backup_enabled)
        self.chk_backup.setToolTip("Deixa a opção de backup já marcada na tela inicial.")
        body.addWidget(self.chk_backup)

        dir_row = QHBoxLayout()
        dir_row.setSpacing(8)
        dir_row.addWidget(QLabel("Pasta dos backups"))
        self.dir_edit = QLineEdit(settings.backup_dir or "")
        self.dir_edit.setPlaceholderText(default_backup_dir)
        self.dir_edit.setToolTip("Onde as cópias de segurança são guardadas. Vazio = pasta padrão do FileFlow.")
        self.btn_browse = QPushButton("📁  Procurar...")
        self.btn_browse.setToolTip("Escolher a pasta dos backups.")
        self.btn_open = QPushButton("Abrir pasta")
        self.btn_open.setToolTip("Abre a pasta dos backups no Explorer para você conferir os arquivos salvos.")
        self.btn_browse.clicked.connect(self._browse)
        self.btn_open.clicked.connect(self._open_backup_dir)
        dir_row.addWidget(self.dir_edit, 1)
        dir_row.addWidget(self.btn_browse)
        dir_row.addWidget(self.btn_open)
        body.addLayout(dir_row)

        limits = QHBoxLayout()
        limits.setSpacing(10)
        self.spin_gb = QDoubleSpinBox()
        self.spin_gb.setRange(0.1, 500.0)
        self.spin_gb.setDecimals(1)
        self.spin_gb.setSuffix(" GB")
        self.spin_gb.setValue(settings.backup_max_gb)
        self.spin_gb.setFixedWidth(120)
        self.spin_gb.setToolTip("Tamanho máximo do backup de uma execução. Se passar, o app avisa antes de mover.")
        self.spin_days = QSpinBox()
        self.spin_days.setRange(1, 365)
        self.spin_days.setSuffix(" dias")
        self.spin_days.setValue(settings.backup_retention_days)
        self.spin_days.setFixedWidth(120)
        self.spin_days.setToolTip("Backups mais antigos que isso são apagados automaticamente ao abrir o programa.")
        limits.addWidget(QLabel("Limite por execução:"))
        limits.addWidget(self.spin_gb)
        limits.addSpacing(18)
        limits.addWidget(QLabel("Manter backups por:"))
        limits.addWidget(self.spin_days)
        limits.addStretch()
        body.addLayout(limits)

        body.addWidget(make_label(
            "O backup copia cada arquivo antes de movê-lo e permite restaurar mesmo que o arquivo movido "
            "seja apagado. Se o backup falhar, o arquivo não é movido. Backups antigos são apagados "
            "automaticamente ao abrir o programa. Use uma pasta exclusiva para backups.", "hint", wrap=True))
        root.addWidget(backup)

        # ---- Card: monitoramento ----
        monitor = Card("Monitoramento em segundo plano", "🔔")
        mbody = monitor.body()
        self.chk_notify = QCheckBox("Mostrar notificação quando arquivos forem organizados automaticamente")
        self.chk_notify.setChecked(settings.notify_on_auto)
        self.chk_notify.setToolTip("Exibe um aviso perto do relógio sempre que o monitoramento organizar arquivos.")
        self.chk_tray = QCheckBox("Ao fechar a janela, continuar monitorando na bandeja do sistema")
        self.chk_tray.setChecked(settings.close_to_tray)
        self.chk_tray.setToolTip("Fechar a janela não encerra o monitoramento; use o ícone da bandeja para abrir ou sair.")
        self.chk_startup = QCheckBox("Iniciar com o Windows (em segundo plano, na bandeja)")
        self.chk_startup.setChecked(startup_enabled)
        self.chk_startup.setEnabled(startup_available)
        self.chk_startup.setToolTip("Abre o FileFlow minimizado quando você entra no Windows. Disponível apenas no Windows.")
        for w in (self.chk_notify, self.chk_tray, self.chk_startup):
            mbody.addWidget(w)
        root.addWidget(monitor)
        root.addStretch()

        buttons = make_button_box("Salvar", "Cancelar")
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        footer = QHBoxLayout()
        footer.addStretch()
        footer.addWidget(buttons)
        root.addLayout(footer)

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Pasta dos backups", self.dir_edit.text())
        if folder:
            self.dir_edit.setText(folder)

    def _open_backup_dir(self) -> None:
        path = Path(self.dir_edit.text().strip() or self._default_dir)
        try:
            path.mkdir(parents=True, exist_ok=True)  # ainda nao existe se nunca houve backup
        except OSError as exc:
            QMessageBox.warning(self, "Pasta dos backups", f"Não foi possível acessar a pasta:\n{exc}")
            return
        error = open_in_explorer(str(path))
        if error:
            QMessageBox.warning(self, "Pasta dos backups", f"Não foi possível abrir a pasta:\n{error}")

    def _on_save(self) -> None:
        text = self.dir_edit.text().strip()
        if text and not Path(text).is_absolute():
            QMessageBox.warning(self, "Configurações", "Informe um caminho completo para a pasta de backup.")
            return
        self.result_settings = AppSettings(
            backup_enabled=self.chk_backup.isChecked(), backup_dir=text or None,
            backup_max_gb=self.spin_gb.value(), backup_retention_days=self.spin_days.value(),
            theme=self._theme, notify_on_auto=self.chk_notify.isChecked(),
            close_to_tray=self.chk_tray.isChecked())
        self.result_startup = self.chk_startup.isChecked()
        self.accept()
