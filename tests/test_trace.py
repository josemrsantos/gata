"""Full trace log — Spec 050 Amendment A (FR-009 to FR-024)."""

import io
import logging
import os
import re
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.parse import quote

import anthropic
import httpx
import openai
import pytest
from anthropic.resources.messages import Messages
from anthropic.types import Message
from google import genai
from google.genai import types as genai_types
from google.genai.models import Models
from openai.resources.chat.completions import Completions
from openai.resources.responses import Responses

import core.cli as cli
import newsletter_merge
import pipeline
from core import model_catalog, roles, trace
from core.config_loader import load_providers_config
from core.model_catalog import Catalog, ModelRecord, Price
from core.runner import run_pipeline
from core.types import (
    AudienceProfile,
    EditionMergeResult,
    PersonaConfig,
    RunTelemetry,
    StrategyBrief,
    TokenUsage,
)
from llm.dual_loop import DualPersonaLoop
from llm.fair_parallel_panel import FairParallelPanel
from llm.parallel_panel import ParallelPanel

REPO = Path(__file__).resolve().parents[1]
KEYS = {
    "ANTHROPIC_API_KEY": "sk-ant-dummy-111",
    "GEMINI_API_KEY": "AIza-dummy-222",
    "GOOGLE_API_KEY": "AIza-dummy-333",
    "XAI_API_KEY": "xai-dummy-444",
    "NEWSAPI_ORG_KEY": "news+dummy/555=",
}
METHODS = [
    (Messages, "create"),
    (Completions, "create"),
    (Responses, "create"),
    (Models, "generate_content"),
    (httpx.Client, "send"),
]


def _files(folder: Path) -> list[Path]:
    return sorted(folder.rglob("trace_*.log")) if folder.exists() else []


def _read(folder: Path) -> str:
    found = _files(folder)
    assert len(found) == 1, found
    return found[0].read_text(encoding="utf-8")


def _claude_reply(text: str, model: str = "claude-sonnet-5-5") -> Message:
    return Message.model_validate(
        {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": model,
            "content": [{"type": "text", "text": text}],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {"input_tokens": 1000, "output_tokens": 200},
        }
    )


def _fake_claude(monkeypatch, behaviour):
    monkeypatch.setattr(Messages, "create", lambda self, **kwargs: behaviour(kwargs))


def _ask(model="claude-sonnet-5-5", text="hello", **extra):
    return Messages.create(
        object(),
        model=model,
        max_tokens=77,
        system="be brief",
        messages=[{"role": "user", "content": text}],
        **extra,
    )


# -- program messages and terminal (FR-015, FR-020, FR-023) --


def test_project_debug_messages_recorded_and_handlers_unchanged(traced):
    # The file gets DEBUG detail while existing handlers see only what they did before.
    seen = io.StringIO()
    handler = logging.StreamHandler(seen)
    root = logging.getLogger()
    root.addHandler(handler)
    previous = root.level
    root.setLevel(logging.WARNING)
    try:
        with trace.session():
            log = logging.getLogger("core.fake")
            log.debug("debug detail %d", 1)
            log.info("info detail")
            log.warning("warn detail")
    finally:
        root.removeHandler(handler)
        root.setLevel(previous)
    assert seen.getvalue() == "warn detail\n"
    text = _read(traced)
    for level, message in (
        ("DEBUG", "debug detail 1"),
        ("INFO", "info detail"),
        ("WARNING", "warn detail"),
    ):
        assert re.search(
            rf"^\d{{4}}-\d\d-\d\d [\d:.]+ {level}\s+core\.fake \| {message}$",
            text,
            re.M,
        ), (level, text)


def test_third_party_only_warnings_and_errors_recorded(traced):
    # Libraries' internal chatter stays out, but their warnings are kept.
    library = logging.getLogger("somelib.internal")
    library.setLevel(logging.DEBUG)
    try:
        with trace.session():
            library.debug("library debug noise")
            library.info("library info noise")
            library.warning("library warning")
    finally:
        library.setLevel(logging.NOTSET)
    text = _read(traced)
    assert "noise" not in text
    assert "library warning" in text


def test_logging_is_restored_after_the_session(traced):
    # Tracing must leave no hooks behind for whatever runs next.
    originals = (logging.Logger.isEnabledFor, logging.Logger.handle, sys.stdout)
    with trace.session():
        pass
    assert (logging.Logger.isEnabledFor, logging.Logger.handle, sys.stdout) == (
        originals
    )


