import logging
from pathlib import Path

from google.genai.errors import APIError as GeminiAPIError

from agents import (
    agent_cultural_strategist,
    agent_image_evaluator,
    agent_image_generator,
    agent_linkedin_post,
    agent_satirist,
)
from core import bundle_writer, trace
from core.image_generation import LINKEDIN_FEATURE_IMAGE_SIZE
from core.types import (
    CartoonLayout,
    ConversationLog,
    EnrichedBrief,
    Headline,
    HumorConfig,
    ModelSpec,
    ProvidersConfig,
    RunTelemetry,
    StrategyBrief,
)
from llm import ClaudeProvider, GeminiProvider, GrokProvider
from llm.base import LLMProvider
from llm.claude import PANELIST_CLAUDE_EFFORT

logger = logging.getLogger(__name__)


class _ListLogHandler(logging.Handler):
    """Captures formatted WARNING+ records in memory for this run's bundle.

    Installed on the root logger for the duration of a single run_pipeline()
    call (Spec 050) so every WARNING/ERROR — from this project's own code or
    any third-party SDK — is persisted to that run's bundle as run.log,
    regardless of terminal verbosity.
    """

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(self.format(record))


def _minimal_brief(topic: str, seed_brief: StrategyBrief) -> EnrichedBrief:
    """Build an EnrichedBrief straight from the topic/seed, no Cultural Strategist.

    Shared by --direct (skip_cultural_strategist) and --research-only — both
    need the Satirist/LinkedIn post generator to have audience/language/tone
    context without paying for cultural enrichment.
    """
    return EnrichedBrief(
        target_audience=seed_brief.target_audience,
        output_language=seed_brief.output_language,
        tone=seed_brief.tone,
        cultural_angle=topic,
        culturally_loaded_references=[],
    )


def _build_provider(spec: ModelSpec, panelist: bool = False) -> LLMProvider:
    """Instantiate the correct LLMProvider from a ModelSpec.

    Claude panelists request low effort (spec 054 amendment A); every other role
    keeps the model's default.
    """
    if spec.provider == "claude":
        return ClaudeProvider(
            spec.model,
            timeout=spec.timeout,
            effort=PANELIST_CLAUDE_EFFORT if panelist else None,
        )
    if spec.provider == "gemini":
        return GeminiProvider(spec.model, timeout=spec.timeout)
    if spec.provider == "grok":
        return GrokProvider(spec.model, timeout=spec.timeout)
    raise ValueError(f"unknown provider: {spec.provider!r}")


# Provider chains created once; each chain tries models in priority order on failure.
_CLAUDE_CHAIN = [
    ClaudeProvider("claude-sonnet-5-5"),
    ClaudeProvider("claude-opus-5-5"),
    ClaudeProvider("claude-haiku-4-5-20251001"),
]
_GEMINI_PRO_CHAIN = [
    GeminiProvider("gemini-3.8-flash"),
    GeminiProvider("gemini-3.5-flash-lite"),
]
_PARALLEL_PANELISTS = [
    ClaudeProvider("claude-sonnet-5-5", effort=PANELIST_CLAUDE_EFFORT),
    GrokProvider("grok-4.20-0309-non-reasoning"),
    GeminiProvider("gemini-3.5-flash-lite"),
]
# Aggregator chain: Grok decides, with Claude then Gemini as fallbacks (the same order
# as providers.yaml) so a Grok outage or exhausted credit no longer takes down the
# aggregation step of every panel. Aggregators keep the default effort.
_AGGREGATOR_CHAIN = [
    GrokProvider("grok-4.3"),
    ClaudeProvider("claude-sonnet-5-5"),
    GeminiProvider("gemini-3.8-flash"),
]
_GEMINI_EVAL_CHAIN = _GEMINI_PRO_CHAIN  # same model priority as evaluator chain


def _remove_old_run_log(bundle_dir: Path) -> None:
    """Delete a run.log left here by an earlier run (Spec 050 FR-024)."""
    try:
        (bundle_dir / "run.log").unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("could not remove the earlier run.log — %s", exc)


