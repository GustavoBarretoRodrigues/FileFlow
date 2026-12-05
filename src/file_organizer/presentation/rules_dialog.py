from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from file_organizer.domain.errors import FileOrganizerError
from file_organizer.domain.rules import (
    ALLOWED_OPERATORS, Condition, Field, MatchMode, Operator, Rule, RuleAction,
)
from .rule_labels import (
    ACTION_LABELS, FIELD_LABELS, MATCH_LABELS, OPERATOR_LABELS, describe_rule_conditions,
)


class RuleEditorDialog(QDialog):
    """Cria/edita uma regra: nome, condicoes (todas devem ser verdadeiras) e acao."""

    def __init__(self, rule: Rule | None = None, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Regra")
        self.resize(720, 460)
        self.result_rule: Rule | None = None
        self._enabled = rule.enabled if rule else True

        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.name_edit = QLineEdit(rule.name if rule else "")
        form.addRow("Nome da regra:", self.name_edit)
        layout.addLayout(form)

        match_row = QHBoxLayout()
        match_row.addWidget(QLabel("<b>Quando o arquivo atender</b>"))
        self.match_combo = QComboBox()
        for mode in MatchMode:
            self.match_combo.addItem(MATCH_LABELS[mode], mode.value)
        match_row.addWidget(self.match_combo)
        match_row.addWidget(QLabel("<b>das condições abaixo:</b>"))
        match_row.addStretch()
        layout.addLayout(match_row)
        self.cond_table = QTableWidget(0, 3)
        self.cond_table.setHorizontalHeaderLabels(["Campo", "Condição", "Valor"])
        self.cond_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.cond_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.cond_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.cond_table)
        row = QHBoxLayout()
        btn_add = QPushButton("Adicionar condição")
        btn_remove = QPushButton("Remover condição")
        btn_add.clicked.connect(lambda: self._add_condition_row())
        btn_remove.clicked.connect(self._remove_condition_row)
        row.addWidget(btn_add)
        row.addWidget(btn_remove)
        row.addStretch()
        layout.addLayout(row)

        layout.addWidget(QLabel("<b>Então:</b>"))
        action_row = QHBoxLayout()
        self.action_combo = QComboBox()
        for action in RuleAction:
            self.action_combo.addItem(ACTION_LABELS[action], action.value)
        self.dest_edit = QLineEdit()
        self.dest_edit.setPlaceholderText("Ex.: Contratos/{ano}")
        self.action_combo.currentIndexChanged.connect(self._on_action_changed)
        action_row.addWidget(self.action_combo)
        action_row.addWidget(self.dest_edit, 1)
        layout.addLayout(action_row)
        layout.addWidget(QLabel(
            "Variáveis no destino: {ano} e {mes} (data de modificação) e {ext} (extensão). "
            "Use / para criar subpastas."))

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        if rule:
            self.match_combo.setCurrentIndex(self.match_combo.findData(rule.match_mode.value))
            self.action_combo.setCurrentIndex(self.action_combo.findData(rule.action.value))
            self.dest_edit.setText(rule.destination)
            for cond in rule.conditions:
                self._add_condition_row(cond)
        else:
            self._add_condition_row()
        self._on_action_changed()

    # ---------- condicoes ----------
    def _add_condition_row(self, cond: Condition | None = None) -> None:
        r = self.cond_table.rowCount()
        self.cond_table.insertRow(r)
        field_combo, op_combo, value_edit = QComboBox(), QComboBox(), QLineEdit()
        for f in Field:
            field_combo.addItem(FIELD_LABELS[f], f.value)
        field_combo.currentIndexChanged.connect(
            lambda _=0, fc=field_combo, oc=op_combo: self._fill_operators(fc, oc))
        self._fill_operators(field_combo, op_combo)
        if cond:
            field_combo.setCurrentIndex(field_combo.findData(cond.field.value))
            op_combo.setCurrentIndex(op_combo.findData(cond.operator.value))
            value_edit.setText(cond.value)
        self.cond_table.setCellWidget(r, 0, field_combo)
        self.cond_table.setCellWidget(r, 1, op_combo)
        self.cond_table.setCellWidget(r, 2, value_edit)

    @staticmethod
    def _fill_operators(field_combo: QComboBox, op_combo: QComboBox) -> None:
        op_combo.clear()
        for op in ALLOWED_OPERATORS[Field(field_combo.currentData())]:
            op_combo.addItem(OPERATOR_LABELS[op], op.value)

    def _remove_condition_row(self) -> None:
        row = self.cond_table.currentRow()
        if row >= 0:
            self.cond_table.removeRow(row)

    def _on_action_changed(self) -> None:
        self.dest_edit.setEnabled(self.action_combo.currentData() == RuleAction.MOVE.value)

    # ---------- salvar ----------
    def _on_save(self) -> None:
        try:
            conditions = tuple(
                Condition(
                    Field(self.cond_table.cellWidget(r, 0).currentData()),
                    Operator(self.cond_table.cellWidget(r, 1).currentData()),
                    self.cond_table.cellWidget(r, 2).text())
                for r in range(self.cond_table.rowCount()))
            self.result_rule = Rule(
                self.name_edit.text(), conditions,
                RuleAction(self.action_combo.currentData()),
                self.dest_edit.text(), self._enabled,
                MatchMode(self.match_combo.currentData()))
        except FileOrganizerError as exc:
            QMessageBox.warning(self, "Regra inválida", str(exc))
            return
        self.accept()


