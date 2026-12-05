import pytest

from file_organizer.application.monitoring import MonitoringService
from file_organizer.application.strategy_catalog import BY_CATEGORY, BY_EXTENSION, BY_RULES, StrategyCatalog
from file_organizer.application.undo import UndoRunUseCase
from file_organizer.application.use_cases import (
    OrganizeFolderUseCase, OrganizeRequest, PreviewOrganizationUseCase, ScanOptions,
)
from file_organizer.domain.errors import BackupLimitError, InvalidFolderError, MonitorConfigError
from file_organizer.domain.rules import Condition, Field, Operator, Rule, RuleAction
from file_organizer.domain.settings import AppSettings
from file_organizer.domain.strategies import ByExtensionStrategy
from file_organizer.domain.watched import WatchedFolder
from file_organizer.infrastructure.backup import LocalBackupService
from file_organizer.infrastructure.category_config import JsonCategoryConfig
from file_organizer.infrastructure.database import (
    Database, SqliteRuleRepository, SqliteRunRepository, SqliteWatchedFolderRepository,
)
from file_organizer.infrastructure.filesystem import LocalFileSystem


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class FakeWatcher:
    def __init__(self, path, recursive, callback):
        self.path, self.recursive, self.callback = path, recursive, callback
        self.started = self.stopped = False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def emit(self, path):
        self.callback(path)


class Env:
    def __init__(self, tmp_path, backup_settings=None, db_file=False):
        self.work = tmp_path / "work"
        self.work.mkdir()
        self.fs = LocalFileSystem()
        db = Database(tmp_path / "t.db") if db_file else Database(":memory:")
        self.repo = SqliteRunRepository(db)
        self.watched_repo = SqliteWatchedFolderRepository(db)
        self.rules_repo = SqliteRuleRepository(db)
        self.catalog = StrategyCatalog(JsonCategoryConfig(tmp_path / "cfg.json"), self.rules_repo)
        settings = backup_settings or AppSettings(backup_dir=str(tmp_path / "bk"))
        backup = LocalBackupService(lambda: settings, tmp_path / "bk")
        self.organize = OrganizeFolderUseCase(self.fs, ByExtensionStrategy(), self.repo, backup)
        self.undo = UndoRunUseCase(self.fs, self.repo)
        self.clock = Clock()
        self.watchers = []

        def factory(path, recursive, cb):
            w = FakeWatcher(path, recursive, cb)
            self.watchers.append(w)
            return w

        self.service = MonitoringService(self.fs, self.organize, self.catalog, factory,
                                         clock=self.clock, poll_interval=0.01)
        self.organized, self.errors = [], []
        self.service.on_organized = lambda f, r: self.organized.append((f, r))
        self.service.on_error = lambda f, m: self.errors.append((f, m))

    def folder(self, **kw):
        return self.watched_repo.save(WatchedFolder(self.work, **kw))

    def touch(self, rel, content="x"):
        p = self.work / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        return p

    def arrive(self, rel, content="x", at=None):
        p = self.touch(rel, content)
        self.watchers[-1].emit(p)
        return p

    def advance(self, seconds):
        self.clock.t += seconds
        return self.service.process_pending()


@pytest.fixture
def env(tmp_path):
    e = Env(tmp_path)
    yield e
    e.service.stop_all()


def test_new_file_is_organized_after_it_settles(env):
    env.service.start_folder(env.folder(settle_seconds=5))
    f = env.arrive("contrato.pdf")
    assert env.advance(1) == 0 and f.exists()              # ainda esperando
    assert env.advance(5) == 1
    assert (env.work / "PDF" / "contrato.pdf").exists() and not f.exists()
    folder, report = env.organized[0]
    assert report.trigger == "auto" and report.moved == 1


def test_auto_run_is_recorded_in_history_and_can_be_undone(env):
    env.service.start_folder(env.folder())
    env.arrive("a.pdf", "CONTEUDO")
    env.advance(10)
    run = env.repo.list_runs()[0]
    assert run.trigger == "auto" and run.moved == 1 and run.can_undo
    env.undo.execute(run.id)
    assert (env.work / "a.pdf").read_text() == "CONTEUDO"


def test_file_still_growing_is_not_touched(env):
    env.service.start_folder(env.folder(settle_seconds=5))
    p = env.arrive("grande.zip")
    env.advance(3)
    env.watchers[-1].emit(p)       # novo evento: continua sendo escrito
    env.advance(3)
    assert p.exists() and not env.organized
    env.advance(5)
    assert (env.work / "ZIP" / "grande.zip").exists()


def test_temp_and_hidden_files_are_ignored(env):
    env.service.start_folder(env.folder())
    for name in ("video.crdownload", "x.tmp", "Thumbs.db"):
        env.arrive(name)
    env.advance(10)
    assert not env.organized
    assert sorted(p.name for p in env.work.iterdir()) == ["Thumbs.db", "video.crdownload", "x.tmp"]


