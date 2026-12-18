import re
import sys
from pathlib import Path

from file_organizer import __version__, branding
from file_organizer.resources import resource_path

ROOT = Path(__file__).resolve().parents[2]
ISS = (ROOT / "packaging" / "installer.iss").read_text(encoding="utf-8")
SPEC = (ROOT / "packaging" / "FileFlow.spec").read_text(encoding="utf-8")


def iss_value(key):
    return re.search(rf"^{key}=(.+)$", ISS, re.MULTILINE).group(1).strip()


def test_installer_matches_branding():
    assert iss_value("AppMutex") == branding.INSTANCE_MUTEX
    assert f'ValueName: "{branding.STARTUP_VALUE}"' in ISS
    assert f'#define MyAppExeName "{branding.EXE_NAME}"' in ISS
    assert f'#define MyAppName "{branding.APP_NAME}"' in ISS
    assert f"{{userappdata}}\\{branding.DATA_DIR_NAME}" in ISS     # pasta apagada na desinstalacao
    assert "--minimized" in ISS


def test_installer_app_id_is_a_valid_guid():
    app_id = iss_value("AppId")
    assert re.fullmatch(r"\{\{[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}\}", app_id)


def test_installer_default_version_matches_package():
    assert f'#define MyAppVersion "{__version__}"' in ISS


def test_spec_bundles_existing_assets_and_names_the_exe():
    for asset in ("fileflow.ico", "fileflow.png"):
        assert f'"{asset}"' in SPEC and (ROOT / "assets" / asset).is_file()
    assert 'assets/ui' in SPEC and (ROOT / "assets" / "ui" / "check.png").is_file()
    assert 'name="FileFlow"' in SPEC and "watchdog" in SPEC
    assert "upx=False" in SPEC


def test_version_info_generation():
    sys.path.insert(0, str(ROOT / "packaging"))
    import make_version_info as m
    assert m.version_tuple("1.2.3") == (1, 2, 3, 0)
    assert m.version_tuple("1.0.0-beta") == (1, 0, 0, 0)
    text = m.render("1.2.3", "FileFlow", "ACME", "(c) ACME", "FileFlow.exe")
    assert "filevers=(1, 2, 3, 0)" in text and "'OriginalFilename', 'FileFlow.exe'" in text
    assert m.read_constant(m.INIT, "__version__") == __version__


def test_resources_resolve_in_source_mode():
    assert resource_path("assets/fileflow.ico").is_file()
    assert resource_path("assets/fileflow.png").is_file()


def test_ico_has_all_windows_sizes():
    try:
        from PIL import Image
    except ImportError:
        return  # Pillow nao instalado: ignora
    sizes = set(Image.open(ROOT / "assets" / "fileflow.ico").info["sizes"])
    assert {(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)} <= sizes
