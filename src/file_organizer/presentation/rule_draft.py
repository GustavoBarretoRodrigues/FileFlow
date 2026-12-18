"""Rascunho editavel de uma regra (sem Qt). A tela edita rascunhos e so valida ao salvar."""
from __future__ import annotations

from dataclasses import dataclass, field

from file_organizer.domain.rules import (
    Condition, Connector, Field, Operator, Rule, RuleAction,
)
from .path_utils import display_destination

FIRST_ROW_CONNECTORS = (Connector.AND, Connector.AND_NOT)  # na 1a linha so importa negar ou nao


def normalize_first_connector(connector: Connector) -> Connector:
    """OU/Se Nao na 1a linha equivalem a E/Nao (nao ha resultado anterior)."""
    return {Connector.OR: Connector.AND, Connector.OR_NOT: Connector.AND_NOT}.get(connector, connector)


@dataclass
class ConditionDraft:
    connector: Connector = Connector.AND
    field: Field = Field.NAME
    operator: Operator = Operator.CONTAINS
    value: str = ""


@dataclass
class RuleDraft:
    name: str = "Nova regra"
    enabled: bool = True
    action: RuleAction = RuleAction.MOVE
    destination: str = ""
    conditions: list[ConditionDraft] = field(default_factory=lambda: [ConditionDraft()])

    @classmethod
    def from_rule(cls, rule: Rule) -> "RuleDraft":
        conditions = [ConditionDraft(c.connector, c.field, c.operator, c.value) for c in rule.conditions]
        if conditions:
            conditions[0].connector = normalize_first_connector(conditions[0].connector)
        return cls(rule.name, rule.enabled, rule.action, display_destination(rule.destination), conditions)

    def to_rule(self) -> Rule:
        """Valida e converte. Levanta RuleConfigError com mensagem em portugues."""
        conditions = tuple(Condition(c.field, c.operator, c.value, c.connector) for c in self.conditions)
        return Rule(self.name, conditions, self.action, self.destination, self.enabled)
