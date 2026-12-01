"""What is known about every model, and what its calls cost (Spec 059).

models.yaml is the only source of prices. One catalog is active at a time: the one a
command refreshed at its start, or the copy shipped with the program.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

PROVIDERS = ("claude", "gemini", "grok")
SHIPPED = Path(__file__).with_name("models.yaml")

_HEADER = """\
# models.yaml — every text model the providers list, and Google's image models.
# Refreshed at the start of every command; the providers' facts overwrite these.
# Prices are USD per 1M tokens. A `later` price takes over on its `from` date.
# You may write a `tier` for a model that has none, so that it can be picked as a
# replacement; a tier written here is kept.
"""


@dataclass(frozen=True)
class LongPrice:
    """Prices for a request whose input is longer than `above` tokens."""

    above: int
    input: float
    output: float


@dataclass(frozen=True)
class Price:
    """USD per 1M tokens; `thinking` is the text-and-thinking output price.

    It is set only where it differs from `output`, as on image models.
    """

    input: float
    output: float
    thinking: float | None = None
    long: LongPrice | None = None
    later: LaterPrice | None = None

    def on(self, day: date) -> Price:
        """The price in force on `day`."""
        if self.later is not None and day >= self.later.start:
            return self.later.price.on(day)
        return self


@dataclass(frozen=True)
class LaterPrice:
    """An announced price and the date it starts."""

    start: date
    price: Price


@dataclass
class ModelRecord:
    kind: str = "text"
    tier: str | None = None
    stable: bool = True
    price: Price | None = None
    released: date | None = None
    shutdown: date | None = None
    replacement: str | None = None
    effort: bool = False
    aliases: list[str] = field(default_factory=list)
    discontinued: bool = False


@dataclass
class Listed:
    """One model as its provider's list describes it."""

    kind: str = "text"
    tier: str | None = None
    stable: bool = True
    released: date | None = None
    shutdown: date | None = None
    effort: bool = False
    aliases: list[str] = field(default_factory=list)


@dataclass
class Retirement:
    """One model's row on a provider's retirement page."""

    released: date | None = None
    shutdown: date | None = None
    replacement: str | None = None
    # Shut down, or its requests already go to another model
    retired: bool = False


@dataclass
class ProviderResult:
    """What one provider's check found; None means that source could not be read."""

    listed: dict[str, Listed] | None = None
    prices: dict[str, Price] | None = None
    retirement: dict[str, Retirement] | None = None
    problems: list[str] = field(default_factory=list)
    # Names whose existence could not be established either way
    unknown: set[str] = field(default_factory=set)
    # Names the list holds that are of a kind no role can use
    unrecorded: set[str] = field(default_factory=set)


@dataclass
class Catalog:
    models: dict[str, dict[str, ModelRecord]] = field(
        default_factory=lambda: {name: {} for name in PROVIDERS}
    )

    def get(self, provider: str, name: str) -> ModelRecord | None:
        """The record for a model name or one of its aliases."""
        records = self.models.get(provider, {})
        if name in records:
            return records[name]
        return next((r for r in records.values() if name in r.aliases), None)

    def price(self, provider: str, name: str) -> Price | None:
        record = self.get(provider, name)
        return None if record is None else record.price

    def rates(
        self, provider: str, name: str, input_tokens: int = 0, day: date | None = None
    ) -> tuple[float, float, float] | None:
        """(input, output, thinking) rates for one request, or None if unpriced."""
        price = self.price(provider, name)
        if price is None:
            return None
        price = price.on(day or date.today())
        if price.long is not None and input_tokens > price.long.above:
            return price.long.input, price.long.output, price.long.output
        thinking = price.output if price.thinking is None else price.thinking
        return price.input, price.output, thinking

    def cost(
        self,
        provider: str,
        name: str,
        input_tokens: int,
        output_tokens: int,
        text_tokens: int = 0,
        day: date | None = None,
    ) -> float:
        """USD for one call.

        `output_tokens` includes thinking; `text_tokens` is the part of it charged at
        the text-and-thinking price.
        """
        rates = self.rates(provider, name, input_tokens, day)
        if rates is None:
            return 0.0
        in_rate, out_rate, thinking_rate = rates
        return (
            input_tokens * in_rate
            + (output_tokens - text_tokens) * out_rate
            + text_tokens * thinking_rate
        ) / 1_000_000

    def merge(self, provider: str, result: ProviderResult) -> None:
        """Bring one provider's records up to date with what its check found."""
        records = self.models.setdefault(provider, {})
        prices = result.prices or {}
        retirement = result.retirement or {}
        listed = result.listed
        for name, facts in (listed or {}).items():
            record = records.setdefault(name, ModelRecord())
            record.kind = facts.kind
            record.stable = facts.stable
            record.effort = facts.effort
            # A tier already recorded may have been written by the operator
            record.tier = record.tier or facts.tier
            record.released = facts.released or record.released
            record.shutdown = facts.shutdown or record.shutdown
            record.aliases = sorted(set(record.aliases) | set(facts.aliases))
            record.discontinued = False
        for name, record in records.items():
            if name in prices:
                record.price = prices[name]
            row = retirement.get(name)
            if row is not None:
                record.released = row.released or record.released
                from_list = listed[name].shutdown if listed and name in listed else None
                record.shutdown = row.shutdown or from_list
                record.replacement = row.replacement or record.replacement
            if listed is None or name in result.unknown:
                continue
            missing = name not in listed and name not in result.unrecorded
            if missing or (row is not None and row.retired):
                record.discontinued = True


