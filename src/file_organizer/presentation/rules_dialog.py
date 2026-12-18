from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMessageBox, QPushButton, QSplitter, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from file_organizer.domain.errors import FileOrganizerError
from file_organizer.domain.rules import (
    ALLOWED_OPERATORS, Connector, Field, Operator, Rule, RuleAction, is_absolute_destination,
)
from .icons import load_app_icon
from .path_utils import keep_placeholder_suffix
from .rule_draft import (
    FIRST_ROW_CONNECTORS, ConditionDraft, RuleDraft, normalize_first_connector,
)
from .rule_labels import (
    ACTION_LABELS, CONNECTOR_LABELS, CONNECTOR_TIPS, FIELD_LABELS, OPERATOR_LABELS,
)
from .widgets import (
    Card, centered_checkbox, confirm, make_button_box, make_divider, make_label, set_role,
)


class RulesDialog(QDialog):
    """Regras personalizadas em uma unica janela: lista (esquerda) + editor (direita).

    Edita rascunhos em memoria; nada e validado nem gravado ate 'Salvar alteracoes'."""

    def __init__(self, rules: list[Rule], parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Regras personalizadas")
        self.resize(1180, 720)
        self.result_rules: list[Rule] | None = None
        self._drafts = [RuleDraft.from_rule(r) for r in rules]
        self._current = -1
        self._loading = False
        self._build_ui()
        self._render_list(0 if self._drafts else None)

    # ------------------------------------------------------------------ construcao
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 12)
        root.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(14)
        logo = QLabel()
        logo.setPixmap(load_app_icon().pixmap(48, 48))
        header.addWidget(logo)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(make_label("Regras personalizadas", "heading"))
        titles.addWidget(make_label(
            "As regras são avaliadas de cima para baixo e a primeira que casar vale. "
            "Regras de “Ignorar” funcionam como filtros.", "hint"))
        header.addLayout(titles, 1)
        root.addLayout(header)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(12)
        self.splitter.addWidget(self._build_list_card())
        self.splitter.addWidget(self._build_editor_card())
        self.splitter.setStretchFactor(0, 35)   # ~35% / ~65%
        self.splitter.setStretchFactor(1, 65)
        self.splitter.setSizes([385, 715])
        root.addWidget(self.splitter, 1)

        footer = QHBoxLayout()
        self.count_label = make_label("", "hint")
        footer.addWidget(self.count_label)
        footer.addStretch()
        self.buttons = make_button_box("Salvar alterações", "Cancelar")
        self.buttons.accepted.connect(self._on_save)
        self.buttons.rejected.connect(self.reject)
        self.buttons.save_button.setAutoDefault(False)   # Enter nos campos nao fecha a janela
        self.buttons.cancel_button.setAutoDefault(False)
        footer.addWidget(self.buttons)
        root.addLayout(footer)

    def _build_list_card(self) -> Card:
        card = Card("Lista de regras", "📋")
        body = card.body()
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Ativa", "Nome"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 74)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.table.setToolTip("Selecione uma regra para editá-la ao lado. Marque “Ativa” para usá-la.")
        body.addWidget(self.table, 1)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.btn_new = QPushButton("+ Nova regra")
        self.btn_remove = QPushButton("✕ Remover")
        self.btn_up = QPushButton("▲ Subir")
        self.btn_down = QPushButton("▼ Descer")
        tips = {
            self.btn_new: "Cria uma nova regra e abre o editor.",
            self.btn_remove: "Remove a regra selecionada.",
            self.btn_up: "Aumenta a prioridade da regra (a primeira que casar vale).",
            self.btn_down: "Diminui a prioridade da regra.",
        }
        for button, tip in tips.items():
            button.setToolTip(tip)
            button.setProperty("iconOnly", True)
            button.setAutoDefault(False)
            row.addWidget(button)
        self.btn_new.clicked.connect(self._new_rule)
        self.btn_remove.clicked.connect(self._remove_rule)
        self.btn_up.clicked.connect(lambda: self._move(-1))
        self.btn_down.clicked.connect(lambda: self._move(1))
        body.addLayout(row)
        return card

    def _build_editor_card(self) -> Card:
        card = Card()
        self.editor_card = card
        body = card.body()
        self.editor_title = make_label("Editar regra", "title")
        body.addWidget(self.editor_title)

        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("Nome da regra:"))
        self.name_edit = QLineEdit()
        self.name_edit.setToolTip("Nome que aparece na lista e na coluna “Regra aplicada” da pré-visualização.")
        self.name_edit.textChanged.connect(self._on_name_changed)
        name_row.addWidget(self.name_edit, 1)
        body.addLayout(name_row)

        body.addWidget(make_label("Condições", "subtitle"))
        body.addWidget(make_label(
            "Lidas da esquerda para a direita, linha a linha. Em cada linha, a coluna “Condições lógicas” "
            "diz como ela se junta ao resultado das anteriores.", "hint", wrap=True))
        self.cond_table = QTableWidget(0, 5)
        self.cond_table.setHorizontalHeaderLabels(["ID", "Condições lógicas", "Campo", "Condição", "Valor"])
        self.cond_table.verticalHeader().setVisible(False)
        self.cond_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.cond_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.cond_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.cond_table.setShowGrid(False)
        self.cond_table.setMinimumHeight(180)
        h = self.cond_table.horizontalHeader()
        for col, width in ((0, 50), (1, 150), (2, 210), (3, 230)):
            h.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            self.cond_table.setColumnWidth(col, width)
        h.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        body.addWidget(self.cond_table, 1)

        cond_buttons = QHBoxLayout()
        self.btn_add_cond = QPushButton("+ Adicionar condição")
        self.btn_remove_cond = QPushButton("— Remover condição")
        self.btn_add_cond.setToolTip("Acrescenta uma linha de condição ao final.")
        self.btn_remove_cond.setToolTip("Remove a linha selecionada (ou a última). A regra precisa de ao menos uma.")
        for button in (self.btn_add_cond, self.btn_remove_cond):
            button.setAutoDefault(False)
            cond_buttons.addWidget(button)
        cond_buttons.addStretch()
        self.btn_add_cond.clicked.connect(lambda: self._add_condition_row())
        self.btn_remove_cond.clicked.connect(self._remove_condition_row)
        body.addLayout(cond_buttons)

        body.addWidget(make_divider())
        body.addWidget(make_label("Então:", "subtitle"))
        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        action_row.addWidget(QLabel("Ação:"))
        self.action_combo = QComboBox()
        for action in RuleAction:
            self.action_combo.addItem(ACTION_LABELS[action], action.value)
        self.action_combo.setToolTip("Mover leva o arquivo ao destino; Ignorar o mantém onde está (serve de filtro).")
        self.action_combo.currentIndexChanged.connect(self._on_action_changed)
        self.dest_edit = QLineEdit()
        self.dest_edit.setPlaceholderText("Ex.: Contratos/{ano}   ou   D:\\Meus Arquivos\\Trabalho\\{ano}")
        self.dest_edit.setToolTip(
            "Pasta de destino. Pode ser relativa à pasta organizada (Contratos/{ano}) ou completa com a "
            "unidade (D:\\Arquivos\\Trabalho). Use / ou \\ para subpastas e as variáveis {ano}, {mes} e {ext}.")
        self.btn_pick = QPushButton("📁")
        self.btn_pick.setProperty("iconOnly", True)
        self.btn_pick.setAutoDefault(False)
        self.btn_pick.setToolTip("Escolher uma pasta existente. As variáveis ({ano}, {mes}, {ext}) já digitadas são mantidas.")
        self.btn_pick.clicked.connect(self._pick_folder)
        action_row.addWidget(self.action_combo)
        action_row.addWidget(self.dest_edit, 1)
        action_row.addWidget(self.btn_pick)
        body.addLayout(action_row)
        body.addWidget(make_label(
            "Variáveis no destino: {ano} e {mes} (data de modificação) e {ext} (extensão). "
            "Use / para criar subpastas.", "hint", wrap=True))
        return card

    # ------------------------------------------------------------------ lista de regras
    def _update_count(self) -> None:
        n = len(self._drafts)
        self.count_label.setText(f"{n} regra(s) cadastrada(s)")

    def _update_buttons(self) -> None:
        has = 0 <= self._current < len(self._drafts)
        self.btn_remove.setEnabled(has)
        self.btn_up.setEnabled(has and self._current > 0)
        self.btn_down.setEnabled(has and self._current < len(self._drafts) - 1)

    def _render_list(self, select: int | None = None) -> None:
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        for draft in self._drafts:
            r = self.table.rowCount()
            self.table.insertRow(r)
            holder, check = centered_checkbox(draft.enabled)
            check.setToolTip("Regra ativa: só regras marcadas são aplicadas.")
            check.toggled.connect(lambda checked, d=draft: setattr(d, "enabled", checked))
            self.table.setCellWidget(r, 0, holder)
            self.table.setItem(r, 1, QTableWidgetItem(draft.name))
            self.table.setRowHeight(r, 40)
        valid = select is not None and 0 <= select < len(self._drafts)
        if valid:
            self.table.selectRow(select)
            self.table.setCurrentCell(select, 1)
        self.table.blockSignals(False)
        self._current = select if valid else -1
        self._load_editor(self._current)
        self._update_count()
        self._update_buttons()

    def _on_selection_changed(self) -> None:
        if self._loading:
            return
        self._commit_editor()
        self._current = self.table.currentRow()
        self._load_editor(self._current)
        self._update_buttons()

    def _new_rule(self) -> None:
        self._commit_editor()
        self._drafts.append(RuleDraft())
        self._render_list(len(self._drafts) - 1)
        self.name_edit.setFocus()
        self.name_edit.selectAll()

    def _remove_rule(self) -> None:
        row = self._current
        if not 0 <= row < len(self._drafts):
            return
        if not confirm(self, "Remover regra", f"Remover a regra “{self._drafts[row].name}”?", default_no=True):
            return
        del self._drafts[row]
        self._render_list(min(row, len(self._drafts) - 1) if self._drafts else None)

    def _move(self, delta: int) -> None:
        row, target = self._current, self._current + delta
        if not 0 <= row < len(self._drafts) or not 0 <= target < len(self._drafts):
            return
        self._commit_editor()
        self._drafts[row], self._drafts[target] = self._drafts[target], self._drafts[row]
        self._render_list(target)

    # ------------------------------------------------------------------ editor
    def _load_editor(self, row: int) -> None:
        self._loading = True
        valid = 0 <= row < len(self._drafts)
        self.editor_card.setEnabled(valid)
        self.cond_table.setRowCount(0)
        if not valid:
            self.editor_title.setText("Editar regra")
            self.name_edit.clear()
            self.dest_edit.clear()
        else:
            draft = self._drafts[row]
            self.editor_title.setText(f"Editar regra: {draft.name}")
            self.name_edit.setText(draft.name)
            self.action_combo.setCurrentIndex(self.action_combo.findData(draft.action.value))
            self.dest_edit.setText(draft.destination)
            for condition in draft.conditions:
                self._add_condition_row(condition)
        self._loading = False
        self._on_action_changed()

    def _commit_editor(self) -> None:
        if self._loading or not 0 <= self._current < len(self._drafts):
            return
        draft = self._drafts[self._current]
        draft.name = self.name_edit.text()
        draft.action = RuleAction(self.action_combo.currentData())
        draft.destination = self.dest_edit.text()
        draft.conditions = self._read_conditions()

    def _on_name_changed(self, text: str) -> None:
        if self._loading or not 0 <= self._current < len(self._drafts):
            return
        self._drafts[self._current].name = text
        item = self.table.item(self._current, 1)
        if item is not None:
            item.setText(text)
        self.editor_title.setText(f"Editar regra: {text}")

    def _on_action_changed(self) -> None:
        moves = self.action_combo.currentData() == RuleAction.MOVE.value
        self.dest_edit.setEnabled(moves)
        self.btn_pick.setEnabled(moves)

    # ------------------------------------------------------------------ condicoes
    @staticmethod
    def _fill_connector_items(combo: QComboBox, first: bool, current: Connector) -> None:
        combo.blockSignals(True)
        combo.clear()
        options = FIRST_ROW_CONNECTORS if first else tuple(Connector)
        for connector in options:
            combo.addItem(CONNECTOR_LABELS[connector], connector.value)
            combo.setItemData(combo.count() - 1, CONNECTOR_TIPS[connector], Qt.ItemDataRole.ToolTipRole)
        if first:
            current = normalize_first_connector(current)
        combo.setCurrentIndex(max(0, combo.findData(current.value)))
        combo.setToolTip("Como esta linha se junta às anteriores: E, OU, Não (E NÃO) ou Se Não (OU NÃO).")
        combo.blockSignals(False)

    @staticmethod
    def _fill_operators(combo: QComboBox, field: Field, current: Operator | None) -> None:
        combo.clear()
        for operator in ALLOWED_OPERATORS[field]:
            combo.addItem(OPERATOR_LABELS[operator], operator.value)
        if current is not None:
            combo.setCurrentIndex(max(0, combo.findData(current.value)))

    def _add_condition_row(self, draft: ConditionDraft | None = None) -> None:
        draft = draft or ConditionDraft()
        r = self.cond_table.rowCount()
        self.cond_table.insertRow(r)
        id_item = QTableWidgetItem(str(r + 1))
        id_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
        id_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self.cond_table.setItem(r, 0, id_item)

        connector_combo = QComboBox()
        self._fill_connector_items(connector_combo, r == 0, draft.connector)
        field_combo = QComboBox()
        for field in Field:
            field_combo.addItem(FIELD_LABELS[field], field.value)
        field_combo.setCurrentIndex(max(0, field_combo.findData(draft.field.value)))
        operator_combo = QComboBox()
        self._fill_operators(operator_combo, draft.field, draft.operator)
        field_combo.currentIndexChanged.connect(
            lambda _i=0, fc=field_combo, oc=operator_combo: self._fill_operators(oc, Field(fc.currentData()), None))
        value_edit = QLineEdit(draft.value)
        value_edit.setPlaceholderText("valor")
        value_edit.setToolTip("Texto, extensões separadas por vírgula (pdf, docx), tamanho em MB ou número de dias.")
        for col, widget in ((1, connector_combo), (2, field_combo), (3, operator_combo), (4, value_edit)):
            self.cond_table.setCellWidget(r, col, widget)
        self.cond_table.setRowHeight(r, 44)

    def _read_conditions(self) -> list[ConditionDraft]:
        rows = []
        for r in range(self.cond_table.rowCount()):
            rows.append(ConditionDraft(
                Connector(self.cond_table.cellWidget(r, 1).currentData()),
                Field(self.cond_table.cellWidget(r, 2).currentData()),
                Operator(self.cond_table.cellWidget(r, 3).currentData()),
                self.cond_table.cellWidget(r, 4).text()))
        return rows

    def _remove_condition_row(self) -> None:
        count = self.cond_table.rowCount()
        if count <= 1:
            QMessageBox.information(self, "Regras", "A regra precisa de ao menos uma condição.")
            return
        row = self.cond_table.currentRow()
        self.cond_table.removeRow(row if 0 <= row < count else count - 1)
        for r in range(self.cond_table.rowCount()):
            self.cond_table.item(r, 0).setText(str(r + 1))
        first = self.cond_table.cellWidget(0, 1)   # a nova 1a linha so aceita E / Não
        self._fill_connector_items(first, True, Connector(first.currentData()))

    # ------------------------------------------------------------------ destino
    @staticmethod
    def _existing_dir_for(text: str) -> str:
        before_vars = text.split("{", 1)[0].strip()
        if not is_absolute_destination(before_vars or "x"):
            return str(Path.home())
        path = Path(before_vars)
        while path != path.parent and not path.exists():
            path = path.parent
        return str(path) if path.exists() else str(Path.home())

    def _pick_folder(self) -> None:
        current = self.dest_edit.text()
        chosen = QFileDialog.getExistingDirectory(
            self, "Escolha a pasta de destino", self._existing_dir_for(current))
        if chosen:
            self.dest_edit.setText(keep_placeholder_suffix(current, chosen))

    # ------------------------------------------------------------------ salvar
    def _on_save(self) -> None:
        self._commit_editor()
        rules: list[Rule] = []
        for index, draft in enumerate(self._drafts):
            try:
                rules.append(draft.to_rule())
            except FileOrganizerError as exc:
                self._render_list(index)
                QMessageBox.warning(self, "Regra inválida", f"Regra “{draft.name}”:\n{exc}")
                return
        self.result_rules = rules
        self.accept()
