class FileOrganizerError(Exception):
    """Erro base do dominio."""


class InvalidFolderError(FileOrganizerError):
    """Pasta inexistente, nao e diretorio ou sem permissao."""


class ProtectedFolderError(FileOrganizerError):
    """Pasta de sistema que nao pode ser organizada."""


class CategoryConfigError(FileOrganizerError):
    """Configuracao de categorias invalida (nome ruim ou extensao duplicada)."""


class RuleConfigError(FileOrganizerError):
    """Regra personalizada invalida (condicao, valor ou destino)."""


class BackupLimitError(FileOrganizerError):
    """Backup nao cabe no limite configurado ou no disco."""


class UndoError(FileOrganizerError):
    """Execucao nao pode ser desfeita (nao existe, simulacao ou ja desfeita)."""


class MonitorConfigError(FileOrganizerError):
    """Configuracao de monitoramento invalida (pasta duplicada, inexistente...)."""
