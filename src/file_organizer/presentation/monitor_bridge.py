from __future__ import annotations

from PySide6.QtCore import QObject, Signal


class MonitorBridge(QObject):
    """Leva eventos da thread de monitoramento para a thread da interface (sinais Qt
    emitidos de outra thread sao entregues de forma segura na thread do receptor)."""

    organized = Signal(object, object)   # (WatchedFolder, OrganizationReport)
    failed = Signal(object, str)         # (WatchedFolder, mensagem)