def test_printed_lines_and_logged_lines_appear_once(traced, capsys):
    # Progress messages belong in the file, and a logged line is not copied twice.
    with trace.session():
        handler = logging.StreamHandler(sys.stderr)
        logging.getLogger().addHandler(handler)
        try:
            print("  Satirist/Co-Satirist...", flush=True)
            print("a rejection", file=sys.stderr)
            logging.getLogger("core.fake").warning("only once please")
        finally:
            logging.getLogger().removeHandler(handler)
    text = _read(traced)
    assert "Satirist/Co-Satirist..." in text
    assert "a rejection" in text
    assert text.count("only once please") == 1
    out, err = capsys.readouterr()
    assert out == "  Satirist/Co-Satirist...\n"
    assert "only once please" in err


# -- model calls (FR-016 to FR-018) --


def test_claude_call_request_and_reply_recorded(traced, monkeypatch):
    # The file must show what was asked, what came back, and what it cost.
    _fake_claude(monkeypatch, lambda kwargs: _claude_reply("the full answer"))
    with trace.session():
        reply = _ask(timeout=12.5, tools=[{"name": "web_search"}])
    assert reply.content[0].text == "the full answer"
    text = _read(traced)
    assert "#1 REQUEST claude claude-sonnet-5-5" in text
    assert "#1 REPLY claude claude-sonnet-5-5" in text
    for part in ("be brief", "hello", "max_tokens: 77", "timeout: 12.5"):
        assert part in text
    assert "web_search" in text
    assert "the full answer" in text
    assert "tokens in=1000 out=200" in text
    # 1000 in at $2 and 200 out at $10 per million
    assert "cost=$0.0040" in text
    assert "stop=end_turn" in text
    assert "estimated cost of recorded model calls: $0.0040" in text


def test_request_is_on_disk_before_the_call_returns(traced, monkeypatch):
    # A call that never returns must still show what was sent.
    during = {}

    def behaviour(kwargs):
        during["text"] = _read(traced)
        return _claude_reply("ok")

    _fake_claude(monkeypatch, behaviour)
    with trace.session():
        _ask(text="are you there")
    assert "#1 REQUEST" in during["text"]
    assert "are you there" in during["text"]
    assert "#1 REPLY" not in during["text"]


def test_failed_call_and_fallback_both_recorded(traced, monkeypatch):
    # Tracing a bad run means seeing the failure and the model that took over.
    def behaviour(kwargs):
        if kwargs["model"] == "claude-gone":
            raise RuntimeError("model not found: claude-gone")
        return _claude_reply("fallback answer")

    _fake_claude(monkeypatch, behaviour)
    with trace.session():
        with pytest.raises(RuntimeError):
            _ask(model="claude-gone")
        _ask()
    text = _read(traced)
    assert "#1 ERROR claude claude-gone" in text
    assert "model not found: claude-gone" in text
    assert "#2 REPLY claude claude-sonnet-5-5" in text


def test_gemini_thinking_tokens_are_shown_and_priced(traced, monkeypatch):
    # A reader must be able to recompute a call's cost from its entry (SC-006).
    reply = genai_types.GenerateContentResponse(
        usage_metadata=genai_types.GenerateContentResponseUsageMetadata(
            prompt_token_count=1_000_000,
            candidates_token_count=600_000,
            thoughts_token_count=400_000,
        )
    )
    monkeypatch.setattr(Models, "generate_content", lambda self, **kwargs: reply)
    model_catalog.activate(
        Catalog({"gemini": {"g": ModelRecord(price=Price(1.0, 2.0))}})
    )
    with trace.session():
        Models.generate_content(object(), model="g", contents="q")
    assert "tokens in=1000000 out=1000000 thinking=400000 cost=$3.0000" in _read(traced)


def test_picture_tokens_are_shown_so_the_cost_can_be_recomputed(traced, monkeypatch):
    # Pictures have their own price, so the entry must say how many tokens they are.
    reply = genai_types.GenerateContentResponse(
        usage_metadata=genai_types.GenerateContentResponseUsageMetadata(
            prompt_token_count=1_000_000,
            candidates_token_count=1_000_000,
            candidates_tokens_details=[
                genai_types.ModalityTokenCount(
                    modality=genai_types.MediaModality.IMAGE, token_count=600_000
                )
            ],
        )
    )
    monkeypatch.setattr(Models, "generate_content", lambda self, **kwargs: reply)
    price = Price(1.0, 10.0, thinking=2.0)
    model_catalog.activate(Catalog({"gemini": {"g": ModelRecord(price=price)}}))
    with trace.session():
        Models.generate_content(object(), model="g", contents="q")
    assert (
        "tokens in=1000000 out=1000000 thinking=0 picture=600000 cost=$7.8000"
        in _read(traced)
    )


