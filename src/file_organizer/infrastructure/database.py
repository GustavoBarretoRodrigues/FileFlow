from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Sequence

from file_organizer.domain.errors import FileOrganizerError, MonitorConfigError
from file_organizer.domain.history import OperationRecord, RunRecord
from file_organizer.domain.report import OrganizationReport
from file_organizer.domain.rules import Condition, Connector, Field, Operator, Rule, RuleAction
from file_organizer.domain.settings import AppSettings
from file_organizer.domain.watched import WatchedFolder

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_folder TEXT NOT NULL,
  strategy TEXT NOT NULL DEFAULT 'by_extension',
  dry_run INTEGER NOT NULL DEFAULT 0,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  total_files INTEGER NOT NULL DEFAULT 0,
  moved INTEGER NOT NULL DEFAULT 0,
  skipped INTEGER NOT NULL DEFAULT 0,
  errors INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL CHECK(status IN ('running','completed','cancelled','failed'))
);
CREATE TABLE IF NOT EXISTS operations (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  original_path TEXT NOT NULL,
  new_path TEXT,
  extension TEXT,
  size_bytes INTEGER,
  status TEXT NOT NULL CHECK(status IN ('moved','skipped','error','planned')),
  error_msg TEXT,
  executed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_operations_run ON operations(run_id);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS watched_folders (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  path TEXT NOT NULL UNIQUE COLLATE NOCASE,
  mode TEXT NOT NULL DEFAULT 'by_extension',
  rules_fallback TEXT NOT NULL DEFAULT 'by_extension',
  include_subfolders INTEGER NOT NULL DEFAULT 0,
  backup INTEGER NOT NULL DEFAULT 0,
  enabled INTEGER NOT NULL DEFAULT 1,
  settle_seconds INTEGER NOT NULL DEFAULT 5
);
CREATE TABLE IF NOT EXISTS rules (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  priority INTEGER NOT NULL DEFAULT 100,
  condition_json TEXT NOT NULL,
  destination TEXT NOT NULL DEFAULT '',
  action TEXT NOT NULL DEFAULT 'move',
  enabled INTEGER NOT NULL DEFAULT 1
);
"""


SCHEMA_VERSION = 3


def _migrate(conn: sqlite3.Connection) -> None:
    """Migracoes sequenciais, controladas por PRAGMA user_version (idempotentes)."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version < 1:  # Fase 5: historico, desfazer e backup
        def add(table: str, column: str, ddl: str) -> None:
            cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
            if column not in cols:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
        add("runs", "undone_at", "TEXT")
        add("runs", "backup_dir", "TEXT")
        add("operations", "backup_path", "TEXT")
        add("operations", "undo_status", "TEXT")
        conn.execute("PRAGMA user_version = 1")
    if version < 2:  # regras com combinacao E / OU
        cols = {r[1] for r in conn.execute("PRAGMA table_info(rules)")}
        if "match_mode" not in cols:
            conn.execute("ALTER TABLE rules ADD COLUMN match_mode TEXT NOT NULL DEFAULT 'all'")
        conn.execute("PRAGMA user_version = 2")
    if version < 3:  # Fase 4: origem da execucao (manual/automatica)
        cols = {r[1] for r in conn.execute("PRAGMA table_info(runs)")}
        if "trigger" not in cols:
            conn.execute("ALTER TABLE runs ADD COLUMN trigger TEXT NOT NULL DEFAULT 'manual'")
        conn.execute("PRAGMA user_version = 3")
    conn.commit()


class Database:
    """Acesso ao SQLite. Em ':memory:' mantem uma unica conexao (testes).
    Em arquivo, abre uma conexao por operacao (seguro entre threads)."""

    def __init__(self, path: Path | str):
        self._path = str(path)
        self._shared = sqlite3.connect(":memory:") if self._path == ":memory:" else None
        conn = self.connect()
        conn.executescript(SCHEMA)
        _migrate(conn)
        self.release(conn)

    def connect(self) -> sqlite3.Connection:
        conn = self._shared or sqlite3.connect(self._path)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.row_factory = sqlite3.Row
        return conn

    def release(self, conn: sqlite3.Connection) -> None:
        if conn is not self._shared:
            conn.close()


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


_RUN_SELECT = (
    "SELECT r.*, (SELECT COUNT(*) FROM operations o WHERE o.run_id = r.id"
    " AND o.status = 'moved' AND o.undo_status IS NULL) AS pending_undo FROM runs r"
)


def _to_run(row: sqlite3.Row) -> RunRecord:
    return RunRecord(
        id=row["id"], source_folder=Path(row["source_folder"]), strategy=row["strategy"],
        dry_run=bool(row["dry_run"]), started_at=datetime.fromisoformat(row["started_at"]),
        finished_at=_dt(row["finished_at"]), total_files=row["total_files"],
        moved=row["moved"], skipped=row["skipped"], errors=row["errors"], status=row["status"],
        undone_at=_dt(row["undone_at"]),
        backup_dir=Path(row["backup_dir"]) if row["backup_dir"] else None,
        pending_undo=row["pending_undo"], trigger=row["trigger"])


def _to_operation(row: sqlite3.Row) -> OperationRecord:
    return OperationRecord(
        id=row["id"], run_id=row["run_id"], original_path=Path(row["original_path"]),
        new_path=Path(row["new_path"]) if row["new_path"] else None,
        backup_path=Path(row["backup_path"]) if row["backup_path"] else None,
        extension=row["extension"], size_bytes=row["size_bytes"], status=row["status"],
        error_msg=row["error_msg"], undo_status=row["undo_status"])


class SqliteRunRepository:
    def __init__(self, db: Database):
        self._db = db

    def save(self, report: OrganizationReport) -> int:
        conn = self._db.connect()
        try:
            with conn:
                cur = conn.execute(
                    "INSERT INTO runs (source_folder, strategy, dry_run, started_at, finished_at,"
                    " total_files, moved, skipped, errors, status, backup_dir, trigger)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (str(report.source), report.strategy, int(report.dry_run),
                     report.started_at.isoformat(),
                     report.finished_at.isoformat() if report.finished_at else None,
                     report.total, report.moved, report.skipped, report.errors,
                     report.status.value,
                     str(report.backup_dir) if report.backup_dir else None,
                     report.trigger),
                )
                run_id = cur.lastrowid
                now = (report.finished_at or report.started_at).isoformat()
                conn.executemany(
                    "INSERT INTO operations (run_id, original_path, new_path, backup_path,"
                    " extension, size_bytes, status, error_msg, executed_at)"
                    " VALUES (?,?,?,?,?,?,?,?,?)",
                    [(run_id, str(o.item.path), str(o.new_path) if o.new_path else None,
                      str(o.backup_path) if o.backup_path else None,
                      o.item.extension, o.item.size_bytes, o.status.value,
                      o.error_message, now) for o in report.operations],
                )
            return int(run_id)
        finally:
            self._db.release(conn)

    def list_runs(self, limit: int = 100, include_dry_runs: bool = False) -> list[RunRecord]:
        conn = self._db.connect()
        try:
            rows = conn.execute(
                f"{_RUN_SELECT} WHERE (? OR r.dry_run = 0) ORDER BY r.id DESC LIMIT ?",
                (int(include_dry_runs), limit)).fetchall()
            return [_to_run(r) for r in rows]
        finally:
            self._db.release(conn)

    def get_run(self, run_id: int) -> RunRecord | None:
        conn = self._db.connect()
        try:
            row = conn.execute(f"{_RUN_SELECT} WHERE r.id = ?", (run_id,)).fetchone()
            return _to_run(row) if row else None
        finally:
            self._db.release(conn)

    def list_operations(self, run_id: int) -> list[OperationRecord]:
        conn = self._db.connect()
        try:
            rows = conn.execute(
                "SELECT * FROM operations WHERE run_id = ? ORDER BY id", (run_id,)).fetchall()
            return [_to_operation(r) for r in rows]
        finally:
            self._db.release(conn)

    def set_operation_undo(self, operation_id: int, undo_status: str) -> None:
        conn = self._db.connect()
        try:
            with conn:
                conn.execute("UPDATE operations SET undo_status = ? WHERE id = ?",
                             (undo_status, operation_id))
        finally:
            self._db.release(conn)

    def mark_run_undone(self, run_id: int, when: datetime) -> None:
        conn = self._db.connect()
        try:
            with conn:
                conn.execute("UPDATE runs SET undone_at = ? WHERE id = ?",
                             (when.isoformat(), run_id))
        finally:
            self._db.release(conn)

    def delete_run(self, run_id: int) -> None:
        conn = self._db.connect()
        try:
            with conn:  # operations caem em cascata (foreign_keys = ON)
                conn.execute("DELETE FROM runs WHERE id = ?", (run_id,))
        finally:
            self._db.release(conn)


