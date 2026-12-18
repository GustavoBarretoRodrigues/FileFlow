from __future__ import annotations

import os
import shutil
import stat
from pathlib import Path
from typing import Iterable, Iterator

from file_organizer.domain.entities import FileItem, FileProbe
from file_organizer.domain.errors import InvalidFolderError, ProtectedFolderError

IGNORED_EXTENSIONS = {".tmp", ".crdownload", ".part", ".partial", ".download"}
IGNORED_NAMES = {"desktop.ini", "thumbs.db"}
IGNORED_DIRS = {".git", ".svn", ".hg", "node_modules", "$recycle.bin",
                "system volume information", ".venv", "venv", "__pycache__"}
_REPARSE_POINT = 0x400  # junctions e similares no Windows


def _protected_roots() -> list[Path]:
    roots: list[Path] = []
    for var in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData"):
        value = os.environ.get(var)
        if value:
            roots.append(Path(value).resolve())
    return roots


class LocalFileSystem:
    def validate_folder(self, folder: Path) -> None:
        if not folder.exists() or not folder.is_dir():
            raise InvalidFolderError(f"Pasta invalida: {folder}")
        if not os.access(folder, os.R_OK | os.W_OK):
            raise InvalidFolderError(f"Sem permissao de leitura/escrita: {folder}")
        resolved = folder.resolve()
        if resolved.parent == resolved:
            raise ProtectedFolderError("Nao e permitido organizar a raiz de um disco.")
        for root in _protected_roots():
            if resolved == root or root in resolved.parents:
                raise ProtectedFolderError(f"Pasta protegida do sistema: {resolved}")

    def list_files(self, folder: Path, recursive: bool = False,
                   max_depth: int = 5) -> Iterator[FileItem]:
        stack: list[tuple[Path, int]] = [(folder, 0)]
        while stack:
            current, depth = stack.pop()
            try:
                with os.scandir(current) as entries:
                    for entry in entries:
                        try:
                            if entry.is_symlink():
                                continue
                            if entry.is_dir(follow_symlinks=False):
                                if recursive and depth < max_depth and not self._skip_dir(entry):
                                    stack.append((Path(entry.path), depth + 1))
                                continue
                            if not entry.is_file(follow_symlinks=False):
                                continue
                            st = entry.stat(follow_symlinks=False)
                            yield FileItem(Path(entry.path), st.st_size, st.st_mtime)
                        except OSError:
                            continue
            except OSError:
                continue

    @staticmethod
    def _skip_dir(entry: os.DirEntry) -> bool:
        name = entry.name.casefold()
        if name in IGNORED_DIRS or name.startswith("."):
            return True
        attrs = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
        blocked = (getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 0)
                   | getattr(stat, "FILE_ATTRIBUTE_SYSTEM", 0) | _REPARSE_POINT)
        return bool(attrs & blocked)

    def is_ignored(self, item: FileItem) -> bool:
        name = item.name.lower()
        if name in IGNORED_NAMES or item.path.suffix.lower() in IGNORED_EXTENSIONS:
            return True
        try:
            attrs = getattr(item.path.stat(), "st_file_attributes", 0)
            hidden = getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 0) | getattr(stat, "FILE_ATTRIBUTE_SYSTEM", 0)
            if attrs & hidden:
                return True
        except OSError:
            return True
        return name.startswith(".")

    def move_safely(self, src: Path, dest_dir: Path) -> Path:
        dest_dir.mkdir(parents=True, exist_ok=True)
        target = self._unique_target(dest_dir, src.name)
        shutil.move(str(src), str(target))
        return target

    def exists(self, path: Path) -> bool:
        return path.is_file()

    def validate_destination(self, path: Path) -> None:
        resolved = path.resolve()
        if resolved.parent == resolved:
            raise ProtectedFolderError("Não é permitido mover arquivos para a raiz de um disco.")
        for root in _protected_roots():
            if resolved == root or root in resolved.parents:
                raise ProtectedFolderError(f"Destino protegido do sistema: {resolved}")

    def stat_file(self, path: Path, root: Path) -> FileItem | None:
        try:
            relative = path.relative_to(root)
            for part in relative.parts[:-1]:  # pastas ignoradas / ocultas no caminho
                if part.casefold() in IGNORED_DIRS or part.startswith("."):
                    return None
            if path.is_symlink():
                return None
            st = path.stat()
            if not stat.S_ISREG(st.st_mode):
                return None
            return FileItem(path, st.st_size, st.st_mtime)
        except (OSError, ValueError):
            return None

    def probe(self, path: Path) -> FileProbe:
        try:
            st = path.stat()
        except OSError:
            return FileProbe(False)
        if not stat.S_ISREG(st.st_mode):
            return FileProbe(False)
        in_use = False
        try:
            with open(path, "ab"):  # no Windows falha se outro programa esta escrevendo
                pass
        except PermissionError:
            in_use = os.access(path, os.W_OK)  # somente-leitura nao conta como "em uso"
        except OSError:
            in_use = True
        return FileProbe(True, st.st_size, in_use)

    def restore_file(self, src: Path, original: Path, copy: bool = False) -> tuple[Path, bool]:
        original.parent.mkdir(parents=True, exist_ok=True)
        target = self._unique_target(original.parent, original.name)
        if copy:
            shutil.copy2(str(src), str(target))
        else:
            shutil.move(str(src), str(target))
        return target, target != original

    def remove_empty_dirs(self, dirs: Iterable[Path], stop_at: Path) -> list[Path]:
        root = stop_at.resolve()
        removed: list[Path] = []
        for directory in sorted(set(dirs), key=lambda p: len(p.parts), reverse=True):
            current = directory
            while True:
                try:
                    resolved = current.resolve()
                except OSError:
                    break
                if resolved == root or root not in resolved.parents:
                    break
                try:
                    current.rmdir()  # so remove se estiver realmente vazia
                except OSError:
                    break
                removed.append(current)
                current = current.parent
        return removed

    @staticmethod
    def _unique_target(dest_dir: Path, name: str) -> Path:
        candidate = dest_dir / name
        if not candidate.exists():
            return candidate
        stem, suffix = Path(name).stem, Path(name).suffix
        counter = 1
        while True:
            candidate = dest_dir / f"{stem} ({counter}){suffix}"
            if not candidate.exists():
                return candidate
            counter += 1
