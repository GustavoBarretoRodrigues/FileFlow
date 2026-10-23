from __future__ import annotations

import logging
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from file_organizer.domain.errors import BackupLimitError
from file_organizer.domain.settings import AppSettings

log = logging.getLogger(__name__)
_STAMP = "%Y%m%d_%H%M%S"
_SAFETY_MARGIN = 1.1


class LocalBackupService:
    """Copia os arquivos para backups/<data_hora>/ antes de move-los.
    Estrutura relativa a pasta organizada e preservada."""

    def __init__(self, settings_provider: Callable[[], AppSettings], default_root: Path):
        self._settings = settings_provider
        self._default_root = default_root

    def root(self) -> Path:
        configured = self._settings().backup_dir
        return Path(configured) if configured else self._default_root

    def ensure_capacity(self, total_bytes: int) -> None:
        limit = int(self._settings().backup_max_gb * 1024 ** 3)
        if total_bytes > limit:
            raise BackupLimitError(
                f"O backup teria {total_bytes / 1024 ** 3:.2f} GB e o limite é "
                f"{limit / 1024 ** 3:.2f} GB. Desative o backup ou aumente o limite nas Configurações.")
        root = self.root()
        root.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(root).free
        if free < total_bytes * _SAFETY_MARGIN:
            raise BackupLimitError("Espaço em disco insuficiente para o backup.")

    def begin(self, started_at: datetime) -> Path:
        base = self.root() / started_at.strftime(_STAMP)
        directory, n = base, 1
        while directory.exists():
            n += 1
            directory = Path(f"{base}_{n}")
        directory.mkdir(parents=True)
        return directory

    def backup_file(self, src: Path, source_root: Path, backup_dir: Path) -> Path:
        try:
            relative = src.relative_to(source_root)
        except ValueError:
            relative = Path(src.name)
        target = backup_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        counter, stem, suffix = 1, target.stem, target.suffix
        while target.exists():
            target = target.with_name(f"{stem} ({counter}){suffix}")
            counter += 1
        shutil.copy2(str(src), str(target))
        if target.stat().st_size != src.stat().st_size:
            target.unlink(missing_ok=True)
            raise OSError("Backup corrompido: tamanhos diferentes.")
        return target

    def purge_older_than(self, days: int) -> int:
        root = self.root()
        if not root.exists():
            return 0
        cutoff = datetime.now() - timedelta(days=days)
        removed = 0
        for child in root.iterdir():
            if not child.is_dir():
                continue
            try:
                created = datetime.strptime(child.name[:15], _STAMP)
            except ValueError:
                continue  # nao e uma pasta de backup nossa: nunca apagar
            if created < cutoff:
                shutil.rmtree(child, ignore_errors=True)
                removed += 1
                log.info("Backup antigo removido: %s", child)
        return removed