class RulesDialog(QDialog):
    """Lista de regras. A ordem da lista e a prioridade: a primeira que casar vence."""

    def __init__(self, rules: list[Rule], parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Regras personalizadas")
        self.resize(900, 480)
        self._rules = list(rules)
        self.result_rules: list[Rule] | None = None

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            "As regras são avaliadas de cima para baixo e a <b>primeira</b> que casar vale. "
            "Regras de “Ignorar” funcionam como filtros."))
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Ativa", "Nome", "Ação", "Condições", "Destino"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.cellDoubleClicked.connect(lambda *_: self._edit())
        layout.addWidget(self.table)

        row = QHBoxLayout()
        for text, slot in (("Nova regra", self._new), ("Editar", self._edit),
                           ("Remover", self._remove), ("Subir ▲", lambda: self._move(-1)),
                           ("Descer ▼", lambda: self._move(1))):
            b = QPushButton(text)
            b.clicked.connect(slot)
            row.addWidget(b)
        row.addStretch()
        layout.addLayout(row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._render()

    def _render(self, select: int | None = None) -> None:
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        for rule in self._rules:
            r = self.table.rowCount()
            self.table.insertRow(r)
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            check.setCheckState(Qt.CheckState.Checked if rule.enabled else Qt.CheckState.Unchecked)
            self.table.setItem(r, 0, check)
            self.table.setItem(r, 1, QTableWidgetItem(rule.name))
            self.table.setItem(r, 2, QTableWidgetItem(ACTION_LABELS[rule.action]))
            self.table.setItem(r, 3, QTableWidgetItem(describe_rule_conditions(rule)))
            self.table.setItem(r, 4, QTableWidgetItem(rule.destination or "-"))
        self.table.blockSignals(False)
        if select is not None and 0 <= select < len(self._rules):
            self.table.selectRow(select)

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if item.column() == 0 and 0 <= item.row() < len(self._rules):
            enabled = item.checkState() == Qt.CheckState.Checked
            self._rules[item.row()] = replace(self._rules[item.row()], enabled=enabled)

    def _new(self) -> None:
        dialog = RuleEditorDialog(None, self)
        if dialog.exec() and dialog.result_rule:
            self._rules.append(dialog.result_rule)
            self._render(len(self._rules) - 1)

    def _edit(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            return
        dialog = RuleEditorDialog(self._rules[row], self)
        if dialog.exec() and dialog.result_rule:
            self._rules[row] = dialog.result_rule
            self._render(row)

    def _remove(self) -> None:
        row = self.table.currentRow()
        if row >= 0:
            del self._rules[row]
            self._render(min(row, len(self._rules) - 1))

    def _move(self, delta: int) -> None:
        row = self.table.currentRow()
        target = row + delta
        if row < 0 or not 0 <= target < len(self._rules):
            return
        self._rules[row], self._rules[target] = self._rules[target], self._rules[row]
        self._render(target)

    def _on_save(self) -> None:
        self.result_rules = list(self._rules)
        self.accept()
