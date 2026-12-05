from __future__ import annotations

import sys
from pathlib import Path


def resource_path(relative: str) -> Path:
    """Localiza arquivos empacotados (assets/...) tanto no codigo-fonte quanto no executavel."""
    bundled = getattr(sys, "_MEIPASS", None)  # PyInstaller
    if bundled:
        return Path(bundled) / relative
    return Path(__file__).resolve().parents[2] / relative  # raiz do projeto
