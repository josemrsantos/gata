"""Writing providers.yaml with prices and alternatives (Spec 059 FR-015 to FR-017)."""

import os
import stat
from datetime import date

import pytest
import yaml

from core import providers_file as pf
from core.config_loader import load_providers_config
from core.model_catalog import Catalog, LaterPrice, LongPrice, ModelRecord, Price
from core.types import ModelSpec

TODAY = date(2026, 12, 1)


def _record(tier, inp, out, day=1, **extra):
    return ModelRecord(
        tier=tier, price=Price(inp, out), released=date(2026, 1, day), **extra
    )


def _catalog():
    return Catalog(
        {
            "claude": {
                "claude-sonnet-5-5": _record("sonnet", 2.0, 10.0, 5),
                "claude-sonnet-5": _record("sonnet", 2.0, 10.0, 3),
                "claude-haiku-5-5": ModelRecord(
                    tier="haiku",
                    price=Price(0.1, 0.5, long=LongPrice(100000, 0.5, 2.5)),
                    released=date(2026, 1, 6),
                ),
                "claude-opus-5-5": _record("opus", 4.0, 20.0, 4),
                "claude-opus-old": _record(
                    "opus", 5.0, 25.0, 9, shutdown=date(2027, 1, 22)
                ),
                "claude-sonnet-gone": _record("sonnet", 1.0, 1.0, 9, discontinued=True),
            },
            "gemini": {
                "gemini-3.5-flash-lite": _record("flash-lite", 0.3, 2.5, 2),
                "gemini-3.8-flash": ModelRecord(
                    tier="flash",
                    price=Price(
                        0.75,
                        3.75,
                        later=LaterPrice(date(2027, 1, 1), Price(1.5, 7.5)),
                    ),
                    released=date(2026, 1, 8),
                ),
                "gemini-9-preview": _record("pro", 1.0, 1.0, 9, stable=False),
                "gemini-4-argon": _record(None, 4.0, 20.0, 9),
                "gemini-free": ModelRecord(tier="pro", released=date(2026, 1, 9)),
                "gemini-3.1-flash-image": ModelRecord(
                    kind="image", tier="flash", price=Price(0.5, 60.0)
                ),
                "gemini-3-pro-image": ModelRecord(
                    kind="image", tier="pro", price=Price(2.0, 120.0)
                ),
            },
            "grok": {
                "grok-4.7": _record("grok", 2.0, 6.0, 7),
                "grok-4.3": _record("grok", 1.25, 2.5, 3),
                "grok-4.20-0309-non-reasoning": _record("grok", 1.25, 2.5, 1),
            },
        }
    )


_FILE = """\
# My header.
# Second line.

panelists:
  - - provider: claude
      model: claude-sonnet-5-5
      timeout: 25
    - provider: gemini
      model: gemini-3.5-flash-lite
  - - provider: grok
      model: grok-4.20-0309-non-reasoning
aggregator:
  - provider: grok
    model: grok-4.3
topics:
  - {provider: gemini, model: gemini-3.5-flash-lite}
"""


def _load(tmp_path, text):
    path = tmp_path / "providers.yaml"
    path.write_text(text)
    return load_providers_config(str(path))


def _render(tmp_path, text=_FILE, today=TODAY, catalog=None):
    document = pf.read(text, _load(tmp_path, text))
    return pf.render(document, catalog or _catalog(), today)


def _lines(text, section):
    block = text.split(f"\n{section}:\n")[1].split("\n\n")[0]
    return [line.rstrip() for line in block.split("\n")]


def test_every_active_line_shows_its_price(tmp_path):
    # The operator chooses by price, so each active line states it.
    lines = _lines("\n" + _render(tmp_path), "aggregator")
    assert lines[0].startswith("  - {provider: grok, model: grok-4.3}")
    assert lines[0].endswith("# $1.25 in, $2.50 out per 1M tokens")


def test_alternatives_are_the_newest_current_model_of_each_tier(tmp_path):
    # One choice per tier and provider, never old, preview, unpriced or unclear.
    lines = _lines("\n" + _render(tmp_path), "panelists")
    slot = lines[: lines.index("  - # slot 2")]
    commented = [
        line.split("model: ")[1].split("}")[0] for line in slot if "# - " in line
    ]
    assert commented == [
        "claude-haiku-5-5",
        "claude-opus-5-5",
        "gemini-3.8-flash",
        "grok-4.7",
    ]


