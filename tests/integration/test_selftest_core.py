from file_organizer.selftest import core_checks


def test_selftest_core_checks_pass_without_watchdog(tmp_path):
    results = core_checks(tmp_path, include_watchdog=False)
    failed = [f"{r.name}: {r.detail}" for r in results if not r.ok]
    assert not failed, failed
    assert [r.name for r in results] == ["versao", "recursos", "banco de dados", "organizar e desfazer"]
