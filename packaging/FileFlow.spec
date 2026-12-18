# -*- mode: python ; coding: utf-8 -*-
# Gera dist/FileFlow/FileFlow.exe (pasta, nao arquivo unico: abre mais rapido e
# levanta menos falsos positivos de antivirus). Rode via packaging/build.ps1.
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))  # para o collect_submodules enxergar o pacote

# Watchdog escolhe o observador do sistema em tempo de execucao: garante todos os modulos.
hiddenimports = collect_submodules("watchdog") + collect_submodules("file_organizer")

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(SRC)],
    binaries=[],
    datas=[
        (str(ROOT / "assets" / "fileflow.ico"), "assets"),
        (str(ROOT / "assets" / "fileflow.png"), "assets"),
        (str(ROOT / "assets" / "ui"), "assets/ui"),   # marca de selecao e setas do tema
    ],
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

# FILEFLOW_CONSOLE=1 gera uma versao com janela de console, util para ver erros de inicializacao.
SHOW_CONSOLE = os.environ.get("FILEFLOW_CONSOLE") == "1"

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="FileFlow",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # UPX aumenta falsos positivos de antivirus
    console=SHOW_CONSOLE,
    icon=str(ROOT / "assets" / "fileflow.ico"),
    version=str(ROOT / "packaging" / "version_info.txt"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="FileFlow",
)
