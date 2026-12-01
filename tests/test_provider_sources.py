"""Reading the providers' model lists and pages (Spec 059 FR-002 to FR-009).

The samples in tests/data/model_sources are trimmed copies of the real sources as
they were on 2026-12-01. No test makes a network call.
"""

import json
import threading
import time
from datetime import date
from pathlib import Path

import httpx
import pytest

from core import provider_sources as ps
from core.model_catalog import LaterPrice, LongPrice, Price

DATA = Path(__file__).parent / "data" / "model_sources"
TODAY = date(2026, 12, 1)
KEYS = {"claude": "key-claude", "gemini": "key-gemini", "grok": "key-grok"}


def _text(name):
    return (DATA / name).read_text(encoding="utf-8")


def _json(name):
    return json.loads(_text(name))


def _claude_listed():
    return ps.parse_claude_models(_json("claude_models.json")["data"])


# -- names, tiers and stability --


@pytest.mark.parametrize(
    "provider, name, tier",
    [
        ("claude", "claude-sonnet-9-9", "sonnet"),
        ("claude", "claude-3-5-haiku-20241022", "haiku"),
        ("claude", "claude-next", None),
        ("gemini", "gemini-9-flash-lite", "flash-lite"),
        ("gemini", "gemini-3.1-flash-image", "flash"),
        ("gemini", "gemini-3-pro-image", "pro"),
        ("gemini", "gemini-4-argon", None),
        ("gemini", "gemini-nano-banana-2.1", None),
        ("grok", "grok-9", "grok"),
        ("grok", "grok-4.20-multi-agent-0309", None),
        ("grok", "grok-imagine-video", None),
    ],
)
def test_tier_is_read_from_the_name(provider, name, tier):
    # A discontinued model unknown to the file can only be replaced by its name's tier.
    assert ps.tier_from_name(provider, name) == tier


@pytest.mark.parametrize(
    "name, stable",
    [
        ("gemini-3.8-flash", True),
        ("grok-4.20-0309-non-reasoning", True),
        ("gemini-3.1-pro-preview", False),
        ("gemini-flash-latest", False),
        ("lyria-realtime-exp", False),
        ("grok-5-beta", False),
    ],
)
def test_previews_and_floating_names_are_not_stable(name, stable):
    # Automatic replacement must never choose a preview or a moving name.
    assert ps.is_stable(name) is stable


# -- model lists --


def test_claude_list_gives_line_effort_release_and_retirement():
    # Tier, effort support and announced retirement come from Claude's own list.
    listed = _claude_listed()
    haiku = listed["claude-haiku-5-5"]
    assert (haiku.tier, haiku.effort, haiku.released) == (
        "haiku",
        True,
        date(2026, 10, 7),
    )
    assert listed["claude-opus-4-5-20251101"].shutdown == date(2027, 1, 22)
    assert not listed["claude-haiku-4-5-20251001"].effort


def test_gemini_list_records_text_and_image_models_only():
    # Speech, video, music and embedding models can do no role and are not recorded.
    listed = ps.parse_gemini_models(_json("gemini_models.json")["models"])
    assert listed["gemini-3.8-flash"].kind == "text"
    assert listed["gemini-3.1-flash-image"].kind == "image"
    assert listed["gemini-nano-banana-2.1"].kind == "image"
    assert listed["gemini-4-argon"].tier is None
    for name in (
        "gemini-3.8-flash-tts",
        "gemini-embedding-2",
        "gemini-3.8-live",
        "gemini-omni-1.2-flash",
        "lyria-3.5",
        "genie-4",
        "gemini-3.5-transcribe",
        "aqa",
    ):
        assert name not in listed, name


def test_listed_models_that_are_not_recorded_still_count_as_existing(web):
    # A speech model is not recorded, but it exists and must not look discontinued.
    web()
    result = ps.collect(KEYS, [], TODAY)["gemini"]
    assert "gemini-3.8-flash-tts" in result.unrecorded
    assert "gemini-3.8-flash" not in result.unrecorded


