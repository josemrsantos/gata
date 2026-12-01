"""Check the configured models at the start of a command (Spec 059).

A model that no longer exists is replaced by one of the same provider and tier that
is stable and priced: the one announced to last longest, then the cheapest, then the
newest. The choice is reported, the files are brought up to date, and every stage then
reads its models from core.roles.
"""

from __future__ import annotations

import copy
import logging
import os
from collections.abc import Collection
from dataclasses import replace
from datetime import date
from pathlib import Path

from core import model_catalog, provider_sources, providers_file, roles
from core.config_loader import load_providers_config
from core.model_catalog import Catalog, ModelRecord, ProviderResult
from core.providers_file import Document, Entry, Retired
from core.types import LIST_ROLES, ModelSpec, ProvidersConfig

logger = logging.getLogger(__name__)

# Tests switch this off so that calling an entry point reads no provider and writes
# no file (conftest.py).
ALLOWED = True


class SelectionError(Exception):
    """A command cannot start; the message is for the operator."""


def prepare(
    providers_path: str | None = None,
    needed: Collection[str] = (),
    today: date | None = None,
) -> ProvidersConfig:
    """Choose this command's models, once, before its first model call.

    `providers_path` is the file named on the command line; without one the usual
    places are searched. `needed` names the roles the command cannot run without.
    """
    today = today or date.today()
    if providers_path is None:
        providers_path = roles.find_providers_config()
    path = None if providers_path is None else Path(providers_path)
    text, config = _read_choices(path)
    if not ALLOWED:
        roles.activate(config)
        _require(config, needed, path)
        return config
    report = _Report()
    folder = (path or roles.user_config()).absolute().parent
    models_path = folder / "models.yaml"
    catalog, recorded, writable = _read_catalog(models_path, report)
    results = provider_sources.collect(_keys(), _claude_names(config), today)
    for provider, result in results.items():
        catalog.merge(provider, result)
        for problem in result.problems:
            report.warn(problem)
    document = providers_file.read(text, config)
    chooser = _Chooser(catalog, results, today, report)
    run_config = chooser.choose(document)
    chooser.report_state(run_config)
    _write_files(
        path, text, document, models_path, catalog, recorded, writable, today, report
    )
    model_catalog.activate(catalog)
    roles.activate(run_config, report.notices)
    _require(run_config, needed, path or roles.user_config())
    return run_config


class _Report:
    """The screen lines of one check, also kept for each run.log."""

    def __init__(self) -> None:
        self.notices: list[str] = []

    def warn(self, message: str) -> None:
        if message not in self.notices:
            self.notices.append(message)
            logger.warning("%s", message)


def _read_choices(path: Path | None) -> tuple[str, ProvidersConfig]:
    """The text the new file is based on, and what it says with defaults added."""
    if path is None:
        return roles.SHIPPED.read_text(encoding="utf-8"), roles.shipped()
    config = load_providers_config(str(path))
    if config is None:
        raise SelectionError(f"providers config not found: {path}")
    return path.read_text(encoding="utf-8"), roles.fill_missing(config)


def _read_catalog(path: Path, report: _Report) -> tuple[Catalog, Catalog | None, bool]:
    """(catalog to update, what the file held, whether the file may be written)."""
    if path.exists():
        try:
            catalog = model_catalog.load(path)
        except (OSError, ValueError) as exc:
            report.warn(
                f"{path} could not be read ({exc}) — using the program's own copy and"
                " leaving the file as it is"
            )
            return model_catalog.load(model_catalog.SHIPPED), None, False
        return catalog, copy.deepcopy(catalog), True
    return model_catalog.load(model_catalog.SHIPPED), None, True


def _keys() -> dict[str, str | None]:
    keys = {
        provider: os.environ.get(name) or None
        for provider, name in provider_sources.KEY_NAMES.items()
    }
    keys["gemini"] = keys["gemini"] or os.environ.get("GOOGLE_API_KEY") or None
    return keys


def _every_spec(config: ProvidersConfig) -> list[ModelSpec]:
    specs = [spec for slot in config.panelists for spec in slot]
    for role in LIST_ROLES:
        specs += getattr(config, role)
    return specs


def _claude_names(config: ProvidersConfig) -> list[str]:
    names = [s.model for s in _every_spec(config) if s.provider == "claude"]
    return list(dict.fromkeys(names))


def _listed_name(result: ProviderResult, name: str) -> str | None:
    """The list's own name for `name`, which may be an alias."""
    listed = result.listed or {}
    if name in listed:
        return name
    return next((real for real, m in listed.items() if name in m.aliases), None)