def test_unlisted_model_cost_is_unknown_not_zero(traced, monkeypatch):
    # A missing price must not look like a free call.
    _fake_claude(monkeypatch, lambda kwargs: _claude_reply("ok", "claude-new"))
    with trace.session():
        _ask(model="claude-new")
    text = _read(traced)
    assert "cost=unknown" in text
    assert "1 call(s) with unknown cost" in text


def test_gemini_images_headers_and_encrypted_blobs_are_not_dumped(traced, monkeypatch):
    # Binary data appears as type and size only, and request headers never appear.
    image = b"\x89PNG" + b"\x00" * 5000
    response = genai_types.GenerateContentResponse(
        candidates=[
            genai_types.Candidate(
                content=genai_types.Content(
                    parts=[
                        genai_types.Part(
                            inline_data=genai_types.Blob(
                                data=image, mime_type="image/png"
                            )
                        )
                    ]
                ),
                finish_reason="STOP",
            )
        ],
        usage_metadata=genai_types.GenerateContentResponseUsageMetadata(
            prompt_token_count=10, candidates_token_count=20
        ),
        sdk_http_response=genai_types.HttpResponse(headers={"x-secret": "HDR-1"}),
    )
    monkeypatch.setattr(Models, "generate_content", lambda self, **kwargs: response)
    with trace.session():
        Models.generate_content(
            object(),
            model="gemini-3.8-flash",
            contents=[
                genai_types.Part(
                    inline_data=genai_types.Blob(data=image, mime_type="image/png")
                ),
                {"encrypted_content": "Q" * 900},
                {"type": "base64", "media_type": "image/jpeg", "data": "Z" * 900},
                "data:image/gif;base64," + "R" * 900,
            ],
            config=genai_types.GenerateContentConfig(
                http_options=genai_types.HttpOptions(headers={"x-auth": "HDR-2"})
            ),
        )
    text = _read(traced)
    assert "image/png, 5004 bytes" in text
    assert "image/jpeg" in text
    assert "stop=STOP" in text
    for leaked in ("QQQQQQQQ", "ZZZZZZZZ", "RRRRRRRR", "\\x00", "HDR-1", "HDR-2"):
        assert leaked not in text
    assert not re.search(r"[A-Za-z0-9+/]{300,}", text)


def test_claude_thinking_signatures_are_not_dumped(traced, monkeypatch):
    # Found in a live run: these are opaque encoded blobs, but the thinking text stays.
    reply = Message.model_validate(
        {
            "id": "msg_2",
            "type": "message",
            "role": "assistant",
            "model": "claude-sonnet-5-5",
            "content": [
                {
                    "type": "thinking",
                    "thinking": "my reasoning",
                    "signature": "S" * 900,
                },
                {"type": "redacted_thinking", "data": "D" * 900},
                {"type": "text", "text": "answer"},
            ],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }
    )
    _fake_claude(monkeypatch, lambda kwargs: reply)
    with trace.session():
        _ask(text="a signature: in ordinary words")
    text = _read(traced)
    assert "my reasoning" in text and "answer" in text
    assert "a signature: in ordinary words" in text
    assert "SSSSSSSS" not in text and "DDDDDDDD" not in text
    assert text.count("900 characters of base64") == 2


def test_openai_style_calls_are_recorded(traced, monkeypatch):
    # Grok is reached two ways, and both must be traced.
    chat = MagicMock()
    chat.model_dump.return_value = {"choices": [{"message": {"content": "chat text"}}]}
    chat.usage.prompt_tokens = 5
    chat.usage.completion_tokens = 6
    searched = MagicMock()
    searched.model_dump.return_value = {"output": [{"url": "https://example.org/a"}]}
    searched.usage.input_tokens = 7
    searched.usage.output_tokens = 8
    monkeypatch.setattr(Completions, "create", lambda self, **kwargs: chat)
    monkeypatch.setattr(Responses, "create", lambda self, **kwargs: searched)
    with trace.session():
        Completions.create(object(), model="grok-4.3", messages=[])
        Responses.create(object(), model="grok-4.3", input="find it")
    text = _read(traced)
    assert "chat text" in text
    assert "https://example.org/a" in text
    assert "tokens in=5 out=6 thinking=0" in text
    assert "tokens in=7 out=8" in text


