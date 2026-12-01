"""The check at the start of a command (Spec 059).

Providers are pretended: each test describes what the three of them would report.
"""

import logging
from datetime import date
from pathlib import Path

import pytest
import yaml

from core import model_catalog, provider_sources, roles
from core import model_selection as ms
from core.config_loader import load_providers_config
from core.model_catalog import Listed, Price, ProviderResult, Retirement
from core.types import LIST_ROLES

TODAY = date(2026, 12, 1)
LOGGER = "core.model_selection"


class World:
    """What the providers report; tests add, remove and alter models."""

    def __init__(self) -> None:
        self.results = {
            p: ProviderResult(listed={}, prices={}, retirement={})
            for p in ("claude", "gemini", "grok")
        }
        self.calls: list[tuple] = []

    def add(
        self,
        name,
        tier="auto",
        price=(1.0, 2.0),
        day=1,
        kind="text",
        stable=True,
        shutdown=None,
        retired=False,
        replacement=None,
        aliases=(),
    ):
        provider = name.split("-")[0]
        result = self.results[provider]
        if tier == "auto":
            tier = provider_sources.tier_from_name(provider, name)
        result.listed[name] = Listed(
            kind=kind,
            tier=tier,
            stable=stable,
            released=date(2026, 1, day),
            aliases=list(aliases),
        )
        if price is not None:
            result.prices[name] = Price(*price)
        if shutdown or retired or replacement:
            result.retirement[name] = Retirement(
                shutdown=shutdown, retired=retired, replacement=replacement
            )
        return self

    def collect(self, keys, wanted, today, **_):
        self.calls.append((keys, list(wanted), today))
        return self.results


def _basic_world() -> World:
    world = World()
    world.add("claude-sonnet-3", price=(3.0, 15.0), day=3)
    world.add("claude-haiku-2", price=(0.1, 0.5), day=2)
    world.add("gemini-3-flash", price=(0.75, 3.75), day=3)
    world.add("gemini-3-flash-lite", price=(0.3, 2.5), day=3)
    world.add("gemini-3-flash-image", price=(0.5, 60.0), kind="image", day=3)
    world.add("grok-fast", price=(1.25, 2.5), day=2)
    world.add("grok-big", price=(2.0, 6.0), day=5)
    return world


@pytest.fixture
def world(monkeypatch, tmp_path):
    """Switch the check on, with a pretended provider side and a temporary home."""
    state = _basic_world()
    monkeypatch.setattr(ms, "ALLOWED", True)
    monkeypatch.setattr(provider_sources, "collect", state.collect)
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path / "home"))
    monkeypatch.chdir(tmp_path)
    for name in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "XAI_API_KEY"):
        monkeypatch.setenv(name, f"value-of-{name}")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    return state


def _entry(name, timeout=None):
    extra = f", timeout: {timeout}" if timeout else ""
    return f"{{provider: {name.split('-')[0]}, model: {name}{extra}}}"


def _file(tmp_path, panelists=None, **sections):
    """Write a complete providers.yaml; any section can be replaced."""
    panelists = panelists or [["claude-sonnet-3"], ["grok-fast"], ["gemini-3-flash"]]
    lists = {
        "aggregator": ["grok-big", "claude-sonnet-3"],
        "newsletter": ["gemini-3-flash-lite"],
        "audience": ["gemini-3-flash-lite"],
        "topics": ["gemini-3-flash-lite"],
        "image": ["gemini-3-flash-image"],
        "image_check": ["gemini-3-flash"],
        **sections,
    }
    text = "# header\n\npanelists:\n"
    for slot in panelists:
        text += "  -\n" + "".join(f"    - {_entry(*_pair(n))}\n" for n in slot)
    for role, names in lists.items():
        text += f"{role}:\n" + "".join(f"  - {_entry(*_pair(n))}\n" for n in names)
    path = tmp_path / "providers.yaml"
    path.write_text(text)
    return path


def _pair(name):
    return name if isinstance(name, tuple) else (name,)


