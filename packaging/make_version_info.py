"""Gera packaging/version_info.txt (propriedades do .exe) a partir de __version__.

Uso:  python packaging/make_version_info.py   -> imprime a versao e grava o arquivo."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INIT = ROOT / "src" / "file_organizer" / "__init__.py"
BRANDING = ROOT / "src" / "file_organizer" / "branding.py"
OUT = ROOT / "packaging" / "version_info.txt"


def read_constant(path: Path, name: str) -> str:
    match = re.search(rf'^{name}\s*=\s*"([^"]*)"', path.read_text(encoding="utf-8"), re.MULTILINE)
    if not match:
        raise SystemExit(f"{name} nao encontrado em {path}")
    return match.group(1)


def version_tuple(version: str) -> tuple[int, int, int, int]:
    numbers = [int(n) for n in re.findall(r"\d+", version)][:4]
    return tuple(numbers + [0] * (4 - len(numbers)))  # type: ignore[return-value]


def render(version: str, name: str, publisher: str, copyright_: str, exe: str) -> str:
    v = version_tuple(version)
    dotted = ".".join(str(n) for n in v)
    return f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={v}, prodvers={v},
    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('041604B0', [
        StringStruct('CompanyName', '{publisher}'),
        StringStruct('FileDescription', '{name}'),
        StringStruct('FileVersion', '{dotted}'),
        StringStruct('InternalName', '{name}'),
        StringStruct('LegalCopyright', '{copyright_}'),
        StringStruct('OriginalFilename', '{exe}'),
        StringStruct('ProductName', '{name}'),
        StringStruct('ProductVersion', '{dotted}')])
    ]),
    VarFileInfo([VarStruct('Translation', [1046, 1200])])
  ]
)
"""


def main() -> None:
    version = read_constant(INIT, "__version__")
    text = render(version, read_constant(BRANDING, "APP_NAME"), read_constant(BRANDING, "PUBLISHER"),
                  read_constant(BRANDING, "COPYRIGHT"), read_constant(BRANDING, "EXE_NAME"))
    OUT.write_text(text, encoding="utf-8")
    print(version)


if __name__ == "__main__":
    main()
