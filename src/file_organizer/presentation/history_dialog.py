from __future__ import annotations

import os

from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from file_organizer.application.history_service import HistoryService
from file_organizer.domain.history import RunRecord
from .undo_controller import UndoController
from .widgets import confirm

_MODE = {"by_extension": "Extensão", "by_category": "Categoria", "by_rules": "Regras"}
_OP_STATUS = {"moved": "Movido", "error": "Erro", "planned": "Simulado", "skipped": "Ignorado"}
_UNDO_STATUS = {"restored": "Restaurado", "restored_renamed": "Restaurado (renomeado)",
                "restored_backup": "Restaurado do backup", "missing": "Não encontrado"}
_MAX_ROWS = 5000


class HistoryDialog(QDialog):
    def __init__(self, history: HistoryService, undo: UndoController, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Histórico de execuções")
        self.resize(980, 640)
        self._history = history
        self._undo = undo
        self._runs: list[RunRecord] = []

        layout = QVBoxLayout(self)
        self.chk_dry = QCheckBox("Mostrar simulações")
        self.chk_dry.toggled.connect(lambda: self._reload())
        layout.addWidget(self.chk_dry)

        self.runs_table = QTableWidget(0, 7)
        self.runs_table.setHorizontalHeaderLabels(
            ["Data", "Pasta", "Modo", "Origem", "Movidos", "Erros", "Situação"])
        self._setup_table(self.runs_table, stretch_col=1)
        self.runs_table.itemSelectionChanged.connect(self._on_selection)
        layout.addWidget(self.runs_table, 3)

        layout.addWidget(QLabel("<b>Arquivos da execução selecionada</b>"))
        self.ops_table = QTableWidget(0, 4)
        self.ops_table.setHorizontalHeaderLabels(["Local original", "Movido para", "Resultado", "Desfazer"])
        self._setup_table(self.ops_table, stretch_col=0)
        self.ops_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.ops_table, 4)
        self.info = QLabel("")
        layout.addWidget(self.info)

        row = QHBoxLayout()
        self.btn_undo = QPushButton("Desfazer esta execução")
        self.btn_open = QPushButton("Abrir pasta")
        self.btn_delete = QPushButton("Remover do histórico")
        btn_close = QPushButton("Fechar")
        self.btn_undo.clicked.connect(self._undo_selected)
        self.btn_open.clicked.connect(self._open_folder)
        self.btn_delete.clicked.connect(self._delete_selected)
        btn_close.clicked.connect(self.accept)
        for b in (self.btn_undo, self.btn_open, self.btn_delete):
            row.addWidget(b)
        row.addStretch()
        row.addWidget(btn_close)
        layout.addLayout(row)
        self._reload()

    @staticmethod
    def _setup_table(table: QTableWidget, stretch_col: int) -> None:
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.horizontalHeader().setSectionResizeMode(stretch_col, QHeaderView.ResizeMode.Stretch)

    def _selected_run(self) -> RunRecord | None:
        row = self.runs_table.currentRow()
        return self._runs[row] if 0 <= row < len(self._runs) else None

    def _reload(self, keep_id: int | None = None) -> None:
        if keep_id is None:
            current = self._selected_run()
            keep_id = current.id if current else None
        self._runs = self._history.list_runs(include_dry_runs=self.chk_dry.isChecked())
        self.runs_table.blockSignals(True)
        self.runs_table.setRowCount(0)
        for run in self._runs:
            r = self.runs_table.rowCount()
            self.runs_table.insertRow(r)
            values = [run.started_at.strftime("%d/%m/%Y %H:%M"), str(run.source_folder),
                      _MODE.get(run.strategy, run.strategy),
                      "Automática" if run.trigger == "auto" else "Manual",
                      str(run.moved), str(run.errors), run.situation]
            for c, text in enumerate(values):
                self.runs_table.setItem(r, c, QTableWidgetItem(text))
        self.runs_table.blockSignals(False)
        select = next((i for i, r in enumerate(self._runs) if r.id == keep_id), 0 if self._runs else -1)
        if select >= 0:
            self.runs_table.selectRow(select)
        self._on_selection()

    def _on_selection(self) -> None:
        run = self._selected_run()
        self.ops_table.setRowCount(0)
        self.btn_undo.setEnabled(bool(run and run.can_undo))
        self.btn_open.setEnabled(run is not None)
        self.btn_delete.setEnabled(run is not None)
        if not run:
            self.info.setText("Nenhuma execução registrada.")
            return
        ops = self._history.operations(run.id)
        for op in ops[:_MAX_ROWS]:
            r = self.ops_table.rowCount()
            self.ops_table.insertRow(r)
            self.ops_table.setItem(r, 0, QTableWidgetItem(str(op.original_path)))
            self.ops_table.setItem(r, 1, QTableWidgetItem(str(op.new_path) if op.new_path else "-"))
            status = _OP_STATUS.get(op.status, op.status)
            if op.error_msg:
                status += f": {op.error_msg}"
            self.ops_table.setItem(r, 2, QTableWidgetItem(status))
            self.ops_table.setItem(r, 3, QTableWidgetItem(_UNDO_STATUS.get(op.undo_status or "", "-")))
        text = f"{len(ops)} arquivo(s) nesta execução."
        if len(ops) > _MAX_ROWS:
            text += f" Mostrando os primeiros {_MAX_ROWS}."
        if run.backup_dir:
            text += f"  Backup: {run.backup_dir}"
        self.info.setText(text)

    def _undo_selected(self) -> None:
        run = self._selected_run()
        if run and run.can_undo:
            self._undo.start(run, on_finished=lambda: self._reload(run.id))

    def _open_folder(self) -> None:
        run = self._selected_run()
        if not run:
            return
        try:
            os.startfile(str(run.source_folder))  # type: ignore[attr-defined]  # Windows
        except (OSError, AttributeError):
            QMessageBox.warning(self, "Histórico", "Não foi possível abrir a pasta.")

    def _delete_selected(self) -> None:
        run = self._selected_run()
        if not run:
            return
        confirmed = confirm(
            self, "Remover do histórico",
            "Remover esta execução do histórico?\nDepois disso não será possível desfazê-la "
            "por aqui (os arquivos não são alterados).", yes="Remover", no="Cancelar", default_no=True)
        if confirmed:
            self._history.delete_run(run.id)
            self._reload(-1)
