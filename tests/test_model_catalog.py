"""Model records, prices and models.yaml (Spec 059 FR-019 to FR-022, FR-025)."""

from datetime import date

import pytest

from core import model_catalog as mc
from core.model_catalog import (
    Catalog,
    LaterPrice,
    Listed,
    LongPrice,
    ModelRecord,
    Price,
    ProviderResult,
    Retirement,
)

TODAY = date(2026, 12, 1)


def _catalog(**records) -> Catalog:
    return Catalog({"claude": dict(records), "gemini": {}, "grok": {}})


def _result(listed=None, prices=None, retirement=None, unknown=()):
    return ProviderResult(
        listed=listed, prices=prices, retirement=retirement, unknown=set(unknown)
    )


def test_dumped_file_loads_back_with_the_same_content(tmp_path):
    # models.yaml is read on every command, so nothing may be lost in a round trip.
    record = ModelRecord(
        kind="text",
        tier="haiku",
        stable=True,
        price=Price(0.1, 0.5, long=LongPrice(100000, 0.5, 2.5)),
        released=date(2026, 10, 7),
        shutdown=date(2027, 10, 7),
        replacement="claude-haiku-6",
        effort=True,
        aliases=["claude-haiku"],
    )
    old = ModelRecord(
        tier="flash",
        price=Price(0.75, 3.75, later=LaterPrice(date(2027, 1, 1), Price(1.5, 7.5))),
        discontinued=True,
    )
    catalog = Catalog({"claude": {"a": record}, "gemini": {"b": old}, "grok": {}})
    path = tmp_path / "models.yaml"
    path.write_text(mc.dump(catalog))
    assert mc.load(path) == catalog


def test_dump_is_stable_and_leaves_out_empty_fields():
    # An unchanged catalog must write identical text, or every run would dirty it.
    catalog = _catalog(zeta=ModelRecord(), alpha=ModelRecord())
    text = mc.dump(catalog)
    assert text == mc.dump(catalog)
    assert text.index("alpha") < text.index("zeta")
    for absent in ("tier", "price", "shutdown", "discontinued", "effort", "aliases"):
        assert absent not in text.split("claude:")[1]


def test_dump_writes_every_value_out_in_full():
    # People read and edit the file, so it must hold no YAML back-references.
    day = date(2027, 1, 1)
    price = Price(1.0, 2.0, later=LaterPrice(day, Price(2.0, 4.0)))
    text = mc.dump(_catalog(a=ModelRecord(price=price), b=ModelRecord(price=price)))
    assert "&id" not in text and "*id" not in text
    assert text.count("2027-01-01") == 2


@pytest.mark.parametrize(
    "text",
    [
        "claude: [1, 2]",
        "- just a list",
        "claude:\n  m: {price: {input: cheap, output: 1}}",
        "claude: {m: {released: soon}}",
        "claude: {m: [}",
    ],
)
def test_invalid_file_is_rejected(tmp_path, text):
    # A broken file must be reported, never half read into wrong prices.
    path = tmp_path / "models.yaml"
    path.write_text(text)
    with pytest.raises(ValueError):
        mc.load(path)


def test_later_price_takes_over_on_its_date():
    # Google announces price changes ahead, and costs must use the price in force.
    price = Price(0.75, 3.75, later=LaterPrice(date(2027, 1, 1), Price(1.5, 7.5)))
    catalog = _catalog(m=ModelRecord(price=price))
    before = catalog.cost("claude", "m", 1_000_000, 1_000_000, day=date(2026, 12, 31))
    after = catalog.cost("claude", "m", 1_000_000, 1_000_000, day=date(2027, 1, 1))
    assert before == pytest.approx(4.5)
    assert after == pytest.approx(9.0)


def test_long_prices_apply_only_above_the_threshold():
    # Haiku 5.5 and Grok charge more for long prompts, for input and output alike.
    price = Price(0.1, 0.5, long=LongPrice(100_000, 0.5, 2.5))
    catalog = _catalog(m=ModelRecord(price=price))
    short = catalog.cost("claude", "m", 100_000, 1000, day=TODAY)
    long = catalog.cost("claude", "m", 100_001, 1000, day=TODAY)
    assert short == pytest.approx((100_000 * 0.1 + 1000 * 0.5) / 1e6)
    assert long == pytest.approx((100_001 * 0.5 + 1000 * 2.5) / 1e6)


def test_thinking_tokens_are_charged_once_at_their_own_price():
    # Thinking is part of the output count and must not be charged twice.
    catalog = _catalog(
        text=ModelRecord(price=Price(1.0, 10.0)),
        image=ModelRecord(price=Price(1.0, 60.0, thinking=3.0)),
    )
    assert catalog.cost("claude", "text", 0, 1000, 400, day=TODAY) == pytest.approx(
        0.01
    )
    assert catalog.cost("claude", "image", 0, 1000, 400, day=TODAY) == pytest.approx(
        (600 * 60.0 + 400 * 3.0) / 1e6
    )


def test_price_is_found_by_alias_and_unknown_models_cost_nothing():
    # xAI answers to aliases; an unpriced model must not crash a run.
    catalog = _catalog(m=ModelRecord(price=Price(1.0, 1.0), aliases=["m-latest"]))
    assert catalog.cost("claude", "m-latest", 1_000_000, 0, day=TODAY) == 1.0
    assert catalog.cost("claude", "other", 1_000_000, 0, day=TODAY) == 0.0
    assert catalog.price("claude", "other") is None


