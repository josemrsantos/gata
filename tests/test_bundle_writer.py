from unittest.mock import MagicMock, patch

from core import roles
from core.types import (
    AgentTelemetry,
    ConversationLog,
    ConversationTurn,
    ModelSpec,
    ProvidersConfig,
    RunTelemetry,
    TokenUsage,
)


def _make_log(loop_name: str, n_iterations: int = 2) -> ConversationLog:
    log = ConversationLog(loop_name=loop_name)
    for i in range(1, n_iterations + 1):
        verdict = "APPROVED" if i == n_iterations else "NEEDS REVISION"
        log.turns.append(
            ConversationTurn(
                iteration=i, role="Proposer", text=f"Proposal {i}", verdict=""
            )
        )
        log.turns.append(
            ConversationTurn(
                iteration=i, role="Reviewer", text=f"Review {i}", verdict=verdict
            )
        )
    return log


# -- format_log: section headers (T010) --


def test_format_log_contains_iteration_header():
    # Each iteration must have a clearly labelled header so the operator can jump to
    # any iteration without reading the entire log.
    from core.bundle_writer import format_log

    log = _make_log("Cultural Strategist", n_iterations=2)
    text = format_log(log)
    assert "=== Iteration 1 ===" in text
    assert "=== Iteration 2 ===" in text


def test_format_log_contains_proposer_role_name():
    # The proposer's persona name must appear before their text so the reader knows
    # which side is speaking in each iteration.
    from core.bundle_writer import format_log

    log = _make_log("Cultural Strategist", n_iterations=1)
    text = format_log(log)
    assert "Proposer" in text


def test_format_log_approved_verdict_label():
    # An APPROVED reviewer turn must be labelled "Verdict: APPROVED" so the operator
    # can grep for approvals without parsing the full text.
    from core.bundle_writer import format_log

    log = _make_log("Cultural Strategist", n_iterations=1)
    text = format_log(log)
    assert "Verdict: APPROVED" in text


def test_format_log_needs_revision_verdict_label():
    # A NEEDS REVISION reviewer turn must be labelled accordingly so the operator can
    # distinguish rejections from approvals at a glance.
    from core.bundle_writer import format_log

    log = _make_log("Cultural Strategist", n_iterations=2)
    text = format_log(log)
    assert "Verdict: NEEDS REVISION" in text


def test_format_log_final_say_verdict_label():
    # A FINAL_SAY reviewer turn must be labelled "FINAL SAY" so the operator knows
    # the Final Say Protocol was triggered rather than consensus being reached.
    from core.bundle_writer import format_log

    log = ConversationLog(loop_name="Satirist/Critic")
    log.turns.append(
        ConversationTurn(
            iteration=5, role="Satirist", text="Final proposal", verdict=""
        )
    )
    log.turns.append(
        ConversationTurn(
            iteration=5, role="Critic", text="Last feedback", verdict="FINAL_SAY"
        )
    )
    text = format_log(log)
    assert "FINAL SAY" in text


def test_format_log_iterations_separated_by_dashes():
    # Iterations must be separated by "---" on its own line so the reader can visually
    # scan between iterations without relying on indentation alone.
    from core.bundle_writer import format_log

    log = _make_log("Satirist/Critic", n_iterations=2)
    text = format_log(log)
    assert "---" in text


def test_format_log_proposer_text_in_output():
    # The full proposer text must appear in the formatted log — truncation would make
    # the log useless for auditing what was actually proposed.
    from core.bundle_writer import format_log

    log = _make_log("Cultural Strategist", n_iterations=1)
    text = format_log(log)
    assert "Proposal 1" in text


def test_format_log_reviewer_text_in_output():
    # The full reviewer text must appear in the formatted log — truncation would make
    # it impossible to see what feedback caused a revision.
    from core.bundle_writer import format_log

    log = _make_log("Cultural Strategist", n_iterations=1)
    text = format_log(log)
    assert "Review 1" in text


