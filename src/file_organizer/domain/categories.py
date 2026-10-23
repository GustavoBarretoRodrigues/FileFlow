from __future__ import annotations

from typing import Iterable, Mapping

from .errors import CategoryConfigError

FALLBACK_CATEGORY = "Outros"
NO_EXTENSION_FOLDER = "SEM_EXTENSAO"
_INVALID_CHARS = set('\\/:*?"<>|')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
             *(f"LPT{i}" for i in range(1, 10))}

DEFAULT_CATEGORIES: dict[str, list[str]] = {
    "Documentos": ["pdf", "doc", "docx", "odt", "rtf", "txt", "md", "epub", "mobi"],
    "Planilhas": ["xls", "xlsx", "ods", "csv"],
    "Apresentações": ["ppt", "pptx", "odp", "key"],
    "Imagens": ["jpg", "jpeg", "png", "gif", "bmp", "webp", "svg", "tiff", "ico", "heic"],
    "Vídeos": ["mp4", "mkv", "avi", "mov", "wmv", "flv", "webm", "m4v"],
    "Áudios": ["mp3", "wav", "flac", "aac", "ogg", "m4a", "wma"],
    "Compactados": ["zip", "rar", "7z", "tar", "gz", "bz2"],
    "Programas": ["exe", "msi", "bat", "apk"],
    "Código": ["py", "js", "ts", "html", "css", "json", "xml", "sql", "java", "cs", "cpp"],
}


def normalize_extension(ext: str) -> str:
    return ext.strip().lstrip(".").upper()


def validate_category_name(name: str) -> str:
    name = name.strip()
    if not name:
        raise CategoryConfigError("O nome da categoria não pode ser vazio.")
    if len(name) > 60:
        raise CategoryConfigError(f"Nome de categoria muito longo: {name[:20]}...")
    if any(c in _INVALID_CHARS for c in name) or name.endswith("."):
        raise CategoryConfigError(f"Nome de categoria inválido para pasta do Windows: {name}")
    if name.split(".")[0].upper() in _RESERVED:
        raise CategoryConfigError(f"Nome reservado do Windows: {name}")
    return name


class CategoryMap:
    """Value object: mapeia extensao -> categoria. Cada extensao pertence a uma so categoria."""

    def __init__(self, categories: Mapping[str, Iterable[str]],
                 fallback: str = FALLBACK_CATEGORY,
                 split_by_extension: bool = False):
        self._fallback = validate_category_name(fallback)
        self._split = split_by_extension
        self._categories: dict[str, list[str]] = {}
        self._lookup: dict[str, str] = {}
        for raw_name, extensions in categories.items():
            name = validate_category_name(raw_name)
            if name in self._categories:
                raise CategoryConfigError(f"Categoria repetida: {name}")
            clean: list[str] = []
            for raw_ext in extensions:
                ext = normalize_extension(raw_ext)
                if not ext or ext in clean:
                    continue
                owner = self._lookup.get(ext)
                if owner is not None:
                    raise CategoryConfigError(
                        f"A extensão .{ext.lower()} está em '{owner}' e em '{name}'.")
                self._lookup[ext] = name
                clean.append(ext)
            self._categories[name] = clean

    @classmethod
    def default(cls) -> "CategoryMap":
        return cls(DEFAULT_CATEGORIES)

    @property
    def fallback(self) -> str:
        return self._fallback

    @property
    def split_by_extension(self) -> bool:
        return self._split

    def with_split(self, split_by_extension: bool) -> "CategoryMap":
        return CategoryMap(self.as_dict(), self._fallback, split_by_extension)

    def category_for(self, extension: str) -> str:
        return self._lookup.get(normalize_extension(extension), self._fallback)

    def folder_for(self, extension: str) -> str:
        """Pasta de destino: 'Documentos' ou, com subpastas, 'Documentos/PDF'."""
        category = self.category_for(extension)
        if not self._split:
            return category
        return f"{category}/{normalize_extension(extension) or NO_EXTENSION_FOLDER}"

    def as_dict(self) -> dict[str, list[str]]:
        return {k: [e.lower() for e in v] for k, v in self._categories.items()}
