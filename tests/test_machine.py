"""gms.machine: tabs turned off on purpose or for lack of memory, with the reason the page shows."""
from gms import machine


def test_disable_by_env(monkeypatch):
    monkeypatch.setenv("GMS_DISABLE", "ming, listen")
    assert "GMS_DISABLE" in machine.disabled("ming")
    assert "GMS_DISABLE" in machine.disabled("listen")
    monkeypatch.setenv("GMS_DISABLE", "")
    if not machine.MAC:
        assert machine.disabled("ming") is None  # Linux: only turned off on purpose


def test_small_mac_turns_heavy_engines_off(monkeypatch):
    monkeypatch.setattr(machine, "MAC", True)
    monkeypatch.setattr(machine, "total_gib", lambda: 16.0)
    monkeypatch.delenv("GMS_DISABLE", raising=False)
    why = machine.disabled("ming")
    assert why and "96 GB" in why and "16 GB" in why
    assert machine.disabled("magenta")  # 24 GB needed
    monkeypatch.setattr(machine, "total_gib", lambda: 256.0)
    assert machine.disabled("ming") is None and machine.disabled("magenta") is None


def test_memory_numbers_are_sane():
    assert machine.total_gib() > 0
    assert 0 <= machine.available_gib() <= machine.total_gib() + 1
    assert machine.guard_floor_gib() >= 2