def test_grok_list_gives_aliases_prices_and_release_date():
    # xAI publishes names, prices and the long-prompt threshold in one list.
    listed, prices = ps.parse_grok_models(_json("xai_models.json")["models"])
    assert "grok-4.3-latest" in listed["grok-4.3"].aliases
    assert listed["grok-4.7"].released == date(2026, 9, 2)
    assert prices["grok-4.3"] == Price(1.25, 2.5, long=LongPrice(200000, 2.5, 5.0))
    assert listed["grok-4.20-multi-agent-0309"].tier is None


def test_names_with_odd_characters_are_ignored():
    # List contents are data: a name that could break a file is never taken.
    data = [{"id": 'x"}\nmodel: evil', "created_at": "2026-01-01T00:00:00Z"}]
    assert ps.parse_claude_models(data) == {}


# -- Claude pages --


def test_claude_prices_are_read_by_display_name():
    # The price table names models for people, so names must map to model ids.
    displays = ps.claude_display_names(_json("claude_models.json")["data"])
    prices = ps.parse_claude_prices(_text("claude_pricing.md"), displays)
    assert prices["claude-sonnet-5-5"] == Price(2.0, 10.0)
    assert prices["claude-opus-4-5-20251101"] == Price(5.0, 25.0)
    assert prices["claude-fable-5-2"] == Price(8.0, 40.0)


def test_claude_long_prompt_price_is_read_and_batch_prices_are_not():
    # Haiku 5.5 has two price rows; the later half-price batch table must not win.
    displays = ps.claude_display_names(_json("claude_models.json")["data"])
    prices = ps.parse_claude_prices(_text("claude_pricing.md"), displays)
    assert prices["claude-haiku-5-5"] == Price(
        0.1, 0.5, long=LongPrice(100000, 0.5, 2.5)
    )


def test_claude_retirement_dates_and_replacements():
    # "Not sooner than" is no announced date; a real date and "Retired" are.
    rows = ps.parse_claude_retirement(_text("claude_deprecations.md"), TODAY)
    assert rows["claude-sonnet-5-5"].shutdown is None
    assert not rows["claude-sonnet-5-5"].retired
    opus = rows["claude-opus-4-5-20251101"]
    assert (opus.shutdown, opus.retired) == (date(2027, 1, 22), False)
    assert opus.replacement == "claude-opus-5-5"
    assert rows["claude-sonnet-4-5-20250929"].retired
    assert rows["claude-opus-4-5-20251101"].shutdown > TODAY


def test_claude_model_counts_as_retired_once_its_date_arrives():
    # FR-003: the date arriving is enough, even before the page changes its wording.
    rows = ps.parse_claude_retirement(
        _text("claude_deprecations.md"), date(2027, 1, 22)
    )
    assert rows["claude-opus-4-5-20251101"].retired


# -- Google pages --


def _gemini_prices(day=TODAY):
    return ps.parse_gemini_prices(_text("gemini_pricing.md"), day)


def test_gemini_dated_price_keeps_the_later_price_and_its_date():
    # The 2027 price change must be recorded now so it applies on the day.
    price = _gemini_prices()["gemini-3.8-flash"]
    assert price == Price(
        0.75, 3.75, later=LaterPrice(date(2027, 1, 1), Price(1.5, 7.5))
    )


def test_gemini_dated_price_after_the_change_is_the_new_price():
    # Once the date has passed, only the new price is in force.
    assert _gemini_prices(date(2027, 1, 1))["gemini-3.8-flash"] == Price(1.5, 7.5)
    assert _gemini_prices()["gemini-4-carbon"] == Price(4.0, 20.0)


def test_gemini_plain_and_per_media_prices_use_the_text_price():
    # "$0.25 (text / image / video)" is the text price; the audio line is not.
    prices = _gemini_prices()
    assert prices["gemini-3.5-flash-lite"] == Price(0.3, 2.5)
    assert prices["gemini-3.1-flash-lite"] == Price(0.25, 1.5)
    assert prices["gemini-4-neon"] == Price(3.0, 15.0)


