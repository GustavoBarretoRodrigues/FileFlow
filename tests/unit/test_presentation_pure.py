import re
from pathlib import Path

import pytest

from file_organizer.domain.errors import RuleConfigError
from file_organizer.domain.rules import Connector, Field, Operator, Rule, RuleAction, Condition
from file_organizer.presentation.path_utils import display_destination, fmt_size, keep_placeholder_suffix
from file_organizer.presentation.rule_draft import (
    ConditionDraft, RuleDraft, normalize_first_connector,
)
from file_organizer.presentation.rule_labels import CONNECTOR_LABELS, describe_rule_conditions
from file_organizer.presentation.theme import PALETTES, build_stylesheet, resolve_theme

ASSETS = Path(__file__).resolve().parents[2] / "assets" / "ui"


def test_fmt_size():
    assert fmt_size(500) == "500 B" and fmt_size(2048) == "2.0 KB" and fmt_size(5 * 1024 ** 3) == "5.0 GB"


def test_display_destination_only_changes_drive_paths():
    assert display_destination("D:/Meus Arquivos/Trabalho/{ano}") == "D:\\Meus Arquivos\\Trabalho\\{ano}"
    assert display_destination("Contratos/{ano}") == "Contratos/{ano}"


@pytest.mark.parametrize("old,new,expected", [
    ("D:\\Antigo\\Trabalho\\{ano}", "E:/Novo", "E:\\Novo\\{ano}"),
    ("D:/Antigo/{ano}/{mes}", "E:/Novo/Sub", "E:\\Novo\\Sub\\{ano}\\{mes}"),
    ("{ano}", "E:/Novo", "E:\\Novo\\{ano}"),
    ("D:\\Sem variaveis", "E:/Novo", "E:\\Novo"),
    ("", "E:/Novo/", "E:\\Novo"),
])
def test_keep_placeholder_suffix(old, new, expected):
    assert keep_placeholder_suffix(old, new) == expected


def test_rule_draft_roundtrip_and_connectors():
    rule = Rule("Trabalho", (Condition(Field.NAME, Operator.CONTAINS, "Roteiro", Connector.OR),
                             Condition(Field.NAME, Operator.STARTS_WITH, "Trabalho", Connector.OR)),
                RuleAction.MOVE, "D:/Meus Arquivos/Trabalho/{ano}")
    draft = RuleDraft.from_rule(rule)
    assert draft.destination == "D:\\Meus Arquivos\\Trabalho\\{ano}"
    assert [c.connector for c in draft.conditions] == [Connector.AND, Connector.OR]   # 1a linha normalizada
    back = draft.to_rule()
    assert back.name == "Trabalho" and back.destination == rule.destination
    assert back.matches.__self__ is back


def test_rule_draft_new_rule_is_invalid_until_filled():
    draft = RuleDraft()
    with pytest.raises(RuleConfigError):
        draft.to_rule()                                  # sem valor e sem destino
    draft.conditions[0].value = "nota"
    draft.destination = "Notas"
    assert draft.to_rule().destination == "Notas"
    draft.conditions.append(ConditionDraft(Connector.AND_NOT, Field.EXTENSION, Operator.IN_LIST, "tmp"))
    assert len(draft.to_rule().conditions) == 2


def test_normalize_first_connector():
    assert normalize_first_connector(Connector.OR) is Connector.AND
    assert normalize_first_connector(Connector.OR_NOT) is Connector.AND_NOT
    assert normalize_first_connector(Connector.AND_NOT) is Connector.AND_NOT


def test_connector_labels_follow_the_spec():
    assert [CONNECTOR_LABELS[c] for c in Connector] == ["E", "OU", "Não", "Se Não"]


def test_sequential_rule_description():
    rule = Rule("r", (Condition(Field.NAME, Operator.CONTAINS, "a", Connector.AND_NOT),
                      Condition(Field.EXTENSION, Operator.IN_LIST, "pdf", Connector.OR),
                      Condition(Field.SIZE_MB, Operator.GREATER_THAN, "5", Connector.OR_NOT)),
                RuleAction.IGNORE)
    text = describe_rule_conditions(rule)
    assert text.startswith("NÃO Nome do arquivo contém “a”") and " OU Extensão " in text and " OU NÃO Tamanho" in text


def test_resolve_theme():
    assert resolve_theme("light", True) == "light" and resolve_theme("dark", False) == "dark"
    assert resolve_theme("auto", True) == "dark" and resolve_theme("auto", False) == "light"
    assert resolve_theme("qualquer", False) == "light"


@pytest.mark.parametrize("name", ["light", "dark"])
def test_stylesheet_is_complete_and_wellformed(name):
    qss = build_stylesheet(name, ASSETS)
    assert "$" not in qss                                   # nenhuma variavel sem substituir
    assert qss.count("{") == qss.count("}")                 # chaves balanceadas
    for color in (PALETTES[name]["card"], PALETTES[name]["primary"], PALETTES[name]["bg"]):
        assert color in qss
    urls = re.findall(r'url\("([^"]+)"\)', qss)
    assert len(urls) >= 4 and all(Path(u).is_file() for u in urls), urls


def test_palettes_follow_the_requested_colors():
    assert PALETTES["light"]["bg"] == "#F3F4F6" and PALETTES["light"]["card"] == "#FFFFFF"
    assert PALETTES["light"]["border"] == "#E5E7EB"
    assert PALETTES["dark"]["bg"] in ("#181C20", "#1E2329") and PALETTES["dark"]["card"] == "#242A32"
    assert set(PALETTES["light"]) == set(PALETTES["dark"])
