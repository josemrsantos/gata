"""Each command checks the models once, before its first model call (Spec 059)."""

import os
import sys
from unittest.mock import MagicMock, patch

import pytest

import core.cli as cli
import newsletter_merge
import pipeline
from core import model_selection, roles
from core.model_selection import SelectionError
from core.runner import run_pipeline
from core.types import (
    AudienceProfile,
    EditionMergeResult,
    Headline,
    ModelSpec,
    ProvidersConfig,
    RunTelemetry,
    StrategyBrief,
)

_ENV = {"ANTHROPIC_API_KEY": "a", "GEMINI_API_KEY": "g", "XAI_API_KEY": "x"}
_COMMUNITIES = """\
communities:
  - name: known
    target_audience: people
    output_language: English
    tone: dry
    topics: [AI]
"""
_CONFIG = ProvidersConfig(
    panelists=[[ModelSpec("grok", "p")]], aggregator=[ModelSpec("grok", "a")]
)
_MANUAL = ["--topic", "T", "--audience", "a", "--language", "English", "--tone", "dry"]
_IMAGES = {"image", "image_check"}
_PANEL = {"panelists", "aggregator"}


@pytest.fixture(autouse=True)
def _folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "communities.yaml").write_text(_COMMUNITIES)


class Events:
    """Records what a command did, in order."""

    def __init__(self, config=_CONFIG, error=None):
        self.log: list[str] = []
        self.prepare = MagicMock(side_effect=self._prepare)
        self.config, self.error = config, error

    def _prepare(self, path=None, needed=()):
        self.log.append("check")
        if self.error:
            raise self.error
        return self.config

    def mock(self, name, result=None):
        def record(*args, **kwargs):
            self.log.append(name)
            return result

        return MagicMock(side_effect=record)


def _run(module, argv, events, **replacements):
    patches = [
        patch.object(model_selection, "prepare", events.prepare),
        *(patch.object(module, name, value) for name, value in replacements.items()),
        patch.object(module, "load_dotenv", return_value=False),
        patch.object(sys, "argv", argv),
        patch.dict(os.environ, _ENV),
    ]
    for item in patches:
        item.start()
    try:
        module.main()
    finally:
        for item in reversed(patches):
            item.stop()


def _pipeline(argv, events):
    headline = Headline("H", "", "seed", "", 0.0)
    brief = StrategyBrief("people", "English", "dry")
    scout = MagicMock()
    scout.get_topics = events.mock("topics", ([headline], "seed"))
    scout.get_topics_for_description = events.mock(
        "topics", ([headline], brief, "seed")
    )
    scout.infer_brief_from_description = events.mock("topics", brief)
    run = events.mock("run", RunTelemetry())
    _run(pipeline, ["pipeline.py", *argv], events, trend_scout=scout, run_pipeline=run)
    return run


@pytest.mark.parametrize(
    "argv, needed",
    [
        (_MANUAL, _PANEL | _IMAGES | {"audience"}),
        ([*_MANUAL, "--direct"], _PANEL | _IMAGES),
        ([*_MANUAL, "--research-only"], _PANEL),
        ([*_MANUAL, "--image-prompt-only"], _PANEL | {"audience"}),
        (["--community", "known"], _PANEL | _IMAGES | {"audience", "topics"}),
        (
            ["--community", "known", "--topic", "T"],
            _PANEL | _IMAGES | {"audience"},
        ),
        (
            ["--community", "some people", "--topic", "T"],
            _PANEL | _IMAGES | {"audience", "topics"},
        ),
        ([], _PANEL | _IMAGES | {"audience", "topics"}),
    ],
)
def test_pipeline_checks_once_for_the_roles_it_needs_before_anything(argv, needed):
    # FR-001: one check, before topic discovery and the run, naming the needed roles.
    events = Events()
    run = _pipeline(argv, events)
    assert events.log[0] == "check" and events.log.count("check") == 1
    assert set(events.prepare.call_args.args[1]) == needed
    assert run.call_args.kwargs["providers_config"] is _CONFIG


def test_pipeline_passes_the_named_file_to_the_check():
    # --providers names the file that is checked and rewritten.
    events = Events()
    _pipeline([*_MANUAL, "--providers", "mine.yaml"], events)
    assert events.prepare.call_args.args[0] == "mine.yaml"


