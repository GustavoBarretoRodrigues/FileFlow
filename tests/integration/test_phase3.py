import os
import time
from pathlib import Path

import pytest

from file_organizer.application.strategy_catalog import (
    BY_CATEGORY, BY_RULES, KEEP, StrategyCatalog,
)
from file_organizer.application.use_cases import (
    OrganizeFolderUseCase, OrganizeRequest, PreviewOrganizationUseCase, ScanOptions,
)
from file_organizer.domain.entities import OperationStatus
from file_organizer.domain.rules import Condition, Field, Operator, Rule, RuleAction
from file_organizer.domain.strategies import ByExtensionStrategy, OrganizationStrategy
from file_organizer.infrastructure.category_config import JsonCategoryConfig
from file_organizer.infrastructure.database import Database, SqliteRuleRepository
from file_organizer.infrastructure.filesystem import LocalFileSystem

SUB = ScanOptions(include_subfolders=True, max_depth=5)


@pytest.fixture
def use_case():
    return OrganizeFolderUseCase(LocalFileSystem(), ByExtensionStrategy())


def touch(base: Path, rel: str, content="x"):
    p = base / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)
    return p


def c(f, o, v):
    return Condition(Field(f), Operator(o), v)


def test_subfolders_are_ignored_by_default(tmp_path, use_case):
    touch(tmp_path, "a.pdf")
    touch(tmp_path, "proj/b.pdf")
    use_case.execute(OrganizeRequest(tmp_path))
    assert (tmp_path / "PDF" / "a.pdf").exists() and (tmp_path / "proj" / "b.pdf").exists()


def test_recursive_moves_files_from_subfolders(tmp_path, use_case):
    touch(tmp_path, "a.pdf")
    touch(tmp_path, "proj/b.pdf")
    touch(tmp_path, "proj/deep/c.jpg")
    report = use_case.execute(OrganizeRequest(tmp_path, scan=SUB))
    assert report.moved == 3
    assert (tmp_path / "PDF" / "b.pdf").exists() and (tmp_path / "JPG" / "c.jpg").exists()


def test_max_depth_limits_recursion(tmp_path, use_case):
    touch(tmp_path, "n1/a.pdf")
    touch(tmp_path, "n1/n2/b.pdf")
    use_case.execute(OrganizeRequest(tmp_path, scan=ScanOptions(True, 1)))
    assert (tmp_path / "PDF" / "a.pdf").exists()
    assert (tmp_path / "n1" / "n2" / "b.pdf").exists()


def test_recursive_run_is_idempotent(tmp_path, use_case):
    touch(tmp_path, "proj/b.pdf")
    use_case.execute(OrganizeRequest(tmp_path, scan=SUB))
    second = use_case.execute(OrganizeRequest(tmp_path, scan=SUB))
    assert second.moved == 0 and not second.operations  # ja no lugar: so contados como ignorados


def test_project_and_system_folders_are_skipped(tmp_path, use_case):
    touch(tmp_path, ".git/x.pdf")
    touch(tmp_path, "node_modules/y.pdf")
    touch(tmp_path, ".venv/z.pdf")
    report = use_case.execute(OrganizeRequest(tmp_path, scan=SUB))
    assert report.total == 0 and (tmp_path / ".git" / "x.pdf").exists()


def test_remove_empty_dirs_only_after_real_run(tmp_path, use_case):
    touch(tmp_path, "proj/deep/c.jpg")
    touch(tmp_path, "docs/readme.txt")
    (tmp_path / "ja_vazia").mkdir()
    dry = use_case.execute(OrganizeRequest(tmp_path, dry_run=True, scan=SUB, remove_empty_dirs=True))
    assert (tmp_path / "proj" / "deep").exists() and not dry.removed_dirs
    report = use_case.execute(OrganizeRequest(tmp_path, scan=SUB, remove_empty_dirs=True))
    assert not (tmp_path / "proj").exists() and not (tmp_path / "docs").exists()
    assert (tmp_path / "ja_vazia").exists()          # ja era vazia: nao e tocada
    assert len(report.removed_dirs) == 3             # deep, proj e docs


def test_nonempty_dirs_are_kept(tmp_path, use_case):
    touch(tmp_path, "proj/a.pdf")
    touch(tmp_path, "proj/notes.xyz.keep")  # ignorada? nao: tambem sera movida
    (tmp_path / "proj" / "Thumbs.db").write_text("x")  # ignorado, impede remocao
    use_case.execute(OrganizeRequest(tmp_path, scan=SUB, remove_empty_dirs=True))
    assert (tmp_path / "proj" / "Thumbs.db").exists()


def test_destination_outside_source_is_blocked(tmp_path):
    class Evil(OrganizationStrategy):
        name = "evil"

        def destination_for(self, item):
            return "../escapou"

    inner = tmp_path / "inner"
    touch(inner, "a.pdf")
    report = OrganizeFolderUseCase(LocalFileSystem(), Evil()).execute(OrganizeRequest(inner))
    assert report.errors == 1 and (inner / "a.pdf").exists()
    assert not (tmp_path / "escapou").exists()


