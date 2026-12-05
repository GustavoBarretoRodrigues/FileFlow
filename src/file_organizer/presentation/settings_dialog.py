from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from file_organizer.domain.settings import AppSettings


class SettingsDialog(QDialog):
    def __init__(self, settings: AppSettings, default_backup_dir: str, parent: QWidget | None = None,
                 *, startup_available: bool = False, startup_enabled: bool = False):
        super().__init__(parent)
        self.setWindowTitle("Configurações")
        self.resize(660, 480)
        self.result_settings: AppSettings | None = None
        self.result_startup: bool = startup_enabled

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("<b>Backup antes de organizar</b>"))
        self.chk_backup = QCheckBox("Marcar “Fazer backup” por padrão")
        self.chk_backup.setChecked(settings.backup_enabled)
        layout.addWidget(self.chk_backup)

        form = QFormLayout()
        row = QHBoxLayout()
        self.dir_edit = QLineEdit(settings.backup_dir or "")
        self.dir_edit.setPlaceholderText(default_backup_dir)
        btn_browse = QPushButton("Procurar...")
        btn_browse.clicked.connect(self._browse)
        row.addWidget(self.dir_edit)
        row.addWidget(btn_browse)
        holder = QWidget()
        holder.setLayout(row)
        row.setContentsMargins(0, 0, 0, 0)
        form.addRow("Pasta dos backups:", holder)
        self.spin_gb = QDoubleSpinBox()
        self.spin_gb.setRange(0.1, 500.0)
        self.spin_gb.setDecimals(1)
        self.spin_gb.setSuffix(" GB")
        self.spin_gb.setValue(settings.backup_max_gb)
        form.addRow("Limite por execução:", self.spin_gb)
        self.spin_days = QSpinBox()
        self.spin_days.setRange(1, 365)
        self.spin_days.setSuffix(" dias")
        self.spin_days.setValue(settings.backup_retention_days)
        form.addRow("Manter backups por:", self.spin_days)
        layout.addLayout(form)

        note = QLabel(
            "O backup copia cada arquivo antes de movê-lo e permite restaurar mesmo que o arquivo "
            "movido seja apagado. Se o backup falhar, o arquivo não é movido. Backups antigos são "
            "apagados automaticamente ao abrir o programa. Use uma pasta exclusiva para backups.")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addWidget(QLabel("<b>Monitoramento em segundo plano</b>"))
        self.chk_notify = QCheckBox("Mostrar notificação quando arquivos forem organizados automaticamente")
        self.chk_notify.setChecked(settings.notify_on_auto)
        self.chk_tray = QCheckBox("Ao fechar a janela, continuar monitorando na bandeja do sistema")
        self.chk_tray.setChecked(settings.close_to_tray)
        self.chk_startup = QCheckBox("Iniciar com o Windows (em segundo plano, na bandeja)")
        self.chk_startup.setChecked(startup_enabled)
        self.chk_startup.setEnabled(startup_available)
        for w in (self.chk_notify, self.chk_tray, self.chk_startup):
            layout.addWidget(w)
        layout.addStretch()

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Pasta dos backups")
        if folder:
            self.dir_edit.setText(folder)

    def _on_save(self) -> None:
        text = self.dir_edit.text().strip()
        if text and not Path(text).is_absolute():
            QMessageBox.warning(self, "Configurações", "Informe um caminho completo para a pasta de backup.")
            return
        self.result_settings = AppSettings(
            backup_enabled=self.chk_backup.isChecked(), backup_dir=text or None,
            backup_max_gb=self.spin_gb.value(), backup_retention_days=self.spin_days.value(),
            notify_on_auto=self.chk_notify.isChecked(), close_to_tray=self.chk_tray.isChecked())
        self.result_startup = self.chk_startup.isChecked()
        self.accept()