# -- write_bundle: log file creation (T011) --


def test_write_bundle_creates_bundle_dir(tmp_path):
    # write_bundle must create the bundle folder derived from the output_path stem —
    # its absence would prevent any files from being written.
    from core.bundle_writer import write_bundle

    output_path = str(tmp_path / "cartoon.png")
    write_bundle(
        output_path,
        _make_log("Cultural Strategist"),
        _make_log("Satirist/Critic"),
        None,
        None,
    )
    assert (tmp_path / "cartoon").is_dir()


def test_write_bundle_creates_agent0_log(tmp_path):
    # agent0_log.txt must be created so the operator can read the Agent 0 negotiation
    # history; its absence means cultural enrichment cannot be audited.
    from core.bundle_writer import write_bundle

    output_path = str(tmp_path / "cartoon.png")
    write_bundle(
        output_path,
        _make_log("Cultural Strategist"),
        _make_log("Satirist/Critic"),
        None,
        None,
    )
    assert (tmp_path / "cartoon" / "agent0_log.txt").exists()


def test_write_bundle_creates_bc_log(tmp_path):
    # bc_log.txt must be created so the operator can read the B/C creative loop history;
    # its absence means the satirical negotiation cannot be audited.
    from core.bundle_writer import write_bundle

    output_path = str(tmp_path / "cartoon.png")
    write_bundle(
        output_path,
        _make_log("Cultural Strategist"),
        _make_log("Satirist/Critic"),
        None,
        None,
    )
    assert (tmp_path / "cartoon" / "bc_log.txt").exists()


def test_write_bundle_agent0_log_content(tmp_path):
    # agent0_log.txt must contain the formatted log text — an empty or wrong file
    # defeats the purpose of the audit trail.
    from core.bundle_writer import write_bundle

    output_path = str(tmp_path / "cartoon.png")
    write_bundle(
        output_path,
        _make_log("Cultural Strategist"),
        _make_log("Satirist/Critic"),
        None,
        None,
    )
    content = (tmp_path / "cartoon" / "agent0_log.txt").read_text()
    assert "=== Iteration 1 ===" in content
    assert "Proposal 1" in content


def test_write_bundle_bc_log_content(tmp_path):
    # bc_log.txt must contain the formatted B/C loop text — callers must be able to
    # read the satirist and critic exchange without any extra processing.
    from core.bundle_writer import write_bundle

    output_path = str(tmp_path / "cartoon.png")
    write_bundle(
        output_path,
        _make_log("Cultural Strategist"),
        _make_log("Satirist/Critic"),
        None,
        None,
    )
    content = (tmp_path / "cartoon" / "bc_log.txt").read_text()
    assert "=== Iteration 1 ===" in content


def test_write_bundle_skips_none_agent0_log(tmp_path):
    # When agent0_log is None (Agent 0 failed before completing), write_bundle must not
    # create agent0_log.txt — partial logs must not appear as if they are complete.
    from core.bundle_writer import write_bundle

    output_path = str(tmp_path / "cartoon.png")
    write_bundle(output_path, None, _make_log("Satirist/Critic"), None, None)
    assert not (tmp_path / "cartoon" / "agent0_log.txt").exists()


def test_write_bundle_skips_none_bc_log(tmp_path):
    # When bc_log is None (B/C loop never ran), write_bundle must not create bc_log.txt
    # so there is no ambiguity about whether the log is complete or missing.
    from core.bundle_writer import write_bundle

    output_path = str(tmp_path / "cartoon.png")
    write_bundle(output_path, _make_log("Cultural Strategist"), None, None, None)
    assert not (tmp_path / "cartoon" / "bc_log.txt").exists()