@pytest.mark.parametrize(
    "error",
    [SelectionError("providers config not found: x"), ValueError("x is not YAML")],
)
def test_pipeline_stops_before_any_call_when_the_check_fails(error, caplog):
    # A bad file or an unusable role must end the command with the reason.
    events = Events(error=error)
    with pytest.raises(SystemExit) as exit_info:
        _pipeline(["--community", "known"], events)
    assert exit_info.value.code == 1
    assert events.log == ["check"]
    assert str(error) in caplog.text


def test_pipeline_argument_errors_come_before_the_check():
    # A wrong command line must not cost a check.
    events = Events()
    with pytest.raises(SystemExit):
        _pipeline(["--topic", "T"], events)
    assert events.log == []


def _gata(argv, events):
    audience = AudienceProfile("x", "people", "English", "dry")
    run = events.mock("run", RunTelemetry())
    _run(
        cli,
        ["gata", "T", *argv],
        events,
        infer_audiences=events.mock("infer", [audience]),
        run_pipeline=run,
    )
    return run


@pytest.mark.parametrize(
    "argv, needed",
    [
        ([], _PANEL | _IMAGES | {"audience"}),
        (["--direct"], _PANEL | _IMAGES),
        (["--direct", "--infer-audiences"], _PANEL | _IMAGES | {"audience"}),
        (["--research-only"], _PANEL),
        (["--image-prompt-only"], _PANEL | {"audience"}),
    ],
)
def test_gata_checks_once_for_the_roles_it_needs(argv, needed):
    # gata now reads providers.yaml, checked once however many audiences run.
    events = Events()
    run = _gata(argv, events)
    assert events.log[0] == "check" and events.log.count("check") == 1
    assert set(events.prepare.call_args.args[1]) == needed
    for call in run.call_args_list:
        assert call.kwargs["providers_config"] is _CONFIG


def test_gata_with_several_audiences_checks_once():
    # FR-001: once per command, not once per audience.
    events = Events()
    run = _gata(["--infer-audiences"], events)
    assert run.call_count == 2 and events.log.count("check") == 1


def test_gata_stops_when_the_check_fails(caplog):
    # No cartoon is attempted without usable models.
    events = Events(error=SelectionError("no usable model for image"))
    with pytest.raises(SystemExit):
        _gata([], events)
    assert events.log == ["check"]
    assert "no usable model for image" in caplog.text


def _merge(argv, events, tmp_path):
    result = EditionMergeResult(
        article_text="# m", notification_text=None, engagement_image_path=None
    )
    merge = events.mock("merge", result)
    _run(
        newsletter_merge,
        ["newsletter_merge.py", str(tmp_path), *argv],
        events,
        merge_edition=merge,
    )
    return merge


@pytest.mark.parametrize(
    "argv, needed",
    [
        ([], {"newsletter", "panelists", "aggregator", "image"}),
        (["--no-image"], {"newsletter"}),
    ],
)
def test_newsletter_merge_checks_once_before_merging(argv, needed, tmp_path):
    # The merge follows the same check, for the roles it uses.
    events = Events()
    merge = _merge(argv, events, tmp_path)
    assert events.log == ["check", "merge"]
    assert set(events.prepare.call_args.args[1]) == needed
    assert merge.call_args.kwargs["providers_config"] is _CONFIG


def test_newsletter_merge_stops_when_the_check_fails(tmp_path, caplog):
    # A role with no usable model ends the merge before any paid call.
    events = Events(error=SelectionError("no usable model for newsletter"))
    with pytest.raises(SystemExit):
        _merge([], events, tmp_path)
    assert events.log == ["check"]
    assert "no usable model for newsletter" in caplog.text


def test_selection_warnings_reach_every_run_log(tmp_path):
    # FR-024: the run's own log says which models were replaced.
    roles.activate(roles.shipped(), ["model replaced in aggregator: a -> b"])
    brief = StrategyBrief("people", "English", "dry")
    with patch(
        "core.runner.agent_linkedin_post.generate_linkedin_post",
        return_value=("report", ""),
    ):
        for name in ("one", "two"):
            run_pipeline("T", brief, str(tmp_path / f"{name}.png"), research_only=True)
            log = (tmp_path / name / "run.log").read_text()
            assert "WARNING: model replaced in aggregator: a -> b" in log


def test_conftest_keeps_command_tests_offline():
    # Guard: no test may read a provider or rewrite a file unless it asks to.
    assert model_selection.ALLOWED is False