def test_non_english_and_multiline_text_stay_readable(traced, monkeypatch):
    # Prompts are read by people, so lines and accents are kept as written.
    _fake_claude(monkeypatch, lambda kwargs: _claude_reply("Não é ação.\nOutra linha"))
    with trace.session():
        _ask(text="Olá \nsegunda linha  ")
    text = _read(traced)
    assert "Não é ação." in text
    assert re.search(r"^\s+Outra linha$", text, re.M)
    assert re.search(r"^\s+segunda linha", text, re.M)


def test_parallel_calls_never_interleave(traced, monkeypatch):
    # Panels run in parallel, so each record must stay in one piece.
    _fake_claude(monkeypatch, lambda kwargs: _claude_reply("ok"))
    with trace.session():
        threads = [
            threading.Thread(
                target=_ask, kwargs={"text": "\n".join([f"marker-{n}"] * 200)}
            )
            for n in range(8)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    lines = _read(traced).splitlines()
    for n in range(8):
        positions = [i for i, line in enumerate(lines) if line.strip() == f"marker-{n}"]
        assert len(positions) == 200
        assert positions[-1] - positions[0] == 199


def test_wrapped_methods_are_restored_after_the_session(traced):
    # The wrappers exist only while a trace is being written.
    originals = [getattr(cls, name) for cls, name in METHODS]
    with trace.session():
        inside = [getattr(cls, name) for cls, name in METHODS]
    assert all(a is not b for a, b in zip(inside, originals))
    assert [getattr(cls, name) for cls, name in METHODS] == originals


def test_wrapped_classes_are_the_ones_real_clients_use():
    # If a library moves a method, this fails instead of calls silently going unseen.
    claude = anthropic.Anthropic(api_key="dummy")
    grok = openai.OpenAI(api_key="dummy")
    gemini = genai.Client(api_key="dummy")
    assert type(claude.messages) is Messages
    assert type(grok.chat.completions) is Completions
    assert type(grok.responses) is Responses
    assert type(gemini.models) is Models


def test_recording_problem_never_breaks_the_call(traced, monkeypatch):
    # An odd reply object must reach the caller even if it cannot be described.
    class Awkward:
        def __repr__(self):
            raise ValueError("cannot describe me")

    awkward = Awkward()
    _fake_claude(monkeypatch, lambda kwargs: awkward)
    with trace.session():
        assert _ask() is awkward
    assert "#1 REPLY" in _read(traced)


def _persona(name, provider):
    return PersonaConfig(name=name, providers=[provider], system_prompt="s")


@pytest.mark.parametrize(
    "build",
    [
        lambda p: FairParallelPanel(
            [_persona("a", p)], _persona("agg", p), panel_name="Step X", iterations=1
        ),
        lambda p: ParallelPanel(
            [_persona("a", p)], _persona("agg", p), panel_name="Step X"
        ),
        lambda p: DualPersonaLoop(
            _persona("a", p), _persona("b", p), loop_name="Step X"
        ),
    ],
)
def test_protocol_calls_carry_their_step_name(traced, monkeypatch, build):
    # A model call record is only useful if it says which step made it.
    _fake_claude(monkeypatch, lambda kwargs: _claude_reply("ok"))
    provider = MagicMock()
    provider.timeout = None
    provider.model_id = "claude-sonnet-5-5"

    def generate(system_prompt, messages, max_tokens=2048):
        _ask()
        # one reply every protocol accepts
        reply = "<verdict>ok</verdict>\nPICK: 1\nAPPROVED"
        return reply, TokenUsage("claude-sonnet-5-5", 1, 1, 0.0)

    provider.generate.side_effect = generate
    with trace.session():
        build(provider).run("topic")
        assert trace.current_step() is None
    assert "step: Step X" in _read(traced)


# -- web requests (FR-019) --


def test_web_requests_give_one_line_each_without_headers(traced):
    # Redirect hops and failures are part of what ran; headers hold credentials.
    def handler(request):
        if request.url.path == "/old":
            return httpx.Response(302, headers={"Location": "/new"})
        if request.url.path == "/down":
            raise httpx.ConnectError("no route", request=request)
        return httpx.Response(200)

    with trace.session():
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            client.get(
                "https://example.invalid/old",
                follow_redirects=True,
                headers={"x-api-key": "HEADER-SECRET"},
            )
            with pytest.raises(httpx.ConnectError):
                client.get("https://example.invalid/down")
    text = _read(traced)
    assert "HTTP GET https://example.invalid/old -> 302" in text
    assert "HTTP GET https://example.invalid/new -> 200" in text
    assert "HTTP GET https://example.invalid/down -> failed: ConnectError" in text
    assert "HEADER-SECRET" not in text


# -- keys (FR-021) --


def test_no_key_value_ever_reaches_the_file(traced, monkeypatch):
    # A shared trace must not leak a key from any source, in any form.
    for name, value in KEYS.items():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEYS["ANTHROPIC_API_KEY"])
    monkeypatch.setattr(
        sys, "argv", ["pipeline.py", "--topic", KEYS["ANTHROPIC_API_KEY"]]
    )
    _fake_claude(
        monkeypatch, lambda kwargs: _claude_reply(f"model says {KEYS['XAI_API_KEY']}")
    )
    with pytest.raises(RuntimeError):
        with trace.session(options={"topic": KEYS["ANTHROPIC_API_KEY"]}):
            # keys loaded after the session starts are masked too
            for name, value in KEYS.items():
                monkeypatch.setenv(name, value)
            for value in KEYS.values():
                logging.getLogger("core.fake").debug("value %s", value)
                print(f"printed {value}")
            transport = httpx.MockTransport(lambda r: httpx.Response(200))
            with httpx.Client(transport=transport) as client:
                client.get(
                    "https://example.invalid/v2",
                    params={"apiKey": KEYS["NEWSAPI_ORG_KEY"]},
                )
            _ask(text=KEYS["GEMINI_API_KEY"])
            raise RuntimeError(f"bad key {KEYS['GOOGLE_API_KEY']}")
    text = _read(traced)
    for value in KEYS.values():
        assert value not in text
        assert quote(value, safe="") not in text
    for name in KEYS:
        assert f"<{name} masked>" in text