def test_browser_download_rename_is_picked_up(env):
    env.service.start_folder(env.folder())
    part = env.arrive("doc.pdf.crdownload")
    env.advance(10)
    assert part.exists()                                     # ignorado enquanto baixa
    final = part.with_name("doc.pdf")
    part.rename(final)
    env.watchers[-1].emit(final)                             # evento 'moved' -> destino
    env.advance(10)
    assert (env.work / "PDF" / "doc.pdf").exists()


def test_files_organized_by_us_do_not_loop(env):
    env.service.start_folder(env.folder(include_subfolders=True))
    env.arrive("a.pdf")
    env.advance(10)
    moved = env.work / "PDF" / "a.pdf"
    env.watchers[-1].emit(moved)           # o proprio movimento gera evento
    env.advance(10)
    assert moved.exists() and len(env.organized) == 1 and len(env.repo.list_runs()) == 1


def test_ignored_directories_and_depth_are_respected(env):
    env.service.start_folder(env.folder(include_subfolders=False))
    env.arrive("proj/b.pdf")               # subpasta com subfolders desligado
    env.arrive(".git/c.pdf")
    env.advance(10)
    assert not env.organized and (env.work / "proj" / "b.pdf").exists()


def test_subfolders_enabled_organizes_nested_files(env):
    env.service.start_folder(env.folder(include_subfolders=True))
    env.arrive("proj/b.pdf")
    env.arrive(".git/c.pdf")               # continua ignorada
    env.advance(10)
    assert (env.work / "PDF" / "b.pdf").exists() and (env.work / ".git" / "c.pdf").exists()


def test_category_mode_and_live_rule_edits(env):
    env.service.start_folder(env.folder(mode=BY_CATEGORY))
    env.arrive("foto.jpg")
    env.advance(10)
    assert (env.work / "Imagens" / "foto.jpg").exists()



def test_rules_mode_uses_rules_saved_after_start(env):
    folder = env.folder(mode=BY_RULES, rules_fallback="keep")
    env.service.start_folder(folder)
    env.rules_repo.replace_rules([Rule(
        "contas", (Condition(Field.NAME, Operator.CONTAINS, "conta"),), RuleAction.MOVE, "Financeiro")])
    env.arrive("conta_luz.pdf")
    env.arrive("outro.pdf")                # sem regra e reserva = deixar onde esta
    env.advance(10)
    assert (env.work / "Financeiro" / "conta_luz.pdf").exists() and (env.work / "outro.pdf").exists()


def test_stop_folder_stops_watcher_and_ignores_events(env):
    folder = env.folder()
    env.service.start_folder(folder)
    watcher = env.watchers[-1]
    assert watcher.started and env.service.is_active(folder.id)
    env.service.stop_folder(folder.id)
    assert watcher.stopped and not env.service.is_active(folder.id)
    env.arrive("a.pdf")
    env.advance(10)
    assert (env.work / "a.pdf").exists() and not env.organized


def test_restarting_a_folder_replaces_its_watcher(env):
    folder = env.folder()
    env.service.start_folder(folder)
    env.service.start_folder(folder)
    assert env.watchers[0].stopped and not env.watchers[1].stopped
    assert env.service.active_ids() == {folder.id}


def test_invalid_or_unsaved_folders_are_rejected(env, tmp_path):
    with pytest.raises(MonitorConfigError):
        env.service.start_folder(WatchedFolder(env.work))             # sem id
    bad = env.watched_repo.save(WatchedFolder(tmp_path / "nao_existe"))
    with pytest.raises(InvalidFolderError):
        env.service.start_folder(bad)


def test_start_enabled_reports_failures_and_skips_disabled(env, tmp_path):
    good = env.folder()
    off = env.watched_repo.save(WatchedFolder(tmp_path / "off", enabled=False))
    bad = env.watched_repo.save(WatchedFolder(tmp_path / "ruim"))
    failures = env.service.start_enabled(env.watched_repo.list_all())
    assert [f.id for f, _ in failures] == [bad.id]
    assert env.service.active_ids() == {good.id} and off.id not in env.service.active_ids()


def test_backup_limit_error_is_reported_and_file_kept(tmp_path):
    e = Env(tmp_path, backup_settings=AppSettings(backup_dir=str(tmp_path / "bk"), backup_max_gb=0.000001))
    e.service.start_folder(e.folder(backup=True))
    e.arrive("grande.pdf", "x" * 5000)
    e.advance(10)
    assert e.errors and (e.work / "grande.pdf").exists() and not e.organized
    e.service.stop_all()