def _money(catalog: Catalog, provider: str, model: str, today: date) -> str:
    price = catalog.price(provider, model)
    if price is None:
        return "price unknown"
    price = price.on(today)
    return f"{providers_file.money(price.input)}/{providers_file.money(price.output)}"


class _Chooser:
    def __init__(
        self,
        catalog: Catalog,
        results: dict[str, ProviderResult],
        today: date,
        report: _Report,
    ) -> None:
        self.catalog = catalog
        self.results = results
        self.today = today
        self.report = report

    def discontinued(self, spec: ModelSpec) -> bool:
        """True only when a successfully read list proves the model is gone."""
        result = self.results[spec.provider]
        if result.listed is None or spec.model in result.unknown:
            return False
        name = _listed_name(result, spec.model)
        rows = result.retirement or {}
        row = rows.get(spec.model) or rows.get(name or "")
        if row is not None and row.retired:
            return True
        if name is None:
            return spec.model not in result.unrecorded
        shutdown = result.listed[name].shutdown
        return shutdown is not None and shutdown <= self.today

    def _identity(self, provider: str, model: str) -> str:
        """One name per model, so that an alias counts as the model it names."""
        result = self.results[provider]
        return _listed_name(result, model) or model

    def candidates(
        self, spec: ModelSpec, kind: str, taken: set[str], barred: set[str]
    ) -> list[str]:
        """Models that may replace `spec`, best first."""
        provider = spec.provider
        result = self.results[provider]
        old = self.catalog.get(provider, spec.model)
        tier = (old.tier if old else None) or provider_sources.tier_from_name(
            provider, spec.model
        )
        named = None
        if provider == "gemini":
            # Google's own named successor counts as the same tier
            row = (result.retirement or {}).get(spec.model)
            named = (row.replacement if row else None) or (
                old.replacement if old else None
            )
        found: list[tuple] = []
        for name, record in self.catalog.models.get(provider, {}).items():
            if name == self._identity(provider, spec.model) or record.kind != kind:
                continue
            reason = self._unfit(ModelSpec(provider, name), record, tier, named)
            if reason is None and name in taken:
                reason = "already in the list"
            if reason is None and name in barred:
                reason = "used on the other side of the panel"
            if reason is None:
                found.append((self._rank(name, record), name))
            else:
                logger.debug(
                    "selection: for %s, %s rejected: %s", spec.model, name, reason
                )
        ranked = [name for _, name in sorted(found)]
        logger.debug(
            "selection: for %s (tier %s) candidates in order: %s",
            spec.model,
            tier,
            ", ".join(ranked) or "none",
        )
        return ranked

    def _unfit(
        self,
        spec: ModelSpec,
        record: ModelRecord,
        tier: str | None,
        named: str | None,
    ) -> str | None:
        """Why this model may not replace one of `tier`, or None when it may."""
        if spec.model not in (self.results[spec.provider].listed or {}):
            return "not in the provider's list"
        if record.discontinued or self.discontinued(spec):
            return "discontinued"
        if not record.stable:
            return "not a stable model"
        if record.price is None:
            return "not priced"
        if spec.model != named and (tier is None or record.tier != tier):
            return f"tier {record.tier or 'unclear'}, not {tier or 'unclear'}"
        return None

    def _rank(self, name: str, record: ModelRecord) -> tuple:
        price = record.price.on(self.today)
        return (
            record.shutdown is not None,
            -record.shutdown.toordinal() if record.shutdown else 0,
            price.input + price.output,
            -record.released.toordinal() if record.released else 0,
            name,
        )

    def _choose_list(
        self, where: str, kind: str, items: list, barred: set[str]
    ) -> tuple[list, list[ModelSpec]]:
        """(the list for the file, the models this run uses)."""
        entries = [item for item in items if isinstance(item, Entry)]
        gone = {id(e) for e in entries if self.discontinued(e.spec)}
        taken = {
            self._identity(e.spec.provider, e.spec.model)
            for e in entries
            if id(e) not in gone
        }
        outcome: list = []
        run: list[ModelSpec] = []
        lost: list[Entry] = []
        for item in items:
            if not isinstance(item, Entry) or id(item) not in gone:
                outcome.append(item)
                if isinstance(item, Entry):
                    run.append(item.spec)
                continue
            old = item.spec
            found = self.candidates(old, kind, taken, barred)
            if not found:
                lost.append(item)
                outcome.append(item)
                continue
            new = replace(old, model=found[0])
            taken.add(found[0])
            logger.debug("selection: for %s, %s chosen", old.model, found[0])
            self.report.warn(
                f"model replaced in {where}: {old.model}"
                f" ({self._money(old)}) -> {new.model} ({self._money(new)}) per 1M"
                f" tokens — {old.model} is discontinued"
            )
            outcome.append(Entry(new, f"replaced {old.model} on {self.today}"))
            run.append(new)
        for item in lost:
            if run:
                consequence = "it is skipped"
                reason = f"discontinued {self.today}: no qualifying replacement"
                outcome[outcome.index(item)] = Retired(item.spec, reason)
            elif where.startswith("panelists"):
                # The line stays: a file with an empty list could not be read
                consequence = "this panelist slot is left out"
            else:
                consequence = f"{where} has no usable model"
            self.report.warn(
                f"no replacement for {item.spec.model} in {where} — {consequence}"
            )
        logger.debug(
            "selection: chosen for %s: %s",
            where,
            ", ".join(f"{s.provider} {s.model}" for s in run) or "nothing",
        )
        return outcome, run

    def _money(self, spec: ModelSpec) -> str:
        return _money(self.catalog, spec.provider, spec.model, self.today)

    def _groks(self, specs: list[ModelSpec]) -> set[str]:
        return {self._identity("grok", s.model) for s in specs if s.provider == "grok"}

    def choose(self, document: Document) -> ProvidersConfig:
        """Update `document` and return the models this run uses."""
        lists: dict[str, list[ModelSpec]] = {}
        # The aggregator is chosen first, avoiding Grok models panelists will keep
        kept = [
            item.spec
            for slot in document.panelists
            for item in slot
            if isinstance(item, Entry) and not self.discontinued(item.spec)
        ]
        order = ["aggregator", *(r for r in LIST_ROLES if r != "aggregator")]
        panelists: list[list[ModelSpec]] = []
        for role in order:
            barred = self._groks(kept) if role == "aggregator" else set()
            kind = "image" if role == "image" else "text"
            document.lists[role], lists[role] = self._choose_list(
                role, kind, document.lists[role], barred
            )
            if role != "aggregator":
                continue
            judges = self._groks(lists[role])
            for number, items in enumerate(document.panelists, 1):
                outcome, run = self._choose_list(
                    f"panelists slot {number}", "text", items, judges
                )
                document.panelists[number - 1] = outcome
                if run:
                    panelists.append(run)
        return ProvidersConfig(panelists=panelists, **lists)

    def report_state(self, config: ProvidersConfig) -> None:
        """Warnings about the models this run uses."""
        seen: set[tuple[str, str]] = set()
        for spec in _every_spec(config):
            if (spec.provider, spec.model) in seen:
                continue
            seen.add((spec.provider, spec.model))
            record = self.catalog.get(spec.provider, spec.model)
            if record and record.shutdown and record.shutdown > self.today:
                self.report.warn(
                    f"{spec.model} is announced to shut down on {record.shutdown}"
                )
            if record is None or record.price is None:
                self.report.warn(
                    f"{spec.model} has no known price — its calls count as $0.00"
                )
                continue
            result = self.results[spec.provider]
            name = _listed_name(result, spec.model)
            if result.prices and name and name not in result.prices:
                self.report.warn(
                    f"{spec.provider} gives no price for {spec.model} — keeping the"
                    " recorded one"
                )
        panel = [spec for slot in config.panelists for spec in slot]
        for model in sorted(self._groks(panel) & self._groks(config.aggregator)):
            self.report.warn(
                f"{model} is in a panelist list and the aggregator list — kept as"
                " written"
            )


