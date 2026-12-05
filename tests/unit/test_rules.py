from pathlib import Path

import pytest

from file_organizer.domain.entities import FileItem
from file_organizer.domain.errors import RuleConfigError
from file_organizer.domain.rules import Condition, Field, Operator, Rule, RuleAction
from file_organizer.domain.strategies import ByExtensionStrategy, RuleBasedStrategy

DAY = 86400
NOW = 1_700_000_000.0


def item(name="a.pdf", size_mb=1.0, age_days=0.0):
    return FileItem(Path(name), int(size_mb * 1024 * 1024), NOW - age_days * DAY)


def cond(f, o, v):
    return Condition(Field(f), Operator(o), v)


def test_name_conditions_are_case_insensitive():
    assert cond("name", "contains", "NOTA").matches(item("minha_nota_fiscal.pdf"), NOW)
    assert cond("name", "starts_with", "minha").matches(item("Minha_nota.pdf"), NOW)
    assert cond("name", "ends_with", ".PDF").matches(item("x.pdf"), NOW)
    assert cond("name", "equals", "X.pdf").matches(item("x.PDF"), NOW)
    assert not cond("name", "contains", "boleto").matches(item("nota.pdf"), NOW)


def test_glob_pattern():
    c = cond("name", "matches", "nota_*.pdf")
    assert c.matches(item("nota_123.pdf"), NOW)
    assert not c.matches(item("recibo_123.pdf"), NOW)


def test_extension_in_and_not_in_list():
    assert cond("extension", "in_list", "pdf, .docx;txt").matches(item("a.DOCX"), NOW)
    assert not cond("extension", "in_list", "pdf").matches(item("a.jpg"), NOW)
    assert cond("extension", "not_in_list", "pdf").matches(item("a.jpg"), NOW)


def test_size_and_age():
    assert cond("size_mb", "greater_than", "5").matches(item(size_mb=6), NOW)
    assert not cond("size_mb", "greater_than", "5").matches(item(size_mb=1), NOW)
    assert cond("size_mb", "less_than", "0,5").matches(item(size_mb=0.1), NOW)
    assert cond("age_days", "older_than", "30").matches(item(age_days=31), NOW)
    assert cond("age_days", "newer_than", "30").matches(item(age_days=1), NOW)


@pytest.mark.parametrize("f,o,v", [
    ("name", "contains", "  "), ("extension", "in_list", " , "),
    ("size_mb", "greater_than", "abc"), ("size_mb", "greater_than", "-1"),
    ("name", "greater_than", "1"),
])
def test_invalid_conditions(f, o, v):
    with pytest.raises(RuleConfigError):
        cond(f, o, v)


@pytest.mark.parametrize("dest", [
    "", "/abs", "C:/x", "..", "a/../b", "a//b", "a/./b", "x{foo}", "CON", "a|b",
])
def test_invalid_destinations(dest):
    with pytest.raises(RuleConfigError):
        Rule("r", (cond("name", "contains", "x"),), RuleAction.MOVE, dest)


def test_destination_is_normalized_and_resolves_placeholders():
    rule = Rule("r", (cond("extension", "in_list", "pdf"),), RuleAction.MOVE, "Contratos\\{ext}\\{ano}-{mes}\\")
    assert rule.destination == "Contratos/{ext}/{ano}-{mes}"
    it = FileItem(Path("a.pdf"), 1, 1_700_000_000.0)
    assert rule.resolve_destination(it).startswith("Contratos/PDF/2023-11")


def test_rule_requires_name_and_condition():
    with pytest.raises(RuleConfigError):
        Rule("  ", (cond("name", "contains", "x"),), destination="A")
    with pytest.raises(RuleConfigError):
        Rule("r", (), destination="A")


def rule(name, c, dest="Dest", action=RuleAction.MOVE, enabled=True):
    return Rule(name, (c,), action, dest, enabled)


def test_first_matching_rule_wins():
    s = RuleBasedStrategy([
        rule("especifica", cond("name", "contains", "nota"), "Notas"),
        rule("geral", cond("extension", "in_list", "pdf"), "PDFs"),
    ], now=lambda: NOW)
    assert s.destination_for(item("nota.pdf")) == "Notas"
    assert s.destination_for(item("outro.pdf")) == "PDFs"


def test_ignore_rule_acts_as_filter():
    s = RuleBasedStrategy([
        rule("recentes", cond("age_days", "newer_than", "1"), action=RuleAction.IGNORE),
        rule("pdf", cond("extension", "in_list", "pdf"), "PDFs"),
    ], now=lambda: NOW)
    assert s.destination_for(item("a.pdf", age_days=0.1)) is None
    assert s.destination_for(item("a.pdf", age_days=5)) == "PDFs"


def test_fallback_and_disabled_rules():
    r = rule("pdf", cond("extension", "in_list", "pdf"), "PDFs", enabled=False)
    with_fb = RuleBasedStrategy([r], ByExtensionStrategy(), now=lambda: NOW)
    assert with_fb.destination_for(item("a.pdf")) == "PDF"
    assert RuleBasedStrategy([r], None, now=lambda: NOW).destination_for(item("a.pdf")) is None


def test_any_mode_matches_when_one_condition_is_true():
    from file_organizer.domain.rules import MatchMode
    conds = (cond("name", "contains", "contas"), cond("name", "contains", "pagamentos"))
    any_rule = Rule("r", conds, RuleAction.MOVE, "Financeiro", match_mode=MatchMode.ANY)
    all_rule = Rule("r", conds, RuleAction.MOVE, "Financeiro")  # padrao = E
    assert all_rule.match_mode is MatchMode.ALL
    assert any_rule.matches(item("Contas_Janeiro.xlsx"), NOW)
    assert any_rule.matches(item("pagamentos_2024.pdf"), NOW)
    assert not any_rule.matches(item("fotos.jpg"), NOW)
    assert not all_rule.matches(item("Contas_Janeiro.xlsx"), NOW)
    assert all_rule.matches(item("Contas_Pagamentos.xlsx"), NOW)


def test_any_mode_mixes_different_fields():
    from file_organizer.domain.rules import MatchMode
    rule = Rule("r", (cond("extension", "in_list", "pdf"), cond("size_mb", "greater_than", "100")),
                RuleAction.MOVE, "X", match_mode=MatchMode.ANY)
    assert rule.matches(item("a.pdf", size_mb=1), NOW)       # so a extensao
    assert rule.matches(item("a.zip", size_mb=200), NOW)     # so o tamanho
    assert not rule.matches(item("a.zip", size_mb=1), NOW)