def test_gemini_long_prompt_prices():
    # Pro models charge more above 200k tokens.
    assert _gemini_prices()["gemini-3.1-pro-preview"] == Price(
        2.0, 12.0, long=LongPrice(200000, 4.0, 18.0)
    )


def test_gemini_image_prices_keep_thinking_apart():
    # Image output and thinking are billed at very different prices.
    prices = _gemini_prices()
    assert prices["gemini-3.1-flash-image"] == Price(0.5, 60.0, thinking=3.0)
    assert prices["gemini-3-pro-image"] == Price(2.0, 120.0, thinking=12.0)
    assert prices["gemini-nano-banana-2.1"] == Price(1.5, 30.0, thinking=7.5)


def test_gemini_price_per_image_is_not_a_token_price():
    # A per-image price cannot be used for token costs, so the model is unpriced.
    assert "gemini-2.5-flash-image" not in _gemini_prices()


def test_gemini_section_covering_several_models_prices_each():
    # One section names several models; each of them gets the price.
    prices = ps.parse_gemini_prices(_text("gemini_pricing.md"), TODAY)
    assert "gemini-3.1-pro-preview-customtools" in prices


def _gemini_retirement(day=TODAY):
    return ps.parse_gemini_retirement(_text("gemini_deprecations.md"), day)


def test_gemini_retirement_dates_releases_and_replacements():
    # Release dates, announced dates and named replacements come from this page.
    rows = _gemini_retirement()
    lite = rows["gemini-3.1-flash-lite"]
    assert (lite.released, lite.shutdown, lite.replacement, lite.retired) == (
        date(2026, 5, 7),
        date(2027, 5, 7),
        "gemini-3.5-flash-lite",
        False,
    )
    assert rows["gemini-3.8-flash"].shutdown is None
    assert rows["gemini-3.1-flash-image"].replacement == "gemini-nano-banana-2.1"
    assert not rows["gemini-3.1-flash-image"].retired


def test_gemini_redirected_and_shut_down_models_are_retired():
    # A redirected name still answers, but with another model, so it is discontinued.
    rows = _gemini_retirement()
    assert rows["gemini-3.7-flash"].retired
    assert rows["gemini-3.7-flash"].replacement == "gemini-3.8-flash"
    assert rows["gemini-2.5-pro"].retired
    assert rows["gemini-3-pro-image-preview"].retired


def test_gemini_future_redirect_is_not_yet_retired():
    # A redirect announced for later only warns until its date.
    before = _gemini_retirement()["gemini-omni-1.1-flash"]
    assert (before.retired, before.shutdown) == (False, date(2026, 12, 3))
    assert _gemini_retirement(date(2026, 12, 3))["gemini-omni-1.1-flash"].retired


@pytest.mark.parametrize(
    "parse",
    [
        lambda t: ps.parse_claude_prices(t, {"Claude Sonnet 5.5": "x"}),
        lambda t: ps.parse_claude_retirement(t, TODAY),
        lambda t: ps.parse_gemini_prices(t, TODAY),
        lambda t: ps.parse_gemini_retirement(t, TODAY),
    ],
)
def test_unrecognised_page_gives_nothing(parse):
    # A page whose layout changed must yield nothing, never invented facts.
    assert parse("<html><body>Moved</body></html>\n| a | b |\n{% table %}") == {}


# -- fetching --


