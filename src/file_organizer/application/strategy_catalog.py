from __future__ import annotations

from typing import Protocol, Sequence

from file_organizer.domain.categories import CategoryMap
from file_organizer.domain.rules import Rule
from file_organizer.domain.strategies import (
    ByCategoryStrategy, ByExtensionStrategy, OrganizationStrategy, RuleBasedStrategy,
)
from .ports import RuleRepositoryPort

BY_EXTENSION = "by_extension"
BY_CATEGORY = "by_category"
BY_RULES = "by_rules"
KEEP = "keep"  # (so como reserva das regras) deixar onde esta


class CategoryConfigPort(Protocol):
    def load(self) -> CategoryMap: ...
    def save(self, category_map: CategoryMap) -> None: ...


class StrategyCatalog:
    """Fabrica de estrategias. Le a configuracao a cada uso, entao edicoes valem na hora."""

    def __init__(self, config: CategoryConfigPort, rules: RuleRepositoryPort | None = None):
        self._config = config
        self._rules = rules

    def get(self, key: str, rules_fallback: str | None = BY_EXTENSION) -> OrganizationStrategy:
        if key == BY_CATEGORY:
            return ByCategoryStrategy(self._config.load())
        if key == BY_RULES:
            fallback = None
            if rules_fallback in (BY_EXTENSION, BY_CATEGORY):
                fallback = self.get(rules_fallback)
            return RuleBasedStrategy(self.load_rules(), fallback)
        return ByExtensionStrategy()

    def load_category_map(self) -> CategoryMap:
        return self._config.load()

    def save_category_map(self, category_map: CategoryMap) -> None:
        self._config.save(category_map)

    def load_rules(self) -> list[Rule]:
        return self._rules.list_rules() if self._rules else []

    def save_rules(self, rules: Sequence[Rule]) -> None:
        if self._rules:
            self._rules.replace_rules(rules)

    @staticmethod
    def default_category_map() -> CategoryMap:
        return CategoryMap.default()