def _prepare(path, needed=(), today=TODAY):
    return ms.prepare(None if path is None else str(path), needed, today=today)


def _models(specs):
    return [s.model for s in specs]


def _warnings(caplog):
    return [
        r.getMessage()
        for r in caplog.records
        if r.name == LOGGER and r.levelno >= logging.WARNING
    ]


# -- what stays --


def test_nothing_changes_when_every_model_exists(world, tmp_path):
    # A check that finds everything present must not move any choice.
    path = _file(tmp_path)
    before = load_providers_config(str(path))
    assert _prepare(path) == before
    assert roles.active() == before


def test_second_quiet_run_modifies_no_file_and_says_nothing(world, tmp_path, caplog):
    # SC-005 and FR-023: unchanged provider data means no writes and no lines.
    path = _file(tmp_path)
    _prepare(path)
    first = (path.read_bytes(), (tmp_path / "models.yaml").read_bytes())
    stamps = (path.stat().st_mtime_ns, (tmp_path / "models.yaml").stat().st_mtime_ns)
    caplog.clear()
    _prepare(path)
    assert (path.read_bytes(), (tmp_path / "models.yaml").read_bytes()) == first
    assert stamps == (
        path.stat().st_mtime_ns,
        (tmp_path / "models.yaml").stat().st_mtime_ns,
    )
    assert _warnings(caplog) == []


def test_check_asks_with_the_environment_keys_and_claude_names(world, tmp_path):
    # Each provider needs its own key, and Claude names may have to be looked up.
    _prepare(_file(tmp_path))
    keys, wanted, today = world.calls[0]
    assert keys == {
        "claude": "value-of-ANTHROPIC_API_KEY",
        "gemini": "value-of-GEMINI_API_KEY",
        "grok": "value-of-XAI_API_KEY",
    }
    assert wanted == ["claude-sonnet-3"]
    assert today == TODAY and len(world.calls) == 1


def test_google_key_is_used_when_the_gemini_one_is_absent(world, tmp_path, monkeypatch):
    # The Google library accepts either name, so the check must too.
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.setenv("GOOGLE_API_KEY", "g")
    _prepare(_file(tmp_path))
    assert world.calls[0][0]["gemini"] == "g"


def test_switched_off_check_fetches_and_writes_nothing(world, tmp_path, monkeypatch):
    # Tests of the commands rely on a switch that keeps them offline.
    monkeypatch.setattr(ms, "ALLOWED", False)
    path = _file(tmp_path)
    before = path.read_text()
    config = _prepare(path)
    assert not world.calls and path.read_text() == before
    assert not (tmp_path / "models.yaml").exists()
    assert roles.active() == config


def test_failed_check_changes_nothing_and_says_so(world, tmp_path, caplog):
    # FR-004: without a list, a configured model must never be replaced.
    world.results["claude"] = ProviderResult(
        problems=["model check skipped for claude: HTTP 500"]
    )
    config = _prepare(_file(tmp_path, [["claude-sonnet-9"]]))
    assert _models(config.panelists[0]) == ["claude-sonnet-9"]
    assert "model check skipped for claude: HTTP 500" in _warnings(caplog)


def test_unanswered_name_is_kept(world, tmp_path):
    # A name that could not be looked up proves nothing.
    world.results["claude"].unknown = {"claude-sonnet-9"}
    config = _prepare(_file(tmp_path, [["claude-sonnet-9"]]))
    assert _models(config.panelists[0]) == ["claude-sonnet-9"]


def test_model_known_by_an_alias_exists(world, tmp_path):
    # FR-003: a provider's other name for a model is not a missing model.
    world.add("grok-big", price=(2.0, 6.0), aliases=["grok-big-new"])
    config = _prepare(_file(tmp_path, aggregator=["grok-big-new"]))
    assert _models(config.aggregator) == ["grok-big-new"]