# -- file life cycle (FR-011 to FR-014, FR-022) --


def test_header_and_footer_describe_the_command(traced, monkeypatch):
    # The opening and closing lines say what ran, where, and how it ended.
    monkeypatch.setattr(sys, "argv", ["pipeline.py", "--topic", "two words"])
    with trace.session(options={"topic": "two words"}):
        pass
    text = _read(traced)
    for part in (
        "version:",
        "command: pipeline.py --topic 'two words'",
        "topic: two words",
        f"working directory: {os.getcwd()}",
        "started:",
        "ended: success",
        "duration:",
        "output folder: not determined",
    ):
        assert part in text, part


@pytest.mark.parametrize(
    "error, outcome, has_traceback",
    [
        (SystemExit(0), "success", False),
        (SystemExit(1), "failure", False),
        (KeyboardInterrupt(), "interrupted", False),
        (RuntimeError("boom"), "failure", True),
    ],
)
def test_how_the_command_ended_is_recorded(traced, error, outcome, has_traceback):
    # Every way out is recorded and the error still reaches the caller.
    with pytest.raises(type(error)):
        with trace.session():
            raise error
    text = _read(traced)
    assert f"ended: {outcome}" in text
    assert ("Traceback" in text) is has_traceback


def test_interrupt_during_a_model_call_keeps_the_request(traced, monkeypatch):
    # Stopping a slow run is exactly when the last request matters.
    def behaviour(kwargs):
        raise KeyboardInterrupt

    _fake_claude(monkeypatch, behaviour)
    with pytest.raises(KeyboardInterrupt):
        with trace.session():
            _ask(text="last request")
    text = _read(traced)
    assert "last request" in text
    assert "#1 ERROR" in text
    assert "ended: interrupted" in text


def test_name_carries_the_start_time_and_nothing_is_overwritten(traced, monkeypatch):
    # Two commands in the same second must leave two files.
    monkeypatch.setattr(trace, "_now", lambda: datetime(2026, 11, 30, 9, 8, 7))
    for _ in range(3):
        with trace.session():
            pass
    assert [p.name for p in _files(traced)] == [
        "trace_20261130_090807.log",
        "trace_20261130_090807_2.log",
        "trace_20261130_090807_3.log",
    ]