def test_rules_end_to_end_with_placeholders_and_fallback(tmp_path):
    f = touch(tmp_path, "contrato_acme.pdf")
    ts = time.mktime((2022, 5, 10, 12, 0, 0, 0, 0, -1))
    os.utime(f, (ts, ts))
    touch(tmp_path, "foto.jpg")
    touch(tmp_path, "rascunho.tmpx")
    rules = [
        Rule("ignorar rascunhos", (c("name", "starts_with", "rascunho"),), RuleAction.IGNORE),
        Rule("contratos", (c("name", "contains", "contrato"), c("extension", "in_list", "pdf")),
             RuleAction.MOVE, "Contratos/{ano}"),
    ]
    db = Database(":memory:")
    catalog = StrategyCatalog(JsonCategoryConfig(tmp_path / "cfg.json"), SqliteRuleRepository(db))
    catalog.save_rules(rules)
    uc = OrganizeFolderUseCase(LocalFileSystem(), ByExtensionStrategy())
    report = uc.execute(OrganizeRequest(tmp_path, strategy=catalog.get(BY_RULES)))
    assert report.strategy == "by_rules"
    assert (tmp_path / "Contratos" / "2022" / "contrato_acme.pdf").exists()
    assert (tmp_path / "JPG" / "foto.jpg").exists()                 # reserva: por extensao
    assert (tmp_path / "rascunho.tmpx").exists()                    # filtrada por regra


def test_rules_with_keep_fallback_leave_unmatched_files(tmp_path):
    touch(tmp_path, "a.pdf")
    touch(tmp_path, "b.jpg")
    catalog = StrategyCatalog(JsonCategoryConfig(tmp_path / "cfg.json"),
                              SqliteRuleRepository(Database(":memory:")))
    catalog.save_rules([Rule("pdfs", (c("extension", "in_list", "pdf"),), RuleAction.MOVE, "Docs")])
    uc = OrganizeFolderUseCase(LocalFileSystem(), ByExtensionStrategy())
    uc.execute(OrganizeRequest(tmp_path, strategy=catalog.get(BY_RULES, KEEP)))
    assert (tmp_path / "Docs" / "a.pdf").exists() and (tmp_path / "b.jpg").exists()


def test_preview_counts_filtered_as_ignored(tmp_path):
    touch(tmp_path, "a.pdf")
    touch(tmp_path, "b.jpg")
    catalog = StrategyCatalog(JsonCategoryConfig(tmp_path / "cfg.json"),
                              SqliteRuleRepository(Database(":memory:")))
    catalog.save_rules([Rule("pdfs", (c("extension", "in_list", "pdf"),), RuleAction.MOVE, "Docs")])
    plan = PreviewOrganizationUseCase(LocalFileSystem(), ByExtensionStrategy()).execute(
        tmp_path, catalog.get(BY_RULES, KEEP))
    assert plan.total == 1 and len(plan.ignored) == 1


def test_rule_repository_keeps_order_and_flags():
    repo = SqliteRuleRepository(Database(":memory:"))
    r1 = Rule("primeira", (c("name", "contains", "a"),), RuleAction.MOVE, "A")
    r2 = Rule("segunda", (c("size_mb", "greater_than", "10"),), RuleAction.IGNORE, enabled=False)
    repo.replace_rules([r1, r2])
    loaded = repo.list_rules()
    assert [r.name for r in loaded] == ["primeira", "segunda"]
    assert loaded[1].enabled is False and loaded[1].action is RuleAction.IGNORE
    repo.replace_rules([r2, r1])
    assert [r.name for r in repo.list_rules()] == ["segunda", "primeira"]


def test_or_rule_end_to_end_and_persistence(tmp_path):
    from file_organizer.domain.rules import MatchMode
    work = tmp_path / "work"
    for n in ["Contas_Maio.xlsx", "Pagamentos_2024.pdf", "fotos.jpg", "Contas_Pagamentos.csv"]:
        touch(work, n)
    rule = Rule("financeiro",
                (c("name", "contains", "Contas"), c("name", "contains", "Pagamentos")),
                RuleAction.MOVE, "Financeiro", match_mode=MatchMode.ANY)
    catalog = StrategyCatalog(JsonCategoryConfig(tmp_path / "cfg.json"),
                              SqliteRuleRepository(Database(":memory:")))
    catalog.save_rules([rule])
    assert catalog.load_rules()[0].match_mode is MatchMode.ANY      # persistiu
    uc = OrganizeFolderUseCase(LocalFileSystem(), ByExtensionStrategy())
    uc.execute(OrganizeRequest(work, strategy=catalog.get(BY_RULES, KEEP)))
    assert sorted(p.name for p in (work / "Financeiro").iterdir()) == [
        "Contas_Maio.xlsx", "Contas_Pagamentos.csv", "Pagamentos_2024.pdf"]
    assert (work / "fotos.jpg").exists()


def test_migration_v2_adds_match_mode_to_existing_rules(tmp_path):
    import sqlite3
    from file_organizer.domain.rules import MatchMode
    from file_organizer.infrastructure.database import SCHEMA
    path = tmp_path / "v1.db"
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    conn.execute("PRAGMA user_version = 1")  # banco da Fase 5, antes do modo OU
    conn.execute(
        "INSERT INTO rules (name, priority, condition_json, destination, action, enabled)"
        " VALUES ('antiga', 0, '[{\"field\":\"name\",\"operator\":\"contains\",\"value\":\"x\"}]', 'D', 'move', 1)")
    conn.commit()
    conn.close()
    rules = SqliteRuleRepository(Database(path)).list_rules()
    assert len(rules) == 1 and rules[0].match_mode is MatchMode.ALL   # regras antigas seguem com E