def test_write_bundle_overwrites_existing_files(tmp_path):
    # Re-running write_bundle over an existing bundle must overwrite files without
    # raising FileExistsError, satisfying FR-013.
    from core.bundle_writer import write_bundle

    output_path = str(tmp_path / "cartoon.png")
    bundle_dir = tmp_path / "cartoon"
    bundle_dir.mkdir()
    (bundle_dir / "agent0_log.txt").write_text("old content")
    write_bundle(
        output_path,
        _make_log("Cultural Strategist"),
        _make_log("Satirist/Critic"),
        None,
        None,
    )
    content = (bundle_dir / "agent0_log.txt").read_text()
    assert content != "old content"


def test_write_bundle_returns_bundle_path(tmp_path):
    # write_bundle must return the absolute path to the bundle folder so callers
    # can log or display it without recomputing the path.
    from core.bundle_writer import write_bundle

    output_path = str(tmp_path / "cartoon.png")
    result = write_bundle(
        output_path,
        _make_log("Cultural Strategist"),
        _make_log("Satirist/Critic"),
        None,
        None,
    )
    assert result == str(tmp_path / "cartoon")


# -- write_bundle: agent_explainer error handling (T019) --


def test_write_bundle_survives_explainer_failure(tmp_path):
    # When agent_explainer.generate_html() raises, write_bundle must catch the error
    # and return normally so the cartoon image and logs are preserved (FR-011).
    from core.bundle_writer import write_bundle
    from core.types import EnrichedBrief

    brief = EnrichedBrief(
        target_audience="test",
        output_language="English",
        tone="dry",
        cultural_angle="angle",
        culturally_loaded_references=["ref"],
    )
    output_path = str(tmp_path / "cartoon.png")
    with patch(
        "core.bundle_writer.agent_explainer.generate_html",
        side_effect=RuntimeError("explainer failed"),
    ):
        # must not raise
        write_bundle(
            output_path,
            _make_log("Cultural Strategist"),
            _make_log("Satirist/Critic"),
            brief,
            "prompt",
            include_html=True,
        )


def test_write_bundle_logs_are_present_after_explainer_failure(tmp_path):
    # Even when agent_explainer fails, agent0_log.txt and bc_log.txt must still be
    # written — the logs are the primary audit trail and must survive HTML failures.
    from core.bundle_writer import write_bundle
    from core.types import EnrichedBrief

    brief = EnrichedBrief(
        target_audience="test",
        output_language="English",
        tone="dry",
        cultural_angle="angle",
        culturally_loaded_references=["ref"],
    )
    output_path = str(tmp_path / "cartoon.png")
    with patch(
        "core.bundle_writer.agent_explainer.generate_html",
        side_effect=RuntimeError("explainer failed"),
    ):
        write_bundle(
            output_path,
            _make_log("Cultural Strategist"),
            _make_log("Satirist/Critic"),
            brief,
            "prompt",
            include_html=True,
        )
    assert (tmp_path / "cartoon" / "agent0_log.txt").exists()
    assert (tmp_path / "cartoon" / "bc_log.txt").exists()


# -- write_bundle: prompt card (T022) --


def test_write_bundle_creates_prompt_card(tmp_path):
    # prompt_card.txt must exist after a successful run so the operator can reuse
    # the image prompt without re-running the full pipeline.
    from core.bundle_writer import write_bundle

    output_path = str(tmp_path / "cartoon.png")
    with patch(
        "core.bundle_writer.agent_explainer.generate_html",
        return_value=("", ""),
    ):
        write_bundle(
            output_path,
            _make_log("Cultural Strategist"),
            _make_log("Satirist/Critic"),
            None,
            "the exact image prompt",
        )
    assert (tmp_path / "cartoon" / "prompt_card.txt").exists()


def test_write_bundle_prompt_card_verbatim_content(tmp_path):
    # prompt_card.txt must contain exactly the image_prompt string — nothing more,
    # nothing less — so it can be pasted directly into an image generation tool.
    from core.bundle_writer import write_bundle

    output_path = str(tmp_path / "cartoon.png")
    image_prompt = "A cat sits at the UN table, wielding a gavel made of fish."
    with patch(
        "core.bundle_writer.agent_explainer.generate_html",
        return_value=("", ""),
    ):
        write_bundle(
            output_path,
            _make_log("Cultural Strategist"),
            _make_log("Satirist/Critic"),
            None,
            image_prompt,
        )
    content = (tmp_path / "cartoon" / "prompt_card.txt").read_text()
    assert content == image_prompt


