from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AppSettings:
    backup_enabled: bool = False          # valor inicial do checkbox "fazer backup"
    backup_dir: str | None = None         # None = pasta padrao em %APPDATA%
    backup_max_gb: float = 5.0            # limite de tamanho por execucao
    backup_retention_days: int = 30       # backups mais antigos sao apagados
    theme: str = "auto"                   # auto (segue o Windows) | light | dark
    notify_on_auto: bool = True           # notificacao ao organizar automaticamente
    close_to_tray: bool = True            # fechar a janela mantem o monitoramento na bandeja
