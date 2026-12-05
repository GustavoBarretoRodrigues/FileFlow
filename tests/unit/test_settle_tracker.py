from pathlib import Path

from file_organizer.application.monitoring import SettleTracker
from file_organizer.domain.entities import FileProbe
from file_organizer.domain.watched import WatchedFolder

P = Path("a.pdf")


def probe_factory(states):
    """states: caminho -> lista de FileProbe consumida a cada verificacao (ultimo se repete)."""
    calls = {}

    def probe(path):
        seq = states[path]
        i = calls.get(path, 0)
        calls[path] = i + 1
        return seq[min(i, len(seq) - 1)]
    return probe


def test_waits_for_quiet_period():
    t = SettleTracker(5)
    t.touch(P, 0)
    ok = probe_factory({P: [FileProbe(True, 10)]})
    assert t.pop_ready(4.9, ok) == []
    assert t.pop_ready(5.0, ok) == [P] and len(t) == 0


def test_new_events_restart_the_wait():
    t = SettleTracker(5)
    ok = probe_factory({P: [FileProbe(True, 10)]})
    t.touch(P, 0)
    t.touch(P, 4)           # arquivo ainda recebendo escrita
    assert t.pop_ready(8, ok) == []
    assert t.pop_ready(9, ok) == [P]


def test_repeated_touches_are_deduplicated():
    t = SettleTracker(2)
    for i in range(50):
        t.touch(P, i * 0.01)
    assert len(t) == 1


def test_file_in_use_is_deferred_then_released():
    t = SettleTracker(2)
    t.touch(P, 0)
    probe = probe_factory({P: [FileProbe(True, 10, in_use=True), FileProbe(True, 10, in_use=False)]})
    assert t.pop_ready(2, probe) == []          # aberto por outro programa
    assert t.pop_ready(3, probe) == []          # nova janela de espera ainda nao venceu
    assert t.pop_ready(4, probe) == [P]


def test_growing_size_defers_even_without_events():
    t = SettleTracker(2)
    t.touch(P, 0)
    probe = probe_factory({P: [FileProbe(True, 100, in_use=True), FileProbe(True, 200), FileProbe(True, 200)]})
    assert t.pop_ready(2, probe) == []   # em uso: guarda tamanho 100
    assert t.pop_ready(4, probe) == []   # tamanho mudou para 200: espera mais
    assert t.pop_ready(6, probe) == [P]  # estavel


def test_missing_file_is_dropped():
    t = SettleTracker(1)
    t.touch(P, 0)
    assert t.pop_ready(2, probe_factory({P: [FileProbe(False)]})) == []
    assert len(t) == 0


def test_gives_up_after_max_pending():
    t = SettleTracker(1, max_pending_seconds=10)
    t.touch(P, 0)
    busy = probe_factory({P: [FileProbe(True, 1, in_use=True)]})
    for now in (2, 4, 6, 8):
        assert t.pop_ready(now, busy) == []
    t.pop_ready(20, busy)
    assert len(t) == 0


def test_watched_folder_clamps_settle_seconds():
    assert WatchedFolder(Path("x"), settle_seconds=0).settle_seconds == 2
    assert WatchedFolder(Path("x"), settle_seconds=9999).settle_seconds == 120
    assert WatchedFolder("C:/x").path == Path("C:/x")
