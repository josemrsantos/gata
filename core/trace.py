"""Full trace log of one command (Spec 050 Amendment A).

A session records the program's own log messages and printed lines, every model
call, and every web request in one text file, with API key values masked. It
observes the logger, the model SDK methods and the web client at run time, so call
sites need no changes and the terminal shows exactly what it showed before. Nothing
here may ever make a run fail.
"""

from __future__ import annotations

import contextlib
import functools
import importlib
import logging
import os
import shlex
import shutil
import sys
import threading
import time
import traceback
from datetime import datetime
from enum import Enum
from pathlib import Path
from urllib.parse import quote, quote_plus

import httpx

from core.__version__ import __version__

logger = logging.getLogger(__name__)

# Tests switch this off so that calling an entry point writes nothing (conftest.py).
ALLOWED = True

KEY_NAMES = (
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "XAI_API_KEY",
    "NEWSAPI_ORG_KEY",
)

# Logger names that belong to this program; everything else is a third-party library.
_PROJECT_PACKAGES = frozenset(
    {"agents", "core", "llm", "pipeline", "newsletter_merge", "__main__"}
)

# The model methods this program calls: (module, class, method, provider name).
_MODEL_METHODS = (
    ("anthropic.resources.messages", "Messages", "create", "claude"),
    ("openai.resources.chat.completions", "Completions", "create", "grok"),
    ("openai.resources.responses", "Responses", "create", "grok"),
    ("google.genai.models", "Models", "generate_content", "gemini"),
)

# Never recorded: headers can carry credentials (FR-019).
_HEADER_FIELDS = frozenset({"headers", "extra_headers", "sdk_http_response"})
# Opaque base64 blobs that arrive as text (FR-018): fields with these names, and
# the fields below inside a block of the given type.
_BLOB_FIELDS = frozenset({"encrypted_content", "encrypted_index"})
_TYPED_BLOB_FIELDS = {
    "base64": "data",
    "thinking": "signature",
    "redacted_thinking": "data",
}

_active: _TraceFile | None = None
_current_step: str | None = None
# Per thread: set while an existing log handler is writing, so the printed-line
# copy does not record the same message twice.
_local = threading.local()


def fallback_dir() -> Path:
    """Where a trace lives until the command knows its output folder."""
    return Path.home() / ".gata" / "logs"


def _now() -> datetime:
    return datetime.now()


def _mask(text: str) -> str:
    # Read at write time, so keys loaded after the session started are covered too.
    secrets: dict[str, str] = {}
    for name in KEY_NAMES:
        value = os.environ.get(name, "").strip()
        if value:
            for form in (value, quote(value, safe=""), quote_plus(value)):
                secrets.setdefault(form, name)
    # Longest first, so a key that contains another is replaced whole.
    for form in sorted(secrets, key=len, reverse=True):
        text = text.replace(form, f"<{secrets[form]} masked>")
    return text