class Web:
    """A pretend internet serving the samples, recording every request."""

    def __init__(self, **overrides):
        self.requests: list[httpx.Request] = []
        self.overrides = overrides

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        host, path = request.url.host, request.url.path
        if host == "platform.claude.com":
            key = "claude_prices" if "pricing" in path else "claude_retirement"
        elif host == "ai.google.dev":
            key = "gemini_prices" if "pricing" in path else "gemini_retirement"
        elif host == "api.anthropic.com":
            key = "claude_lookup" if "/v1/models/" in path else "claude_list"
        elif host == "generativelanguage.googleapis.com":
            key = "gemini_list"
        elif host == "api.x.ai":
            key = "grok_list"
        else:
            raise AssertionError(f"unexpected request: {request.url}")
        return self._reply(request, key)

    def _reply(self, request, key):
        override = self.overrides.get(key)
        if callable(override):
            return override(request)
        if override is not None:
            return override
        files = {
            "claude_prices": "claude_pricing.md",
            "claude_retirement": "claude_deprecations.md",
            "gemini_prices": "gemini_pricing.md",
            "gemini_retirement": "gemini_deprecations.md",
            "claude_list": "claude_models.json",
            "gemini_list": "gemini_models.json",
            "grok_list": "xai_models.json",
        }
        if key == "claude_lookup":
            return httpx.Response(404, json={"type": "error"})
        return httpx.Response(200, text=_text(files[key]))


@pytest.fixture
def web(monkeypatch):
    def install(**overrides):
        fake = Web(**overrides)
        monkeypatch.setattr(ps, "_transport", httpx.MockTransport(fake))
        return fake

    return install


def test_collect_reads_every_source(web):
    # One check gathers lists, prices and retirement facts for all three providers.
    web()
    results = ps.collect(KEYS, [], TODAY)
    for provider in ("claude", "gemini", "grok"):
        assert results[provider].listed, provider
        assert results[provider].prices, provider
        assert not results[provider].problems, results[provider].problems
    assert results["claude"].retirement and results["gemini"].retirement
    assert results["grok"].retirement is None


def test_each_key_goes_only_to_its_own_provider_and_never_in_the_address(web):
    # A leaked key costs money, so it travels only in a header to its owner (FR-007).
    fake = web()
    ps.collect(KEYS, [], TODAY)
    owners = {
        "key-claude": "api.anthropic.com",
        "key-gemini": "generativelanguage.googleapis.com",
        "key-grok": "api.x.ai",
    }
    for request in fake.requests:
        headers = " ".join(request.headers.values())
        for key, host in owners.items():
            assert key not in str(request.url)
            if key in headers:
                assert request.url.host == host


def test_request_carrying_a_key_follows_no_redirect(web):
    # A redirect could carry a custom key header to another host.
    moved = httpx.Response(302, headers={"location": "https://evil.example/models"})
    fake = web(gemini_list=moved)
    results = ps.collect(KEYS, [], TODAY)
    assert results["gemini"].listed is None
    assert not [r for r in fake.requests if r.url.host == "evil.example"]


def test_missing_key_skips_that_provider_with_a_reason(web):
    # Without a key the list cannot be asked for; the check is skipped, not failed.
    fake = web()
    results = ps.collect({**KEYS, "grok": None}, [], TODAY)
    assert results["grok"].listed is None
    assert "XAI_API_KEY" in results["grok"].problems[0]
    assert not [r for r in fake.requests if r.url.host == "api.x.ai"]


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(500),
        httpx.Response(200, text="not json"),
        httpx.Response(200, json={"data": []}),
        httpx.Response(200, json=["odd"]),
    ],
)
def test_failed_empty_or_odd_list_is_a_failed_check(web, reply):
    # Anything but a real list must never make a model look discontinued.
    web(claude_list=reply)
    result = ps.collect(KEYS, [], TODAY)["claude"]
    assert result.listed is None
    assert "model check skipped for claude" in result.problems[0]


def test_error_text_never_holds_a_key(web):
    # Library errors can quote header values, and problems are shown to the operator.
    def fail(request):
        raise httpx.LocalProtocolError(f"Illegal header value {KEYS['claude']}")

    web(claude_list=fail)
    result = ps.collect(KEYS, [], TODAY)["claude"]
    assert KEYS["claude"] not in " ".join(result.problems)