def test_listed_but_unrecorded_model_exists(world, tmp_path):
    # A model of another kind is still a model the provider has.
    world.results["gemini"].unrecorded = {"gemini-3-flash-tts"}
    config = _prepare(_file(tmp_path, topics=["gemini-3-flash-tts"]))
    assert _models(config.topics) == ["gemini-3-flash-tts"]


# -- what counts as discontinued --


def test_missing_model_is_replaced_and_reported_with_both_prices(
    world, tmp_path, caplog
):
    # US1: one line names the role, both models and both prices.
    world.add("claude-sonnet-1", price=(9.0, 9.0), retired=True)
    path = _file(tmp_path, [[("claude-sonnet-1", 25.0)], ["grok-fast"]])
    config = _prepare(path)
    assert config.panelists[0][0].model == "claude-sonnet-3"
    assert config.panelists[0][0].timeout == 25.0
    assert (
        "model replaced in panelists slot 1: claude-sonnet-1 ($9.00/$9.00) ->"
        " claude-sonnet-3 ($3.00/$15.00) per 1M tokens — claude-sonnet-1 is"
        " discontinued"
    ) in _warnings(caplog)
    text = path.read_text()
    assert "replaced claude-sonnet-1 on 2026-12-01" in text
    assert load_providers_config(str(path)).panelists[0][0].timeout == 25.0


def test_rewritten_file_stays_unchanged_afterwards(world, tmp_path):
    # The replacement note and prices must not cause a rewrite on every run.
    path = _file(tmp_path, [["claude-sonnet-1"], ["grok-fast"]])
    _prepare(path)
    first = path.read_text()
    _prepare(path, today=date(2026, 12, 2))
    assert path.read_text() == first


@pytest.mark.parametrize(
    "facts",
    [{"retired": True}, {"shutdown": TODAY, "retired": True}],
)
def test_model_the_retirement_page_ends_is_replaced(world, tmp_path, facts):
    # A listed model that is shut down or redirected is discontinued (FR-003).
    world.add("claude-sonnet-1", **facts)
    config = _prepare(_file(tmp_path, [["claude-sonnet-1"]]))
    assert _models(config.panelists[0]) == ["claude-sonnet-3"]


def test_model_past_its_listed_shutdown_date_is_replaced(world, tmp_path):
    # Claude's own list can give the date, and it arriving is enough.
    world.add("claude-sonnet-1")
    world.results["claude"].listed["claude-sonnet-1"].shutdown = TODAY
    config = _prepare(_file(tmp_path, [["claude-sonnet-1"]]))
    assert _models(config.panelists[0]) == ["claude-sonnet-3"]


def test_announced_shutdown_warns_once_and_changes_nothing(world, tmp_path, caplog):
    # FR-005: a future date only warns, once, however often the model is used.
    world.add("claude-sonnet-3", shutdown=date(2027, 1, 22))
    config = _prepare(_file(tmp_path))
    assert config.panelists[0][0].model == "claude-sonnet-3"
    dated = [w for w in _warnings(caplog) if "shut down" in w]
    assert dated == ["claude-sonnet-3 is announced to shut down on 2027-01-22"]


# -- choosing --


@pytest.mark.parametrize(
    "unfit",
    [
        {"stable": False},
        {"price": None},
        {"retired": True},
        {"tier": "opus"},
        {"tier": None},
        {"kind": "image"},
    ],
)
def test_unfit_models_are_never_chosen(world, tmp_path, unfit):
    # FR-008: same tier and kind, stable, priced and in service, or nothing.
    world.add("claude-sonnet-8", day=20, **{"price": (0.01, 0.01), **unfit})
    config = _prepare(_file(tmp_path, [["claude-sonnet-1"]]))
    assert _models(config.panelists[0]) == ["claude-sonnet-3"]


def test_model_only_remembered_is_not_chosen(world, tmp_path):
    # Only a model the provider's own list holds can be selected (FR-007).
    (tmp_path / "models.yaml").write_text(
        "claude:\n  claude-sonnet-0:\n    tier: sonnet\n"
        "    price: {input: 0.0, output: 0.0}\n"
    )
    config = _prepare(_file(tmp_path, [["claude-sonnet-1"]]))
    assert _models(config.panelists[0]) == ["claude-sonnet-3"]


