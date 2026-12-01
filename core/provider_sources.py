"""Read each provider's model list, prices and retirement dates (Spec 059).

Everything fetched is data: only model names, prices and dates are taken from it. A
failure of any source is reported in words and never raised to the caller. API keys
travel only in headers, only to their own provider.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections.abc import Callable, Iterable
from datetime import date, datetime, timezone
from urllib.parse import quote

import httpx

from core.model_catalog import (
    PROVIDERS,
    LaterPrice,
    Listed,
    LongPrice,
    Price,
    ProviderResult,
    Retirement,
)

logger = logging.getLogger(__name__)

CLAUDE_MODELS = "https://api.anthropic.com/v1/models"
CLAUDE_PRICES = "https://platform.claude.com/docs/en/about-claude/pricing.md"
CLAUDE_RETIREMENT = (
    "https://platform.claude.com/docs/en/about-claude/model-deprecations.md"
)
GEMINI_MODELS = "https://generativelanguage.googleapis.com/v1beta/models"
GEMINI_PRICES = "https://ai.google.dev/gemini-api/docs/pricing.md.txt"
GEMINI_RETIREMENT = "https://ai.google.dev/gemini-api/docs/deprecations.md.txt"
GROK_MODELS = "https://api.x.ai/v1/language-models"

KEY_NAMES = {
    "claude": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "grok": "XAI_API_KEY",
}

REQUEST_TIMEOUT = 10.0
TOTAL_TIMEOUT = 20.0
_MAX_BYTES = 5_000_000
_MAX_PAGES = 10

# Tests replace the network here
_transport: httpx.BaseTransport | None = None

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
_UNSTABLE = re.compile(r"(^|-)(preview|exp|experimental|beta|latest)(-|$)")
_CLAUDE_TIER = re.compile(r"(^|-)(fable|mythos|opus|sonnet|haiku)(-|$)")
_NOT_GROK_TEXT = ("multi-agent", "image", "video", "imagine", "voice", "tts", "stt")
# Google lists many kinds of model; none of these can do a role
_OTHER_GEMINI = (
    "tts",
    "transcribe",
    "robotics",
    "computer-use",
    "omni",
    "live",
    "audio",
    "embedding",
    "decision",
)


def valid_name(name: object) -> bool:
    return isinstance(name, str) and _NAME.fullmatch(name) is not None


def is_stable(name: str) -> bool:
    return _UNSTABLE.search(name) is None


def tier_from_name(provider: str, name: str) -> str | None:
    """The tier a model name shows, or None when it shows none."""
    if provider == "claude":
        found = _CLAUDE_TIER.search(name)
        return found.group(2) if found else None
    if provider == "gemini":
        if not name.startswith("gemini-"):
            return None
        if "flash-lite" in name:
            return "flash-lite"
        parts = name.split("-")
        return next((tier for tier in ("flash", "pro") if tier in parts), None)
    if name.startswith("grok") and not any(word in name for word in _NOT_GROK_TEXT):
        return "grok"
    return None


def _day(text: object) -> date | None:
    """A date from "2027-01-22T…", "May 7, 2027" or "August 2026"."""
    if not isinstance(text, str):
        return None
    text = text.strip()
    iso = re.match(r"\d{4}-\d{2}-\d{2}", text)
    for value, pattern in (
        (iso.group(0) if iso else None, "%Y-%m-%d"),
        (text, "%B %d, %Y"),
        (text, "%B %Y"),
    ):
        if value is None:
            continue
        try:
            return datetime.strptime(value, pattern).date()
        except ValueError:
            continue
    return None


# -- model lists --


def _entries(data: object, name_field: str) -> list[tuple[str, dict]]:
    """The list's usable entries; anything oddly shaped or oddly named is skipped."""
    found = []
    for entry in data if isinstance(data, list) else []:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get(name_field, "")).removeprefix("models/")
        if valid_name(name):
            found.append((name, entry))
    return found


def parse_claude_models(data: list) -> dict[str, Listed]:
    listed = {}
    for name, entry in _entries(data, "id"):
        effort = (entry.get("capabilities") or {}).get("effort") or {}
        line = entry.get("line")
        listed[name] = Listed(
            tier=line if valid_name(line) else tier_from_name("claude", name),
            stable=is_stable(name),
            released=_day(entry.get("created_at")),
            shutdown=_day(entry.get("retires_at")),
            effort=bool(effort.get("supported")),
        )
    return listed


def claude_display_names(data: list) -> dict[str, str]:
    return {
        str(entry.get("display_name")): name for name, entry in _entries(data, "id")
    }


