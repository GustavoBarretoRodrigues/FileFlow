from pathlib import Path

from file_organizer.domain.entities import FileItem
from file_organizer.domain.strategies import ByExtensionStrategy


def item(name: str) -> FileItem:
    return FileItem(Path(name), 1)


def test_extension_is_uppercase():
    assert ByExtensionStrategy().destination_for(item("foto.jpg")) == "JPG"


def test_case_insensitive():
    s = ByExtensionStrategy()
    assert s.destination_for(item("A.PDF")) == s.destination_for(item("b.pdf"))


def test_no_extension():
    assert ByExtensionStrategy().destination_for(item("LICENSE")) == "SEM_EXTENSAO"