def test_file_moves_to_the_output_folder_with_everything(traced, tmp_path):
    # One file holds the early steps and the run, and no copy stays behind.
    target = tmp_path / "bundle"
    with trace.session():
        logging.getLogger("core.fake").debug("before the folder")
        trace.set_output_folder(target)
        logging.getLogger("core.fake").debug("after the folder")
    assert _files(traced) == []
    text = _read(target)
    assert "before the folder" in text and "after the folder" in text
    assert f"output folder: {target}" in text


def test_run_folder_applies_only_when_no_folder_is_set(traced, tmp_path):
    # A multi-audience command keeps its topic folder when each run starts.
    with trace.session():
        trace.set_output_folder(tmp_path / "topic")
        trace.use_run_folder(tmp_path / "topic" / "audience")
    assert [p.parent for p in _files(tmp_path / "topic")] == [tmp_path / "topic"]


def test_unusable_trace_folder_warns_once_and_continues(
    traced, monkeypatch, tmp_path, caplog
):
    # A logging problem must never cost the operator a paid run.
    blocker = tmp_path / "blocker"
    blocker.write_text("not a folder")
    monkeypatch.setattr(trace, "fallback_dir", lambda: blocker / "logs")
    ran = []
    with caplog.at_level(logging.WARNING):
        with trace.session():
            logging.getLogger("core.fake").warning("still working")
            ran.append(True)
    assert ran
    assert sum("trace:" in r.getMessage() for r in caplog.records) == 1


def test_missing_home_folder_does_not_stop_the_command(traced, monkeypatch):
    # With no home folder to be found, the command still runs, just without a trace.
    def no_home():
        raise RuntimeError("could not determine home directory")

    monkeypatch.setattr(trace, "fallback_dir", no_home)
    ran = []
    with trace.session():
        ran.append(True)
    assert ran


def test_write_failure_warns_once_and_continues(traced, caplog):
    # A full disk part-way through gives one warning, not one per message.
    with caplog.at_level(logging.WARNING):
        with trace.session():
            trace._active._handle.close()
            for _ in range(3):
                logging.getLogger("core.fake").warning("still working")
    assert sum("trace:" in r.getMessage() for r in caplog.records) == 1


def test_failed_move_leaves_the_file_where_it_is(traced, tmp_path, caplog):
    # If the folder cannot be used, the record is kept and the operator is told.
    blocker = tmp_path / "blocker"
    blocker.write_text("not a folder")
    with caplog.at_level(logging.WARNING):
        with trace.session():
            trace.set_output_folder(blocker / "bundle")
            logging.getLogger("core.fake").debug("after the failed move")
    assert "after the failed move" in _read(traced)
    assert sum("trace:" in r.getMessage() for r in caplog.records) == 1


def test_disabled_session_creates_and_wraps_nothing(traced):
    # --no-trace means exactly the old behaviour.
    originals = [getattr(cls, name) for cls, name in METHODS]
    with trace.session(enabled=False):
        assert [getattr(cls, name) for cls, name in METHODS] == originals
        trace.set_output_folder(traced / "never")
    assert not traced.exists()


def test_unfinished_printed_line_is_not_lost(traced):
    # Text printed without a newline just before the end still belongs in the file.
    with trace.session():
        print("half a line", end="")
    text = _read(traced)
    assert "half a line" in text
    assert text.index("half a line") < text.index("ended: success")


def test_move_that_fails_part_way_leaves_no_empty_file(traced, tmp_path, caplog):
    # A failed move must not leave a second, empty trace to mislead the reader.
    target = tmp_path / "bundle"
    with caplog.at_level(logging.WARNING):
        with trace.session():
            with (
                patch.object(trace.os, "replace", side_effect=OSError("no")),
                patch.object(trace.shutil, "copyfile", side_effect=OSError("no")),
            ):
                trace.set_output_folder(target)
            logging.getLogger("core.fake").debug("after the failed move")
    assert _files(target) == []
    assert "after the failed move" in _read(traced)


def test_one_undumpable_value_does_not_hide_the_request(traced, monkeypatch):
    # If one object cannot be converted, the rest of the request is still shown.
    class Stubborn:
        def model_dump(self, **kwargs):
            raise ValueError("will not serialise")

        def __repr__(self):
            return "Stubborn()"

    _fake_claude(monkeypatch, lambda kwargs: _claude_reply("ok"))
    with trace.session():
        _ask(text="still visible", metadata=Stubborn())
    text = _read(traced)
    assert "still visible" in text
    assert "metadata: Stubborn()" in text


# -- run_pipeline and configuration (FR-014, FR-024) --


