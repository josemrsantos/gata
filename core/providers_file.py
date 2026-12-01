"""Rewrite providers.yaml with prices and commented alternatives (Spec 059).

The operator changes a default by moving a `#`, so every model is one line. The
program keeps the header, the order, every timeout and its own notes; the other
comments inside the lists are generated.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

from core.model_catalog import PROVIDERS, Catalog, Price
from core.types import LIST_ROLES, ROLE_PROVIDERS, ModelSpec, ProvidersConfig

# The column the price comments start in
_WIDTH = 66
_PLAIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]*")
_SECTION = re.compile(r"^([A-Za-z_][\w-]*):")
_ACTIVE = re.compile(r"^\s*(?:- )?- (\{.*\})\s*(?:#\s*(.*?))?\s*$")
_COMMENTED = re.compile(r"^\s*#\s*- (\{.*?\})\s*(?:#\s*(.*?))?\s*$")
_REPLACED = re.compile(r"replaced \S+ on \d{4}-\d{2}-\d{2}")


@dataclass
class Entry:
    """An active line; `note` records what it replaced."""

    spec: ModelSpec
    note: str = ""


@dataclass
class Retired:
    """A discontinued model nothing could replace, kept as a commented line."""

    spec: ModelSpec
    reason: str


@dataclass
class Document:
    header: str
    order: list[str]
    panelists: list[list]
    lists: dict[str, list]
    extra: dict = field(default_factory=dict)


def _header(text: str) -> str:
    lines = []
    for line in text.split("\n"):
        if line.strip() and not line.lstrip().startswith("#"):
            break
        lines.append(line)
    return "\n".join(lines).strip("\n")


def _body(text: str) -> list[str]:
    lines = text.split("\n")
    start = next((i for i, x in enumerate(lines) if _SECTION.match(x)), len(lines))
    return lines[start:]


def _flow(text: str) -> ModelSpec | None:
    try:
        data = yaml.safe_load(text)
        timeout = data.get("timeout")
        return ModelSpec(
            str(data["provider"]),
            str(data["model"]),
            None if timeout is None else float(timeout),
        )
    except (yaml.YAMLError, AttributeError, KeyError, TypeError, ValueError):
        return None


def _managed(text: str) -> list[tuple]:
    """The lines the program writes: (kind, section, slot, count, spec, comment).

    `count` is how many active lines of the same list came before.
    """
    found: list[tuple] = []
    section, slot, slot_indent, count = "", -1, None, 0
    for line in _body(text):
        name = _SECTION.match(line)
        if name:
            section, slot, slot_indent, count = name.group(1), -1, None, 0
            found.append(("section", section, -1, 0, None, ""))
            continue
        if section == "panelists":
            dash = re.match(r"^(\s*)-(\s|$)", line)
            if dash and slot_indent is None:
                slot_indent = dash.group(1)
            if dash and dash.group(1) == slot_indent:
                slot, count = slot + 1, 0
        active = _ACTIVE.match(line)
        commented = _COMMENTED.match(line)
        match = commented or active
        if match is None:
            # An active line in another layout still counts for positions
            if re.match(r"^\s*(-\s+)*-\s*provider:", line):
                count += 1
            continue
        spec = _flow(match.group(1))
        if spec is None:
            continue
        kind = "commented" if commented else "active"
        found.append((kind, section, slot, count, spec, match.group(2) or ""))
        if kind == "active":
            count += 1
    return found


def read(text: str, config: ProvidersConfig) -> Document:
    """The file's parts: `config` is what the same text loads as, defaults added."""
    raw = yaml.safe_load(text) or {}
    known = ("panelists", *LIST_ROLES)
    present = [key for key in raw if key in known]
    order = present + [key for key in known if key not in raw and _has(config, key)]
    notes: dict[tuple, str] = {}
    retired: dict[tuple, list[tuple[int, Retired]]] = {}
    for kind, section, slot, count, spec, comment in _managed(text):
        if kind == "active" and (note := _REPLACED.search(comment)):
            notes[section, slot, spec.model] = note.group(0)
        if kind == "commented" and comment.startswith("discontinued "):
            item = (count, Retired(spec, comment))
            retired.setdefault((section, slot), []).append(item)

    def items(section: str, slot: int, specs: list[ModelSpec]) -> list:
        kept = retired.get((section, slot), [])
        merged: list = []
        for index, spec in enumerate(specs):
            merged += [item for position, item in kept if position == index]
            merged.append(Entry(spec, notes.get((section, slot, spec.model), "")))
        merged += [item for position, item in kept if position >= len(specs)]
        return merged

    return Document(
        header=_header(text),
        order=order,
        panelists=[
            items("panelists", i, slot) for i, slot in enumerate(config.panelists)
        ],
        lists={
            role: items(role, -1, getattr(config, role))
            for role in LIST_ROLES
            if role in order
        },
        extra={key: value for key, value in raw.items() if key not in known},
    )


def _has(config: ProvidersConfig, section: str) -> bool:
    return bool(getattr(config, section))


# -- alternatives --