def parse_gemini_models(data: list) -> dict[str, Listed]:
    listed = {}
    for name, entry in _entries(data, "name"):
        if "generateContent" not in (entry.get("supportedGenerationMethods") or []):
            continue
        if any(word in name for word in _OTHER_GEMINI):
            continue
        if "image" in name or "nano-banana" in name:
            kind = "image"
        elif name.startswith(("gemini-", "gemma-")):
            kind = "text"
        else:
            continue
        listed[name] = Listed(
            kind=kind, tier=tier_from_name("gemini", name), stable=is_stable(name)
        )
    return listed


def _xai_rate(value: object) -> float | None:
    # xAI gives prices in ten-thousandths of a dollar per million tokens
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    return value / 10_000


def parse_grok_models(data: list) -> tuple[dict[str, Listed], dict[str, Price]]:
    listed: dict[str, Listed] = {}
    prices: dict[str, Price] = {}
    for name, entry in _entries(data, "id"):
        outputs = entry.get("output_modalities") or ["text"]
        if "text" not in outputs:
            continue
        created = entry.get("created")
        released = None
        if isinstance(created, int):
            released = datetime.fromtimestamp(created, timezone.utc).date()
        listed[name] = Listed(
            tier=tier_from_name("grok", name),
            stable=is_stable(name),
            released=released,
            aliases=[a for a in entry.get("aliases") or [] if valid_name(a)],
        )
        short = (
            _xai_rate(entry.get("prompt_text_token_price")),
            _xai_rate(entry.get("completion_text_token_price")),
        )
        if None in short:
            continue
        long = (
            _xai_rate(entry.get("prompt_text_token_price_long_context")),
            _xai_rate(entry.get("completion_text_token_price_long_context")),
        )
        above = entry.get("long_context_threshold")
        prices[name] = Price(
            *short,
            long=LongPrice(above, *long)
            if isinstance(above, int) and None not in long
            else None,
        )
    return listed, prices


# -- Claude pages --


def _table_rows(lines: Iterable[str]) -> list[list[str]]:
    """Consecutive "| a | b |" lines as cell lists, without the ruler line."""
    rows = []
    for line in lines:
        line = line.strip()
        if not line.startswith("|"):
            if rows:
                break
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if not all(set(cell) <= set(":- ") for cell in cells):
            rows.append(cells)
    return rows


def _markdown_tables(text: str) -> list[list[list[str]]]:
    tables, block = [], []
    for line in [*text.split("\n"), ""]:
        if line.strip().startswith("|"):
            block.append(line)
        elif block:
            tables.append(_table_rows(block))
            block = []
    return tables


def _column(header: list[str], word: str) -> int | None:
    return next((i for i, cell in enumerate(header) if word in cell.lower()), None)


def _dollars(cell: str) -> float | None:
    found = re.search(r"\$\s*(\d+(?:\.\d+)?)", cell)
    return float(found.group(1)) if found else None


def parse_claude_prices(text: str, displays: dict[str, str]) -> dict[str, Price]:
    """Prices by model id from the first table under "## Model pricing"."""
    start = text.find("## Model pricing")
    if start < 0:
        return {}
    rows = _table_rows(text[start:].split("\n"))
    if len(rows) < 2:
        return {}
    in_col = _column(rows[0], "base input")
    out_col = _column(rows[0], "output")
    if in_col is None or out_col is None:
        return {}
    short: dict[str, tuple[float, float]] = {}
    long: dict[str, LongPrice] = {}
    for row in rows[1:]:
        if len(row) <= max(in_col, out_col):
            continue
        name = displays.get(row[0].split("(")[0].strip())
        rates = (_dollars(row[in_col]), _dollars(row[out_col]))
        if name is None or None in rates:
            continue
        over = re.search(r"for prompts over ([\d,]+) tokens", row[0])
        if over:
            long[name] = LongPrice(int(over.group(1).replace(",", "")), *rates)
        else:
            short[name] = rates
    return {name: Price(*rates, long=long.get(name)) for name, rates in short.items()}