def _research_run(output_path: Path, article=lambda *a, **k: ("# report", "")):
    brief = StrategyBrief(target_audience="a", output_language="English", tone="dry")
    with patch(
        "core.runner.agent_linkedin_post.generate_linkedin_post", side_effect=article
    ):
        run_pipeline("topic", brief, str(output_path), research_only=True)


def test_rerun_without_warnings_removes_the_old_run_log(tmp_path):
    # A run.log must always belong to the run that is in the folder.
    bundle = tmp_path / "x"
    bundle.mkdir()
    (bundle / "run.log").write_text("WARNING: from last week")
    _research_run(tmp_path / "x.png")
    assert not (bundle / "run.log").exists()


def test_rerun_with_warnings_writes_only_new_ones(tmp_path):
    # The replacement run.log holds this run's warnings and nothing older.
    bundle = tmp_path / "x"
    bundle.mkdir()
    (bundle / "run.log").write_text("WARNING: from last week")

    def article(*args, **kwargs):
        logging.getLogger("core.fake").warning("from today")
        return "# report", ""

    _research_run(tmp_path / "x.png", article)
    assert (bundle / "run.log").read_text() == "WARNING: from today"


def test_run_pipeline_places_the_trace_and_names_the_providers(traced, tmp_path):
    # The record sits beside the run's other files and says which models were set.
    with trace.session():
        _research_run(tmp_path / "x.png")
    text = _read(tmp_path / "x")
    assert "providers from the command's roles" in text
    assert "grok-4.3" in text


def test_configuration_files_read_are_recorded(traced):
    # The record says which configuration the run actually used.
    with trace.session():
        load_providers_config(str(REPO / "providers.yaml"))
    assert str(REPO / "providers.yaml") in _read(traced)


# -- entry points (FR-009, FR-010, FR-012, FR-023) --

_MANUAL = [
    "pipeline.py",
    "--topic",
    "T",
    "--audience",
    "a",
    "--language",
    "English",
    "--tone",
    "dry",
    "--research-only",
]
_ENV = {"ANTHROPIC_API_KEY": "k-a", "GEMINI_API_KEY": "k-g", "XAI_API_KEY": "k-x"}


def _main(module, argv, *patches):
    with (
        patch.dict(os.environ, _ENV),
        patch.object(module, "load_dotenv", return_value=False),
        patch.object(sys, "argv", argv),
    ):
        for extra in patches:
            extra.start()
        try:
            module.main()
        finally:
            for extra in patches:
                extra.stop()


def _article_patch():
    return patch(
        "core.runner.agent_linkedin_post.generate_linkedin_post",
        return_value=("# report", ""),
    )


@pytest.mark.parametrize(
    "module, argv",
    [(pipeline, _MANUAL), (cli, ["gata", "T", "--research-only"])],
)
def test_single_run_commands_put_the_trace_in_the_run_folder(
    traced, tmp_path, monkeypatch, module, argv
):
    # pipeline.py and a one-run gata command leave the trace with the run's files.
    monkeypatch.chdir(tmp_path)
    _main(module, argv, _article_patch())
    (found,) = _files(tmp_path / "output")
    assert (found.parent / "research_report.md").exists()
    assert _files(traced) == []
    assert "ended: success" in found.read_text()


def _fake_run_pipeline(topic, brief, output_path, **kwargs):
    trace.use_run_folder(Path(output_path).parent / Path(output_path).stem)
    if "bad" in output_path:
        raise RuntimeError("this audience failed")
    return RunTelemetry()


def test_gata_with_two_audiences_uses_the_topic_folder(traced, tmp_path, monkeypatch):
    # One command, one file, even when one of the audiences fails.
    monkeypatch.chdir(tmp_path)
    audiences = [
        AudienceProfile(name=n, audience=n, language="English", tone="dry")
        for n in ("good", "bad")
    ]
    with pytest.raises(SystemExit):
        _main(
            cli,
            ["gata", "T", "--infer-audiences"],
            patch.object(cli, "infer_audiences", return_value=audiences),
            patch.object(cli, "_ensure_uk", side_effect=lambda a: a),
            patch.object(cli, "run_pipeline", side_effect=_fake_run_pipeline),
        )
    (found,) = _files(tmp_path)
    assert found.parent.name == "t"
    assert "ended: failure" in found.read_text()


