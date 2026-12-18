from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Callable, Iterable

from .categories import NO_EXTENSION_FOLDER, CategoryMap
from .entities import FileItem
from .rules import Rule, RuleAction


class OrganizationStrategy(ABC):
    """Strategy: define a pasta de destino de cada arquivo (None = deixar onde esta)."""

    name: str = "base"
    label: str = ""   # texto curto para a coluna "Regra aplicada"

    @abstractmethod
    def destination_for(self, item: FileItem) -> str | None: ...

    def rule_name_for(self, item: FileItem) -> str:
        return self.label


class ByExtensionStrategy(OrganizationStrategy):
    name = "by_extension"
    label = "Por extensão"

    def destination_for(self, item: FileItem) -> str:
        return item.extension or NO_EXTENSION_FOLDER


class ByCategoryStrategy(OrganizationStrategy):
    """Agrupa por categoria (Documentos, Imagens, Videos, Audios...)."""

    name = "by_category"
    label = "Por categoria"

    def __init__(self, category_map: CategoryMap):
        self._map = category_map

    def destination_for(self, item: FileItem) -> str:
        return self._map.folder_for(item.extension)


class RuleBasedStrategy(OrganizationStrategy):
    """Regras do usuario: a primeira que casar vence (a ordem da lista e a prioridade).
    Sem regra aplicavel, usa a estrategia de reserva (ou deixa o arquivo no lugar)."""

    name = "by_rules"

    def __init__(self, rules: Iterable[Rule], fallback: OrganizationStrategy | None = None,
                 now: Callable[[], float] = time.time):
        self._rules = [r for r in rules if r.enabled]
        self._fallback = fallback
        self._now = now

    def _find(self, item: FileItem) -> Rule | None:
        now = self._now()
        for rule in self._rules:
            if rule.matches(item, now):
                return rule
        return None

    def destination_for(self, item: FileItem) -> str | None:
        rule = self._find(item)
        if rule is not None:
            return None if rule.action is RuleAction.IGNORE else rule.resolve_destination(item)
        return self._fallback.destination_for(item) if self._fallback else None

    def rule_name_for(self, item: FileItem) -> str:
        rule = self._find(item)
        if rule is not None:
            return rule.name
        return f"Padrão ({self._fallback.label.lower()})" if self._fallback else ""
