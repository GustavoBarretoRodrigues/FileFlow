import pytest

from file_organizer.application.use_cases import (
    OrganizeFolderUseCase, OrganizeRequest, PreviewOrganizationUseCase,
)
from file_organizer.domain.entities import OperationStatus, RunStatus
from file_organizer.domain.errors import InvalidFolderError
from file_organizer.domain.strategies import ByExtensionStrategy
from file_organizer.infrastructure.database import Database, SqliteRunRepository
from file_organizer.infrastructure.filesystem import LocalFileSystem


@pytest.fixture
def repo():
    return SqliteRunRepository(Database(":memory:"))


@pytest.fixture
def use_case(repo):
    return OrganizeFolderUseCase(LocalFileSystem(), ByExtensionStrategy(), repo)


def make(tmp_path, *names):
    for n in names:
        (tmp_path / n).write_text("x")


def test_organizes_by_extension(tmp_path, use_case):
    make(tmp_path, "contrato.pdf", "nota.pdf", "foto.jpg", "musica.mp3")
    report = use_case.execute(OrganizeRequest(tmp_path))
    assert report.moved == 4 and report.errors == 0
    assert (tmp_path / "PDF" / "contrato.pdf").exists()
    assert (tmp_path / "JPG" / "foto.jpg").exists()
    assert (tmp_path / "MP3" / "musica.mp3").exists()


def test_case_insensitive_same_folder(tmp_path, use_case):
    make(tmp_path, "FOTO.JPG", "foto2.jpg")
    use_case.execute(OrganizeRequest(tmp_path))
    assert len(list((tmp_path / "JPG").iterdir())) == 2


def test_no_extension(tmp_path, use_case):
    make(tmp_path, "LICENSE")
    use_case.execute(OrganizeRequest(tmp_path))
    assert (tmp_path / "SEM_EXTENSAO" / "LICENSE").exists()


def test_never_overwrites(tmp_path, use_case):
    (tmp_path / "PDF").mkdir()
    (tmp_path / "PDF" / "a.pdf").write_text("antigo")
    (tmp_path / "a.pdf").write_text("novo")
    use_case.execute(OrganizeRequest(tmp_path))
    assert (tmp_path / "PDF" / "a.pdf").read_text() == "antigo"
    assert (tmp_path / "PDF" / "a (1).pdf").read_text() == "novo"


def test_dry_run_moves_nothing(tmp_path, use_case):
    make(tmp_path, "a.pdf")
    report = use_case.execute(OrganizeRequest(tmp_path, dry_run=True))
    assert (tmp_path / "a.pdf").exists() and not (tmp_path / "PDF").exists()
    assert report.operations[0].status == OperationStatus.PLANNED


def test_ignores_temp_files_and_subfolders(tmp_path, use_case):
    make(tmp_path, "x.tmp", "y.crdownload")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "z.pdf").write_text("x")
    report = use_case.execute(OrganizeRequest(tmp_path))
    assert report.moved == 0 and report.ignored_count == 2
    assert (tmp_path / "sub" / "z.pdf").exists()


def test_is_idempotent(tmp_path, use_case):
    make(tmp_path, "a.pdf")
    use_case.execute(OrganizeRequest(tmp_path))
    second = use_case.execute(OrganizeRequest(tmp_path))
    assert second.total == 0


def test_cancel(tmp_path, use_case):
    make(tmp_path, "a.pdf", "b.pdf")
    report = use_case.execute(OrganizeRequest(tmp_path), should_cancel=lambda: True)
    assert report.status == RunStatus.CANCELLED and report.moved == 0


def test_error_does_not_stop_batch(tmp_path, repo):
    class FlakyFS(LocalFileSystem):
        def move_safely(self, src, dest_dir):
            if src.name == "bad.pdf":
                raise PermissionError("em uso")
            return super().move_safely(src, dest_dir)

    make(tmp_path, "bad.pdf", "good.pdf")
    report = OrganizeFolderUseCase(FlakyFS(), ByExtensionStrategy(), repo).execute(
        OrganizeRequest(tmp_path))
    assert report.errors == 1 and report.moved == 1


def test_run_is_persisted(tmp_path, use_case, repo):
    make(tmp_path, "a.pdf")
    use_case.execute(OrganizeRequest(tmp_path))
    runs = repo.list_runs()
    assert len(runs) == 1 and runs[0].moved == 1


def test_invalid_folder(tmp_path):
    uc = PreviewOrganizationUseCase(LocalFileSystem(), ByExtensionStrategy())
    with pytest.raises(InvalidFolderError):
        uc.execute(tmp_path / "nao_existe")
