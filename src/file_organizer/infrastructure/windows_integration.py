from __future__ import annotations

import sys

_mutex_handle = None  # precisa viver enquanto o processo viver


def set_app_user_model_id(app_id: str) -> None:
    """Faz o Windows tratar o app como 'FileFlow' (icone correto na barra de tarefas)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:
        pass


def acquire_installer_mutex(name: str) -> None:
    """Mutex nomeado: o instalador/desinstalador detecta o app aberto e pede para fecha-lo."""
    global _mutex_handle
    if sys.platform != "win32":
        return
    try:
        import ctypes
        _mutex_handle = ctypes.windll.kernel32.CreateMutexW(None, False, name)
    except Exception:
        pass