class SqliteRuleRepository:
    """Regras do usuario. A ordem (priority) define qual regra vence."""

    def __init__(self, db: Database):
        self._db = db

    def list_rules(self) -> list[Rule]:
        conn = self._db.connect()
        try:
            rows = conn.execute("SELECT * FROM rules ORDER BY priority, id").fetchall()
        finally:
            self._db.release(conn)
        rules: list[Rule] = []
        for row in rows:
            try:
                # regras salvas antes do conectivo por linha usavam um modo global (E/OU)
                legacy = Connector.OR if row["match_mode"] == "any" else Connector.AND
                conditions = tuple(
                    Condition(Field(d["field"]), Operator(d["operator"]), d["value"],
                              Connector(d["connector"]) if d.get("connector") else legacy)
                    for d in json.loads(row["condition_json"]))
                rules.append(Rule(row["name"], conditions, RuleAction(row["action"]),
                                  row["destination"], bool(row["enabled"])))
            except (ValueError, KeyError, TypeError, FileOrganizerError):
                log.exception("Regra invalida ignorada (id=%s)", row["id"])
        return rules

    def replace_rules(self, rules: Sequence[Rule]) -> None:
        conn = self._db.connect()
        try:
            with conn:
                conn.execute("DELETE FROM rules")
                conn.executemany(
                    "INSERT INTO rules (name, priority, condition_json, destination, action, enabled)"
                    " VALUES (?,?,?,?,?,?)",
                    [(r.name, i, json.dumps(
                        [{"field": c.field.value, "operator": c.operator.value, "value": c.value,
                          "connector": c.connector.value} for c in r.conditions], ensure_ascii=False),
                      r.destination, r.action.value, int(r.enabled))
                     for i, r in enumerate(rules)])
        finally:
            self._db.release(conn)