def test_write_bundle_skips_prompt_card_when_none(tmp_path):
    # When image_prompt is None, prompt_card.txt must not be created — omission is
    # better than an empty or placeholder file.
    from core.bundle_writer import write_bundle

    output_path = str(tmp_path / "cartoon.png")
    write_bundle(
        output_path,
        _make_log("Cultural Strategist"),
        _make_log("Satirist/Critic"),
        None,
        None,
    )
    assert not (tmp_path / "cartoon" / "prompt_card.txt").exists()


# -- format_summary: human-readable telemetry rollup --


def _make_telemetry() -> RunTelemetry:
    agent0 = AgentTelemetry(
        agent_name="Cultural Strategist",
        duration_seconds=18.3,
        iterations=2,
        calls=[
            TokenUsage(
                model="claude-sonnet-4-6",
                input_tokens=900,
                output_tokens=350,
                cost_usd=0.008,
            )
        ],
    )
    image_gen = AgentTelemetry(
        agent_name="Image Generator", duration_seconds=5.0, iterations=1
    )
    return RunTelemetry(agents=[agent0, image_gen])


def test_format_summary_lists_each_agent_by_name():
    # Every agent that ran must appear by name so the operator can see where the
    # time and cost went without opening telemetry.json.
    from core.bundle_writer import format_summary

    text = format_summary(_make_telemetry())
    assert "Cultural Strategist" in text
    assert "Image Generator" in text


def test_format_summary_includes_per_agent_duration_and_iterations():
    # The per-agent line must show duration and iteration count, the two numbers an
    # operator needs to spot a slow or looping agent.
    from core.bundle_writer import format_summary

    text = format_summary(_make_telemetry())
    assert "18.3s" in text
    assert "2 iteration(s)" in text


def test_format_summary_includes_per_agent_cost():
    # The per-agent line must show its cost so the operator can see which agent is
    # driving the bill, not just the total.
    from core.bundle_writer import format_summary

    text = format_summary(_make_telemetry())
    assert "$0.0080" in text


def test_format_summary_includes_total_line():
    # A TOTAL line summing duration and cost across all agents is the headline number
    # for an announcement post — it must be present and correct.
    from core.bundle_writer import format_summary

    text = format_summary(_make_telemetry())
    assert "TOTAL: 23.3s" in text
    assert "$0.0080" in text


# -- write_bundle: summary.txt --


def test_write_bundle_creates_summary_txt_when_telemetry_given(tmp_path):
    # summary.txt must be written alongside telemetry.json so the human-readable
    # rollup is available without parsing JSON.
    from core.bundle_writer import write_bundle

    output_path = str(tmp_path / "cartoon.png")
    write_bundle(
        output_path,
        _make_log("Cultural Strategist"),
        _make_log("Satirist/Critic"),
        None,
        None,
        telemetry=_make_telemetry(),
    )
    assert (tmp_path / "cartoon" / "summary.txt").exists()


def test_write_bundle_skips_summary_txt_when_telemetry_none(tmp_path):
    # When no telemetry was collected, summary.txt must not be created — an empty or
    # placeholder file would be misleading.
    from core.bundle_writer import write_bundle

    output_path = str(tmp_path / "cartoon.png")
    write_bundle(
        output_path,
        _make_log("Cultural Strategist"),
        _make_log("Satirist/Critic"),
        None,
        None,
    )
    assert not (tmp_path / "cartoon" / "summary.txt").exists()


