import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from file_organizer.application.history_service import HistoryService
from file_organizer.application.undo import UndoRunUseCase
from file_organizer.application.use_cases import (
    OrganizeFolderUseCase, OrganizeRequest, ScanOptions,
)
from file_organizer.domain.entities import OperationStatus
from file_organizer.domain.errors import BackupLimitError, UndoError
from file_organizer.domain.history import UndoOutcome
from file_organizer.domain.settings import AppSettings
from file_organizer.domain.strategies import ByExtensionStrategy
from file_organizer.infrastructure.backup import LocalBackupService
from file_organizer.infrastructure.database import (
    SCHEMA, Database, SqliteRunRepository, SqliteSettingsRepository,
)
from file_organizer.infrastructure.filesystem import LocalFileSystem


class Env:
    def __init__(self, tmp_path: Path, settings: AppSettings | None = None, backup_cls=LocalBackupService):
        self.work = tmp_path / "work"
        self.work.mkdir()
        self.bk_root = tmp_path / "bk"
        self.settings = settings or AppSettings(backup_dir=str(self.bk_root))
        self.fs = LocalFileSystem()
        self.repo = SqliteRunRepository(Database(":memory:"))
        self.backup = backup_cls(lambda: self.settings, self.bk_root)
        self.organize = OrganizeFolderUseCase(self.fs, ByExtensionStrategy(), self.repo, self.backup)
        self.undo = UndoRunUseCase(self.fs, self.repo)

    def touch(self, rel, content="x"):
        p = self.work / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        return p

    def run(self, **kw):
        return self.organize.execute(OrganizeRequest(self.work, **kw))


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


def test_undo_restores_files_and_removes_empty_folders(env):
    env.touch("a.pdf", "A")
    env.touch("b.jpg", "B")
    report = env.run()
    assert (env.work / "PDF" / "a.pdf").exists()
    result = env.undo.execute(report.run_id)
    assert result.restored == 2 and result.errors == 0 and result.fully_undone
    assert (env.work / "a.pdf").read_text() == "A" and (env.work / "b.jpg").read_text() == "B"
    assert not (env.work / "PDF").exists() and not (env.work / "JPG").exists()
    assert env.repo.get_run(report.run_id).undone_at is not None


def test_cannot_undo_twice_or_dry_run_or_unknown(env):
    env.touch("a.pdf")
    report = env.run()
    env.undo.execute(report.run_id)
    with pytest.raises(UndoError):
        env.undo.execute(report.run_id)
    dry = env.run(dry_run=True)
    with pytest.raises(UndoError):
        env.undo.execute(dry.run_id)
    with pytest.raises(UndoError):
        env.undo.execute(9999)


def test_occupied_original_is_never_overwritten(env):
    env.touch("a.pdf", "ORIGINAL")
    report = env.run()
    env.touch("a.pdf", "NOVO ARQUIVO DO USUARIO")  # alguem recriou o nome original
    result = env.undo.execute(report.run_id)
    assert result.renamed == 1
    assert (env.work / "a.pdf").read_text() == "NOVO ARQUIVO DO USUARIO"
    assert (env.work / "a (1).pdf").read_text() == "ORIGINAL"


def test_missing_file_without_backup_is_reported(tmp_path):
    env = Env(tmp_path)
    env.touch("a.pdf")
    report = env.run(backup=False)
    (env.work / "PDF" / "a.pdf").unlink()
    result = env.undo.execute(report.run_id)
    assert result.missing == 1 and result.restored == 0 and result.fully_undone


def test_missing_file_is_restored_from_backup(env):
    env.touch("a.pdf", "CONTEUDO")
    report = env.run(backup=True)
    assert report.backup_dir is not None and report.backup_dir.exists()
    (env.work / "PDF" / "a.pdf").unlink()  # usuario apagou o arquivo movido
    result = env.undo.execute(report.run_id)
    assert result.from_backup == 1
    assert (env.work / "a.pdf").read_text() == "CONTEUDO"


def test_undo_recreates_removed_parent_folders(env):
    env.touch("proj/deep/c.jpg", "IMG")
    report = env.run(scan=ScanOptions(True), remove_empty_dirs=True)
    assert not (env.work / "proj").exists()
    env.undo.execute(report.run_id)
    assert (env.work / "proj" / "deep" / "c.jpg").read_text() == "IMG"


def test_cancelled_undo_is_partial_then_can_be_finished(env):
    for n in ("a.pdf", "b.pdf", "c.pdf"):
        env.touch(n)
    report = env.run()
    calls = {"n": 0}

    def cancel_after_first():
        calls["n"] += 1
        return calls["n"] > 1

    partial = env.undo.execute(report.run_id, should_cancel=cancel_after_first)
    assert partial.cancelled and partial.restored == 1 and not partial.fully_undone
    run = env.repo.get_run(report.run_id)
    assert run.undone_at is None and run.pending_undo == 2 and run.can_undo
    assert run.situation == "Parcialmente desfeita"
    final = env.undo.execute(report.run_id)
    assert final.restored == 2 and final.fully_undone
    assert sorted(p.name for p in env.work.iterdir()) == ["a.pdf", "b.pdf", "c.pdf"]


