from __future__ import annotations

from PySide6.QtGui import QIcon

from file_organizer.resources import resource_path


def load_app_icon() -> QIcon:
    return QIcon(str(resource_path("assets/fileflow.ico")))