def _make_brief():
    from core.types import EnrichedBrief

    return EnrichedBrief(
        target_audience="test",
        output_language="English",
        tone="dry",
        cultural_angle="angle",
        culturally_loaded_references=["ref"],
    )


def test_write_bundle_skips_html_by_default(tmp_path):
    # HTML generation costs an extra Claude + Gemini round trip on every run; it must
    # stay off unless the caller explicitly opts in via include_html.
    from core.bundle_writer import write_bundle

    output_path = str(tmp_path / "cartoon.png")
    with patch(
        "core.bundle_writer.agent_explainer.generate_html",
        return_value=("in-lang", "english"),
    ) as mock_generate:
        write_bundle(
            output_path,
            _make_log("Cultural Strategist"),
            _make_log("Satirist/Critic"),
            _make_brief(),
            "prompt",
        )
    mock_generate.assert_not_called()
    assert not (tmp_path / "cartoon" / "explanation.html").exists()
    assert not (tmp_path / "cartoon" / "deep_dive_en.html").exists()


def test_write_bundle_generates_html_when_requested(tmp_path):
    # Passing include_html=True must restore the original behavior so operators who
    # want the explanation pages can still get them on demand.
    from core.bundle_writer import write_bundle

    output_path = str(tmp_path / "cartoon.png")
    with patch(
        "core.bundle_writer.agent_explainer.generate_html",
        return_value=("in-lang", "english"),
    ) as mock_generate:
        write_bundle(
            output_path,
            _make_log("Cultural Strategist"),
            _make_log("Satirist/Critic"),
            _make_brief(),
            "prompt",
            include_html=True,
        )
    mock_generate.assert_called_once()
    assert (tmp_path / "cartoon" / "explanation.html").read_text() == "in-lang"
    assert (tmp_path / "cartoon" / "deep_dive_en.html").read_text() == "english"


def test_write_bundle_generate_html_uses_panelist_and_aggregator_kwargs(tmp_path):
    # write_bundle() must call agent_explainer.generate_html with panelist_providers
    # and aggregator_providers kwargs (not writer_providers/editor_providers) so the
    # Stage 029 Grok-primary provider configuration flows through correctly.
    from core.bundle_writer import write_bundle
    from core.types import EnrichedBrief

    brief = EnrichedBrief(
        target_audience="test",
        output_language="English",
        tone="dry",
        cultural_angle="angle",
        culturally_loaded_references=["ref"],
    )
    output_path = str(tmp_path / "cartoon.png")
    with patch(
        "core.bundle_writer.agent_explainer.generate_html",
        return_value=("in-lang", "english"),
    ) as mock_generate:
        write_bundle(
            output_path,
            _make_log("Cultural Strategist"),
            _make_log("Satirist/Critic"),
            brief,
            "prompt",
            include_html=True,
        )
    call_kwargs = mock_generate.call_args.kwargs
    assert "panelist_providers" in call_kwargs
    assert "aggregator_providers" in call_kwargs
    assert "writer_providers" not in call_kwargs
    assert "editor_providers" not in call_kwargs


def test_write_bundle_summary_txt_matches_format_summary(tmp_path):
    # summary.txt content must be exactly what format_summary produces — no separate,
    # potentially diverging formatting logic for the file vs. the log line.
    from core.bundle_writer import format_summary, write_bundle

    output_path = str(tmp_path / "cartoon.png")
    telemetry = _make_telemetry()
    write_bundle(
        output_path,
        _make_log("Cultural Strategist"),
        _make_log("Satirist/Critic"),
        None,
        None,
        telemetry=telemetry,
    )
    content = (tmp_path / "cartoon" / "summary.txt").read_text()
    assert content == format_summary(telemetry)


# -- format_total_line / write_bundle: run.log (Spec 050) --


def test_format_total_line_returns_only_total():
    # Spec 050 SC-001: the quiet-mode print must be exactly the TOTAL line,
    # with no per-agent/per-model breakdown mixed in.
    from core.bundle_writer import format_total_line

    text = format_total_line(_make_telemetry())
    assert text == "TOTAL: 23.3s — $0.0080"


