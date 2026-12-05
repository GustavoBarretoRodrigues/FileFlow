from __future__ import annotations

import sys

from file_organizer.branding import LEGACY_STARTUP_VALUE, STARTUP_VALUE

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_VALUE_NAME = STARTUP_VALUE


def build_command() -> str:
    """Comando que inicia o app minimizado na bandeja."""
    if getattr(sys, "frozen", False):          # executavel gerado pelo PyInstaller
        return f'"{sys.executable}" --minimized'
    exe = sys.executable
    if exe.lower().endswith("python.exe"):     # sem janela de console
        exe = exe[:-len("python.exe")] + "pythonw.exe"
    return f'"{exe}" -m file_organizer.main --minimized'


class WindowsStartup:
    """Liga/desliga a inicializacao com o Windows (chave HKCU\\...\\Run, sem admin)."""

    @property
    def available(self) -> bool:
        return sys.platform == "win32"

    def is_enabled(self) -> bool:
        if not self.available:
            return False
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
                winreg.QueryValueEx(key, _VALUE_NAME)
                return True
        except OSError:
            return False

    def set_enabled(self, enabled: bool) -> None:
        if not self.available:
            raise OSError("Disponível apenas no Windows.")
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            try:  # remove o valor do nome antigo (desenvolvimento), se existir
                winreg.DeleteValue(key, LEGACY_STARTUP_VALUE)
            except FileNotFoundError:
                pass
            if enabled:
                winreg.SetValueEx(key, _VALUE_NAME, 0, winreg.REG_SZ, build_command())
            else:
                try:
                    winreg.DeleteValue(key, _VALUE_NAME)
                except FileNotFoundError:
                    pass