@pytest.mark.parametrize(
    "better, worse",
    [
        # no announced shutdown beats a cheaper model with one
        ({"price": (9, 9)}, {"price": (1, 1), "shutdown": date(2028, 1, 1)}),
        # the later date beats the earlier one
        (
            {"price": (9, 9), "shutdown": date(2028, 1, 1)},
            {"price": (1, 1), "shutdown": date(2027, 1, 1)},
        ),
        # then the cheaper input plus output
        ({"price": (1, 2), "day": 1}, {"price": (2, 2), "day": 20}),
        # then the newer release
        ({"price": (1, 1), "day": 20}, {"price": (1, 1), "day": 1}),
    ],
)
def test_ranking(world, tmp_path, better, worse):
    # FR-010: longest announced life, then price, then release date.
    del world.results["claude"].listed["claude-sonnet-3"]
    world.add("claude-sonnet-b", **better)
    world.add("claude-sonnet-a", **worse)
    config = _prepare(_file(tmp_path, [["claude-sonnet-1"]]))
    assert _models(config.panelists[0]) == ["claude-sonnet-b"]


def test_name_order_settles_a_full_tie(world, tmp_path):
    # The same facts must always give the same choice.
    del world.results["claude"].listed["claude-sonnet-3"]
    world.add("claude-sonnet-z").add("claude-sonnet-m")
    config = _prepare(_file(tmp_path, [["claude-sonnet-1"]]))
    assert _models(config.panelists[0]) == ["claude-sonnet-m"]


def test_replacement_already_in_the_list_is_not_added_twice(world, tmp_path):
    # A list must never try the same model twice; the next candidate is taken.
    world.add("claude-sonnet-4", price=(4.0, 20.0))
    config = _prepare(_file(tmp_path, [["claude-sonnet-1", "claude-sonnet-3"]]))
    assert _models(config.panelists[0]) == ["claude-sonnet-4", "claude-sonnet-3"]


def test_recorded_tier_wins_over_the_name(world, tmp_path):
    # The operator's tier for a discontinued model decides its replacement.
    (tmp_path / "models.yaml").write_text("claude:\n  claude-sonnet-1: {tier: haiku}\n")
    config = _prepare(_file(tmp_path, [["claude-sonnet-1"]]))
    assert _models(config.panelists[0]) == ["claude-haiku-2"]


def test_operator_written_tier_makes_a_model_eligible(world, tmp_path):
    # A model whose name shows no tier is picked only if the operator gives one.
    del world.results["gemini"].listed["gemini-3-flash-lite"]
    world.add("gemini-4-argon", tier=None)
    path = _file(tmp_path, topics=["gemini-1-flash-lite"], newsletter=["grok-big"])
    path_models = tmp_path / "models.yaml"
    path_models.write_text("gemini:\n  gemini-4-argon: {tier: flash-lite}\n")
    assert _models(_prepare(path).topics) == ["gemini-4-argon"]
    assert yaml.safe_load(path_models.read_text())["gemini"]["gemini-4-argon"][
        "tier"
    ] == ("flash-lite")


def test_model_showing_no_tier_is_not_replaced(world, tmp_path, caplog):
    # With no record and no tier in the name, nothing can safely replace it.
    config = _prepare(_file(tmp_path, [["claude-mystery", "claude-sonnet-3"]]))
    assert _models(config.panelists[0]) == ["claude-sonnet-3"]
    assert any("no replacement for claude-mystery" in w for w in _warnings(caplog))


def test_google_named_replacement_qualifies_across_tiers(world, tmp_path):
    # FR-009: Google's own named successor counts even without a tier in its name.
    del world.results["gemini"].listed["gemini-3-flash-image"]
    world.add("gemini-nano-x", tier=None, kind="image", price=(1.5, 30.0))
    world.results["gemini"].retirement["gemini-2-flash-image"] = Retirement(
        retired=True, replacement="gemini-nano-x"
    )
    config = _prepare(_file(tmp_path, image=["gemini-2-flash-image"]))
    assert _models(config.image) == ["gemini-nano-x"]