def test_alternatives_sit_under_the_first_active_line_with_prices(tmp_path):
    # The layout of the contract: first choice, its alternatives, then fallbacks.
    lines = _lines("\n" + _render(tmp_path), "panelists")
    assert lines[0] == "  - # slot 1"
    assert lines[1].startswith(
        "    - {provider: claude, model: claude-sonnet-5-5, timeout: 25.0}"
    )
    assert lines[2].startswith("    # - {provider: claude, model: claude-haiku-5-5}")
    assert lines[2].endswith("# $0.10 in, $0.50 out")
    assert "gemini-3.5-flash-lite" in lines[6]


def test_grok_models_of_the_other_side_are_not_offered(tmp_path):
    # An alternative must not break the panelist and aggregator separation.
    text = "\n" + _render(tmp_path)
    assert "model: grok-4.3}" not in "\n".join(_lines(text, "panelists"))
    assert "grok-4.20-0309-non-reasoning" not in "\n".join(_lines(text, "aggregator"))


def test_google_only_and_image_sections_offer_only_suitable_models(tmp_path):
    # A commented line must always be one the section can really use.
    text = _FILE + "image:\n  - {provider: gemini, model: gemini-3.1-flash-image}\n"
    rendered = "\n" + _render(tmp_path, text)
    topics = "\n".join(_lines(rendered, "topics"))
    assert "claude" not in topics and "grok" not in topics
    assert "gemini-3.8-flash" in topics and "image" not in topics
    image = _lines(rendered, "image")
    assert [line for line in image if "# - " in line][0].count("gemini-3-pro-image")


def test_prices_follow_the_date(tmp_path):
    # After an announced price change the comments show the new price.
    after = _render(tmp_path, today=date(2027, 1, 1))
    assert "gemini-3.8-flash}" in after and "$1.50 in, $7.50 out" in after


def test_unpriced_active_model_says_so(tmp_path):
    # A hand-chosen model without a price must be visibly unpriced.
    text = _FILE.replace("grok-4.3", "grok-mystery")
    assert "# price unknown" in _render(tmp_path, text)


def test_header_order_timeouts_and_unknown_keys_are_kept(tmp_path):
    # A rewrite must not lose what the operator wrote (FR-017).
    text = _FILE + "my_notes: keep me\n"
    rendered = _render(tmp_path, text)
    assert rendered.startswith("# My header.\n# Second line.\n\npanelists:\n")
    assert rendered.index("aggregator:") < rendered.index("topics:")
    loaded = _load(tmp_path, rendered)
    assert loaded == _load(tmp_path, text)
    assert yaml.safe_load(rendered)["my_notes"] == "keep me"


def test_rendering_is_stable(tmp_path):
    # Rendering a rendered file changes nothing, so a quiet run writes nothing.
    once = _render(tmp_path)
    assert _render(tmp_path, once) == once
    assert not pf.changed(once, once)


def test_missing_sections_are_added_after_the_existing_ones(tmp_path):
    # An old two-section file gains the new roles without reordering the rest.
    config = _load(tmp_path, _FILE)
    config.audience = [ModelSpec("gemini", "gemini-3.5-flash-lite")]
    rendered = pf.render(pf.read(_FILE, config), _catalog(), TODAY)
    assert rendered.index("topics:") < rendered.index("audience:")
    assert pf.changed(_FILE, rendered)


def test_replaced_note_is_kept(tmp_path):
    # The record of what changed must survive later rewrites.
    document = pf.read(_FILE, _load(tmp_path, _FILE))
    document.lists["aggregator"][0] = pf.Entry(
        ModelSpec("grok", "grok-4.7"), "replaced grok-4.3 on 2026-12-01"
    )
    first = pf.render(document, _catalog(), TODAY)
    assert "per 1M tokens; replaced grok-4.3 on 2026-12-01" in first
    assert _render(tmp_path, first) == first


