from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field as dc_field
from datetime import datetime
from enum import Enum

from .categories import normalize_extension, validate_category_name
from .entities import FileItem
from .errors import CategoryConfigError, RuleConfigError

_MB = 1024 * 1024
_DAY = 86400


class Field(str, Enum):
    NAME = "name"
    EXTENSION = "extension"
    SIZE_MB = "size_mb"
    AGE_DAYS = "age_days"


class Operator(str, Enum):
    CONTAINS = "contains"
    STARTS_WITH = "starts_with"
    ENDS_WITH = "ends_with"
    EQUALS = "equals"
    MATCHES = "matches"          # padrao glob: * e ?
    IN_LIST = "in_list"
    NOT_IN_LIST = "not_in_list"
    GREATER_THAN = "greater_than"
    LESS_THAN = "less_than"
    OLDER_THAN = "older_than"
    NEWER_THAN = "newer_than"


ALLOWED_OPERATORS: dict[Field, tuple[Operator, ...]] = {
    Field.NAME: (Operator.CONTAINS, Operator.STARTS_WITH, Operator.ENDS_WITH,
                 Operator.EQUALS, Operator.MATCHES),
    Field.EXTENSION: (Operator.IN_LIST, Operator.NOT_IN_LIST),
    Field.SIZE_MB: (Operator.GREATER_THAN, Operator.LESS_THAN),
    Field.AGE_DAYS: (Operator.OLDER_THAN, Operator.NEWER_THAN),
}


@dataclass(frozen=True)
class Condition:
    field: Field
    operator: Operator
    value: str
    _parsed: object = dc_field(init=False, repr=False, compare=False, default=None)

    def __post_init__(self) -> None:
        if self.operator not in ALLOWED_OPERATORS[self.field]:
            raise RuleConfigError(f"Operador '{self.operator.value}' não vale para '{self.field.value}'.")
        object.__setattr__(self, "_parsed", self._parse())

    def _parse(self) -> object:
        raw = self.value.strip()
        if self.field is Field.NAME:
            if not raw:
                raise RuleConfigError("Informe um texto para a condição de nome.")
            return raw.casefold()
        if self.field is Field.EXTENSION:
            exts = frozenset(e for e in (normalize_extension(p) for p in re.split(r"[,;\s]+", raw)) if e)
            if not exts:
                raise RuleConfigError("Informe ao menos uma extensão.")
            return exts
        try:
            number = float(raw.replace(",", "."))
        except ValueError:
            raise RuleConfigError(f"Valor numérico inválido: '{self.value}'.") from None
        if number < 0:
            raise RuleConfigError("O valor não pode ser negativo.")
        return number

    def matches(self, item: FileItem, now: float) -> bool:
        op, parsed = self.operator, self._parsed
        if self.field is Field.NAME:
            name = item.name.casefold()
            if op is Operator.CONTAINS:
                return parsed in name
            if op is Operator.STARTS_WITH:
                return name.startswith(parsed)
            if op is Operator.ENDS_WITH:
                return name.endswith(parsed)
            if op is Operator.EQUALS:
                return name == parsed
            return fnmatch.fnmatchcase(name, parsed)
        if self.field is Field.EXTENSION:
            return (item.extension in parsed) == (op is Operator.IN_LIST)
        if self.field is Field.SIZE_MB:
            size = item.size_bytes / _MB
            return size > parsed if op is Operator.GREATER_THAN else size < parsed
        age = (now - item.modified_at) / _DAY
        return age >= parsed if op is Operator.OLDER_THAN else age < parsed


class MatchMode(str, Enum):
    ALL = "all"   # E: todas as condicoes precisam ser verdadeiras
    ANY = "any"   # OU: basta uma condicao ser verdadeira


class RuleAction(str, Enum):
    MOVE = "move"
    IGNORE = "ignore"   # funciona como filtro: mantem o arquivo no lugar


def validate_destination_template(template: str) -> str:
    """Valida e normaliza um destino relativo, ex.: 'Contratos/{ano}'."""
    text = template.strip().replace("\\", "/")
    if not text or text.startswith("/"):
        raise RuleConfigError("O destino deve ser um caminho relativo (ex.: Contratos/{ano}).")
    text = text.rstrip("/")
    probe = text.replace("{ano}", "2000").replace("{mes}", "01").replace("{ext}", "EXT")
    if "{" in probe or "}" in probe:
        raise RuleConfigError("Variável desconhecida. Use apenas {ano}, {mes} e {ext}.")
    for segment in probe.split("/"):
        if segment.strip() in ("", ".", ".."):
            raise RuleConfigError("Destino inválido: não use '..', '.' ou segmentos vazios.")
        try:
            validate_category_name(segment)
        except CategoryConfigError as exc:
            raise RuleConfigError(str(exc)) from None
    return text


@dataclass(frozen=True)
class Rule:
    name: str
    conditions: tuple[Condition, ...]
    action: RuleAction = RuleAction.MOVE
    destination: str = ""
    enabled: bool = True
    match_mode: MatchMode = MatchMode.ALL

    def __post_init__(self) -> None:
        name = self.name.strip()
        if not name:
            raise RuleConfigError("A regra precisa de um nome.")
        if not self.conditions:
            raise RuleConfigError("A regra precisa de ao menos uma condição.")
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "conditions", tuple(self.conditions))
        if self.action is RuleAction.MOVE:
            object.__setattr__(self, "destination", validate_destination_template(self.destination))
        else:
            object.__setattr__(self, "destination", "")

    def matches(self, item: FileItem, now: float) -> bool:
        results = (c.matches(item, now) for c in self.conditions)
        return any(results) if self.match_mode is MatchMode.ANY else all(results)

    def resolve_destination(self, item: FileItem) -> str:
        try:
            when = datetime.fromtimestamp(max(item.modified_at, 0.0))
        except (OverflowError, OSError, ValueError):
            when = datetime(1970, 1, 1)
        return (self.destination
                .replace("{ano}", f"{when.year:04d}")
                .replace("{mes}", f"{when.month:02d}")
                .replace("{ext}", item.extension or "SEM_EXTENSAO"))
