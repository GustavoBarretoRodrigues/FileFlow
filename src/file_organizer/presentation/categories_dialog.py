from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from file_organizer.domain.categories import CategoryMap
from file_organizer.domain.errors import CategoryConfigError


class CategoriesDialog(QDialog):
    """Editor do mapa categoria -> extensoes."""

    def __init__(self, category_map: CategoryMap, default_map: CategoryMap, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Editar categorias")
        self.resize(640, 460)
        self._default = default_map
        self.result_map: CategoryMap | None = None

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            "Cada categoria vira uma pasta. Informe as extensões separadas por vírgula "
            "(ex.: pdf, docx, txt). Arquivos de extensões não listadas vão para "
            f"“{category_map.fallback}”."))
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Categoria", "Extensões"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)

        row = QHBoxLayout()
        btn_add = QPushButton("Adicionar categoria")
        btn_remove = QPushButton("Remover selecionada")
        btn_reset = QPushButton("Restaurar padrão")
        btn_add.clicked.connect(lambda: self._add_row("", ""))
        btn_remove.clicked.connect(self._remove_selected)
        btn_reset.clicked.connect(lambda: self._fill(self._default))
        for b in (btn_add, btn_remove, btn_reset):
            row.addWidget(b)
        row.addStretch()
        layout.addLayout(row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._fallback = category_map.fallback
        self._split = category_map.split_by_extension
        self._fill(category_map)

    def _fill(self, category_map: CategoryMap) -> None:
        self.table.setRowCount(0)
        for name, exts in category_map.as_dict().items():
            self._add_row(name, ", ".join(exts))

    def _add_row(self, name: str, exts: str) -> None:
        r = self.table.rowCount()
        self.table.insertRow(r)
        self.table.setItem(r, 0, QTableWidgetItem(name))
        self.table.setItem(r, 1, QTableWidgetItem(exts))

    def _remove_selected(self) -> None:
        for index in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(index)

    def _on_save(self) -> None:
        data: dict[str, list[str]] = {}
        for r in range(self.table.rowCount()):
            name = (self.table.item(r, 0).text() if self.table.item(r, 0) else "").strip()
            exts_text = self.table.item(r, 1).text() if self.table.item(r, 1) else ""
            if not name and not exts_text.strip():
                continue  # linha vazia
            if name in data:
                QMessageBox.warning(self, "Categorias", f"Categoria repetida: {name}")
                return
            data[name] = [e for e in exts_text.replace(";", ",").split(",") if e.strip()]
        try:
            self.result_map = CategoryMap(data, self._fallback, self._split)
        except CategoryConfigError as exc:
            QMessageBox.warning(self, "Categorias", str(exc))
            return
        self.accept()
