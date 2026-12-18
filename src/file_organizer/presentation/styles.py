from __future__ import annotations

from PySide6.QtWidgets import QProxyStyle, QStyle


class FileFlowStyle(QProxyStyle):
    """Fusion (aparencia consistente com o QSS) + dicas (tooltips) em ~0,5 s."""

    TOOLTIP_DELAY_MS = 500

    def __init__(self) -> None:
        super().__init__("Fusion")

    def styleHint(self, hint, option=None, widget=None, returnData=None):  # noqa: N802
        if hint == QStyle.StyleHint.SH_ToolTip_WakeUpDelay:
            return self.TOOLTIP_DELAY_MS
        return super().styleHint(hint, option, widget, returnData)