def test_write_bundle_creates_run_log_when_lines_given(tmp_path):
    # Spec 050 FR-004: non-empty log_lines must be persisted as run.log,
    # one line per entry, alongside the bundle's other files.
    from core.bundle_writer import write_bundle

    output_path = str(tmp_path / "cartoon.png")
    write_bundle(
        output_path,
        None,
        None,
        None,
        None,
        log_lines=["WARNING: something happened", "ERROR: something worse"],
    )
    content = (tmp_path / "cartoon" / "run.log").read_text()
    assert content == "WARNING: something happened\nERROR: something worse"


def test_write_bundle_skips_run_log_when_lines_empty_or_none(tmp_path):
    # Spec 050 SC-004: a clean run (no WARNING+) must not create an empty
    # run.log — omission, same convention as every other optional file.
    from core.bundle_writer import write_bundle

    output_path = str(tmp_path / "cartoon.png")
    write_bundle(output_path, None, None, None, None, log_lines=[])
    assert not (tmp_path / "cartoon" / "run.log").exists()
    write_bundle(output_path, None, None, None, None, log_lines=None)
    assert not (tmp_path / "cartoon" / "run.log").exists()


# -- write_bundle: research_report (Spec 046) --


def test_write_bundle_creates_research_report_when_supplied(tmp_path):
    # Spec 046 FR-007: research_report must be written as research_report.md,
    # independent of the existing linkedin_post param.
    from core.bundle_writer import write_bundle

    output_path = str(tmp_path / "report.md")
    write_bundle(
        output_path,
        None,
        None,
        None,
        None,
        research_report="# A neutral report\n\nBody text.",
    )
    content = (tmp_path / "report" / "research_report.md").read_text()
    assert content == "# A neutral report\n\nBody text."


def test_write_bundle_skips_research_report_when_none(tmp_path):
    # Omitting research_report (default None) must not create the file at all —
    # no empty/placeholder artifact in bundles that don't use this mode.
    from core.bundle_writer import write_bundle

    output_path = str(tmp_path / "report.md")
    write_bundle(output_path, None, None, None, None)
    assert not (tmp_path / "report" / "research_report.md").exists()


def test_write_bundle_research_report_independent_of_linkedin_post(tmp_path):
    # research_report and linkedin_post must not interfere with each other —
    # each is written from its own parameter, regardless of the other's value.
    from core.bundle_writer import write_bundle

    output_path = str(tmp_path / "report.md")
    write_bundle(
        output_path,
        None,
        None,
        None,
        None,
        research_report="neutral content",
        linkedin_post=("branded content", "notification"),
    )
    bundle_dir = tmp_path / "report"
    assert (bundle_dir / "research_report.md").read_text() == "neutral content"
    assert (bundle_dir / "linkedin_post.md").read_text() == "branded content"


# -- format_summary: per-model breakdown (Spec 033) --


def _make_single_agent_telemetry(calls: list[TokenUsage]) -> RunTelemetry:
    agent = AgentTelemetry(
        agent_name="Cultural Strategist",
        duration_seconds=10.0,
        iterations=1,
        calls=calls,
    )
    return RunTelemetry(agents=[agent])


def test_format_summary_shows_model_name_as_indented_sub_line():
    # The model name must appear indented under its agent line so the operator can
    # identify which LLM drove the cost without opening telemetry.json.
    from core.bundle_writer import format_summary

    tel = _make_single_agent_telemetry(
        [
            TokenUsage(
                model="claude-sonnet-4-6",
                input_tokens=100,
                output_tokens=50,
                cost_usd=0.001,
            )
        ]
    )
    text = format_summary(tel)
    assert "  claude-sonnet-4-6:" in text