def _names(specs, catalog: Catalog) -> set[tuple[str, int]]:
    """Identify models by record, so an alias counts as the model it names."""
    found = set()
    for spec in specs:
        record = catalog.get(spec.provider, spec.model)
        if record is not None:
            found.add((spec.provider, id(record)))
    return found


def alternatives(
    section: str,
    active: list[ModelSpec],
    barred: list[ModelSpec],
    catalog: Catalog,
    today: date,
) -> list[ModelSpec]:
    """The newest current model of each tier, leaving out active and barred ones."""
    kind = "image" if section == "image" else "text"
    taken = _names(active, catalog) | _names(barred, catalog)
    found: list[ModelSpec] = []
    for provider in PROVIDERS:
        if provider not in ROLE_PROVIDERS[section]:
            continue
        newest: dict[str, tuple] = {}
        for name, record in catalog.models.get(provider, {}).items():
            current = (
                record.kind == kind
                and record.tier
                and record.stable
                and record.price is not None
                and not record.discontinued
                and record.shutdown is None
            )
            if not current:
                continue
            # Newest release first; name order settles a tie
            rank = (-(record.released.toordinal() if record.released else 0), name)
            if record.tier not in newest or rank < newest[record.tier][0]:
                newest[record.tier] = (rank, name, record)
        choices = [
            (_total(record.price, today), name)
            for _, name, record in newest.values()
            if (provider, id(record)) not in taken
        ]
        found += [ModelSpec(provider, name) for _, name in sorted(choices)]
    return found


def _total(price: Price, today: date) -> float:
    price = price.on(today)
    return price.input + price.output


# -- rendering --


def money(value: float) -> str:
    if round(value, 2) == value:
        return f"${value:.2f}"
    return "$" + f"{value:.4f}".rstrip("0")


def _price_text(spec: ModelSpec, catalog: Catalog, today: date) -> str:
    price = catalog.price(spec.provider, spec.model)
    if price is None:
        return "price unknown"
    price = price.on(today)
    return f"{money(price.input)} in, {money(price.output)} out"


def _mapping(spec: ModelSpec) -> str:
    model = spec.model
    if not _PLAIN.fullmatch(model):
        model = json.dumps(model)
    timeout = "" if spec.timeout is None else f", timeout: {spec.timeout}"
    return f"{{provider: {spec.provider}, model: {model}{timeout}}}"


def _line(start: str, spec: ModelSpec, comment: str) -> str:
    return f"{start + _mapping(spec):<{_WIDTH}}  # {comment}"


def _render_list(
    section: str,
    items: list,
    barred: list[ModelSpec],
    indent: str,
    catalog: Catalog,
    today: date,
) -> list[str]:
    active = [item.spec for item in items if isinstance(item, Entry)]
    lines, offered = [], False
    for item in items:
        if isinstance(item, Retired):
            lines.append(_line(f"{indent}# - ", item.spec, item.reason))
            continue
        comment = _price_text(item.spec, catalog, today)
        if comment != "price unknown":
            comment += " per 1M tokens"
        if item.note:
            comment += f"; {item.note}"
        lines.append(_line(f"{indent}- ", item.spec, comment))
        if not offered:
            offered = True
            for spec in alternatives(section, active, barred, catalog, today):
                price = _price_text(spec, catalog, today)
                lines.append(_line(f"{indent}# - ", spec, price))
    return lines


def _groks(items) -> list[ModelSpec]:
    return [
        item.spec
        for item in items
        if isinstance(item, Entry) and item.spec.provider == "grok"
    ]


def render(document: Document, catalog: Catalog, today: date) -> str:
    # A Grok model on one side is never offered to the other (FR-011)
    panel = _groks(item for slot in document.panelists for item in slot)
    aggregator = _groks(document.lists.get("aggregator", []))
    blocks = [document.header] if document.header else []
    for section in document.order:
        lines = [f"{section}:"]
        if section == "panelists":
            for number, items in enumerate(document.panelists, 1):
                lines.append(f"  - # slot {number}")
                lines += _render_list(
                    section, items, aggregator, "    ", catalog, today
                )
        else:
            barred = panel if section == "aggregator" else []
            lines += _render_list(
                section, document.lists[section], barred, "  ", catalog, today
            )
        blocks.append("\n".join(lines))
    if document.extra:
        extra = yaml.safe_dump(document.extra, sort_keys=False, allow_unicode=True)
        blocks.append(extra.rstrip("\n"))
    return "\n\n".join(blocks) + "\n"


def changed(old: str, new: str) -> bool:
    """Whether the program's own lines differ; hand comments alone do not count."""

    def lines(text: str) -> list[tuple]:
        return [(k, s, n, spec, c) for k, s, n, _, spec, c in _managed(text)]

    return lines(old) != lines(new)


def write(path: str | Path, text: str) -> None:
    """Replace a file in one step, following a link and keeping its permissions."""
    target = Path(path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    mode = target.stat().st_mode & 0o777 if target.exists() else 0o644
    handle = tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=target.parent, delete=False, suffix=".tmp"
    )
    try:
        with handle:
            handle.write(text)
        os.chmod(handle.name, mode)
        os.replace(handle.name, target)
    except OSError:
        Path(handle.name).unlink(missing_ok=True)
        raise