def test_unreadable_page_is_reported_and_the_list_still_counts(web):
    # Losing a price or retirement page must not lose the availability check.
    web(
        gemini_prices=httpx.Response(404),
        gemini_retirement=httpx.Response(200, text="Moved"),
    )
    result = ps.collect(KEYS, [], TODAY)["gemini"]
    assert result.listed and result.prices is None and result.retirement is None
    assert len(result.problems) == 2
    assert all("keeping the recorded" in p for p in result.problems)


def test_lists_are_read_page_by_page(web):
    # A long list arrives in pages, and a model on page two must not look retired.
    data = _json("claude_models.json")["data"]

    def paged(request):
        if request.url.params.get("after_id"):
            return httpx.Response(200, json={"data": data[1:], "has_more": False})
        return httpx.Response(
            200, json={"data": data[:1], "has_more": True, "last_id": data[0]["id"]}
        )

    names = _json("gemini_models.json")["models"]

    def gemini_paged(request):
        if request.url.params.get("pageToken"):
            return httpx.Response(200, json={"models": names[1:]})
        return httpx.Response(200, json={"models": names[:1], "nextPageToken": "n"})

    web(claude_list=paged, gemini_list=gemini_paged)
    results = ps.collect(KEYS, [], TODAY)
    assert "claude-haiku-4-5-20251001" in results["claude"].listed
    assert "gemini-3.8-flash" in results["gemini"].listed


def test_unlisted_claude_name_is_asked_for_directly(web):
    # Claude's list has no aliases, so a dateless name must be looked up.
    def lookup(request):
        if request.url.path.endswith("/claude-haiku-4-5"):
            found = _json("claude_models.json")["data"][-1]
            return httpx.Response(200, json=found)
        return httpx.Response(404)

    fake = web(claude_lookup=lookup)
    wanted = ["claude-haiku-4-5", "claude-sonnet-9-9", "claude-sonnet-5-5"]
    result = ps.collect(KEYS, wanted, TODAY)["claude"]
    assert "claude-haiku-4-5" in result.listed["claude-haiku-4-5-20251001"].aliases
    assert result.prices["claude-haiku-4-5-20251001"] == Price(1.0, 5.0)
    assert "claude-sonnet-9-9" not in result.listed
    assert not result.unknown
    asked = [r.url.path for r in fake.requests if "/v1/models/" in r.url.path]
    assert len(asked) == 2


def test_unanswered_lookup_leaves_the_name_unknown(web):
    # A lookup that fails proves nothing, so the name must be kept.
    web(claude_lookup=httpx.Response(500))
    result = ps.collect(KEYS, ["claude-haiku-4-5"], TODAY)["claude"]
    assert result.unknown == {"claude-haiku-4-5"}
    assert "claude-haiku-4-5" in result.problems[0]


def test_hanging_sources_are_abandoned_at_the_overall_limit(web):
    # A hung provider must never hold up a run for long (FR-006, SC-003).
    release = threading.Event()

    def hang(request):
        release.wait(5)
        return httpx.Response(200, json={})

    web(claude_list=hang, gemini_prices=hang)
    started = time.monotonic()
    results = ps.collect(KEYS, [], TODAY, total_timeout=0.5)
    elapsed = time.monotonic() - started
    release.set()
    assert elapsed < 2
    assert results["claude"].listed is None
    assert results["gemini"].listed and results["gemini"].prices is None
    assert results["grok"].listed


class _Trickle(httpx.SyncByteStream):
    def __iter__(self):
        for _ in range(50):
            time.sleep(0.05)
            yield b"x"


def test_trickling_reply_is_abandoned_at_the_request_limit(web):
    # A reply that drips forever must be cut off by the per-request limit.
    web(claude_prices=httpx.Response(200, stream=_Trickle()))
    started = time.monotonic()
    result = ps.collect(KEYS, [], TODAY, request_timeout=0.3)["claude"]
    assert time.monotonic() - started < 2
    assert result.prices is None


def test_default_limits_match_the_spec():
    # FR-006 fixes the limits at 10 seconds per request and 20 overall.
    assert (ps.REQUEST_TIMEOUT, ps.TOTAL_TIMEOUT) == (10.0, 20.0)
