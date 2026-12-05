"""Identidade do produto. Tudo que o instalador e o Windows precisam enxergar fica aqui."""

APP_NAME = "FileFlow"
APP_USER_MODEL_ID = "FileFlow.App"            # agrupa janela/bandeja/atalhos na barra de tarefas
DATA_DIR_NAME = "FileFlow"                    # %APPDATA%\FileFlow
LEGACY_DATA_DIR_NAME = "FileOrganizer"        # nome usado durante o desenvolvimento
INSTANCE_MUTEX = "FileFlowSingleInstance"     # o Inno Setup (AppMutex) usa para detectar o app aberto
STARTUP_VALUE = "FileFlow"                    # valor em HKCU\...\Run
LEGACY_STARTUP_VALUE = "FileOrganizer"
EXE_NAME = "FileFlow.exe"
PUBLISHER = "FileFlow"                        # troque pelo seu nome/empresa antes de vender
COPYRIGHT = "Copyright (c) 2026 FileFlow"