def _merge_patches():
    result = EditionMergeResult(
        article_text="# merged", engagement_image_path=None, notification_text=None
    )
    return (
        patch.object(roles, "find_providers_config", return_value=None),
        patch.object(newsletter_merge, "merge_edition", return_value=result),
    )


def test_newsletter_merge_uses_the_edition_folder(traced, tmp_path):
    # The merge had no log at all; its record now sits in the edition folder.
    edition = tmp_path / "edition"
    edition.mkdir()
    _main(newsletter_merge, ["newsletter_merge.py", str(edition)], *_merge_patches())
    text = _read(edition)
    assert "Merged edition draft written to" in text
    assert "config: read" in text
    assert _files(traced) == []


def test_newsletter_merge_with_a_missing_folder_uses_the_fallback(traced, tmp_path):
    # Without an edition folder the record goes to the fallback folder.
    edition = tmp_path / "missing"
    with pytest.raises(SystemExit):
        _main(
            newsletter_merge,
            ["newsletter_merge.py", str(edition)],
            *_merge_patches()[:1],
        )
    assert not edition.exists()
    text = _read(traced)
    assert "edition folder not found" in text
    assert "ended: failure" in text


@pytest.mark.parametrize(
    "module, argv, message",
    [
        (
            pipeline,
            ["pipeline.py", "--community", " "],
            "--community must not be empty",
        ),
        (cli, ["gata", " "], "topic must not be empty"),
    ],
)
def test_rejected_command_is_traced_to_the_fallback_folder(
    traced, module, argv, message
):
    # A command that stops before it has a folder still leaves a record.
    with pytest.raises(SystemExit):
        _main(module, argv)
    text = _read(traced)
    assert message in text
    assert "ended: failure" in text


@pytest.mark.parametrize(
    "module, program",
    [(pipeline, "pipeline.py"), (cli, "gata"), (newsletter_merge, "merge.py")],
)
def test_help_writes_no_trace(traced, module, program):
    # Reading the options is not a run.
    with pytest.raises(SystemExit):
        _main(module, [program, "--help"])
    assert not traced.exists()


def test_no_trace_option_creates_nothing_on_any_command(traced, tmp_path, monkeypatch):
    # The switch-off option works on all three entry points.
    monkeypatch.chdir(tmp_path)
    (tmp_path / "edition").mkdir()
    _main(pipeline, [*_MANUAL, "--no-trace"], _article_patch())
    _main(cli, ["gata", "T", "--research-only", "--no-trace"], _article_patch())
    _main(
        newsletter_merge,
        ["newsletter_merge.py", "edition", "--no-trace"],
        *_merge_patches(),
    )
    assert _files(tmp_path) == []


_TERMINAL_SCRIPT = """
import logging, sys
from core import trace
with trace.session(enabled=sys.argv[1] == "on"):
    log = logging.getLogger("core.sample")
    log.error("early error before logging is configured")
    logging.basicConfig(
        level=getattr(logging, sys.argv[2]), format="%(name)s %(message)s"
    )
    log.debug("debug line")
    log.info("info line")
    log.warning("warning line")
    logging.getLogger("somelib").info("library info")
    print("progress line")
"""


def _run_python(args, home: Path):
    env = {**os.environ, "HOME": str(home), "PYTHONPATH": str(REPO)}
    return subprocess.run(
        [sys.executable, *args],
        cwd=home,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


@pytest.mark.parametrize("level", ["WARNING", "INFO"])
def test_real_terminal_output_is_identical_with_and_without_trace(tmp_path, level):
    # Checked in a clean process, because pytest adds its own log handlers.
    on = _run_python(["-c", _TERMINAL_SCRIPT, "on", level], tmp_path)
    off = _run_python(["-c", _TERMINAL_SCRIPT, "off", level], tmp_path)
    assert on.returncode == 0, on.stderr
    assert (on.stdout, on.stderr) == (off.stdout, off.stderr)
    assert "debug line" not in on.stderr
    assert "debug line" in _read(tmp_path / ".gata" / "logs")


def test_real_command_rejection_looks_the_same_with_and_without_trace(tmp_path):
    # End to end through pipeline.py, using only a rejected option (no API calls).
    script = str(REPO / "pipeline.py")
    on = _run_python([script, "--community", " "], tmp_path)
    off = _run_python([script, "--community", " ", "--no-trace"], tmp_path)
    assert on.returncode == off.returncode == 1
    assert (on.stdout, on.stderr) == (off.stdout, off.stderr)
    assert len(_files(tmp_path / ".gata" / "logs")) == 1