def test_aggregator_is_chosen_first_and_panelist_grok_differs(world, tmp_path):
    # FR-011: when both are replaced, the aggregator picks and the panelist avoids.
    world.add("grok-mid", price=(1.5, 3.0))
    path = _file(
        tmp_path,
        [["claude-sonnet-3"], ["grok-old-panel"]],
        aggregator=["grok-old-judge"],
    )
    del world.results["grok"].listed["grok-fast"]
    config = _prepare(path)
    assert _models(config.aggregator) == ["grok-mid"]
    assert _models(config.panelists[1]) == ["grok-big"]


def test_aggregator_replacement_avoids_a_kept_panelist_grok(world, tmp_path):
    # The aggregator must not become a model a panelist is already using.
    config = _prepare(_file(tmp_path, aggregator=["grok-old-judge"]))
    assert _models(config.aggregator) == ["grok-big"]


def test_hand_made_grok_overlap_is_kept_with_a_warning(world, tmp_path, caplog):
    # The operator's own choice is respected but flagged.
    config = _prepare(_file(tmp_path, aggregator=["grok-fast"]))
    assert _models(config.aggregator) == ["grok-fast"]
    assert any(
        "grok-fast is in a panelist list and the aggregator list" in w
        for w in _warnings(caplog)
    )


# -- nothing to replace it --


def test_unreplaceable_model_is_commented_out_and_skipped(world, tmp_path, caplog):
    # The line stays visible with the reason, and the next model is used.
    del world.results["claude"].listed["claude-sonnet-3"]
    path = _file(
        tmp_path,
        [["claude-sonnet-1", "grok-fast"]],
        aggregator=["grok-big"],
    )
    config = _prepare(path)
    assert _models(config.panelists[0]) == ["grok-fast"]
    assert "# - {provider: claude, model: claude-sonnet-1}" in path.read_text()
    assert "discontinued 2026-12-01: no qualifying replacement" in path.read_text()
    assert (
        "no replacement for claude-sonnet-1 in panelists slot 1 — it is skipped"
    ) in _warnings(caplog)
    first = path.read_text()
    _prepare(path)
    assert path.read_text() == first


def test_emptied_panelist_slot_is_left_out_but_kept_in_the_file(
    world, tmp_path, caplog
):
    # The file stays readable; the run goes on with the other slots.
    del world.results["claude"].listed["claude-sonnet-3"]
    path = _file(
        tmp_path, [["claude-sonnet-1"], ["grok-fast"]], aggregator=["grok-big"]
    )
    config = _prepare(path, needed=["panelists", "aggregator"])
    assert [_models(s) for s in config.panelists] == [["grok-fast"]]
    assert load_providers_config(str(path)).panelists[0][0].model == "claude-sonnet-1"
    assert any("panelist slot is left out" in w for w in _warnings(caplog))


@pytest.mark.parametrize(
    "role, sections",
    [
        ("image", {"image": ["gemini-1-pro-image"]}),
        ("aggregator", {"aggregator": ["claude-opus-1"]}),
    ],
)
def test_needed_role_with_nothing_usable_stops_the_command(
    world, tmp_path, role, sections
):
    # Better to stop before any paid call than to fail half way through.
    path = _file(tmp_path, **sections)
    with pytest.raises(ms.SelectionError, match=f"no usable model for {role}"):
        _prepare(path, needed=[role])
    assert load_providers_config(str(path))
    assert _prepare(path, needed=[]) is not None


def test_every_slot_emptied_stops_a_command_that_needs_panelists(world, tmp_path):
    # With no panelist at all there is nothing to run.
    path = _file(tmp_path, [["claude-opus-1"]])
    with pytest.raises(ms.SelectionError, match="panelists"):
        _prepare(path, needed=["panelists"])


