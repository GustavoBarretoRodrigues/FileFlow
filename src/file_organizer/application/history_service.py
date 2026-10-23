from __future__ import annotations

from file_organizer.domain.history import OperationRecord, RunRecord
from .ports import RunRepositoryPort


class HistoryService:
    """Consulta e manutencao do historico de execucoes."""

    def __init__(self, repo: RunRepositoryPort):
        self._repo = repo

    def list_runs(self, include_dry_runs: bool = False, limit: int = 200) -> list[RunRecord]:
        return self._repo.list_runs(limit, include_dry_runs)

    def get_run(self, run_id: int) -> RunRecord | None:
        return self._repo.get_run(run_id)

    def operations(self, run_id: int) -> list[OperationRecord]:
        return self._repo.list_operations(run_id)

    def delete_run(self, run_id: int) -> None:
        self._repo.delete_run(run_id)