def parse_claude_retirement(text: str, today: date) -> dict[str, Retirement]:
    rows: dict[str, Retirement] = {}
    replacements: dict[str, str] = {}
    for table in _markdown_tables(text):
        if not table:
            continue
        header = table[0]
        name_col = _column(header, "api model name")
        deprecated_col = _column(header, "deprecated model")
        if name_col is not None:
            state_col = _column(header, "state")
            date_col = _column(header, "retirement date")
            if state_col is None or date_col is None:
                continue
            for row in table[1:]:
                if len(row) <= max(name_col, state_col, date_col):
                    continue
                name = row[name_col].strip("` ")
                if not valid_name(name):
                    continue
                # "Not sooner than …" is a promise, not an announced date
                shutdown = _day(row[date_col])
                retired = row[state_col] == "Retired" or bool(
                    shutdown and shutdown <= today
                )
                rows[name] = Retirement(shutdown=shutdown, retired=retired)
        elif deprecated_col is not None:
            new_col = _column(header, "recommended replacement")
            for row in table[1:]:
                if new_col is None or len(row) <= max(deprecated_col, new_col):
                    continue
                old = row[deprecated_col].strip("` ")
                new = row[new_col].strip("` ")
                if valid_name(old) and valid_name(new):
                    # The newest announcement comes first on the page
                    replacements.setdefault(old, new)
    for name, row in rows.items():
        row.replacement = replacements.get(name)
    return rows


# -- Google pages --


def _doc_table(block: str) -> list[list[str]]:
    """Rows of one "{% table %}" block; a cell keeps its lines."""
    first = re.search(r"(?m)^( *)\* ", block)
    if first is None:
        return []
    bullet = re.compile(rf"^{first.group(1)}\*(?:\s|$)")
    rows: list[list[str]] = [[]]
    for line in block.split("\n"):
        if line.strip() == "---":
            rows.append([])
        elif bullet.match(line):
            rows[-1].append(line.strip()[1:].strip())
        elif rows[-1] and line.strip():
            rows[-1][-1] += "\n" + line.strip()
    return [row for row in rows if row]


_TABLE = re.compile(r"\{% table %\}(.*?)\{% /table %\}", re.S)
_MONTH_DATE = r"([A-Z][a-z]+ \d{1,2}, \d{4})"


def _gemini_amount(cell: str, today: date) -> dict:
    """What one price cell says: now, long, later and thinking amounts."""
    now = long = above = later = start = thinking = images = None
    ending = None
    for line in cell.split("\n"):
        line = line.strip()
        amount = _dollars(line) if line.startswith("$") else None
        # A price per picture, song or second is not a price per token
        if amount is None or re.search(r"\bper\b", line):
            continue
        if "(images)" in line:
            images = amount
            continue
        if "(text and thinking)" in line:
            thinking = amount
            continue
        until = re.search(rf"through {_MONTH_DATE}", line)
        since = re.search(rf"starting {_MONTH_DATE}", line)
        limit = re.search(r"prompts\s*(<=|>)\s*(\d+)k", line)
        if until and _day(until.group(1)):
            ending = (amount, _day(until.group(1)))
        elif since and _day(since.group(1)):
            later, start = amount, _day(since.group(1))
        elif limit and limit.group(1) == ">":
            long, above = amount, int(limit.group(2)) * 1000
        elif now is None:
            # The first plain line is the text price; audio lines follow it
            now = amount
    if ending and today <= ending[1]:
        now = ending[0]
    elif later is not None and start <= today:
        now, later, start = later, None, None
    if images is not None:
        now = images
    return {
        "now": now,
        "long": long,
        "above": above,
        "later": later,
        "start": start,
        # "text and thinking" only matters where pictures have their own price
        "thinking": thinking if images is not None else None,
    }


def parse_gemini_prices(text: str, today: date) -> dict[str, Price]:
    """Standard paid-tier prices by model name."""
    prices: dict[str, Price] = {}
    for section in re.split(r"(?m)^## ", text)[1:]:
        table = _TABLE.search(section)
        if table is None:
            continue
        found: dict[str, dict] = {}
        for row in _doc_table(table.group(1)):
            label = row[0].lower()
            for side in ("input", "output"):
                if label.startswith(f"{side} price") and len(row) > 1:
                    found[side] = _gemini_amount(row[-1], today)
        if len(found) < 2:
            continue
        inp, out = found["input"], found["output"]
        if inp["now"] is None or out["now"] is None:
            continue
        long = None
        if inp["long"] is not None or out["long"] is not None:
            long = LongPrice(
                inp["above"] or out["above"],
                inp["long"] or inp["now"],
                out["long"] or out["now"],
            )
        later = None
        start = inp["start"] or out["start"]
        if start is not None:
            later = LaterPrice(
                start,
                Price(inp["later"] or inp["now"], out["later"] or out["now"]),
            )
        price = Price(
            inp["now"], out["now"], thinking=out["thinking"], long=long, later=later
        )
        # The names a section covers are quoted above its first rule
        heading = section.split("{% hr")[0].split("{% tabs")[0]
        names = re.findall(r"`([^`]+)`", heading) or re.findall(
            r'\{% id="([^"]+)"', heading
        )
        for name in names:
            if valid_name(name) and name.startswith(("gemini-", "gemma-", "nano-")):
                prices.setdefault(name, price)
    return prices