# -- the file --


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise ValueError(f"not a price: {value!r}")
    return float(value)


def _day(value: object) -> date | None:
    if value is None or isinstance(value, date):
        return value
    raise ValueError(f"not a date: {value!r}")


def _read_price(raw: object) -> Price | None:
    if raw is None:
        return None
    long = raw.get("long")
    later = raw.get("later")
    thinking = raw.get("thinking")
    return Price(
        input=_number(raw["input"]),
        output=_number(raw["output"]),
        thinking=None if thinking is None else _number(thinking),
        long=None
        if long is None
        else LongPrice(
            int(long["above"]), _number(long["input"]), _number(long["output"])
        ),
        later=None
        if later is None
        else LaterPrice(_required_day(later["from"]), _read_price(later)),
    )


def _required_day(value: object) -> date:
    day = _day(value)
    if day is None:
        raise ValueError("a later price needs a 'from' date")
    return day


def _read_record(raw: dict) -> ModelRecord:
    # `later` rows carry their own "from"; nested later prices are not written
    return ModelRecord(
        kind=str(raw.get("kind", "text")),
        tier=None if raw.get("tier") is None else str(raw["tier"]),
        stable=bool(raw.get("stable", True)),
        price=_read_price(raw.get("price")),
        released=_day(raw.get("released")),
        shutdown=_day(raw.get("shutdown")),
        replacement=raw.get("replacement"),
        effort=bool(raw.get("effort", False)),
        aliases=[str(a) for a in raw.get("aliases") or []],
        discontinued=bool(raw.get("discontinued", False)),
    )


def parse(text: str) -> Catalog:
    """Read models.yaml text; ValueError when any part of it cannot be understood."""
    try:
        raw = yaml.safe_load(text)
        catalog = Catalog()
        for provider, models in (raw or {}).items():
            catalog.models[str(provider)] = {
                str(name): _read_record(record or {})
                for name, record in (models or {}).items()
            }
    except (yaml.YAMLError, AttributeError, KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"not a valid models file: {exc}") from exc
    return catalog


def load(path: str | Path) -> Catalog:
    try:
        return parse(Path(path).read_text(encoding="utf-8"))
    except UnicodeDecodeError as exc:
        raise ValueError(f"not a valid models file: {exc}") from exc


def _price_data(price: Price) -> dict:
    data: dict = {"input": price.input, "output": price.output}
    if price.thinking is not None:
        data["thinking"] = price.thinking
    if price.long is not None:
        data["long"] = {
            "above": price.long.above,
            "input": price.long.input,
            "output": price.long.output,
        }
    if price.later is not None:
        data["later"] = {"from": price.later.start, **_price_data(price.later.price)}
    return data


def _record_data(record: ModelRecord) -> dict:
    data = {
        "kind": record.kind,
        "tier": record.tier,
        "stable": record.stable,
        "price": None if record.price is None else _price_data(record.price),
        "released": record.released,
        "shutdown": record.shutdown,
        "replacement": record.replacement,
        "effort": record.effort or None,
        "aliases": record.aliases or None,
        "discontinued": record.discontinued or None,
    }
    return {key: value for key, value in data.items() if value is not None}


class _Dumper(yaml.SafeDumper):
    def ignore_aliases(self, data: object) -> bool:
        # Repeated values are written out in full, for the people who read the file
        return True


def dump(catalog: Catalog) -> str:
    data = {
        provider: {name: _record_data(records[name]) for name in sorted(records)}
        for provider, records in catalog.models.items()
    }
    body = yaml.dump(
        data,
        Dumper=_Dumper,
        sort_keys=False,
        default_flow_style=None,
        width=1000,
        allow_unicode=True,
    )
    return _HEADER + body


# -- the active catalog --

_active: Catalog | None = None


def active() -> Catalog:
    global _active
    if _active is None:
        _active = load(SHIPPED)
    return _active


def activate(catalog: Catalog) -> None:
    global _active
    _active = catalog


def reset() -> None:
    global _active
    _active = None


def cost(
    provider: str,
    name: str,
    input_tokens: int,
    output_tokens: int,
    text_tokens: int = 0,
) -> float:
    return active().cost(provider, name, input_tokens, output_tokens, text_tokens)
