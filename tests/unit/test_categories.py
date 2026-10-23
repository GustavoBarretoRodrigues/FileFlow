from pathlib import Path

import pytest

from file_organizer.domain.categories import CategoryMap
from file_organizer.domain.entities import FileItem
from file_organizer.domain.errors import CategoryConfigError
from file_organizer.domain.strategies import ByCategoryStrategy


def item(name):
    return FileItem(Path(name), 1)


def test_default_map_groups_known_extensions():
    s = ByCategoryStrategy(CategoryMap.default())
    assert s.destination_for(item("a.pdf")) == "Documentos"
    assert s.destination_for(item("a.JPG")) == "Imagens"
    assert s.destination_for(item("a.mp4")) == "Vídeos"
    assert s.destination_for(item("a.mp3")) == "Áudios"


def test_unknown_and_no_extension_go_to_fallback():
    s = ByCategoryStrategy(CategoryMap.default())
    assert s.destination_for(item("a.xyz")) == "Outros"
    assert s.destination_for(item("LICENSE")) == "Outros"


def test_extension_normalization():
    m = CategoryMap({"Docs": [".PDF", " docx "]})
    assert m.category_for("pdf") == "Docs" and m.category_for("DOCX") == "Docs"


def test_duplicate_extension_is_rejected():
    with pytest.raises(CategoryConfigError):
        CategoryMap({"A": ["pdf"], "B": ["PDF"]})


@pytest.mark.parametrize("bad", ["", "  ", "a/b", "a:b", "nome."])
def test_invalid_category_names(bad):
    with pytest.raises(CategoryConfigError):
        CategoryMap({bad: ["x"]})


def test_custom_fallback():
    assert CategoryMap({"A": ["x"]}, fallback="Diversos").category_for("zzz") == "Diversos"


def test_split_by_extension_destinations():
    m = CategoryMap.default().with_split(True)
    s = ByCategoryStrategy(m)
    assert s.destination_for(item("a.pdf")) == "Documentos/PDF"
    assert s.destination_for(item("a.XLSX")) == "Planilhas/XLSX"
    assert s.destination_for(item("a.xyz")) == "Outros/XYZ"
    assert s.destination_for(item("LICENSE")) == "Outros/SEM_EXTENSAO"


def test_split_is_off_by_default_and_with_split_keeps_categories():
    base = CategoryMap({"Docs": ["pdf"]}, fallback="Diversos")
    assert not base.split_by_extension and base.folder_for("pdf") == "Docs"
    split = base.with_split(True)
    assert split.fallback == "Diversos" and split.folder_for("pdf") == "Docs/PDF"