# -- prices and records --


def test_models_file_is_created_beside_the_file_in_use(world, tmp_path):
    # FR-019: the facts live next to the choices they inform.
    folder = tmp_path / "elsewhere"
    folder.mkdir()
    _prepare(_file(folder))
    recorded = model_catalog.load(folder / "models.yaml")
    assert recorded.price("grok", "grok-big") == Price(2.0, 6.0)
    # shipped records the providers no longer list are kept, marked
    assert recorded.get("claude", "claude-sonnet-5-5").discontinued


def test_refreshed_prices_drive_costs_and_comments(world, tmp_path):
    # US3: a provider's price change reaches the file and every cost report.
    path = _file(tmp_path)
    _prepare(path)
    world.add("grok-big", price=(3.0, 9.0))
    _prepare(path)
    assert "$3.00 in, $9.00 out" in path.read_text()
    assert model_catalog.cost("grok", "grok-big", 1_000_000, 0) == 3.0


def test_invalid_models_file_is_left_alone(world, tmp_path, caplog):
    # A broken file may hold the operator's work, so it is never overwritten.
    (tmp_path / "models.yaml").write_text("claude: [broken")
    _prepare(_file(tmp_path))
    assert (tmp_path / "models.yaml").read_text() == "claude: [broken"
    assert any("could not be read" in w for w in _warnings(caplog))


def test_unwritable_files_warn_and_the_run_uses_its_choice(
    world, tmp_path, caplog, monkeypatch
):
    # A read-only folder must not stop a run.
    def fail(*_):
        raise OSError("read-only")

    monkeypatch.setattr(ms.providers_file, "write", fail)
    config = _prepare(_file(tmp_path, [["claude-sonnet-1"]]))
    assert _models(config.panelists[0]) == ["claude-sonnet-3"]
    assert sum("could not write" in w for w in _warnings(caplog)) == 2


def test_price_a_page_stops_giving_is_kept_with_a_warning(world, tmp_path, caplog):
    # The last known price is better than none, and the operator is told.
    path = _file(tmp_path)
    _prepare(path)
    del world.results["gemini"].prices["gemini-3-flash"]
    caplog.clear()
    _prepare(path)
    assert model_catalog.cost("gemini", "gemini-3-flash", 1_000_000, 0) == 0.75
    assert _warnings(caplog) == [
        "gemini gives no price for gemini-3-flash — keeping the recorded one"
    ]


def test_unpriced_configured_model_warns_once(world, tmp_path, caplog):
    # Calls to it will show as $0.00, so the operator must know.
    world.add("gemini-free-flash", price=None)
    _prepare(
        _file(tmp_path, topics=["gemini-free-flash"], audience=["gemini-free-flash"])
    )
    unpriced = [w for w in _warnings(caplog) if "gemini-free-flash" in w]
    assert unpriced == [
        "gemini-free-flash has no known price — its calls count as $0.00"
    ]


def test_trace_gets_the_choices_and_the_reasons(world, tmp_path, caplog):
    # FR-024: the full record shows every role, why and what was rejected.
    world.add("claude-sonnet-8", stable=False)
    with caplog.at_level(logging.DEBUG, logger=LOGGER):
        _prepare(_file(tmp_path, [["claude-sonnet-1"]]))
    debug = "\n".join(r.getMessage() for r in caplog.records)
    for role in ("panelists slot 1", *LIST_ROLES):
        assert f"chosen for {role}:" in debug
    assert "claude-sonnet-8 rejected: not a stable model" in debug
    assert "claude-haiku-2 rejected: tier haiku, not sonnet" in debug
    assert "claude-sonnet-3 chosen" in debug


def test_warnings_are_kept_for_the_run_log(world, tmp_path, caplog):
    # FR-024: every selection warning must also reach run.log.
    _prepare(_file(tmp_path, [["claude-sonnet-1"]]))
    assert roles.notices() == _warnings(caplog)
    assert roles.notices()


# -- finding and creating the file --