def parse_gemini_retirement(text: str, today: date) -> dict[str, Retirement]:
    rows: dict[str, Retirement] = {}
    for table in _TABLE.finditer(text):
        for row in _doc_table(table.group(1)):
            quoted = re.findall(r"`([^`]+)`", row[0])
            if len(row) < 3 or not quoted or not valid_name(quoted[0]):
                continue
            name = quoted[0]
            released, shutdown = _day(row[1]), _day(row[2])
            note = " ".join(row[3].split()) if len(row) > 3 else ""
            replacement = next(
                (
                    other
                    for other in re.findall(r"`([^`]+)`", note)
                    if other != name and valid_name(other)
                ),
                None,
            )
            redirected = False
            if re.search(r"\brout(e|es|ed|ing)\b", note):
                since = re.search(rf"[Ee]ffective {_MONTH_DATE}", note)
                effective = _day(since.group(1)) if since else None
                redirected = effective is None or effective <= today
                shutdown = shutdown or effective
            retired = redirected or bool(shutdown and shutdown <= today)
            rows.setdefault(name, Retirement(released, shutdown, replacement, retired))
    return rows


# -- fetching --


class _Skip(Exception):
    """A reason, safe to show, why a source could not be read."""


def _get(url: str, headers: dict, limit: float, params: dict | None = None):
    """(status, text) of one request, abandoned after `limit` seconds."""
    deadline = time.monotonic() + limit
    client = httpx.Client(
        transport=_transport,
        timeout=limit,
        # A redirect would carry a key header to wherever it points
        follow_redirects=not headers,
    )
    try:
        with client, client.stream("GET", url, headers=headers, params=params) as reply:
            chunks, size = [], 0
            for chunk in reply.iter_bytes():
                size += len(chunk)
                if time.monotonic() > deadline or size > _MAX_BYTES:
                    raise _Skip("the reply took too long or was too large")
                chunks.append(chunk)
            return reply.status_code, b"".join(chunks).decode("utf-8", "replace")
    except _Skip:
        raise
    except Exception as exc:
        # Only the type is kept: an error's text can quote a header, so a key
        raise _Skip(type(exc).__name__) from None


def _page(url: str, limit: float) -> str:
    status, text = _get(url, {}, limit)
    if status != 200:
        raise _Skip(f"HTTP {status}")
    return text


def _json(url: str, headers: dict, limit: float, params: dict | None = None) -> dict:
    status, text = _get(url, headers, limit, params)
    if status != 200:
        raise _Skip(f"HTTP {status}")
    try:
        body = json.loads(text)
    except ValueError:
        raise _Skip("the reply was not readable") from None
    if not isinstance(body, dict):
        raise _Skip("the reply was not readable")
    return body


def _claude_list(key: str, wanted: list[str], limit: float):
    """(listed, display names, unanswered names, reasons for those)."""
    headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
    data: list = []
    params = {"limit": "100"}
    for _ in range(_MAX_PAGES):
        body = _json(CLAUDE_MODELS, headers, limit, params)
        data += body.get("data") or []
        if not body.get("has_more") or not body.get("last_id"):
            break
        params = {"limit": "100", "after_id": str(body["last_id"])}
    listed = parse_claude_models(data)
    if not listed:
        raise _Skip("the list was empty or not readable")
    unknown, reasons = set(), []
    # The list holds no aliases, so any other configured name is asked for itself
    for name in wanted:
        if name in listed:
            continue
        try:
            status, text = _get(
                f"{CLAUDE_MODELS}/{quote(name, safe='')}", headers, limit
            )
            if status == 404:
                continue
            if status != 200:
                raise _Skip(f"HTTP {status}")
            entry = json.loads(text)
            found = parse_claude_models([entry])
            if not found:
                raise _Skip("the reply was not readable")
        except (_Skip, ValueError) as exc:
            unknown.add(name)
            reasons.append(f"model check skipped for {name}: {exc}")
            continue
        real = next(iter(found))
        if real not in listed:
            listed[real] = found[real]
            data.append(entry)
        if real != name:
            listed[real].aliases.append(name)
    return listed, claude_display_names(data), unknown, reasons