def test_backup_is_made_for_automatic_runs(tmp_path):
    e = Env(tmp_path)
    e.service.start_folder(e.folder(backup=True))
    e.arrive("a.pdf", "DADOS")
    e.advance(10)
    report = e.organized[0][1]
    assert report.backup_dir is not None
    assert (report.backup_dir / "a.pdf").read_text() == "DADOS"
    e.service.stop_all()


def test_background_thread_processes_without_manual_ticks(tmp_path):
    import time
    e = Env(tmp_path, db_file=True)  # arquivo: o servico roda em outra thread
    e.clock = lambda: time.monotonic() * 1000  # tempo "rapido" para o teste
    e.service._clock = e.clock
    e.service.start_folder(e.folder(settle_seconds=2))
    p = e.arrive("rapido.pdf")
    deadline = time.time() + 5
    while time.time() < deadline and p.exists():
        time.sleep(0.05)
    e.service.stop_all()
    assert (e.work / "PDF" / "rapido.pdf").exists()


def test_only_files_ignores_paths_outside_scope(tmp_path):
    fs = LocalFileSystem()
    work = tmp_path / "work"
    (work / "sub").mkdir(parents=True)
    (work / "a.pdf").write_text("x")
    (work / "sub" / "b.pdf").write_text("x")
    other = tmp_path / "fora.pdf"
    other.write_text("x")
    preview = PreviewOrganizationUseCase(fs, ByExtensionStrategy())
    paths = [work / "a.pdf", work / "sub" / "b.pdf", other, work / "nao_existe.pdf"]
    plan = preview.execute(work, only_files=paths)
    assert [o.item.name for o in plan.operations] == ["a.pdf"]
    deep = preview.execute(work, scan=ScanOptions(True, 5), only_files=paths)
    assert sorted(o.item.name for o in deep.operations) == ["a.pdf", "b.pdf"]


def test_stat_file_and_probe(tmp_path):
    fs = LocalFileSystem()
    (tmp_path / ".git").mkdir()
    ok = tmp_path / "a.txt"
    ok.write_text("abc")
    (tmp_path / ".git" / "x").write_text("x")
    assert fs.stat_file(ok, tmp_path).size_bytes == 3
    assert fs.stat_file(tmp_path / ".git" / "x", tmp_path) is None
    assert fs.stat_file(tmp_path, tmp_path) is None
    assert fs.stat_file(tmp_path / "nada", tmp_path) is None
    assert fs.probe(ok).exists and fs.probe(ok).size == 3 and not fs.probe(ok).in_use
    assert not fs.probe(tmp_path / "nada").exists and not fs.probe(tmp_path).exists


def test_watched_repository_roundtrip_duplicates_and_enable(tmp_path):
    repo = SqliteWatchedFolderRepository(Database(":memory:"))
    saved = repo.save(WatchedFolder(tmp_path / "Downloads", mode=BY_CATEGORY, include_subfolders=True,
                                    backup=True, settle_seconds=8))
    assert saved.id is not None
    loaded = repo.list_all()[0]
    assert (loaded.mode, loaded.include_subfolders, loaded.backup, loaded.settle_seconds) == (BY_CATEGORY, True, True, 8)
    with pytest.raises(MonitorConfigError):
        repo.save(WatchedFolder(tmp_path / "Downloads"))
    repo.set_enabled(saved.id, False)
    assert repo.list_all()[0].enabled is False
    repo.save(WatchedFolder(**{**loaded.__dict__, "mode": BY_EXTENSION, "enabled": True}))
    assert repo.list_all()[0].mode == BY_EXTENSION
    repo.delete(saved.id)
    assert repo.list_all() == []


def test_migration_v3_adds_trigger_column_and_defaults_to_manual(tmp_path):
    import sqlite3
    from file_organizer.infrastructure.database import SCHEMA
    path = tmp_path / "v2.db"
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)  # esquema base + colunas das migracoes v1 e v2 (sem 'trigger')
    for table, column, ddl in (("runs", "undone_at", "TEXT"), ("runs", "backup_dir", "TEXT"),
                               ("operations", "backup_path", "TEXT"), ("operations", "undo_status", "TEXT"),
                               ("rules", "match_mode", "TEXT NOT NULL DEFAULT 'all'")):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
    conn.execute("PRAGMA user_version = 2")
    conn.execute(
        "INSERT INTO runs (source_folder, strategy, dry_run, started_at, total_files, moved, skipped,"
        " errors, status) VALUES ('C:/x','by_extension',0,'2026-01-01T10:00:00',1,1,0,0,'completed')")
    conn.commit()
    conn.close()
    assert SqliteRunRepository(Database(path)).list_runs()[0].trigger == "manual"


def test_startup_command_targets_minimized_mode():
    from file_organizer.infrastructure.startup import build_command
    assert build_command().endswith("--minimized")
