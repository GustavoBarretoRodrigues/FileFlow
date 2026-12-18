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
    "", "/abs", "..", "a/../b", "a//b", "a/./b", "x{foo}", "CON", "a|b",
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


def cc(f, o, v, connector="and"):
    from file_organizer.domain.rules import Connector
    return Condition(Field(f), Operator(o), v, Connector(connector))


def test_default_connector_is_and():
    from file_organizer.domain.rules import Connector
    assert cond("name", "contains", "x").connector is Connector.AND
    rule = Rule("r", (cond("name", "contains", "contas"), cond("name", "contains", "pagamentos")),
                RuleAction.MOVE, "F")
    assert rule.matches(item("Contas_Pagamentos.xlsx"), NOW)
    assert not rule.matches(item("Contas.xlsx"), NOW)


def test_or_connector_matches_either_term():
    rule = Rule("r", (cc("name", "contains", "contas"), cc("name", "contains", "pagamentos", "or")),
                RuleAction.MOVE, "Financeiro")
    assert rule.matches(item("Contas_Janeiro.xlsx"), NOW)
    assert rule.matches(item("pagamentos_2024.pdf"), NOW)
    assert not rule.matches(item("fotos.jpg"), NOW)


def test_not_connectors_truth_table():
    # A = nome contem "a"; B = nome contem "b"
    a_and_not_b = Rule("r", (cc("name", "contains", "a"), cc("name", "contains", "b", "and_not")), RuleAction.IGNORE)
    a_or_not_b = Rule("r", (cc("name", "contains", "a"), cc("name", "contains", "b", "or_not")), RuleAction.IGNORE)
    for name, expect_and_not, expect_or_not in [
        ("a.x", True, True),    # A, !B
        ("ab.x", False, True),  # A,  B
        ("b.x", False, False),  # !A, B
        ("c.x", False, True),   # !A, !B
    ]:
        assert a_and_not_b.matches(item(name), NOW) is expect_and_not, name
        assert a_or_not_b.matches(item(name), NOW) is expect_or_not, name


def test_first_row_not_negates_the_condition():
    rule = Rule("r", (cc("name", "contains", "rascunho", "and_not"),), RuleAction.MOVE, "Final")
    assert rule.matches(item("contrato.pdf"), NOW)
    assert not rule.matches(item("rascunho_v2.pdf"), NOW)
    first_or = Rule("r", (cc("name", "contains", "x", "or"),), RuleAction.MOVE, "D")
    assert first_or.matches(item("x.pdf"), NOW) and not first_or.matches(item("y.pdf"), NOW)


def test_evaluation_is_sequential_left_to_right():
    # (A OU B) E C  -- sem precedencia: o resultado acumulado e combinado com a proxima linha
    rule = Rule("r", (cc("name", "contains", "a"), cc("name", "contains", "b", "or"),
                      cc("extension", "in_list", "pdf", "and")), RuleAction.MOVE, "X")
    assert rule.matches(item("a.pdf"), NOW) and rule.matches(item("b.pdf"), NOW)
    assert not rule.matches(item("a.txt"), NOW)           # (A) E pdf -> falso
    assert not rule.matches(item("c.pdf"), NOW)           # (A ou B) falso -> falso


def test_mixed_fields_with_or():
    rule = Rule("r", (cond("extension", "in_list", "pdf"), cc("size_mb", "greater_than", "100", "or")),
                RuleAction.MOVE, "X")
    assert rule.matches(item("a.pdf", size_mb=1), NOW)
    assert rule.matches(item("a.zip", size_mb=200), NOW)
    assert not rule.matches(item("a.zip", size_mb=1), NOW)


@pytest.mark.parametrize("dest", ["D:/Meus Arquivos/Trabalho", "D:\\Meus Arquivos\\Trabalho\\{ano}", "c:/x/{ext}/{mes}"])
def test_absolute_destinations_are_accepted_and_normalized(dest):
    from file_organizer.domain.rules import is_absolute_destination
    rule = Rule("r", (cond("name", "contains", "x"),), RuleAction.MOVE, dest)
    assert "\\" not in rule.destination and is_absolute_destination(rule.destination)


@pytest.mark.parametrize("dest", ["D:", "D:/", "D:x", "//servidor/share/p", "D:/a/../b", "D:/a|b", "D:/CON", "D:/a/{foo}"])
def test_invalid_absolute_destinations(dest):
    with pytest.raises(RuleConfigError):
        Rule("r", (cond("name", "contains", "x"),), RuleAction.MOVE, dest)


def test_absolute_destination_resolves_placeholders():
    rule = Rule("r", (cond("name", "contains", "x"),), RuleAction.MOVE, "D:\\Meus Arquivos\\Trabalho\\{ano}")
    it = FileItem(Path("a.pdf"), 1, 1_700_000_000.0)
    assert rule.resolve_destination(it) == "D:/Meus Arquivos/Trabalho/2023"


def test_rule_name_is_reported_by_strategies():
    from file_organizer.domain.strategies import ByCategoryStrategy
    from file_organizer.domain.categories import CategoryMap
    r = Rule("Trabalho", (cond("name", "contains", "roteiro"),), RuleAction.MOVE, "Trabalho")
    s = RuleBasedStrategy([r], ByExtensionStrategy(), now=lambda: NOW)
    assert s.rule_name_for(item("Roteiro 3.pdf")) == "Trabalho"
    assert s.rule_name_for(item("outro.pdf")) == "Padrão (por extensão)"
    assert RuleBasedStrategy([r], None, now=lambda: NOW).rule_name_for(item("outro.pdf")) == ""
    assert ByExtensionStrategy().rule_name_for(item("a.pdf")) == "Por extensão"
    assert ByCategoryStrategy(CategoryMap.default()).rule_name_for(item("a.pdf")) == "Por categoria"