def _gemini_list(key: str, limit: float):
    """(listed, the other names the list holds)."""
    headers = {"x-goog-api-key": key}
    data: list = []
    params = {"pageSize": "1000"}
    for _ in range(_MAX_PAGES):
        body = _json(GEMINI_MODELS, headers, limit, params)
        data += body.get("models") or []
        if not body.get("nextPageToken"):
            break
        params = {"pageSize": "1000", "pageToken": str(body["nextPageToken"])}
    listed = parse_gemini_models(data)
    if not listed:
        raise _Skip("the list was empty or not readable")
    return listed, {name for name, _ in _entries(data, "name")} - set(listed)


def _grok_list(key: str, limit: float):
    body = _json(GROK_MODELS, {"Authorization": f"Bearer {key}"}, limit)
    listed, prices = parse_grok_models(body.get("models"))
    if not listed:
        raise _Skip("the list was empty or not readable")
    every = {name for name, _ in _entries(body.get("models"), "id")}
    return listed, prices, every - set(listed)


def _run_all(jobs: dict[str, Callable], total: float) -> dict[str, tuple[bool, object]]:
    """Run every job at once and give up on the unfinished ones after `total`."""
    done: dict[str, tuple[bool, object]] = {}

    def run(label: str, job: Callable) -> None:
        try:
            done[label] = (True, job())
        except _Skip as exc:
            done[label] = (False, str(exc))
        except Exception as exc:  # an unforeseen shape must not stop the command
            logger.debug("model check: %s failed", label, exc_info=True)
            done[label] = (False, type(exc).__name__)

    # Daemon threads: a hung request must not delay the end of the command either
    threads = [
        threading.Thread(target=run, args=item, daemon=True) for item in jobs.items()
    ]
    for thread in threads:
        thread.start()
    deadline = time.monotonic() + total
    for thread in threads:
        thread.join(max(0.0, deadline - time.monotonic()))
    finished = dict(done)
    late = (False, f"no answer within {total:g} seconds")
    return {label: finished.get(label, late) for label in jobs}


def collect(
    keys: dict[str, str | None],
    wanted_claude: Iterable[str],
    today: date,
    request_timeout: float = REQUEST_TIMEOUT,
    total_timeout: float = TOTAL_TIMEOUT,
) -> dict[str, ProviderResult]:
    """Read every source for the three providers; never raises."""
    wanted = [name for name in dict.fromkeys(wanted_claude) if valid_name(name)]
    limit = request_timeout
    jobs: dict[str, Callable] = {
        "claude prices": lambda: _page(CLAUDE_PRICES, limit),
        "claude retirement": lambda: _page(CLAUDE_RETIREMENT, limit),
        "gemini prices": lambda: _page(GEMINI_PRICES, limit),
        "gemini retirement": lambda: _page(GEMINI_RETIREMENT, limit),
    }
    if keys.get("claude"):
        jobs["claude list"] = lambda: _claude_list(keys["claude"], wanted, limit)
    if keys.get("gemini"):
        jobs["gemini list"] = lambda: _gemini_list(keys["gemini"], limit)
    if keys.get("grok"):
        jobs["grok list"] = lambda: _grok_list(keys["grok"], limit)
    done = _run_all(jobs, total_timeout)
    results = {provider: ProviderResult() for provider in PROVIDERS}
    displays: dict[str, str] = {}
    for provider, result in results.items():
        label = f"{provider} list"
        if label not in done:
            reason = f"no API key ({KEY_NAMES[provider]})"
        else:
            ok, value = done[label]
            if ok:
                if provider == "claude":
                    result.listed, displays, result.unknown, notes = value
                    result.problems += notes
                elif provider == "grok":
                    result.listed, result.prices, result.unrecorded = value
                else:
                    result.listed, result.unrecorded = value
                continue
            reason = value
        result.problems.append(f"model check skipped for {provider}: {reason}")

    def read(provider: str, what: str, parse: Callable[[str], dict]) -> dict | None:
        ok, value = done[f"{provider} {what}"]
        found = parse(value) if ok else {}
        if found:
            return found
        reason = "the page was not understood" if ok else value
        kind = "prices" if what == "prices" else "retirement dates"
        results[provider].problems.append(
            f"{provider} {kind} could not be read: {reason} — keeping the recorded"
            f" {kind}"
        )
        return None

    # Claude's price table names models as people do, so it needs the list
    if displays:
        results["claude"].prices = read(
            "claude", "prices", lambda text: parse_claude_prices(text, displays)
        )
    results["claude"].retirement = read(
        "claude", "retirement", lambda text: parse_claude_retirement(text, today)
    )
    results["gemini"].prices = read(
        "gemini", "prices", lambda text: parse_gemini_prices(text, today)
    )
    results["gemini"].retirement = read(
        "gemini", "retirement", lambda text: parse_gemini_retirement(text, today)
    )
    return results