def test_discontinued_line_is_kept_commented_in_place(tmp_path):
    # A model nothing can replace stays visible, with the reason, but inactive.
    document = pf.read(_FILE, _load(tmp_path, _FILE))
    gone = ModelSpec("gemini", "gemini-gone", 4.0)
    reason = "discontinued 2026-12-01: no qualifying replacement"
    document.panelists[0].insert(1, pf.Retired(gone, reason))
    first = pf.render(document, _catalog(), TODAY)
    assert "    # - {provider: gemini, model: gemini-gone, timeout: 4.0}" in first
    assert reason in first
    assert "gemini-gone" not in str(_load(tmp_path, first))
    assert _render(tmp_path, first) == first


def test_swapping_a_hash_changes_the_choice_and_is_kept(tmp_path):
    # SC-002: two edited lines change a default, and the next run respects it.
    lines = _render(tmp_path).split("\n")
    active = next(
        i for i, x in enumerate(lines) if x.startswith("    - {") and "sonnet" in x
    )
    other = next(
        i
        for i, x in enumerate(lines)
        if "# - {provider: claude, model: claude-opus-5-5}" in x
    )
    lines[active] = lines[active].replace("    - {", "    # - {")
    lines[other] = lines[other].replace("    # - {", "    - {")
    edited = "\n".join(lines)
    config = _load(tmp_path, edited)
    assert config.panelists[0][0].model == "claude-opus-5-5"
    rewritten = pf.render(pf.read(edited, config), _catalog(), TODAY)
    assert _load(tmp_path, rewritten) == config
    assert "# - {provider: claude, model: claude-sonnet-5-5}" in rewritten


def test_a_hand_comment_alone_does_not_cause_a_rewrite(tmp_path):
    # FR-016: only a replacement, price, alternative or section change rewrites.
    rendered = _render(tmp_path)
    commented = rendered.replace("aggregator:\n", "# my own note\naggregator:\n")
    assert not pf.changed(commented, _render(tmp_path, commented))


@pytest.mark.parametrize(
    "edit",
    [
        lambda t: t.replace("$1.25 in", "$9.99 in"),
        lambda t: "\n".join(x for x in t.split("\n") if "claude-haiku-5-5" not in x),
    ],
)
def test_changed_price_or_alternative_causes_a_rewrite(tmp_path, edit):
    # A stale price or a missing alternative is corrected.
    rendered = _render(tmp_path)
    stale = edit(rendered)
    assert pf.changed(stale, _render(tmp_path, stale))


def test_odd_model_name_is_quoted_safely(tmp_path):
    # A hand-written name with special characters must stay valid YAML.
    text = _FILE.replace("model: grok-4.3", 'model: "odd: name}"')
    rendered = _render(tmp_path, text)
    assert _load(tmp_path, rendered).aggregator[0].model == "odd: name}"


def test_write_replaces_the_file_in_one_step_keeping_link_and_mode(tmp_path):
    # Two commands must never see half a file, and a linked file stays linked.
    real = tmp_path / "real.yaml"
    real.write_text("old")
    os.chmod(real, 0o640)
    link = tmp_path / "providers.yaml"
    link.symlink_to(real)
    pf.write(link, "new")
    assert link.is_symlink() and real.read_text() == "new"
    assert stat.S_IMODE(real.stat().st_mode) == 0o640
    assert sorted(p.name for p in tmp_path.iterdir()) == ["providers.yaml", "real.yaml"]


def test_write_creates_a_readable_file_and_its_folder(tmp_path):
    # A new file under ~/.gata must be readable by the operator's other tools.
    target = tmp_path / "new" / "providers.yaml"
    pf.write(target, "text")
    assert target.read_text() == "text"
    assert stat.S_IMODE(target.stat().st_mode) == 0o644


def test_failed_write_leaves_no_temporary_file(tmp_path, monkeypatch):
    # A write that fails must leave the old file and nothing else behind.
    target = tmp_path / "providers.yaml"
    target.write_text("old")

    def fail(*_):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError):
        pf.write(target, "new")
    assert target.read_text() == "old"
    assert [p.name for p in tmp_path.iterdir()] == ["providers.yaml"]
