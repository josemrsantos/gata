from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from agents import agent_engagement_image
from agents.agent_newsletter_editor import generate_merged_post, parse_merge_response
from core import model_catalog, roles
from core.image_generation import LINKEDIN_FEATURE_IMAGE_SIZE, ImageGeneration
from core.types import EditionMergeResult, OrderedStory, ProvidersConfig
from llm.base import LLMProvider

logger = logging.getLogger(__name__)

_PREFIX_RE = re.compile(r"^(\d+)[-_]")
_IMAGE_GENERATOR_AGENT_NAME = "Image Generator"
_DEFAULT_MAX_TOKENS = 4096
_CHARS_PER_TOKEN_ESTIMATE = 4
_ENGAGEMENT_IMAGE_FILENAME = "engagement_image.png"


class NewsletterMergeError(Exception):
    """Any FR-0xx hard-error condition raised by this module."""


def discover_and_order_stories(edition_dir: Path, audience: str) -> list[OrderedStory]:
    """Find, validate, and order every story folder under edition_dir (FR-002-006)."""
    if not edition_dir.is_dir():
        raise NewsletterMergeError(f"edition folder not found: {edition_dir}")
    candidates = sorted(
        p for p in edition_dir.iterdir() if p.is_dir() and not p.name.startswith(".")
    )
    if len(candidates) < 2:
        raise NewsletterMergeError(
            f"need at least 2 story folders under {edition_dir} — found"
            f" {len(candidates)}; merging a single story is meaningless, use its"
            " own linkedin_post.md directly"
        )
    # Every candidate must carry a leading number fixing its position (FR-004).
    missing_prefix = [p.name for p in candidates if not _PREFIX_RE.match(p.name)]
    if missing_prefix:
        raise NewsletterMergeError(
            "every story folder needs a leading number to fix its order (e.g."
            f" 01_story-name) — missing on: {', '.join(sorted(missing_prefix))}"
        )
    # Two folders cannot claim the same position (FR-005).
    numbered = [(int(_PREFIX_RE.match(p.name).group(1)), p) for p in candidates]
    seen: dict[int, Path] = {}
    collisions: list[str] = []
    for number, path in numbered:
        if number in seen:
            collisions.append(
                f"{seen[number].name!r} and {path.name!r} both use {number}"
            )
        else:
            seen[number] = path
    if collisions:
        raise NewsletterMergeError(
            f"story folders have colliding numeric prefixes: {'; '.join(collisions)}"
        )
    numbered.sort(key=lambda item: (item[0], item[1].name))
    # Only now read each story's content — every folder is confirmed unambiguous.
    stories: list[OrderedStory] = []
    for order, path in numbered:
        post_path = path / audience / "linkedin_post.md"
        if not post_path.is_file():
            raise NewsletterMergeError(
                f"{path.name}: missing expected file {post_path}"
            )
        text = post_path.read_text(encoding="utf-8")
        cost = sum_image_generator_cost(path / audience / "telemetry.json", path.name)
        stories.append(
            OrderedStory(
                path=path, order=order, text=text, image_generator_cost_usd=cost
            )
        )
    return stories


