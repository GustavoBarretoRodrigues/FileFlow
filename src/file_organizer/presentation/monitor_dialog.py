from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton,
    QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from file_organizer.application.monitoring import MonitoringService
from file_organizer.application.ports import WatchedFolderRepositoryPort
from file_organizer.application.strategy_catalog import BY_CATEGORY, BY_EXTENSION, BY_RULES, KEEP
from file_organizer.domain.errors import FileOrganizerError
from file_organizer.domain.watched import MAX_SETTLE_SECONDS, MIN_SETTLE_SECONDS, WatchedFolder

_MODE_LABELS = {BY_EXTENSION: "Por extensão", BY_CATEGORY: "Por categoria", BY_RULES: "Por regras"}


class WatchedFolderDialog(QDialog):
    def __init__(self, folder: WatchedFolder | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Pasta monitorada")
        self.resize(640, 340)
        self._folder = folder
        self.result_folder: WatchedFolder | None = None

        layout = QVBoxLayout(self)
        form = QFormLayout()
        row = QHBoxLayout()
        self.path_edit = QLineEdit(str(folder.path) if folder else "")
        btn = QPushButton("Procurar...")
        btn.clicked.connect(self._browse)
        row.addWidget(self.path_edit)
        row.addWidget(btn)
        row.setContentsMargins(0, 0, 0, 0)
        holder = QWidget()
        holder.setLayout(row)
        form.addRow("Pasta:", holder)

        self.mode_combo = QComboBox()
        for key, label in _MODE_LABELS.items():
            self.mode_combo.addItem(label, key)
        self.fallback_combo = QComboBox()
        self.fallback_combo.addItem("organizar por extensão", BY_EXTENSION)
        self.fallback_combo.addItem("organizar por categoria", BY_CATEGORY)
        self.fallback_combo.addItem("deixar onde estão", KEEP)
        form.addRow("Modo:", self.mode_combo)
        form.addRow("Arquivos sem regra:", self.fallback_combo)

        self.chk_sub = QCheckBox("Incluir subpastas")
        self.chk_backup = QCheckBox("Fazer backup antes de mover")
        form.addRow("", self.chk_sub)
        form.addRow("", self.chk_backup)
        self.spin_settle = QSpinBox()
        self.spin_settle.setRange(MIN_SETTLE_SECONDS, MAX_SETTLE_SECONDS)
        self.spin_settle.setSuffix(" s")
        form.addRow("Esperar o arquivo ficar parado por:", self.spin_settle)
        layout.addLayout(form)

        note = QLabel("Arquivos novos só são organizados depois que terminam de ser gravados "
                      "ou baixados. Arquivos temporários (.crdownload, .tmp...) são ignorados.")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.mode_combo.currentIndexChanged.connect(self._sync)
        if folder:
            self.mode_combo.setCurrentIndex(self.mode_combo.findData(folder.mode))
            self.fallback_combo.setCurrentIndex(self.fallback_combo.findData(folder.rules_fallback))
        self.chk_sub.setChecked(folder.include_subfolders if folder else False)
        self.chk_backup.setChecked(folder.backup if folder else False)
        self.spin_settle.setValue(folder.settle_seconds if folder else 5)
        self._sync()

    def _sync(self) -> None:
        self.fallback_combo.setEnabled(self.mode_combo.currentData() == BY_RULES)

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Pasta a monitorar", self.path_edit.text())
        if folder:
            self.path_edit.setText(folder)

    def _on_save(self) -> None:
        text = self.path_edit.text().strip()
        if not text or not Path(text).is_dir():
            QMessageBox.warning(self, "Monitoramento", "Escolha uma pasta existente.")
            return
        self.result_folder = WatchedFolder(
            path=Path(text), mode=self.mode_combo.currentData(),
            rules_fallback=self.fallback_combo.currentData(),
            include_subfolders=self.chk_sub.isChecked(), backup=self.chk_backup.isChecked(),
            enabled=self._folder.enabled if self._folder else True,
            settle_seconds=self.spin_settle.value(), id=self._folder.id if self._folder else None)
        self.accept()


class MonitorDialog(QDialog):
    """Lista as pastas monitoradas; ligar/desligar a caixa 'Ativa' inicia/para o monitoramento."""

    def __init__(self, service: MonitoringService, repo: WatchedFolderRepositoryPort,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Monitoramento de pastas")
        self.resize(860, 440)
        self._service = service
        self._repo = repo
        self._folders: list[WatchedFolder] = []

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            "Arquivos novos nas pastas abaixo são organizados automaticamente. "
            "Cada organização automática aparece no Histórico e pode ser desfeita."))
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Ativa", "Pasta", "Modo", "Subpastas", "Backup", "Estado"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.cellDoubleClicked.connect(lambda *_: self._edit())
        layout.addWidget(self.table)

        row = QHBoxLayout()
        for text, slot in (("Adicionar pasta...", self._add), ("Editar", self._edit),
                           ("Remover", self._remove)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch()
        close = QPushButton("Fechar")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        layout.addLayout(row)
        self._reload()

    def _reload(self, select_id: int | None = None) -> None:
        self._folders = self._repo.list_all()
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        for folder in self._folders:
            r = self.table.rowCount()
            self.table.insertRow(r)
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            check.setCheckState(Qt.CheckState.Checked if folder.enabled else Qt.CheckState.Unchecked)
            self.table.setItem(r, 0, check)
            state = "Monitorando" if self._service.is_active(folder.id) else "Parado"
            for c, text in enumerate((str(folder.path), _MODE_LABELS.get(folder.mode, folder.mode),
                                      "Sim" if folder.include_subfolders else "Não",
                                      "Sim" if folder.backup else "Não", state), start=1):
                self.table.setItem(r, c, QTableWidgetItem(text))
        self.table.blockSignals(False)
        for i, f in enumerate(self._folders):
            if f.id == select_id:
                self.table.selectRow(i)

    def _current(self) -> WatchedFolder | None:
        row = self.table.currentRow()
        return self._folders[row] if 0 <= row < len(self._folders) else None

    def _apply(self, folder: WatchedFolder) -> None:
        """Alinha o servico ao que esta salvo: ativa -> (re)inicia; inativa -> para."""
        if folder.enabled:
            try:
                self._service.start_folder(folder)
            except Exception as exc:
                self._repo.set_enabled(folder.id, False)
                QMessageBox.warning(self, "Monitoramento",
                                    f"Não foi possível monitorar a pasta:\n{exc}\n\nEla foi salva como inativa.")
        elif folder.id is not None:
            self._service.stop_folder(folder.id)

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() != 0 or not 0 <= item.row() < len(self._folders):
            return
        folder = self._folders[item.row()]
        enabled = item.checkState() == Qt.CheckState.Checked
        self._repo.set_enabled(folder.id, enabled)
        self._apply(replace(folder, enabled=enabled))
        self._reload(folder.id)

    def _add(self) -> None:
        dialog = WatchedFolderDialog(None, self)
        if dialog.exec() and dialog.result_folder:
            self._save(dialog.result_folder)

    def _edit(self) -> None:
        current = self._current()
        if current is None:
            return
        dialog = WatchedFolderDialog(current, self)
        if dialog.exec() and dialog.result_folder:
            self._save(dialog.result_folder)

    def _save(self, folder: WatchedFolder) -> None:
        try:
            saved = self._repo.save(folder)
        except FileOrganizerError as exc:
            QMessageBox.warning(self, "Monitoramento", str(exc))
            return
        self._apply(saved)
        self._reload(saved.id)

    def _remove(self) -> None:
        current = self._current()
        if current is None:
            return
        if QMessageBox.question(self, "Remover", f"Parar de monitorar:\n{current.path}?") \
                == QMessageBox.StandardButton.Yes:
            self._service.stop_folder(current.id)
            self._repo.delete(current.id)
            self._reload()