class _TraceFile:
    """The open file of one session; every record is one write followed by a flush."""

    def __init__(self, folder: Path, started: datetime) -> None:
        self._lock = threading.RLock()
        self._name = f"trace_{started:%Y%m%d_%H%M%S}"
        self.path, self._handle = self._create(folder)
        self.output_folder: Path | None = None
        self.failed = False
        self.calls = 0
        self.cost = 0.0
        self.unpriced = 0

    def _create(self, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        number = 1
        # Exclusive creation: an existing trace is never overwritten.
        while True:
            suffix = "" if number == 1 else f"_{number}"
            path = folder / f"{self._name}{suffix}.log"
            try:
                return path, open(path, "x", encoding="utf-8", errors="replace")
            except FileExistsError:
                number += 1

    def write(self, level: str, source: str, text: str) -> None:
        stamp = _now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        # Continuation lines are indented so each record stays visibly one block.
        body = "\n    ".join(text.split("\n"))
        record = _mask(f"{stamp} {level:<8} {source} | {body}") + "\n"
        with self._lock:
            if self.failed:
                return
            try:
                self._handle.write(record)
                self._handle.flush()
                return
            except (OSError, ValueError) as exc:
                self.failed = True
                problem = str(exc)
        # Warn outside the lock: the warning passes back through this object.
        logger.warning(
            "trace: cannot write %s — %s; tracing stopped", self.path, problem
        )

    def _relocate(self, folder: Path) -> None:
        target, reserved = self._create(folder)
        reserved.close()
        self._handle.close()
        try:
            try:
                os.replace(self.path, target)
            except OSError:
                # A different disk: copy the content, then remove the original.
                shutil.copyfile(self.path, target)
                self.path.unlink()
        except OSError:
            # Do not leave the empty or partial target behind to mislead a reader.
            if self.path.exists():
                target.unlink(missing_ok=True)
            raise
        self.path = target

    def move_to(self, folder: Path) -> None:
        folder = Path(folder).resolve()
        problem = None
        with self._lock:
            self.output_folder = folder
            if self.failed or folder == self.path.parent.resolve():
                return
            try:
                self._relocate(folder)
            except OSError as exc:
                problem = str(exc)
            # Whether or not the move worked, keep writing to wherever the file is.
            if self._handle.closed:
                try:
                    self._handle = open(
                        self.path, "a", encoding="utf-8", errors="replace"
                    )
                except OSError as exc:
                    self.failed = True
                    problem = str(exc)
        if problem:
            logger.warning(
                "trace: cannot move the trace to %s — %s; it stays at %s",
                folder,
                problem,
                self.path,
            )

    def next_call(self) -> int:
        with self._lock:
            self.calls += 1
            return self.calls

    def add_cost(self, cost: float | None) -> None:
        with self._lock:
            if cost is None:
                self.unpriced += 1
            else:
                self.cost += cost

    def close(self) -> None:
        with self._lock:
            self.failed = True
            with contextlib.suppress(OSError, ValueError):
                self._handle.close()


def _write(level: str, source: str, text: str) -> None:
    if _active is not None:
        _active.write(level, source, text)


def set_output_folder(folder: str | Path) -> None:
    """Move the trace into the command's output folder; does nothing without one."""
    if _active is not None:
        _active.move_to(Path(folder))


def use_run_folder(folder: str | Path) -> None:
    """Like set_output_folder, unless the command already chose a folder."""
    if _active is not None and _active.output_folder is None:
        _active.move_to(Path(folder))


def current_step() -> str | None:
    return _current_step


def in_step(run):
    """Name the model calls made while a protocol's run() is working."""

    @functools.wraps(run)
    def wrapper(self, *args, **kwargs):
        global _current_step
        previous = _current_step
        _current_step = (
            getattr(self, "_panel_name", None)
            or getattr(self, "_loop_name", None)
            or type(self).__name__
        )
        try:
            return run(self, *args, **kwargs)
        finally:
            _current_step = previous

    return wrapper


# -- describing values --


def _binary(kind: str | None, size: str) -> str:
    return f"<binary: {kind or 'unknown type'}, {size}>"


def _plain(value, kind: str | None = None):
    """Reduce a request or reply to text-friendly data, without binary content."""
    if isinstance(value, Enum):
        return str(value.value)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        if value.startswith("data:") and ";base64," in value[:100]:
            media = value[5 : value.index(";")]
            return _binary(media, f"{len(value)} characters of base64")
        return value
    if isinstance(value, (bytes, bytearray)):
        return _binary(kind, f"{len(value)} bytes")
    if isinstance(value, dict):
        kind = value.get("mime_type") or value.get("media_type") or kind
        result = {}
        for key, item in value.items():
            if key in _HEADER_FIELDS or item is None:
                continue
            is_blob = key in _BLOB_FIELDS or key == _TYPED_BLOB_FIELDS.get(
                str(value.get("type"))
            )
            if is_blob and isinstance(item, str):
                result[key] = _binary(kind, f"{len(item)} characters of base64")
            else:
                result[key] = _plain(item, kind)
        return result
    if isinstance(value, (list, tuple, set)):
        return [_plain(item, kind) for item in value]
    dump = getattr(value, "model_dump", None)
    if callable(dump) and not isinstance(value, type):
        # warnings=False keeps library serialisation notices off the terminal; not
        # every library model accepts it, and a few values cannot be dumped at all.
        for options in ({"warnings": False}, {}):
            try:
                return _plain(dump(exclude_none=True, **options), kind)
            except Exception:
                continue
    size = getattr(value, "size", None)
    if type(value).__module__.startswith("PIL.") and size:
        return _binary("image", f"{size[0]}x{size[1]} pixels")
    return repr(value)


def _render(value) -> list[str]:
    """Indented text; multi-line strings keep their own lines."""
    if isinstance(value, dict):
        lines = []
        for key, item in value.items():
            nested = _render(item)
            if len(nested) == 1 and not isinstance(item, (dict, list)):
                lines.append(f"{key}: {nested[0]}")
            else:
                lines.append(f"{key}:")
                lines.extend(f"  {line}" for line in nested)
        return lines
    if isinstance(value, list):
        lines = []
        for item in value:
            nested = _render(item) or [""]
            lines.append(f"- {nested[0]}")
            lines.extend(f"  {line}" for line in nested[1:])
        return lines
    return str(value).split("\n")


def _describe(value) -> str:
    try:
        return "\n".join(_render(_plain(value)))
    except Exception as exc:  # recording must never break the call
        return f"(could not be described: {type(exc).__name__}: {exc})"


# -- model calls --


def _callers() -> str:
    """The project functions that led to this call, innermost first."""
    names = []
    frame = sys._getframe(1)
    while frame is not None and len(names) < 4:
        module = frame.f_globals.get("__name__", "")
        if module != __name__ and module.split(".")[0] in _PROJECT_PACKAGES:
            names.append(f"{module}.{frame.f_code.co_name}")
        frame = frame.f_back
    return " < ".join(names) or "unknown"


def _number(value) -> int:
    return value if isinstance(value, int) else 0


def _price(provider: str, model: str) -> tuple[float, float] | None:
    # The same price tables the cost report uses; imported late to avoid a cycle.
    module = importlib.import_module(f"llm.{provider}")
    return module._COST_PER_M.get(model)


def _usage_line(provider: str, model: str, response, trace: _TraceFile) -> str:
    usage = getattr(response, "usage_metadata" if provider == "gemini" else "usage", 0)
    pairs = (
        ("prompt_token_count", "candidates_token_count"),
        ("input_tokens", "output_tokens"),
        ("prompt_tokens", "completion_tokens"),
    )
    tokens_in = tokens_out = 0
    for first, second in pairs:
        tokens_in = tokens_in or _number(getattr(usage, first, 0))
        tokens_out = tokens_out or _number(getattr(usage, second, 0))
    stop = getattr(response, "stop_reason", None) or getattr(response, "status", None)
    choices = getattr(response, "candidates", None) or getattr(
        response, "choices", None
    )
    if isinstance(choices, list) and choices:
        stop = getattr(choices[0], "finish_reason", None) or stop
    stop = getattr(stop, "name", stop)
    rates = _price(provider, model)
    cost = None
    if rates is not None:
        cost = (tokens_in * rates[0] + tokens_out * rates[1]) / 1_000_000
    trace.add_cost(cost)
    shown = "unknown" if cost is None else f"${cost:.4f} (estimate)"
    return (
        f"tokens in={tokens_in} out={tokens_out} cost={shown}"
        f" stop={stop if isinstance(stop, str) else 'not given'}"
    )


def _wrap_model_call(original, provider: str):
    @functools.wraps(original)
    def wrapper(self, *args, **kwargs):
        trace = _active
        if trace is None:
            return original(self, *args, **kwargs)
        number = trace.next_call()
        model = str(kwargs.get("model", "unknown"))
        label = f"{provider} {model}"
        request = {**kwargs, "positional": list(args)} if args else kwargs
        trace.write(
            "INFO",
            "model",
            f"#{number} REQUEST {label}\nstep: {_current_step or 'none'}\n"
            f"called from: {_callers()}\n{_describe(request)}",
        )
        started = time.monotonic()
        try:
            response = original(self, *args, **kwargs)
        except BaseException as exc:
            trace.write(
                "ERROR",
                "model",
                f"#{number} ERROR {label} after {time.monotonic() - started:.1f}s\n"
                f"{type(exc).__name__}: {exc}",
            )
            raise
        elapsed = time.monotonic() - started
        try:
            summary = _usage_line(provider, model, response, trace)
        except Exception as exc:  # recording must never break the call
            summary = f"usage not readable: {type(exc).__name__}: {exc}"
        trace.write(
            "INFO",
            "model",
            f"#{number} REPLY {label} after {elapsed:.1f}s\n{summary}\n"
            f"{_describe(response)}",
        )
        return response

    return wrapper


# -- web requests --


def _wrap_send(original):
    @functools.wraps(original)
    def wrapper(self, request, *args, **kwargs):
        try:
            response = original(self, request, *args, **kwargs)
        except BaseException as exc:
            _write(
                "WARNING",
                "web",
                f"HTTP {request.method} {request.url} -> failed:"
                f" {type(exc).__name__}: {exc}",
            )
            raise
        # One line per hop, so followed redirects are visible too.
        for hop in [*response.history, response]:
            _write(
                "INFO",
                "web",
                f"HTTP {hop.request.method} {hop.request.url} -> {hop.status_code}",
            )
        return response

    return wrapper


# -- program messages and printed lines --


def _is_project(name: str) -> bool:
    return name.split(".", 1)[0] in _PROJECT_PACKAGES


def _record_message(record: logging.LogRecord) -> None:
    try:
        text = record.getMessage()
    except Exception:  # a badly formed message is still worth keeping
        text = f"{record.msg!r} {record.args!r}"
    if record.exc_info and record.exc_info[0] is not None:
        text += "\n" + "".join(traceback.format_exception(*record.exc_info)).rstrip()
    _write(record.levelname, record.name, text)


def _wrap_logger(is_enabled, handle):
    def enabled(self, level):
        # The program's own loggers create DEBUG records so the file can have them.
        if level >= logging.DEBUG and _is_project(self.name):
            return True
        return is_enabled(self, level)

    def deliver(self, record):
        if _is_project(self.name) or record.levelno >= logging.WARNING:
            _record_message(record)
        # Existing handlers get only what they would have received without a trace.
        if is_enabled(self, record.levelno):
            _local.logging = getattr(_local, "logging", 0) + 1
            try:
                handle(self, record)
            finally:
                _local.logging -= 1

    return enabled, deliver


class _Tee:
    """Pass writes through to the real stream and copy whole lines into the trace."""

    def __init__(self, stream, source: str) -> None:
        self._stream = stream
        self._source = source
        self._pending = ""
        self._lock = threading.Lock()

    def write(self, text):
        result = self._stream.write(text)
        if _active is not None and not getattr(_local, "logging", 0):
            with self._lock:
                *lines, self._pending = (self._pending + text).split("\n")
            for line in lines:
                if line.strip():
                    _write("OUTPUT", self._source, line)
        return result

    def writelines(self, lines):
        for line in lines:
            self.write(line)

    def finish(self) -> None:
        with self._lock:
            line, self._pending = self._pending, ""
        if line.strip():
            _write("OUTPUT", self._source, line)

    def __getattr__(self, name):
        return getattr(self._stream, name)


# -- the session --


@contextlib.contextmanager
def _patched():
    """Install every observer, and put the originals back afterwards."""
    originals = []

    def replace(owner, name, new):
        originals.append((owner, name, getattr(owner, name)))
        setattr(owner, name, new)

    streams = (sys.stdout, sys.stderr)
    tees = (_Tee(streams[0], "stdout"), _Tee(streams[1], "stderr"))
    # Handed to the session, which flushes unfinished lines before the closing record
    try:
        enabled, deliver = _wrap_logger(
            logging.Logger.isEnabledFor, logging.Logger.handle
        )
        replace(logging.Logger, "isEnabledFor", enabled)
        replace(logging.Logger, "handle", deliver)
        replace(httpx.Client, "send", _wrap_send(httpx.Client.send))
        for module, cls_name, method, provider in _MODEL_METHODS:
            try:
                owner = getattr(importlib.import_module(module), cls_name)
                original = getattr(owner, method)
            except (ImportError, AttributeError) as exc:
                logger.warning("trace: %s calls will not be recorded — %s", module, exc)
                continue
            replace(owner, method, _wrap_model_call(original, provider))
        sys.stdout, sys.stderr = tees
        yield tees
    finally:
        sys.stdout, sys.stderr = streams
        for owner, name, original in reversed(originals):
            setattr(owner, name, original)


def _header(options: dict | None, started: datetime) -> str:
    return "\n".join(
        [
            "trace started",
            f"version: {__version__}",
            f"command: {shlex.join(sys.argv)}",
            f"working directory: {os.getcwd()}",
            f"started: {started:%Y-%m-%d %H:%M:%S}",
            "options:",
            *(f"  {line}" for line in _describe(options or {}).split("\n")),
        ]
    )


def _footer(trace: _TraceFile, outcome: str, seconds: float) -> str:
    cost = f"estimated cost of recorded model calls: ${trace.cost:.4f}"
    if trace.unpriced:
        cost += f" (plus {trace.unpriced} call(s) with unknown cost)"
    return "\n".join(
        [
            f"ended: {outcome}",
            f"duration: {seconds:.1f}s",
            cost,
            f"model calls: {trace.calls}",
            f"output folder: {trace.output_folder or 'not determined'}",
        ]
    )


@contextlib.contextmanager
def session(enabled: bool = True, options: dict | None = None):
    """Record everything that happens inside this block into one trace file."""
    global _active
    if not (enabled and ALLOWED) or _active is not None:
        yield
        return
    started = _now()
    try:
        trace = _TraceFile(fallback_dir(), started)
    except (OSError, RuntimeError) as exc:
        logger.warning("trace: cannot create a trace file — %s", exc)
        yield
        return
    clock = time.monotonic()
    _active = trace
    trace.write("INFO", "trace", _header(options, started))
    outcome = "success"
    try:
        with _patched() as tees:
            try:
                yield
            finally:
                for tee in tees:
                    tee.finish()
    except SystemExit as exc:
        if exc.code not in (None, 0):
            outcome = f"failure (exit code {exc.code})"
        raise
    except KeyboardInterrupt:
        outcome = "interrupted"
        raise
    except BaseException:
        outcome = "failure"
        trace.write("ERROR", "trace", traceback.format_exc().rstrip())
        raise
    finally:
        trace.write("INFO", "trace", _footer(trace, outcome, time.monotonic() - clock))
        _active = None
        trace.close()
