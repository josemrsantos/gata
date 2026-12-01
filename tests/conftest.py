"""Shared test setup: no test writes a trace file unless it asks to (Spec 050)."""

import httpx
import pytest

from core import model_catalog, model_selection, provider_sources, roles, trace


@pytest.fixture(autouse=True)
def _fresh_model_choice():
    # A command's selection and prices are process-wide and must not leak.
    yield
    roles.reset()
    model_catalog.reset()


def _no_network(request):
    raise AssertionError(f"a test tried to reach {request.url.host}")


@pytest.fixture(autouse=True)
def _model_check_off(monkeypatch):
    # Entry-point tests call main(); the check would read the providers over the
    # network and rewrite configuration files.
    monkeypatch.setattr(model_selection, "ALLOWED", False)
    monkeypatch.setattr(
        provider_sources, "_transport", httpx.MockTransport(_no_network)
    )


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