def test_backup_preserves_structure_and_content(env):
    env.touch("proj/x.pdf", "PDFDATA")
    report = env.run(backup=True, scan=ScanOptions(True))
    copy = report.backup_dir / "proj" / "x.pdf"
    assert copy.read_text() == "PDFDATA"
    assert report.operations[0].backup_path == copy


def test_failed_backup_prevents_the_move(tmp_path):
    class FlakyBackup(LocalBackupService):
        def backup_file(self, src, source_root, backup_dir):
            if src.name == "bad.pdf":
                raise OSError("disco com problema")
            return super().backup_file(src, source_root, backup_dir)

    env = Env(tmp_path, backup_cls=FlakyBackup)
    env.touch("bad.pdf")
    env.touch("good.jpg")
    report = env.run(backup=True)
    assert (env.work / "bad.pdf").exists()                 # nao foi movido
    assert (env.work / "JPG" / "good.jpg").exists()
    assert report.errors == 1 and report.moved == 1


def test_backup_limit_blocks_before_any_move(tmp_path):
    settings = AppSettings(backup_dir=str(tmp_path / "bk"), backup_max_gb=0.000001)  # ~1 KB
    env = Env(tmp_path, settings)
    env.touch("grande.pdf", "x" * 5000)
    with pytest.raises(BackupLimitError):
        env.run(backup=True)
    assert (env.work / "grande.pdf").exists()


def test_purge_removes_only_old_backup_folders(env):
    old = env.bk_root / "20000101_000000"
    recent = env.bk_root / datetime.now().strftime("%Y%m%d_%H%M%S")
    other = env.bk_root / "minhas_fotos"
    for d in (old, recent, other):
        d.mkdir(parents=True)
        (d / "f.txt").write_text("x")
    assert env.backup.purge_older_than(30) == 1
    assert not old.exists() and recent.exists() and other.exists()


def test_history_hides_dry_runs_by_default_and_delete_cascades(env):
    env.touch("a.pdf")
    env.run(dry_run=True)
    real = env.run()
    history = HistoryService(env.repo)
    assert [r.id for r in history.list_runs()] == [real.run_id]
    assert len(history.list_runs(include_dry_runs=True)) == 2
    assert len(history.operations(real.run_id)) == 1
    history.delete_run(real.run_id)
    assert history.get_run(real.run_id) is None and history.operations(real.run_id) == []


def test_operations_store_paths_and_status(env):
    env.touch("a.pdf")
    report = env.run(backup=True)
    op = env.repo.list_operations(report.run_id)[0]
    assert op.status == OperationStatus.MOVED.value
    assert op.original_path == env.work / "a.pdf" and op.new_path == env.work / "PDF" / "a.pdf"
    assert op.backup_path is not None and op.undo_status is None


def test_migration_upgrades_old_database_and_keeps_data(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)  # esquema das fases anteriores (sem colunas da Fase 5)
    conn.execute(
        "INSERT INTO runs (source_folder, strategy, dry_run, started_at, total_files, moved,"
        " skipped, errors, status) VALUES ('C:/x','by_extension',0,'2026-01-01T10:00:00',1,1,0,0,'completed')")
    conn.commit()
    conn.close()
    repo = SqliteRunRepository(Database(path))
    runs = repo.list_runs()
    assert len(runs) == 1 and runs[0].undone_at is None and runs[0].pending_undo == 0
    Database(path)  # reabrir e idempotente
    assert sqlite3.connect(path).execute("PRAGMA user_version").fetchone()[0] == 3


def test_settings_roundtrip_clamp_and_corruption(tmp_path):
    db = Database(":memory:")
    repo = SqliteSettingsRepository(db)
    assert repo.load() == AppSettings()
    repo.save(AppSettings(True, "D:/bk", 12.5, 45))
    assert repo.load() == AppSettings(True, "D:/bk", 12.5, 45)
    repo.save(AppSettings(True, None, 9999.0, 0))
    loaded = repo.load()
    assert loaded.backup_max_gb == 500.0 and loaded.backup_retention_days == 1
    conn = db.connect()
    conn.execute("UPDATE settings SET value = '{nao json' WHERE key = ?", (SqliteSettingsRepository.KEY,))
    conn.commit()
    assert repo.load() == AppSettings()


def test_theme_setting_roundtrip_and_invalid_value_falls_back_to_auto():
    db = Database(":memory:")
    repo = SqliteSettingsRepository(db)
    assert repo.load().theme == "auto"
    repo.save(AppSettings(theme="dark"))
    assert repo.load().theme == "dark"
    conn = db.connect()
    conn.execute("UPDATE settings SET value = replace(value, '\"dark\"', '\"neon\"') WHERE key = ?",
                 (SqliteSettingsRepository.KEY,))
    conn.commit()
    assert repo.load().theme == "auto"