def test_format_summary_shows_token_counts_for_model():
    # Token counts (in/out) must appear on the model sub-line so the operator can
    # spot unexpectedly large prompts or responses at a glance.
    from core.bundle_writer import format_summary

    tel = _make_single_agent_telemetry(
        [
            TokenUsage(
                model="grok-3-mini", input_tokens=800, output_tokens=320, cost_usd=0.005
            )
        ]
    )
    text = format_summary(tel)
    assert "800" in text
    assert "320" in text


def test_format_summary_aggregates_repeated_model_calls():
    # When the same model is called more than once within one agent (e.g., retry),
    # tokens and cost must be summed into a single sub-line so the totals are clear.
    from core.bundle_writer import format_summary

    tel = _make_single_agent_telemetry(
        [
            TokenUsage(
                model="gemini-2.5-flash",
                input_tokens=400,
                output_tokens=100,
                cost_usd=0.002,
            ),
            TokenUsage(
                model="gemini-2.5-flash",
                input_tokens=600,
                output_tokens=200,
                cost_usd=0.003,
            ),
        ]
    )
    text = format_summary(tel)
    model_lines = [row for row in text.splitlines() if "gemini-2.5-flash" in row]
    assert len(model_lines) == 1, "repeated model must be collapsed to one sub-line"
    assert "1,000" in model_lines[0] or "1000" in model_lines[0]


def test_format_summary_two_models_both_appear_in_order():
    # When two different models are used in one agent, both must appear as sub-lines
    # in first-call order so the operator can trace the fallback sequence.
    from core.bundle_writer import format_summary

    tel = _make_single_agent_telemetry(
        [
            TokenUsage(
                model="claude-sonnet-4-6",
                input_tokens=500,
                output_tokens=200,
                cost_usd=0.004,
            ),
            TokenUsage(
                model="grok-3-mini", input_tokens=300, output_tokens=150, cost_usd=0.001
            ),
        ]
    )
    text = format_summary(tel)
    idx_claude = text.index("claude-sonnet-4-6")
    idx_grok = text.index("grok-3-mini")
    assert idx_claude < idx_grok, "models must appear in first-call order"


def test_format_summary_agent_with_no_calls_emits_no_model_lines():
    # An agent with an empty calls list (e.g. image generator writing bytes) must
    # not crash and must not emit any model sub-lines.
    from core.bundle_writer import format_summary

    agent = AgentTelemetry(
        agent_name="Image Generator", duration_seconds=5.0, iterations=1, calls=[]
    )
    tel = RunTelemetry(agents=[agent])
    text = format_summary(tel)
    non_agent_lines = [
        row
        for row in text.splitlines()
        if "Image Generator" not in row
        and row
        and not row.startswith("TOTAL")
        and not row.startswith("*")
    ]
    assert all(not row.startswith("  ") for row in non_agent_lines)


def test_format_summary_disclaimer_is_last_line():
    # The cost disclaimer must always be the last line of the summary so it is never
    # missed when the output is truncated from the top.
    from core.bundle_writer import format_summary

    text = format_summary(_make_telemetry())
    last_non_empty = [row for row in text.splitlines() if row.strip()][-1]
    assert last_non_empty.startswith("*")
    assert "estimate" in last_non_empty.lower()


def test_format_summary_multiple_agents_each_have_own_model_lines():
    # Each agent must have its own model sub-lines — model lines must not bleed
    # across agent boundaries, which would corrupt the breakdown.
    from core.bundle_writer import format_summary

    agent_a = AgentTelemetry(
        agent_name="Cultural Strategist",
        duration_seconds=10.0,
        iterations=1,
        calls=[
            TokenUsage(
                model="claude-sonnet-4-6",
                input_tokens=200,
                output_tokens=80,
                cost_usd=0.002,
            )
        ],
    )
    agent_b = AgentTelemetry(
        agent_name="Satirist",
        duration_seconds=8.0,
        iterations=1,
        calls=[
            TokenUsage(
                model="grok-3-mini", input_tokens=300, output_tokens=100, cost_usd=0.001
            )
        ],
    )
    tel = RunTelemetry(agents=[agent_a, agent_b])
    text = format_summary(tel)
    rows = text.splitlines()
    cs_idx = next(i for i, row in enumerate(rows) if "Cultural Strategist" in row)
    sat_idx = next(
        i for i, row in enumerate(rows) if "Satirist" in row and "Cultural" not in row
    )
    model_lines_between = [
        row for row in rows[cs_idx + 1 : sat_idx] if row.startswith("  ")
    ]
    assert len(model_lines_between) == 1
    assert "claude-sonnet-4-6" in model_lines_between[0]


