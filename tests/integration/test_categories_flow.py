from file_organizer.application.strategy_catalog import BY_CATEGORY, BY_EXTENSION, StrategyCatalog
from file_organizer.application.use_cases import OrganizeFolderUseCase, OrganizeRequest, ScanOptions
from file_organizer.domain.categories import CategoryMap
from file_organizer.domain.strategies import ByExtensionStrategy
from file_organizer.infrastructure.category_config import JsonCategoryConfig
from file_organizer.infrastructure.filesystem import LocalFileSystem


def test_organize_by_category_overrides_default_strategy(tmp_path):
    for n in ["a.pdf", "b.docx", "c.jpg", "d.mp3", "e.mp4", "f.xyz"]:
        (tmp_path / n).write_text("x")
    catalog = StrategyCatalog(JsonCategoryConfig(tmp_path / "cfg.json"))
    uc = OrganizeFolderUseCase(LocalFileSystem(), ByExtensionStrategy())
    report = uc.execute(OrganizeRequest(tmp_path, strategy=catalog.get(BY_CATEGORY)))
    assert report.strategy == "by_category" and report.moved == 6
    assert (tmp_path / "Documentos" / "a.pdf").exists()
    assert (tmp_path / "Documentos" / "b.docx").exists()
    assert (tmp_path / "Imagens" / "c.jpg").exists()
    assert (tmp_path / "Áudios" / "d.mp3").exists()
    assert (tmp_path / "Vídeos" / "e.mp4").exists()
    assert (tmp_path / "Outros" / "f.xyz").exists()


def test_default_strategy_still_by_extension(tmp_path):
    (tmp_path / "a.pdf").write_text("x")
    uc = OrganizeFolderUseCase(LocalFileSystem(), ByExtensionStrategy())
    uc.execute(OrganizeRequest(tmp_path))
    assert (tmp_path / "PDF" / "a.pdf").exists()


def test_config_roundtrip_and_custom_rule(tmp_path):
    cfg = JsonCategoryConfig(tmp_path / "cfg.json")
    cfg.save(CategoryMap({"Contratos": ["pdf"]}, fallback="Diversos"))
    loaded = cfg.load()
    assert loaded.category_for("pdf") == "Contratos" and loaded.fallback == "Diversos"


def test_corrupted_config_falls_back_to_default(tmp_path):
    path = tmp_path / "cfg.json"
    path.write_text("{ nao e json")
    assert JsonCategoryConfig(path).load().category_for("pdf") == "Documentos"


def test_catalog_returns_extension_strategy():
    catalog = StrategyCatalog(JsonCategoryConfig(__import__("pathlib").Path("x.json")))
    assert catalog.get(BY_EXTENSION).name == "by_extension"


def test_organize_with_subcategories_and_idempotency(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    for n in ["contrato.pdf", "nota.pdf", "planilha.xlsx", "foto.jpg", "foto.png", "x.zzz"]:
        (work / n).write_text("x")
    cfg = JsonCategoryConfig(tmp_path / "cfg.json")
    cfg.save(CategoryMap.default().with_split(True))
    assert cfg.load().split_by_extension is True
    catalog = StrategyCatalog(cfg)
    uc = OrganizeFolderUseCase(LocalFileSystem(), ByExtensionStrategy())
    scan = ScanOptions(include_subfolders=True)
    report = uc.execute(OrganizeRequest(work, strategy=catalog.get(BY_CATEGORY), scan=scan))
    assert report.moved == 6
    assert (work / "Documentos" / "PDF" / "contrato.pdf").exists()
    assert (work / "Documentos" / "PDF" / "nota.pdf").exists()
    assert (work / "Planilhas" / "XLSX" / "planilha.xlsx").exists()
    assert (work / "Imagens" / "JPG" / "foto.jpg").exists()
    assert (work / "Imagens" / "PNG" / "foto.png").exists()
    assert (work / "Outros" / "ZZZ" / "x.zzz").exists()
    second = uc.execute(OrganizeRequest(work, strategy=catalog.get(BY_CATEGORY), scan=scan))
    assert second.moved == 0 and not second.operations   # ja no lugar certo


def test_old_config_without_flag_defaults_to_flat(tmp_path):
    path = tmp_path / "cfg.json"
    path.write_text('{"version": 1, "fallback": "Outros", "categories": {"Docs": ["pdf"]}}')
    assert JsonCategoryConfig(path).load().split_by_extension is False
