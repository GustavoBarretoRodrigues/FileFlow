import os
import sqlite3
from pathlib import Path

from file_organizer.branding import DATA_DIR_NAME, LEGACY_DATA_DIR_NAME
from file_organizer.infrastructure.database import Database
from file_organizer.infrastructure.logging_setup import app_data_dir, migrate_legacy_data_dir


def make_legacy(base: Path) -> Path:
    legacy = base / LEGACY_DATA_DIR_NAME
    legacy.mkdir()
    Database(legacy / "data.db")
    (legacy / "categories.json").write_text("{}")
    conn = sqlite3.connect(legacy / "data.db")
    backup = legacy / "backups" / "20260101_100000"
    conn.execute(
        "INSERT INTO runs (source_folder, strategy, dry_run, started_at, total_files, moved, skipped,"
        " errors, status, backup_dir) VALUES ('C:/x','by_extension',0,'2026-01-01T10:00:00',1,1,0,0,'completed',?)",
        (str(backup),))
    conn.execute(
        "INSERT INTO operations (run_id, original_path, status, executed_at, backup_path)"
        " VALUES (1,'C:/x/a.pdf','moved','2026-01-01T10:00:00',?)", (str(backup / "a.pdf"),))
    conn.commit()
    conn.close()
    return legacy


def test_legacy_folder_is_renamed_and_backup_paths_follow(tmp_path):
    legacy = make_legacy(tmp_path)
    assert migrate_legacy_data_dir(tmp_path) is True
    new = tmp_path / DATA_DIR_NAME
    assert new.is_dir() and not legacy.exists() and (new / "categories.json").exists()
    conn = sqlite3.connect(new / "data.db")
    run_dir = conn.execute("SELECT backup_dir FROM runs").fetchone()[0]
    op_path = conn.execute("SELECT backup_path FROM operations").fetchone()[0]
    conn.close()
    assert run_dir.startswith(str(new)) and op_path.startswith(str(new))
    assert LEGACY_DATA_DIR_NAME not in run_dir + op_path


def test_no_migration_when_new_folder_already_exists_or_no_legacy(tmp_path):
    assert migrate_legacy_data_dir(tmp_path) is False          # nada a migrar
    legacy = make_legacy(tmp_path)
    (tmp_path / DATA_DIR_NAME).mkdir()
    assert migrate_legacy_data_dir(tmp_path) is False          # nunca mistura com a pasta nova
    assert legacy.exists()


def test_data_dir_override_for_tests_and_selftest(tmp_path):
    target = tmp_path / "meus_dados"
    os.environ["FILEFLOW_DATA_DIR"] = str(target)
    try:
        assert app_data_dir() == target and target.is_dir()
    finally:
        del os.environ["FILEFLOW_DATA_DIR"]
