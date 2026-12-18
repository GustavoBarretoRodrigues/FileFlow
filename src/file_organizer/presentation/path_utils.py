"""Funcoes puras de apresentacao (sem Qt), faceis de testar."""
from __future__ import annotations

from file_organizer.domain.rules import is_absolute_destination


def fmt_size(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} B"


def display_destination(text: str) -> str:
    """Mostra caminhos com letra de unidade no estilo do Windows (D:\\Pasta\\Sub)."""
    return text.replace("/", "\\") if is_absolute_destination(text) else text


def keep_placeholder_suffix(old_text: str, new_dir: str) -> str:
    """Ao escolher uma pasta no seletor, preserva as variaveis do destino atual.

    'D:\\Antigo\\Trabalho\\{ano}\\{mes}' + nova pasta 'E:/Novo'  ->  'E:\\Novo\\{ano}\\{mes}'
    Sem variaveis no texto atual, devolve apenas a nova pasta."""
    new_dir = new_dir.strip().replace("/", "\\").rstrip("\\")
    normalized = old_text.replace("/", "\\")
    brace = normalized.find("{")
    if brace == -1:
        return new_dir
    cut = normalized.rfind("\\", 0, brace)
    suffix = normalized[cut:] if cut != -1 else "\\" + normalized
    return new_dir + suffix.rstrip("\\")
