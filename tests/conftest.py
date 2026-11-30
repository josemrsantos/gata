"""Shared test setup: no test writes a trace file unless it asks to (Spec 050)."""

import pytest

from core import trace


@pytest.fixture(autouse=True)
def _tracing_off(monkeypatch):
    # Entry-point tests call main(); tracing would write into the real home folder.
    monkeypatch.setattr(trace, "ALLOWED", False)


@pytest.fixture
def traced(monkeypatch, tmp_path):
    """Allow tracing, with the fallback folder inside this test's temporary folder."""
    logs = tmp_path / "home" / ".gata" / "logs"
    monkeypatch.setattr(trace, "ALLOWED", True)
    monkeypatch.setattr(trace, "fallback_dir", lambda: logs)
    return logs