class SqliteSettingsRepository:
    """Configuracoes do app (JSON na tabela settings). Valores invalidos viram o padrao."""

    KEY = "app_settings"

    def __init__(self, db: Database):
        self._db = db

    def load(self) -> AppSettings:
        conn = self._db.connect()
        try:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (self.KEY,)).fetchone()
        finally:
            self._db.release(conn)
        if not row:
            return AppSettings()
        try:
            data = json.loads(row["value"])
            backup_dir = data.get("backup_dir") or None
            return AppSettings(
                backup_enabled=bool(data.get("backup_enabled", False)),
                backup_dir=str(backup_dir) if backup_dir else None,
                backup_max_gb=max(0.1, min(float(data.get("backup_max_gb", 5.0)), 500.0)),
                backup_retention_days=max(1, min(int(data.get("backup_retention_days", 30)), 365)),
                theme=data.get("theme") if data.get("theme") in ("auto", "light", "dark") else "auto",
                notify_on_auto=bool(data.get("notify_on_auto", True)),
                close_to_tray=bool(data.get("close_to_tray", True)))
        except (ValueError, TypeError, AttributeError):
            log.exception("Configuracoes invalidas; usando o padrao")
            return AppSettings()

    def save(self, settings: AppSettings) -> None:
        conn = self._db.connect()
        try:
            with conn:
                conn.execute(
                    "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                    (self.KEY, json.dumps({
                        "backup_enabled": settings.backup_enabled,
                        "backup_dir": settings.backup_dir,
                        "backup_max_gb": settings.backup_max_gb,
                        "backup_retention_days": settings.backup_retention_days,
                        "theme": settings.theme,
                        "notify_on_auto": settings.notify_on_auto,
                        "close_to_tray": settings.close_to_tray})))
        finally:
            self._db.release(conn)


class SqliteWatchedFolderRepository:
    """Pastas monitoradas (persistem entre execucoes do programa)."""

    def __init__(self, db: Database):
        self._db = db

    @staticmethod
    def _to_folder(row: sqlite3.Row) -> WatchedFolder:
        return WatchedFolder(
            path=Path(row["path"]), mode=row["mode"], rules_fallback=row["rules_fallback"],
            include_subfolders=bool(row["include_subfolders"]), backup=bool(row["backup"]),
            enabled=bool(row["enabled"]), settle_seconds=row["settle_seconds"], id=row["id"])

    def list_all(self) -> list[WatchedFolder]:
        conn = self._db.connect()
        try:
            rows = conn.execute("SELECT * FROM watched_folders ORDER BY id").fetchall()
            return [self._to_folder(r) for r in rows]
        finally:
            self._db.release(conn)

    def save(self, folder: WatchedFolder) -> WatchedFolder:
        values = (str(folder.path), folder.mode, folder.rules_fallback,
                  int(folder.include_subfolders), int(folder.backup), int(folder.enabled),
                  folder.settle_seconds)
        conn = self._db.connect()
        try:
            with conn:
                if folder.id is None:
                    cur = conn.execute(
                        "INSERT INTO watched_folders (path, mode, rules_fallback, include_subfolders,"
                        " backup, enabled, settle_seconds) VALUES (?,?,?,?,?,?,?)", values)
                    new_id = int(cur.lastrowid)
                else:
                    conn.execute(
                        "UPDATE watched_folders SET path=?, mode=?, rules_fallback=?,"
                        " include_subfolders=?, backup=?, enabled=?, settle_seconds=? WHERE id=?",
                        values + (folder.id,))
                    new_id = folder.id
            return WatchedFolder(**{**folder.__dict__, "id": new_id})
        except sqlite3.IntegrityError:
            raise MonitorConfigError("Esta pasta já está na lista de monitoramento.") from None
        finally:
            self._db.release(conn)

    def delete(self, folder_id: int) -> None:
        conn = self._db.connect()
        try:
            with conn:
                conn.execute("DELETE FROM watched_folders WHERE id = ?", (folder_id,))
        finally:
            self._db.release(conn)

    def set_enabled(self, folder_id: int, enabled: bool) -> None:
        conn = self._db.connect()
        try:
            with conn:
                conn.execute("UPDATE watched_folders SET enabled = ? WHERE id = ?",
                             (int(enabled), folder_id))
        finally:
            self._db.release(conn)