def test_merge_overwrites_fetched_facts():
    # The providers are the authority on prices, dates and stability.
    catalog = _catalog(m=ModelRecord(price=Price(9.0, 9.0), stable=False))
    catalog.merge(
        "claude",
        _result(
            listed={"m": Listed(tier="haiku", effort=True)},
            prices={"m": Price(1.0, 2.0)},
            retirement={"m": Retirement(shutdown=date(2027, 5, 1), replacement="n")},
        ),
    )
    record = catalog.get("claude", "m")
    assert record.price == Price(1.0, 2.0)
    assert record.stable and record.effort
    assert (record.shutdown, record.replacement) == (date(2027, 5, 1), "n")


def test_merge_keeps_a_recorded_tier_and_an_unpublished_price():
    # An operator's tier and a price the page no longer shows must survive (FR-021).
    catalog = _catalog(m=ModelRecord(tier="mine", price=Price(1.0, 2.0)))
    catalog.merge("claude", _result(listed={"m": Listed(tier="opus")}, prices={}))
    record = catalog.get("claude", "m")
    assert record.tier == "mine"
    assert record.price == Price(1.0, 2.0)


def test_merge_keeps_recorded_dates_when_the_retirement_page_is_unreadable():
    # A missing page must not erase what is known about a shutdown.
    catalog = _catalog(m=ModelRecord(shutdown=date(2027, 1, 1), replacement="n"))
    catalog.merge("claude", _result(listed={"m": Listed()}, retirement=None))
    assert catalog.get("claude", "m").shutdown == date(2027, 1, 1)
    assert catalog.get("claude", "m").replacement == "n"


def test_merge_clears_a_date_the_page_withdraws():
    # A shutdown the provider cancels must disappear from the record.
    catalog = _catalog(m=ModelRecord(shutdown=date(2027, 1, 1)))
    catalog.merge(
        "claude", _result(listed={"m": Listed()}, retirement={"m": Retirement()})
    )
    assert catalog.get("claude", "m").shutdown is None


def test_merge_marks_missing_models_discontinued_and_unmarks_returned_ones():
    # Discontinued models stay in the file, marked, so their facts are not lost.
    catalog = _catalog(
        gone=ModelRecord(price=Price(1.0, 1.0)), back=ModelRecord(discontinued=True)
    )
    catalog.merge("claude", _result(listed={"back": Listed()}))
    assert catalog.get("claude", "gone").discontinued
    assert catalog.get("claude", "gone").price == Price(1.0, 1.0)
    assert not catalog.get("claude", "back").discontinued


def test_merge_marks_a_listed_but_retired_model_discontinued():
    # Google still lists models it has shut down or redirected.
    catalog = _catalog()
    catalog.merge(
        "claude",
        _result(listed={"m": Listed()}, retirement={"m": Retirement(retired=True)}),
    )
    assert catalog.get("claude", "m").discontinued


def test_failed_check_changes_no_availability():
    # Without a model list nothing may be declared discontinued (FR-004).
    catalog = _catalog(m=ModelRecord())
    catalog.merge("claude", _result(listed=None))
    assert not catalog.get("claude", "m").discontinued


def test_failed_check_still_records_prices_of_known_models():
    # A readable price page is useful even when the model list is down.
    catalog = _catalog(m=ModelRecord(price=Price(1.0, 1.0)))
    catalog.merge(
        "claude",
        _result(listed=None, prices={"m": Price(2.0, 2.0), "new": Price(1.0, 1.0)}),
    )
    assert catalog.get("claude", "m").price == Price(2.0, 2.0)
    assert catalog.get("claude", "new") is None


def test_listed_but_unrecorded_model_is_not_marked_discontinued():
    # A model the provider lists is not gone just because it is of another kind.
    catalog = _catalog(m=ModelRecord())
    result = _result(listed={})
    result.unrecorded = {"m"}
    catalog.merge("claude", result)
    assert not catalog.get("claude", "m").discontinued


def test_unanswered_lookup_is_not_marked_discontinued():
    # A name that could not be checked must be left as it was.
    catalog = _catalog(m=ModelRecord())
    catalog.merge("claude", _result(listed={}, unknown=["m"]))
    assert not catalog.get("claude", "m").discontinued


def test_alias_found_by_lookup_is_added_to_the_record():
    # Claude names without a date resolve to a dated model and share its price.
    catalog = _catalog()
    catalog.merge(
        "claude",
        _result(
            listed={"m-2026": Listed(aliases=["m"])},
            prices={"m-2026": Price(1.0, 1.0)},
        ),
    )
    catalog.merge("claude", _result(listed={"m-2026": Listed()}))
    assert catalog.get("claude", "m").price == Price(1.0, 1.0)


def test_active_catalog_defaults_to_the_shipped_copy():
    # Before any check, costs come from the file shipped with the program.
    mc.reset()
    assert mc.active() == mc.load(mc.SHIPPED)


def test_activated_catalog_is_used_for_costs():
    # The command's refreshed prices must drive every cost report.
    mc.activate(_catalog(m=ModelRecord(price=Price(3.0, 0.0))))
    assert mc.cost("claude", "m", 1_000_000, 0) == pytest.approx(3.0)
    mc.reset()
