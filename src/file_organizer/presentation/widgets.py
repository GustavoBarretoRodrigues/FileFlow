"""Pecas visuais reutilizaveis: cards, botoes primario/secundario, caixas em portugues."""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QDialogButtonBox, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton,
    QVBoxLayout, QWidget,
)


def repolish(widget: QWidget) -> None:
    """Reaplica o QSS depois de mudar uma propriedade dinamica."""
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)


def set_role(widget: QWidget, role: str) -> QWidget:
    widget.setProperty("role", role)
    return widget


def set_primary(button: QPushButton, primary: bool = True) -> QPushButton:
    button.setProperty("primary", primary)
    repolish(button)
    return button


def make_label(text: str, role: str | None = None, wrap: bool = False) -> QLabel:
    label = QLabel(text)
    if role:
        set_role(label, role)
    label.setWordWrap(wrap)
    return label


class Card(QFrame):
    """Bloco visual com borda arredondada e espacamento interno padrao (estilo no QSS)."""

    def __init__(self, title: str = "", icon: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("card")
        self._body = QVBoxLayout(self)
        self._body.setContentsMargins(16, 14, 16, 16)
        self._body.setSpacing(10)
        self.title_label: QLabel | None = None
        if title:
            self.title_label = make_label(f"{icon}  {title}" if icon else title, "title")
            self._body.addWidget(self.title_label)

    def body(self) -> QVBoxLayout:
        return self._body


def make_divider() -> QFrame:
    line = QFrame()
    line.setObjectName("divider")
    line.setFrameShape(QFrame.Shape.NoFrame)
    return line


def make_button_box(save_text: str = "Salvar", cancel_text: str = "Cancelar") -> QDialogButtonBox:
    """Botoes Salvar/Cancelar em portugues (o Qt os mostraria em ingles sem traducoes instaladas)."""
    box = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    save = box.button(QDialogButtonBox.StandardButton.Save)
    cancel = box.button(QDialogButtonBox.StandardButton.Cancel)
    save.setText(save_text)
    cancel.setText(cancel_text)
    set_primary(save)
    save.setToolTip("Grava as alterações e fecha a janela.")
    cancel.setToolTip("Fecha a janela sem gravar as alterações.")
    box.save_button = save      # acesso pratico para quem monta a tela
    box.cancel_button = cancel
    return box


def centered_checkbox(checked: bool = False) -> tuple[QWidget, QCheckBox]:
    """Checkbox centralizado dentro de uma celula de tabela."""
    holder = QWidget()
    layout = QHBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
    check = QCheckBox()
    check.setChecked(checked)
    layout.addWidget(check)
    return holder, check


def confirm(parent: QWidget | None, title: str, text: str, yes: str = "Sim", no: str = "Não",
            default_no: bool = False) -> bool:
    """Pergunta Sim/Nao em portugues. Retorna True se o usuario confirmou."""
    box = QMessageBox(QMessageBox.Icon.Question, title, text, QMessageBox.StandardButton.NoButton, parent)
    yes_button = box.addButton(yes, QMessageBox.ButtonRole.YesRole)
    no_button = box.addButton(no, QMessageBox.ButtonRole.NoRole)
    box.setDefaultButton(no_button if default_no else yes_button)
    box.exec()
    return box.clickedButton() is yes_button


def open_in_explorer(path: str) -> str | None:
    """Abre a pasta/arquivo no Explorer. Retorna a mensagem de erro, ou None se deu certo."""
    try:
        os.startfile(path)  # type: ignore[attr-defined]  # so existe no Windows
        return None
    except AttributeError:
        return "Disponível apenas no Windows."
    except OSError as exc:
        return str(exc)
