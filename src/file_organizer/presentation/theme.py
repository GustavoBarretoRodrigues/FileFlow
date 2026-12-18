"""Tema claro/escuro centralizado (QSS + paleta). A parte pura nao importa o Qt."""
from __future__ import annotations

from pathlib import Path
from string import Template

THEME_MODES = ("auto", "light", "dark")

PALETTES: dict[str, dict[str, str]] = {
    "light": {
        "bg": "#F3F4F6", "card": "#FFFFFF", "border": "#E5E7EB", "border_strong": "#D1D5DB",
        "text": "#111827", "muted": "#6B7280", "disabled": "#9CA3AF",
        "input_bg": "#FFFFFF", "input_border": "#D1D5DB", "focus": "#3B82F6",
        "primary": "#2563EB", "primary_hover": "#1D4ED8", "primary_pressed": "#1E40AF",
        "primary_text": "#FFFFFF", "primary_disabled": "#BFD3F8", "primary_disabled_text": "#F3F6FD",
        "btn": "#FFFFFF", "btn_hover": "#F3F4F6", "btn_pressed": "#E5E7EB", "btn_disabled": "#F3F4F6",
        "header_bg": "#F9FAFB", "alt_row": "#F9FAFB", "selection": "#DBEAFE", "scroll": "#D1D5DB",
    },
    "dark": {
        "bg": "#181C20", "card": "#242A32", "border": "#323A45", "border_strong": "#3E4856",
        "text": "#E5E7EB", "muted": "#9CA3AF", "disabled": "#6B7280",
        "input_bg": "#1E2329", "input_border": "#3E4856", "focus": "#60A5FA",
        "primary": "#3B82F6", "primary_hover": "#60A5FA", "primary_pressed": "#2563EB",
        "primary_text": "#FFFFFF", "primary_disabled": "#2B4A7A", "primary_disabled_text": "#8FA6C8",
        "btn": "#2B323C", "btn_hover": "#343D49", "btn_pressed": "#3C4654", "btn_disabled": "#222830",
        "header_bg": "#2B323C", "alt_row": "#20262D", "selection": "#1E3A5F", "scroll": "#46505E",
    },
}

_QSS = Template("""
QWidget { color: $text; font-size: 10pt; }
QMainWindow, QDialog { background: $bg; }
QWidget#root { background: $bg; }
QLabel { background: transparent; }
QLabel[role="heading"] { font-size: 15pt; font-weight: 600; }
QLabel[role="title"] { font-size: 11pt; font-weight: 600; }
QLabel[role="subtitle"] { font-size: 10pt; font-weight: 600; }
QLabel[role="hint"] { color: $muted; font-size: 9pt; }

QFrame#card { background: $card; border: 1px solid $border; border-radius: 12px; }
QFrame#divider { background: $border; border: none; min-height: 1px; max-height: 1px; }

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background: $input_bg; border: 1px solid $input_border; border-radius: 8px;
    padding: 5px 10px; min-height: 22px;
    selection-background-color: $selection; selection-color: $text;
}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border: 1px solid $focus; }
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {
    color: $disabled; background: $btn_disabled;
}
QComboBox::drop-down { border: none; width: 26px; }
QComboBox::down-arrow { image: url("$chevron_down"); width: 12px; height: 12px; }
QComboBox QAbstractItemView {
    background: $card; border: 1px solid $border; outline: 0;
    selection-background-color: $selection; selection-color: $text;
}
QSpinBox::up-button, QDoubleSpinBox::up-button {
    subcontrol-origin: border; subcontrol-position: top right; width: 22px; border: none; background: transparent;
}
QSpinBox::down-button, QDoubleSpinBox::down-button {
    subcontrol-origin: border; subcontrol-position: bottom right; width: 22px; border: none; background: transparent;
}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow { image: url("$chevron_up"); width: 10px; height: 10px; }
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow { image: url("$chevron_down"); width: 10px; height: 10px; }

QPushButton {
    background: $btn; border: 1px solid $border_strong; border-radius: 8px;
    padding: 6px 16px; min-height: 22px;
}
QPushButton:hover { background: $btn_hover; }
QPushButton:pressed { background: $btn_pressed; }
QPushButton:focus { border: 1px solid $focus; }
QPushButton:disabled { color: $disabled; background: $btn_disabled; border: 1px solid $border; }
QPushButton[primary="true"] {
    background: $primary; border: 1px solid $primary; color: $primary_text; font-weight: 600;
}
QPushButton[primary="true"]:hover { background: $primary_hover; border: 1px solid $primary_hover; }
QPushButton[primary="true"]:pressed { background: $primary_pressed; border: 1px solid $primary_pressed; }
QPushButton[primary="true"]:disabled {
    background: $primary_disabled; border: 1px solid $primary_disabled; color: $primary_disabled_text;
}
QPushButton[iconOnly="true"] { padding: 6px 10px; }

QToolButton[role="disclosure"] {
    background: transparent; border: none; color: $muted; padding: 4px 2px; text-align: left;
}
QToolButton[role="disclosure"]:hover { color: $text; }

QCheckBox { background: transparent; spacing: 8px; }
QCheckBox:disabled { color: $disabled; }
QCheckBox::indicator {
    width: 18px; height: 18px; border-radius: 5px;
    border: 1px solid $input_border; background: $input_bg;
}
QCheckBox::indicator:hover { border: 1px solid $focus; }
QCheckBox::indicator:checked { background: $primary; border: 1px solid $primary; image: url("$check"); }
QCheckBox::indicator:disabled { background: $btn_disabled; border: 1px solid $border; }

QTableWidget, QTableView, QListWidget {
    background: $card; alternate-background-color: $alt_row; border: 1px solid $border;
    border-radius: 8px; gridline-color: transparent; outline: 0;
    selection-background-color: $selection; selection-color: $text;
}
QTableWidget::item, QTableView::item { padding: 4px 8px; border: none; }
QTableWidget::item:selected, QTableView::item:selected { background: $selection; color: $text; }
QHeaderView { background: transparent; }
QHeaderView::section {
    background: $header_bg; color: $muted; border: none; border-bottom: 1px solid $border;
    padding: 8px 10px; font-weight: 600;
}
QTableCornerButton::section { background: $header_bg; border: none; }

QScrollBar:vertical { background: transparent; width: 12px; margin: 2px; }
QScrollBar::handle:vertical { background: $scroll; border-radius: 4px; min-height: 28px; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 2px; }
QScrollBar::handle:horizontal { background: $scroll; border-radius: 4px; min-width: 28px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0px; height: 0px; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QProgressBar {
    background: $input_bg; border: 1px solid $border; border-radius: 7px;
    text-align: center; min-height: 14px; max-height: 14px;
}
QProgressBar::chunk { background: $primary; border-radius: 6px; }

QMenuBar { background: $bg; }
QMenuBar::item { padding: 5px 10px; background: transparent; border-radius: 6px; }
QMenuBar::item:selected { background: $btn_hover; }
QMenu { background: $card; border: 1px solid $border; padding: 4px; }
QMenu::item { padding: 6px 26px 6px 14px; border-radius: 6px; }
QMenu::item:selected { background: $selection; color: $text; }
QMenu::separator { height: 1px; background: $border; margin: 4px 8px; }

QStatusBar { background: $bg; color: $muted; }
QStatusBar::item { border: none; }
QSplitter::handle { background: transparent; }
QToolTip {
    background: $card; color: $text; border: 1px solid $border_strong; border-radius: 6px; padding: 6px 8px;
}
""")