def test_local_file_is_found(world, tmp_path):
    # With no --providers, ./providers.yaml is the file in use.
    _file(tmp_path, [["claude-sonnet-1"]])
    assert _models(_prepare(None).panelists[0]) == ["claude-sonnet-3"]
    assert "replaced claude-sonnet-1" in (tmp_path / "providers.yaml").read_text()


def test_named_file_that_does_not_exist_is_an_error(world, tmp_path):
    # An explicit --providers that is wrong must not be silently ignored.
    with pytest.raises(ms.SelectionError, match="providers config not found"):
        _prepare(tmp_path / "nope.yaml")
    assert not world.calls


def test_invalid_file_is_an_error_and_is_not_rewritten(world, tmp_path):
    # A file the program cannot read is the operator's to fix.
    path = tmp_path / "providers.yaml"
    path.write_text("panelists: nonsense\n")
    with pytest.raises(ValueError, match="panelists"):
        _prepare(path)
    assert path.read_text() == "panelists: nonsense\n"


def test_old_two_section_file_gains_the_other_roles(world, tmp_path):
    # An existing file keeps working and learns the new sections.
    path = tmp_path / "providers.yaml"
    path.write_text(
        "panelists:\n  - - {provider: grok, model: grok-fast}\n"
        "aggregator:\n  - {provider: grok, model: grok-big}\n"
    )
    _use_shipped(world)
    world.add("grok-fast").add("grok-big")
    _prepare(path)
    written = load_providers_config(str(path))
    assert written.topics == roles.shipped().topics
    assert _models(written.aggregator) == ["grok-big"]


def _use_shipped(world):
    """Make the providers report everything the shipped model file records."""
    shipped = model_catalog.load(model_catalog.SHIPPED)
    for provider, records in shipped.models.items():
        result = world.results[provider]
        result.listed, result.prices, result.retirement = {}, {}, {}
        for name, record in records.items():
            if record.discontinued:
                continue
            result.listed[name] = Listed(
                kind=record.kind,
                tier=record.tier,
                stable=record.stable,
                released=record.released,
                shutdown=record.shutdown,
                effort=record.effort,
                aliases=record.aliases,
            )
            if record.price is not None:
                result.prices[name] = record.price


def test_no_file_anywhere_creates_both_in_the_home_folder(world, tmp_path, caplog):
    # US4 and FR-018: the run starts from the preferred models and writes them.
    _use_shipped(world)
    config = _prepare(None, needed=["panelists", "aggregator", "image"])
    folder = tmp_path / "home" / ".gata"
    assert config == roles.shipped()
    assert load_providers_config(str(folder / "providers.yaml")) == config
    assert model_catalog.load(folder / "models.yaml")
    text = (folder / "providers.yaml").read_text()
    assert text.startswith(roles.SHIPPED.read_text().split("\n")[0])
    assert (
        f"wrote {folder / 'providers.yaml'} and {folder / 'models.yaml'}"
        in _warnings(caplog)
    )
    assert not (tmp_path / "providers.yaml").exists()


@pytest.mark.parametrize(
    "spec",
    sorted(
        {
            (s.provider, s.model)
            for specs in (
                *roles.shipped().panelists,
                *(getattr(roles.shipped(), role) for role in LIST_ROLES),
            )
            for s in specs
        }
    ),
)
def test_every_preferred_model_can_vanish_without_stopping_a_command(
    world, tmp_path, caplog, spec
):
    # SC-001: rename any active model to a missing one of its tier and still run.
    provider, model = spec
    _use_shipped(world)
    missing = f"{model}9"
    path = tmp_path / "providers.yaml"
    path.write_text(
        roles.SHIPPED.read_text().replace(f"model: {model}}}", f"model: {missing}}}")
    )
    config = _prepare(path, needed=["panelists", *LIST_ROLES])
    active = [s for slot in config.panelists for s in slot]
    for role in LIST_ROLES:
        active += getattr(config, role)
    assert missing not in _models(active)
    assert any(missing in w for w in _warnings(caplog))
