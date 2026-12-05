from __future__ import annotations

from file_organizer.domain.rules import Condition, Field, MatchMode, Operator, Rule, RuleAction

FIELD_LABELS = {
    Field.NAME: "Nome do arquivo",
    Field.EXTENSION: "Extensão",
    Field.SIZE_MB: "Tamanho (MB)",
    Field.AGE_DAYS: "Dias desde a modificação",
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


MATCH_LABELS = {
    MatchMode.ALL: "TODAS (E)",
    MatchMode.ANY: "QUALQUER UMA (OU)",
}


def describe_condition(c: Condition) -> str:
    return f"{FIELD_LABELS[c.field]} {OPERATOR_LABELS[c.operator]} “{c.value}”"


def describe_rule_conditions(rule: Rule) -> str:
    joiner = "  OU  " if rule.match_mode is MatchMode.ANY else "  E  "
    return joiner.join(describe_condition(c) for c in rule.conditions)