def sum_image_generator_cost(telemetry_path: Path, story_name: str) -> float:
    """Sum every "Image Generator" agent's cost in telemetry_path (FR-010a, FR-012)."""
    try:
        data = json.loads(telemetry_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise NewsletterMergeError(
            f"{story_name}: could not read {telemetry_path} — {exc}"
        ) from exc
    costs = [
        agent.get("total_cost_usd", 0.0)
        for agent in data.get("agents", [])
        if agent.get("agent") == _IMAGE_GENERATOR_AGENT_NAME
    ]
    if not costs:
        raise NewsletterMergeError(
            f"{story_name}: {telemetry_path} has no {_IMAGE_GENERATOR_AGENT_NAME!r}"
            " entries"
        )
    return sum(costs)


def estimate_merge_call_cost(
    rate: tuple[float, float], input_text: str, max_tokens: int
) -> float:
    """Conservative cost estimate: real input size, capped output (FR-010b)."""
    input_rate, output_rate = rate
    estimated_input_tokens = max(1, len(input_text) // _CHARS_PER_TOKEN_ESTIMATE)
    return (estimated_input_tokens * input_rate + max_tokens * output_rate) / 1_000_000


def build_fallback_chain(
    input_tokens: int = 0,
) -> list[tuple[LLMProvider, tuple[float, float]]]:
    """The newsletter role's models in written order, each with its rate (FR-013).

    The rate is the one a prompt of `input_tokens` would be billed at. A model with no
    known price is left out: the merge publishes a cost ceiling.
    """
    catalog = model_catalog.active()
    chain = []
    for spec in roles.active().newsletter:
        rates = catalog.rates(spec.provider, spec.model, input_tokens)
        if rates is None:
            logger.warning(
                "newsletter_merge: %s has no known price — skipped", spec.model
            )
            continue
        chain.append((roles.build_provider(spec), rates[:2]))
    if not chain:
        raise NewsletterMergeError(
            "no model in the newsletter list of providers.yaml has a known price"
        )
    return chain


def _build_engagement_providers(
    providers_config: ProvidersConfig | None,
) -> tuple[list[list[LLMProvider]], list[LLMProvider]]:
    """Build the FairParallelPanel provider lists for the engagement-image concept.

    Reuses the panelists and aggregator of providers.yaml (Spec 041 FR-002).
    """
    config = providers_config or roles.active()
    panelist_providers = [
        [roles.build_provider(s, panelist=True) for s in slot]
        for slot in config.panelists
    ]
    return panelist_providers, [roles.build_provider(s) for s in config.aggregator]


def generate_engagement_image(
    stories: list[OrderedStory],
    edition_dir: Path,
    providers_config: ProvidersConfig | None = None,
) -> tuple[str | None, float]:
    """Run the concept deliberation and render the engagement image.

    Returns (image_path, total_cost). On any failure this is a soft failure per
    Spec 041 FR-008: logs a warning and returns (None, 0.0) rather than raising —
    the caller must still be able to write the merged article.
    """
    panelist_providers, aggregator_providers = _build_engagement_providers(
        providers_config
    )
    try:
        prompt, concept_tel = agent_engagement_image.run(
            stories, panelist_providers, aggregator_providers
        )
        output_path = str(edition_dir / _ENGAGEMENT_IMAGE_FILENAME)
        image_path, image_tel = ImageGeneration().generate(
            prompt,
            output_path,
            show_title=False,
            target_size=LINKEDIN_FEATURE_IMAGE_SIZE,
        )
    except Exception as exc:
        logger.warning("newsletter_merge: engagement image step failed — %s", exc)
        return None, 0.0
    total_cost = concept_tel.total_cost_usd + image_tel.total_cost_usd
    logger.info(
        "newsletter_merge: engagement image written to %s (cost=$%.4f)",
        image_path,
        total_cost,
    )
    return image_path, total_cost


def write_output(text: str, output_path: Path) -> None:
    """Write text verbatim to output_path (FR-016)."""
    try:
        output_path.write_text(text, encoding="utf-8")
    except OSError as exc:
        raise NewsletterMergeError(f"could not write {output_path} — {exc}") from exc


def merge_edition(
    edition_dir: Path,
    audience: str = "uk-tech-engineers",
    max_tokens: int = _DEFAULT_MAX_TOKENS,
    generate_image: bool = True,
    providers_config: ProvidersConfig | None = None,
) -> EditionMergeResult:
    """Discover, cost, and merge one edition folder into a single draft document.

    When generate_image is True (default), also runs the engagement-image
    deliberation and rendering before the merge-text call, so the resulting exact
    cost can be folded into the published total (Spec 041 FR-010). A failure in
    that step is soft (FR-008): the merge still proceeds and still succeeds.
    """
    stories = discover_and_order_stories(edition_dir, audience)
    engagement_image_path: str | None = None
    engagement_cost = 0.0
    if generate_image:
        engagement_image_path, engagement_cost = generate_engagement_image(
            stories, edition_dir, providers_config
        )
    combined_text = "\n\n".join(story.text for story in stories)
    chain = build_fallback_chain(len(combined_text) // _CHARS_PER_TOKEN_ESTIMATE)
    # The priciest candidate in the *whole* chain sets the estimate's rate, so the
    # published total is a true upper bound no matter which model actually
    # succeeds — the chain is in the operator's order, so every entry is scanned.
    priciest_rate = max((rate for _, rate in chain), key=lambda r: r[0] + r[1])
    merge_estimate = estimate_merge_call_cost(priciest_rate, combined_text, max_tokens)
    image_costs_total = sum(story.image_generator_cost_usd for story in stories)
    total_estimate = image_costs_total + merge_estimate + engagement_cost
    providers = [provider for provider, _ in chain]
    merged_text, usage = generate_merged_post(
        providers,
        stories,
        estimated_total_cost_usd=total_estimate,
        max_tokens=max_tokens,
    )
    article_text, notification_text = parse_merge_response(merged_text)
    if notification_text is None:
        logger.warning(
            "newsletter_merge: merge response had no ===NOTIFICATION=== section —"
            " edition_notification.txt will not be written"
        )
    logger.info(
        "newsletter_merge: published total=$%.4f (images=$%.4f + merge"
        " estimate=$%.4f + engagement=$%.4f) — actual merge-call cost=$%.4f (model=%s)",
        total_estimate,
        image_costs_total,
        merge_estimate,
        engagement_cost,
        usage.cost_usd,
        usage.model,
    )
    return EditionMergeResult(
        article_text=article_text,
        notification_text=notification_text,
        engagement_image_path=engagement_image_path,
    )
