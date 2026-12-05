from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication, QMenu, QStyle, QSystemTrayIcon, QWidget


class TrayController(QObject):
    """Icone na bandeja: abrir, pausar/retomar monitoramento e sair."""

    def __init__(self, window: QWidget, on_open: Callable[[], None],
                 on_monitoring_toggled: Callable[[bool], None], on_quit: Callable[[], None]):
        super().__init__(window)
        icon = QApplication.windowIcon()
        if icon.isNull():  # sem o icone do app (ex.: execucao parcial): usa o padrao do sistema
            icon = QApplication.style().standardIcon(QStyle.StandardPixmap.SP_DirIcon)
        self._on_open = on_open
        self._tray = QSystemTrayIcon(icon, window)
        self._tray.setToolTip("FileFlow")
        self._menu = QMenu()
        self._menu.addAction("Abrir FileFlow").triggered.connect(lambda: on_open())
        self._monitor_action = self._menu.addAction("Monitoramento ativo")
        self._monitor_action.setCheckable(True)
        self._monitor_action.toggled.connect(on_monitoring_toggled)
        self._menu.addSeparator()
        self._menu.addAction("Sair").triggered.connect(lambda: on_quit())
        self._tray.setContextMenu(self._menu)
        self._tray.activated.connect(self._on_activated)
        self._tray.show()

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self._on_open()

    def set_monitoring(self, active: bool) -> None:
        self._monitor_action.blockSignals(True)
        self._monitor_action.setChecked(active)
        self._monitor_action.blockSignals(False)

    def notify(self, text: str, warning: bool = False) -> None:
        icon = (QSystemTrayIcon.MessageIcon.Warning if warning
                else QSystemTrayIcon.MessageIcon.Information)
        self._tray.showMessage("FileFlow", text, icon, 6000)