# -- write_bundle: image_prompt.txt (Spec 056) --


def test_write_bundle_writes_image_prompt_file_when_given(tmp_path):
    # image_prompt.txt must hold exactly the text handed in, so the operator can
    # paste the saved request into Gemini unchanged.
    from core.bundle_writer import write_bundle

    write_bundle(
        str(tmp_path / "cartoon.png"),
        None,
        None,
        None,
        "concept text",
        image_prompt_file="header\n=====\nthe request",
    )
    saved = (tmp_path / "cartoon" / "image_prompt.txt").read_text()
    assert saved == "header\n=====\nthe request"


def test_write_bundle_skips_image_prompt_file_by_default(tmp_path):
    # A normal run must not create image_prompt.txt — the file exists only in
    # --image-prompt-only mode (constitution section 2).
    from core.bundle_writer import write_bundle

    write_bundle(str(tmp_path / "cartoon.png"), None, None, None, "concept text")
    assert not (tmp_path / "cartoon" / "image_prompt.txt").exists()


def test_write_bundle_prompt_card_unchanged_with_image_prompt_file(tmp_path):
    # prompt_card.txt must be written exactly as before even in prompt-only mode
    # (FR-015), so adding the new file never alters the existing one.
    from core.bundle_writer import write_bundle

    write_bundle(
        str(tmp_path / "cartoon.png"),
        None,
        None,
        None,
        "concept text",
        image_prompt_file="the request",
    )
    assert (tmp_path / "cartoon" / "prompt_card.txt").read_text() == "concept text"


def test_write_bundle_overwrites_existing_image_prompt_file(tmp_path):
    # A second run in the same folder must replace an older image_prompt.txt, like
    # every other bundle file, so a stale prompt is never left behind.
    from core.bundle_writer import write_bundle

    bundle = tmp_path / "cartoon"
    bundle.mkdir()
    (bundle / "image_prompt.txt").write_text("old")
    write_bundle(
        str(tmp_path / "cartoon.png"),
        None,
        None,
        None,
        None,
        image_prompt_file="new",
    )
    assert (bundle / "image_prompt.txt").read_text() == "new"


def test_explainer_without_providers_uses_the_active_roles(tmp_path):
    # Called without providers, the explainer must still follow providers.yaml.
    from core.bundle_writer import write_bundle

    spec = ModelSpec("claude", "claude-sonnet-5-5")
    roles.activate(ProvidersConfig(panelists=[[spec]], aggregator=[spec]))
    with patch(
        "core.bundle_writer.agent_explainer.generate_html", return_value=("a", "b")
    ) as generate:
        write_bundle(
            str(tmp_path / "c.png"),
            None,
            None,
            MagicMock(),
            "prompt",
            include_html=True,
        )
    kwargs = generate.call_args.kwargs
    assert [[p.model_id for p in s] for s in kwargs["panelist_providers"]] == [
        ["claude-sonnet-5-5"]
    ]
    assert [p.model_id for p in kwargs["aggregator_providers"]] == ["claude-sonnet-5-5"]


def test_summary_says_where_its_prices_come_from():
    # Prices are read on every run, so the report must not claim they are old ones.
    from core.bundle_writer import format_summary

    text = format_summary(RunTelemetry())
    assert "token prices recorded in models.yaml" in text
    assert "time of coding" not in text