def _report_prompt_file(bundle_dir: str) -> None:
    """Tell the operator no image was made and where the Gemini request is."""
    # absolute, so the operator can open it from any folder
    prompt_path = (Path(bundle_dir) / "image_prompt.txt").resolve()
    if not prompt_path.exists():
        logger.error("image_prompt.txt could not be written to %s", bundle_dir)
        return
    print(
        "No image was auto-generated (--image-prompt-only).\n"
        "Generate it manually: give this file to Gemini as the prompt:\n"
        f"  {prompt_path}",
        flush=True,
    )


def run_pipeline(
    topic: str,
    seed_brief: StrategyBrief,
    output_path: str,
    news_headline: Headline | None = None,
    humor: HumorConfig | None = None,
    layout: CartoonLayout | None = None,
    include_html: bool = False,
    show_title: bool = True,
    providers_config: ProvidersConfig | None = None,
    skip_cultural_strategist: bool = False,
    generate_linkedin_post: bool = False,
    angles: list[str] | None = None,
    research_only: bool = False,
    verbose: bool = False,
    image_prompt_only: bool = False,
) -> RunTelemetry:
    """Run the full pipeline for a single topic and write the output image."""
    # Build provider lists from config when supplied; otherwise wrap hardcoded defaults
    # in single-element lists so each slot has the same list[list[LLMProvider]] shape.
    if providers_config is not None:
        panelist_providers: list[list[LLMProvider]] = [
            [_build_provider(s, panelist=True) for s in slot]
            for slot in providers_config.panelists
        ]
        aggregator_providers: list[LLMProvider] = [
            _build_provider(s) for s in providers_config.aggregator
        ]
    else:
        panelist_providers = [[p] for p in _PARALLEL_PANELISTS]
        aggregator_providers = _AGGREGATOR_CHAIN

    agent0_log: ConversationLog | None = None
    bc_log: ConversationLog | None = None
    enriched_brief = None
    concept = None
    telemetry = RunTelemetry()
    image_prompt_file: str | None = None
    # The trace joins the run's other files unless the command chose a folder
    bundle_folder = Path(output_path).parent / Path(output_path).stem
    trace.use_run_folder(bundle_folder)
    logger.debug(
        "run_pipeline: providers from %s — panelists=%s aggregator=%s",
        "built-in defaults" if providers_config is None else "providers config",
        [[p.model_id for p in slot] for slot in panelist_providers],
        [p.model_id for p in aggregator_providers],
    )
    log_handler = _ListLogHandler()
    logging.getLogger().addHandler(log_handler)
    try:
        # Any run.log present afterwards must belong to this run
        _remove_old_run_log(bundle_folder)
        if research_only:
            # Research-only mode: skip the entire satirical pipeline — Cultural
            # Strategist, Satirist, Image Generator, Image Evaluator — and let
            # the `finally` block's report generation run against a minimal brief.
            print(
                "  Research-only mode — skipping Cultural Strategist, Satirist,"
                " Image Generator, Image Evaluator",
                flush=True,
            )
            logger.info(
                "run_pipeline: research-only mode — Cultural Strategist, Satirist,"
                " Image Generator, Image Evaluator all skipped"
            )
            enriched_brief = _minimal_brief(topic, seed_brief)
        elif skip_cultural_strategist:
            # Direct mode: build a minimal brief from the seed so the Satirist has
            # audience/language/tone context without paying Cultural Strategist cost.
            print("  Direct mode — skipping Cultural Strategist", flush=True)
            logger.info("run_pipeline: direct mode — Cultural Strategist skipped")
            enriched_brief = _minimal_brief(topic, seed_brief)
        else:
            print("  Cultural Strategist...", flush=True)
            enriched_brief, agent0_log, agent0_tel = agent_cultural_strategist.run(
                topic,
                seed_brief,
                panelist_providers=panelist_providers,
                aggregator_providers=aggregator_providers,
                news_brief=news_headline,
                humor=humor,
            )
            telemetry.agents.append(agent0_tel)
        if not research_only:
            print("  Satirist/Co-Satirist...", flush=True)
            concept, bc_log, bc_tel, chosen_layout = agent_satirist.run(
                topic,
                enriched_brief,
                panelist_providers=panelist_providers,
                aggregator_providers=aggregator_providers,
                humor=humor,
                layout_override=layout,
            )
            telemetry.agents.append(bc_tel)
            _MAX_IMAGE_RETRIES = 2
            # A --linkedin-post cartoon becomes the LinkedIn cover, so it must be
            # pinned to LinkedIn's exact size — but only when its layout is
            # horizontal, since a vertical multi-panel crop would mutilate it.
            _image_target_size = (
                LINKEDIN_FEATURE_IMAGE_SIZE
                if generate_linkedin_post
                and chosen_layout is not None
                and chosen_layout.direction == "horizontal"
                else None
            )
            if image_prompt_only:
                # Prompt-only mode: save the exact request for manual use in Gemini
                # instead of paying for an image and an evaluation.
                print("  Image prompt (no image will be generated)...", flush=True)
                image_prompt_file = agent_image_generator.build_prompt_file(
                    concept, chosen_layout, show_title, _image_target_size
                )
                if not agent_image_generator.request_has_gata_description(
                    agent_image_generator.build_image_request(concept, chosen_layout)
                ):
                    logger.warning(
                        "image request has no Gata character description — the"
                        " image will probably not show Gata"
                    )
            else:
                print("  Image Generator...", flush=True)
                for _attempt in range(_MAX_IMAGE_RETRIES + 1):
                    _image_path, image_tel = agent_image_generator.generate(
                        concept,
                        output_path,
                        layout=chosen_layout,
                        show_title=show_title,
                        target_size=_image_target_size,
                    )
                    telemetry.agents.append(image_tel)
                    print("  Image Evaluator...", flush=True)
                    _eval_result, eval_tel = agent_image_evaluator.evaluate(
                        _image_path,
                        concept,
                        enriched_brief,
                        evaluator_providers=_GEMINI_EVAL_CHAIN,
                        layout=chosen_layout,
                    )
                    telemetry.agents.append(eval_tel)
                    if _eval_result.verdict == "APPROVED":
                        break
                    if _attempt < _MAX_IMAGE_RETRIES:
                        logger.warning(
                            "image evaluator: REJECTED (attempt %d/%d)"
                            " artifacts=%r funny=%s — regenerating",
                            _attempt + 1,
                            _MAX_IMAGE_RETRIES + 1,
                            _eval_result.artifacts,
                            _eval_result.is_funny,
                        )
                    else:
                        logger.warning(
                            "image evaluator: REJECTED after %d attempt(s)"
                            " — using last image",
                            _MAX_IMAGE_RETRIES + 1,
                        )
    except (TimeoutError, ValueError, RuntimeError, OSError, GeminiAPIError) as exc:
        logger.error("pipeline failed: %s", exc)
        raise
    finally:
        if concept is not None:
            has_panels = concept.panels is not None
            image_prompt = concept.full_text if has_panels else concept.image_prompt
        else:
            image_prompt = None
        linkedin_post: tuple[str, str] | None = None
        research_report: str | None = None
        # research_only always generates a report (branded per generate_linkedin_post's
        # own value); otherwise, unchanged: only when requested and a concept exists.
        _can_generate_post = research_only or (
            generate_linkedin_post
            and enriched_brief is not None
            and image_prompt is not None
        )
        if _can_generate_post:
            _branded = generate_linkedin_post if research_only else True
            print(
                "  LinkedIn Post..." if _branded else "  Research Report...", flush=True
            )
            article_md, notification_txt = agent_linkedin_post.generate_linkedin_post(
                enriched_brief,
                topic,
                telemetry,
                panelist_providers,
                aggregator_providers,
                angles=angles,
                branded=_branded,
                checkpoint_dir=Path(output_path).parent / Path(output_path).stem,
            )
            if article_md:
                if _branded:
                    linkedin_post = (article_md, notification_txt)
                else:
                    research_report = article_md
            else:
                logger.warning("linkedin_post: generation failed — files not written")
        logging.getLogger().removeHandler(log_handler)
        bundle_dir = bundle_writer.write_bundle(
            output_path,
            agent0_log,
            bc_log,
            enriched_brief,
            image_prompt,
            telemetry=telemetry,
            include_html=include_html,
            panelist_providers=panelist_providers,
            aggregator_providers=aggregator_providers,
            linkedin_post=linkedin_post,
            research_report=research_report,
            log_lines=log_handler.lines,
            image_prompt_file=image_prompt_file,
        )
        print(
            bundle_writer.format_summary(telemetry)
            if verbose
            else bundle_writer.format_total_line(telemetry)
        )
        if image_prompt_file is not None:
            _report_prompt_file(bundle_dir)
    return telemetry
