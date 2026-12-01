"""Invariants for the shipped preferred models and model facts (Spec 059).

Since Spec 059 the defaults live in core/providers.yaml and every price in
core/models.yaml. A default must be priced and in service, panels keep their provider
order, and no model name in program code decides anything.
"""

import ast
import re
from datetime import date
from pathlib import Path

import pytest

from core import model_catalog, roles
from core.config_loader import load_providers_config
from core.types import LIST_ROLES, ROLE_PROVIDERS

_REPO = Path(__file__).resolve().parent.parent

# Names that must never again be a built-in default: superseded by a same-tier
# successor, or already failing for our key (Spec 054 and Spec 059).
_NOT_DEFAULTS = {
    "gemini-3.1-flash-image-preview",
    "gemini-3-pro-image-preview",
    "gemini-2.5-flash-image",
    "gemini-2.5-flash-lite",
    "claude-sonnet-4-6",
    "claude-opus-4-7",
    "claude-haiku-4-5-20251001",
    "grok-build-0.1",
    "gemini-2.5-flash",
    "gemini-2.5-pro",
}
_MODEL_ID = re.compile(
    r"claude-(?:\d|sonnet|opus|haiku|fable|mythos)[\w.\-]*"
    r"|gemini-(?:\d|flash|pro|nano)[\w.\-]*"
    r"|grok-\d[\w.\-]*"
)


def _models(specs) -> list[str]:
    return [s.model for s in specs]


def _every_default() -> list:
    config = roles.shipped()
    specs = [s for slot in config.panelists for s in slot]
    for role in LIST_ROLES:
        specs += getattr(config, role)
    return specs


def test_panelists_keep_their_order_and_use_haiku_5_5():
    # The panel keeps one primary per provider; only Haiku moved to its successor.
    assert [_models(slot) for slot in roles.shipped().panelists] == [
        [
            "claude-sonnet-5-5",
            "gemini-3.5-flash-lite",
            "grok-4.20-0309-non-reasoning",
        ],
        ["grok-4.20-0309-non-reasoning", "gemini-3.5-flash-lite", "claude-haiku-5-5"],
        ["gemini-3.5-flash-lite", "grok-4.20-0309-non-reasoning", "claude-haiku-5-5"],
    ]


@pytest.mark.parametrize(
    "role, models",
    [
        ("aggregator", ["grok-4.3", "claude-sonnet-5-5", "gemini-3.8-flash"]),
        (
            "newsletter",
            [
                "gemini-3.1-flash-lite",
                "gemini-3.5-flash-lite",
                "gemini-3.8-flash",
                "gemini-3.1-pro-preview",
                "claude-haiku-5-5",
                "grok-4.20-0309-non-reasoning",
                "grok-4.3",
                "grok-4.5",
                "claude-sonnet-5-5",
                "claude-opus-5-5",
            ],
        ),
        ("audience", ["gemini-3.5-flash-lite", "gemini-3.8-flash"]),
        ("topics", ["gemini-3.5-flash-lite"]),
        ("image", ["gemini-3.1-flash-image", "gemini-3-pro-image"]),
        ("image_check", ["gemini-3.8-flash", "gemini-3.5-flash-lite"]),
    ],
)
def test_role_lists_match_the_spec(role, models):
    # FR-013 fixes each role's preferred models and their order.
    assert _models(getattr(roles.shipped(), role)) == models


def test_no_superseded_or_dead_model_is_a_default():
    # A superseded model must not come back as a default.
    leaked = set(_models(_every_default())) & _NOT_DEFAULTS
    assert not leaked, sorted(leaked)


def test_every_default_is_priced_and_in_service_in_the_shipped_file():
    # A default that is unpriced or discontinued would cost $0.00 or fail at once.
    catalog = model_catalog.load(model_catalog.SHIPPED)
    for spec in _every_default():
        record = catalog.get(spec.provider, spec.model)
        assert record is not None, spec.model
        assert record.price is not None, spec.model
        assert not record.discontinued, spec.model


def test_every_default_has_a_tier_so_it_can_be_replaced():
    # A default without a tier could never be replaced automatically.
    catalog = model_catalog.load(model_catalog.SHIPPED)
    for spec in _every_default():
        assert catalog.get(spec.provider, spec.model).tier, spec.model


def test_image_defaults_are_stable_image_models():
    # Image generation uses stable models only (constitution §1).
    catalog = model_catalog.load(model_catalog.SHIPPED)
    for spec in roles.shipped().image:
        record = catalog.get(spec.provider, spec.model)
        assert (record.kind, record.stable) == ("image", True), spec.model


def test_shipped_prices_know_the_2027_google_change():
    # The announced price rise must apply on its day without a manual edit.
    catalog = model_catalog.load(model_catalog.SHIPPED)
    price = catalog.price("gemini", "gemini-3.8-flash")
    assert price.on(date(2027, 1, 1)).input == 2 * price.on(date(2026, 12, 31)).input


def test_grok_panelist_and_aggregator_stay_distinct_models():
    # Constitution §6: the aggregator never judges its own proposal.
    config = roles.shipped()
    panel = {s.model for slot in config.panelists for s in slot if s.provider == "grok"}
    aggregator = {s.model for s in config.aggregator if s.provider == "grok"}
    assert panel and aggregator and panel.isdisjoint(aggregator)


def test_repository_providers_file_loads_and_covers_every_role():
    # The operator's file in the repository must always be usable.
    config = load_providers_config(str(_REPO / "providers.yaml"))
    assert config.panelists
    for role in ROLE_PROVIDERS:
        assert getattr(config, role), role


def _code_strings(path: Path) -> list[str]:
    """Every string value in a module's code, leaving out docstrings."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    documentation = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr):
            documentation.add(id(body[0].value))
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in documentation
    ]


def test_no_model_name_in_program_code():
    # SC-007: which model is called, its price and settings come from the two files.
    sources = [_REPO / "pipeline.py", _REPO / "newsletter_merge.py"]
    for folder in ("agents", "core", "llm"):
        sources += sorted((_REPO / folder).rglob("*.py"))
    named = {
        str(path.relative_to(_REPO)): found
        for path in sources
        if (found := [s for s in _code_strings(path) if _MODEL_ID.search(s)])
    }
    assert not named, named
