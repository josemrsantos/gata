"""The models each role uses (Spec 059 FR-013, FR-014)."""

import pytest

from core import model_catalog, roles
from core.model_catalog import Catalog, ModelRecord
from core.types import ModelSpec, ProvidersConfig
from llm import ClaudeProvider, GeminiProvider, GrokProvider


def _spec(provider="claude", model="m", timeout=None):
    return ModelSpec(provider=provider, model=model, timeout=timeout)


def test_shipped_file_gives_every_role_a_model():
    # Without any configuration every role must still have something to call.
    config = roles.shipped()
    assert len(config.panelists) == 3
    for role in roles.LIST_ROLES:
        assert getattr(config, role), role


def test_active_roles_default_to_the_shipped_file():
    # Code run outside a command still gets the preferred models.
    assert roles.active() == roles.shipped()


def test_activated_roles_and_notices_replace_the_default():
    # A command's selection and its warnings must reach every later stage.
    config = ProvidersConfig(panelists=[[_spec()]], aggregator=[_spec()])
    roles.activate(config, ["a warning"])
    assert roles.active().aggregator == config.aggregator
    assert roles.notices() == ["a warning"]
    roles.reset()
    assert roles.notices() == []


def test_missing_role_sections_are_filled_from_the_shipped_file():
    # An older providers.yaml with two sections must keep working (FR-013).
    old = ProvidersConfig(panelists=[[_spec()]], aggregator=[_spec(model="mine")])
    filled = roles.fill_missing(old)
    assert filled.aggregator == old.aggregator
    assert filled.topics == roles.shipped().topics
    assert filled.newsletter == roles.shipped().newsletter


@pytest.mark.parametrize(
    "provider, expected",
    [("claude", ClaudeProvider), ("gemini", GeminiProvider), ("grok", GrokProvider)],
)
def test_build_provider_makes_the_right_class_with_its_timeout(provider, expected):
    # Every role builds its callers through one place.
    built = roles.build_provider(_spec(provider, "x", 7.0))
    assert isinstance(built, expected)
    assert (built.model_id, built.timeout) == ("x", 7.0)


def test_only_a_claude_panelist_asks_for_low_effort():
    # Panelists run at low effort; an aggregator keeps the model's default.
    record = ModelRecord(effort=True)
    model_catalog.activate(Catalog({"claude": {"m": record}}))
    assert roles.build_provider(_spec(), panelist=True).effort == "low"
    assert roles.build_provider(_spec()).effort is None


def test_unknown_provider_is_rejected():
    # A provider the program cannot call must never be silently ignored.
    with pytest.raises(ValueError, match="unknown provider"):
        roles.build_provider(_spec("openai"))
