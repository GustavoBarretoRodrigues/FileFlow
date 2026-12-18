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


class MatchMode(str, Enum):
    """Modo global antigo (E/OU para a regra toda). So e lido ao migrar regras salvas
    em versoes anteriores; hoje cada condicao tem o seu proprio conectivo."""
    ALL = "all"
    ANY = "any"


class Connector(str, Enum):
    """Como a condicao se liga ao resultado acumulado das linhas anteriores (da esquerda
    para a direita, sem precedencia). Na 1a linha, 'nao' apenas nega a condicao."""
    AND = "and"          # E
    OR = "or"            # OU
    AND_NOT = "and_not"  # Nao      (E ... NAO)
    OR_NOT = "or_not"    # Se Nao   (OU ... NAO)


@dataclass(frozen=True)
class Condition:
    field: Field
    operator: Operator
    value: str
    connector: Connector = Connector.AND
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


class RuleAction(str, Enum):
    MOVE = "move"
    IGNORE = "ignore"   # funciona como filtro: mantem o arquivo no lugar


_DRIVE_PATH = re.compile(r"^[A-Za-z]:/")
_DRIVE_ONLY = re.compile(r"^[A-Za-z]:")


def is_absolute_destination(template: str) -> bool:
    """True para destinos com letra de unidade (ex.: D:\\Meus Arquivos\\Trabalho)."""
    return bool(_DRIVE_PATH.match(template.strip().replace("\\", "/")))


def validate_destination_template(template: str) -> str:
    """Valida e normaliza o destino de uma regra.

    Aceita caminho relativo a pasta organizada ('Contratos/{ano}') ou absoluto com letra
    de unidade ('D:/Meus Arquivos/Trabalho/{ano}'). Variaveis: {ano}, {mes}, {ext}."""
    text = template.strip().replace("\\", "/")
    if not text:
        raise RuleConfigError("Informe o destino (ex.: Contratos/{ano} ou D:\\Arquivos\\Trabalho).")
    absolute = bool(_DRIVE_PATH.match(text))
    if not absolute and (text.startswith("/") or _DRIVE_ONLY.match(text)):
        raise RuleConfigError(
            "Use um caminho relativo (Contratos/{ano}) ou completo com a unidade (D:\\Pasta). "
            "Caminhos de rede (\\\\servidor) não são aceitos: use uma letra de unidade.")
    text = text.rstrip("/")
    probe = text.replace("{ano}", "2000").replace("{mes}", "01").replace("{ext}", "EXT")
    if "{" in probe or "}" in probe:
        raise RuleConfigError("Variável desconhecida. Use apenas {ano}, {mes} e {ext}.")
    segments = probe.split("/")
    if absolute:
        segments = segments[1:]  # remove "D:"
        if not segments:
            raise RuleConfigError("Escolha uma pasta dentro da unidade (a raiz do disco não é permitida).")
    for segment in segments:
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
        result = False
        for index, condition in enumerate(self.conditions):
            value = condition.matches(item, now)
            connector = condition.connector
            negated = connector in (Connector.AND_NOT, Connector.OR_NOT)
            if index == 0:
                result = (not value) if negated else value
            elif connector is Connector.AND:
                result = result and value
            elif connector is Connector.OR:
                result = result or value
            elif connector is Connector.AND_NOT:
                result = result and not value
            else:  # OR_NOT
                result = result or not value
        return result

    def resolve_destination(self, item: FileItem) -> str:
        try:
            when = datetime.fromtimestamp(max(item.modified_at, 0.0))
        except (OverflowError, OSError, ValueError):
            when = datetime(1970, 1, 1)
        return (self.destination
                .replace("{ano}", f"{when.year:04d}")
                .replace("{mes}", f"{when.month:02d}")
                .replace("{ext}", item.extension or "SEM_EXTENSAO"))