def resolve_theme(mode: str, system_is_dark: bool) -> str:
    if mode == "light":
        return "light"
    if mode == "dark":
        return "dark"
    return "dark" if system_is_dark else "light"


def _qss_path(path: Path) -> str:
    return str(path).replace("\\", "/")  # url() do QSS exige barras normais


def build_stylesheet(name: str, assets_dir: Path) -> str:
    """Folha de estilo completa do tema ('light' ou 'dark'). assets_dir contem check.png e chevron_*.png."""
    values = dict(PALETTES[name])
    values["check"] = _qss_path(assets_dir / "check.png")
    values["chevron_down"] = _qss_path(assets_dir / f"chevron_down_{name}.png")
    values["chevron_up"] = _qss_path(assets_dir / f"chevron_up_{name}.png")
    return _QSS.substitute(values)


def apply_theme(app, mode: str) -> str:
    """Aplica paleta + QSS ao aplicativo. Devolve o tema efetivo ('light'/'dark')."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPalette

    from file_organizer.resources import resource_path

    try:
        system_dark = app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except AttributeError:  # Qt antigo, sem colorScheme()
        system_dark = False
    name = resolve_theme(mode, system_dark)
    c = PALETTES[name]
    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: c["bg"], QPalette.ColorRole.WindowText: c["text"],
        QPalette.ColorRole.Base: c["input_bg"], QPalette.ColorRole.AlternateBase: c["alt_row"],
        QPalette.ColorRole.Text: c["text"], QPalette.ColorRole.Button: c["btn"],
        QPalette.ColorRole.ButtonText: c["text"], QPalette.ColorRole.Highlight: c["primary"],
        QPalette.ColorRole.HighlightedText: c["primary_text"], QPalette.ColorRole.ToolTipBase: c["card"],
        QPalette.ColorRole.ToolTipText: c["text"], QPalette.ColorRole.PlaceholderText: c["muted"],
        QPalette.ColorRole.Link: c["primary"],
    }
    for role, color in roles.items():
        palette.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(c["disabled"]))
    app.setPalette(palette)
    app.setStyleSheet(build_stylesheet(name, resource_path("assets/ui")))
    return name


class ThemeManager:
    """Guarda o modo escolhido (auto/claro/escuro) e reaplica quando o Windows muda de tema."""

    def __init__(self, app):
        self._app = app
        self.mode = "auto"
        self.current = "light"
        try:
            app.styleHints().colorSchemeChanged.connect(self._on_system_changed)
        except AttributeError:
            pass

    def set_mode(self, mode: str) -> str:
        self.mode = mode if mode in THEME_MODES else "auto"
        self.current = apply_theme(self._app, self.mode)
        return self.current

    def _on_system_changed(self, *_args) -> None:
        if self.mode == "auto":
            self.current = apply_theme(self._app, self.mode)


_manager: ThemeManager | None = None


def get_theme_manager() -> ThemeManager:
    global _manager
    if _manager is None:
        from PySide6.QtWidgets import QApplication
        _manager = ThemeManager(QApplication.instance())
    return _manager
