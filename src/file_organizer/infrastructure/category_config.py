from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from file_organizer.domain.categories import FALLBACK_CATEGORY, CategoryMap
from file_organizer.domain.errors import CategoryConfigError

log = logging.getLogger(__name__)


class JsonCategoryConfig:
    """Guarda o mapa de categorias em JSON. Arquivo ausente/corrompido -> padrao."""

    def __init__(self, path: Path):
        self._path = path

    def load(self) -> CategoryMap:
        if not self._path.exists():
            return CategoryMap.default()
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return CategoryMap(data["categories"], data.get("fallback", FALLBACK_CATEGORY),
                               bool(data.get("split_by_extension", False)))
        except (OSError, ValueError, KeyError, TypeError, CategoryConfigError):
            log.exception("Configuracao de categorias invalida; usando o padrao")
            return CategoryMap.default()

    def save(self, category_map: CategoryMap) -> None:
        payload = {"version": 1, "fallback": category_map.fallback,
                   "split_by_extension": category_map.split_by_extension,
                   "categories": category_map.as_dict()}
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self._path)  # escrita atomica