def _write_files(
    path: Path | None,
    text: str,
    document: Document,
    models_path: Path,
    catalog: Catalog,
    recorded: Catalog | None,
    writable: bool,
    today: date,
    report: _Report,
) -> None:
    """Write whichever file's content changed; a failure only warns."""
    target = path or roles.user_config()
    rendered = providers_file.render(document, catalog, today)
    wanted = []
    if path is None or providers_file.changed(text, rendered):
        wanted.append((target, rendered))
    if writable and catalog != recorded:
        wanted.append((models_path, model_catalog.dump(catalog)))
    written = []
    for file_path, content in wanted:
        try:
            providers_file.write(file_path, content)
        except OSError as exc:
            report.warn(
                f"could not write {file_path} ({exc}) — this run uses its choice anyway"
            )
            continue
        written.append(str(file_path))
    # Files created from nothing are named together
    if path is None and written:
        report.warn(f"wrote {' and '.join(written)}")
        return
    for name in written:
        report.warn(f"wrote {name}")


def _require(config: ProvidersConfig, needed: Collection[str], path) -> None:
    for role in needed:
        if not getattr(config, role):
            raise SelectionError(
                f"no usable model for {role} — every model listed there is"
                f" discontinued and none can replace it; edit {path or roles.SHIPPED}"
            )
