from __future__ import annotations

from file_organizer.domain.rules import (
    Condition, Connector, Field, Operator, Rule, RuleAction,
)

FIELD_LABELS = {
    Field.NAME: "Nome do arquivo",
    Field.EXTENSION: "Extensão",
    Field.SIZE_MB: "Tamanho (MB)",
    Field.AGE_DAYS: "Data (dias desde a modificação)",
}

OPERATOR_LABELS = {
    Operator.CONTAINS: "contém",
    Operator.STARTS_WITH: "começa com",
    Operator.ENDS_WITH: "termina com",
    Operator.EQUALS: "é igual a",
    Operator.MATCHES: "combina com o padrão (* e ?)",
    Operator.IN_LIST: "está em",
    Operator.NOT_IN_LIST: "não está em",
    Operator.GREATER_THAN: "maior que",
    Operator.LESS_THAN: "menor que",
    Operator.OLDER_THAN: "mais antigo que",
    Operator.NEWER_THAN: "mais recente que",
}

ACTION_LABELS = {
    RuleAction.MOVE: "Mover para",
    RuleAction.IGNORE: "Ignorar (manter no lugar)",
}

CONNECTOR_LABELS = {
    Connector.AND: "E",
    Connector.OR: "OU",
    Connector.AND_NOT: "Não",
    Connector.OR_NOT: "Se Não",
}

CONNECTOR_TIPS = {
    Connector.AND: "E: esta condição também precisa ser verdadeira.",
    Connector.OR: "OU: basta esta condição ser verdadeira (ou o resultado das linhas anteriores).",
    Connector.AND_NOT: "Não (E NÃO): esta condição precisa ser FALSA. Na 1ª linha, nega a condição.",
    Connector.OR_NOT: "Se Não (OU NÃO): vale se o resultado anterior for verdadeiro OU esta condição for falsa.",
}

_JOINERS = {Connector.AND: "E", Connector.OR: "OU", Connector.AND_NOT: "E NÃO", Connector.OR_NOT: "OU NÃO"}


def describe_condition(c: Condition) -> str:
    return f"{FIELD_LABELS[c.field]} {OPERATOR_LABELS[c.operator]} “{c.value}”"


def describe_rule_conditions(rule: Rule) -> str:
    """Leitura sequencial, da esquerda para a direita: 'A E B OU NÃO C'."""
    parts: list[str] = []
    for index, condition in enumerate(rule.conditions):
        text = describe_condition(condition)
        if index == 0:
            negated = condition.connector in (Connector.AND_NOT, Connector.OR_NOT)
            parts.append(("NÃO " if negated else "") + text)
        else:
            parts.append(f"{_JOINERS[condition.connector]} {text}")
    return " ".join(parts)
