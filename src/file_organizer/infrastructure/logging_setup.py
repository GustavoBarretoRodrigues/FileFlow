from __future__ import annotations

import logging
import os
import sqlite3
from logging.handlers import RotatingFileHandler
from pathlib import Path

from file_organizer.branding import DATA_DIR_NAME, LEGACY_DATA_DIR_NAME


def _rewrite_backup_paths(db_path: Path, old_dir: str, new_dir: str) -> None:
    """Apos renomear a pasta de dados, corrige os caminhos de backup guardados no banco."""
    if not db_path.exists():
        return
    conn = sqlite3.connect(db_path)
    try:
        with conn:
            conn.execute("UPDATE runs SET backup_dir = REPLACE(backup_dir, ?, ?) "
                         "WHERE backup_dir LIKE ?", (old_dir, new_dir, old_dir + "%"))
            conn.execute("UPDATE operations SET backup_path = REPLACE(backup_path, ?, ?) "
                         "WHERE backup_path LIKE ?", (old_dir, new_dir, old_dir + "%"))
    except sqlite3.Error:
        pass  # banco de versao antiga sem essas colunas: nada a corrigir
    finally:
        conn.close()


def migrate_legacy_data_dir(base: Path) -> bool:
    """FileOrganizer -> FileFlow (so se a nova ainda nao existir). Mantem historico e backups."""
    legacy, new = base / LEGACY_DATA_DIR_NAME, base / DATA_DIR_NAME
    if new.exists() or not legacy.exists():
        return False
    try:
        legacy.rename(new)
    except OSError:
        return False
    _rewrite_backup_paths(new / "data.db", str(legacy), str(new))
    return True


def app_data_dir() -> Path:
    override = os.environ.get("FILEFLOW_DATA_DIR")  # testes, autoteste e uso portatil
    if override:
        path = Path(override)
    else:
        base = Path(os.environ.get("APPDATA") or Path.home())
        migrate_legacy_data_dir(base)
        path = base / DATA_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def log_file_path() -> Path:
    return app_data_dir() / "fileflow.log"


def setup_logging() -> Path:
    path = log_file_path()
    handler = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=5, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    return path
