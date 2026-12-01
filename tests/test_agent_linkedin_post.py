import json
import logging
import threading
from unittest.mock import MagicMock, patch

import httpx
import pytest

from agents import agent_linkedin_post as alp
from core import model_catalog
from core.model_catalog import Catalog, LongPrice, ModelRecord, Price
from core.types import (
    AgentTelemetry,
    ConversationLog,
    EnrichedBrief,
    LoopOutput,
    ResearchDigest,
    ResearchSource,
    RunTelemetry,
)
from llm.claude import ClaudeProvider
from llm.gemini import GeminiProvider
from llm.grok import GrokProvider

BRIEF = EnrichedBrief(
    target_audience="engineers",
    output_language="English",
    tone="neutral",
    cultural_angle="",
    culturally_loaded_references=[],
)


def _provider(model_id: str) -> MagicMock:
    provider = MagicMock()
    provider.model_id = model_id
    return provider


def _panelist_providers() -> list[list[MagicMock]]:
    return [[_provider("model-a")], [_provider("model-b")], [_provider("model-c")]]


def _call_with_deadline(func, *args, deadline: float = 2.0, **kwargs):
    # Runs func in a daemon thread and joins with a deadline — a regression
    # to the pre-Spec-042-amendment-2026-09-15 executor.shutdown(wait=True)
    # bug would hang this call forever; daemon=True keeps that failure from
    # ever blocking the test process itself, so the assertion below is what
    # actually catches it (Spec 042 amendment 2026-09-15 FR-032).
    result: list = []
    thread = threading.Thread(
        target=lambda: result.append(func(*args, **kwargs)), daemon=True
    )
    thread.start()
    thread.join(timeout=deadline)
    if thread.is_alive():
        raise AssertionError(f"{func.__name__} did not return within {deadline}s")
    return result[0]


# -- _build_research_query --


def test_build_research_query_includes_angles_as_bullets():
    # FR-007: supplied angles must reach the research query so search terms
    # reflect what the operator actually wants investigated.
    query = alp._build_research_query("Vibe coding", ["angle one", "angle two"])
    assert "angle one" in query
    assert "angle two" in query
    assert "Vibe coding" in query


def test_build_research_query_without_angles_is_just_the_topic():
    # No angle supplied must not inject an empty/garbled angles section.
    query = alp._build_research_query("Vibe coding", None)
    assert query.startswith("Topic: Vibe coding")
    assert "angles" not in query.lower()


def test_build_research_query_steers_toward_reputable_sources():
    # Spec 042 amendment 2 FR-024: every research query nudges toward
    # academic/reputable sources, regardless of whether angles were supplied.
    query = alp._build_research_query("Vibe coding", None)
    assert "academic" in query.lower() or "reputable" in query.lower()


# -- _extract_gemini_sources --


def test_extract_gemini_sources_reads_grounding_chunks():
    # FR-003: sources must come from real grounding metadata, not model prose.
    web = MagicMock(title="Example", uri="https://example.com/a")
    chunk = MagicMock(web=web)
    response = MagicMock()
    response.candidates = [
        MagicMock(grounding_metadata=MagicMock(grounding_chunks=[chunk]))
    ]
    sources = alp._extract_gemini_sources(response)
    assert sources == [ResearchSource(title="Example", url="https://example.com/a")]


def test_extract_gemini_sources_dedupes_by_url():
    # The same URL appearing twice in grounding metadata must not be published twice.
    web = MagicMock(title="Example", uri="https://example.com/a")
    chunk1, chunk2 = MagicMock(web=web), MagicMock(web=web)
    response = MagicMock()
    response.candidates = [
        MagicMock(grounding_metadata=MagicMock(grounding_chunks=[chunk1, chunk2]))
    ]
    assert len(alp._extract_gemini_sources(response)) == 1


def test_extract_gemini_sources_handles_no_candidates():
    # A response with no candidates must not raise — treated as zero sources.
    response = MagicMock(candidates=[])
    assert alp._extract_gemini_sources(response) == []


# -- _extract_claude_sources --


def test_extract_claude_sources_reads_citations_from_content_blocks():
    # Claude's citations are attached per content block — must be collected
    # across all blocks, not just the first. Spec 044: the raw citation title
    # is returned un-prefixed; the shared resolver (_resolve_sources) applies
    # the domain prefix uniformly across all three providers.
    citation = MagicMock(url="https://example.com/b", title="B Source")
    block = MagicMock(citations=[citation])
    response = MagicMock(content=[block])
    sources = alp._extract_claude_sources(response)
    assert sources == [ResearchSource(title="B Source", url="https://example.com/b")]


def test_extract_claude_sources_handles_no_citations():
    # A block with no citations attribute (or an empty one) must not raise.
    block = MagicMock(citations=[])
    response = MagicMock(content=[block])
    assert alp._extract_claude_sources(response) == []


def test_extract_claude_sources_yields_empty_title_when_none():
    # Spec 044: a citation with no title at all must yield an empty raw
    # title (not a "None" string) — the shared resolver treats an empty
    # title as non-descriptive and falls through to its other signals.
    citation = MagicMock(url="https://example.com/b", title=None)
    block = MagicMock(citations=[citation])
    response = MagicMock(content=[block])
    sources = alp._extract_claude_sources(response)
    assert sources == [ResearchSource(title="", url="https://example.com/b")]


# -- _extract_grok_sources --


def test_extract_grok_sources_from_output_annotations():
    # xAI's Agent Tools / Responses API attaches citations as annotations on an
    # output message's content — must produce usable ResearchSource entries.
    # `title` on the real annotation is just the footnote number, not a page
    # title, so the bare domain is used as the pre-fetch baseline (Spec 043
    # FR-005) — the same starting point Gemini's own API gives for free.
    annotation = MagicMock(url="https://example.com/c", title="1")
    content = MagicMock(annotations=[annotation])
    item = MagicMock(content=[content])
    response = MagicMock(output=[item])
    sources = alp._extract_grok_sources(response)
    assert sources == [ResearchSource(title="example.com", url="https://example.com/c")]


def test_extract_grok_sources_dedupes_by_url():
    # The same URL annotated on two different content items must not be
    # published twice.
    annotation = MagicMock(url="https://example.com/c", title="C")
    content = MagicMock(annotations=[annotation, annotation])
    item = MagicMock(content=[content])
    response = MagicMock(output=[item])
    assert len(alp._extract_grok_sources(response)) == 1


def test_extract_grok_sources_degrades_to_empty_on_unrecognised_shape():
    # An unexpected response shape must degrade to zero sources, never raise —
    # this is the graceful-degradation path called out in the spec's Assumptions
    # (xAI's exact Responses API citation shape isn't independently verified).
    response = MagicMock(output=None)
    assert alp._extract_grok_sources(response) == []


# -- _research_gemini / _research_claude / _research_grok --


def test_research_gemini_success_returns_digest_and_usage():
    # A successful grounded call must produce a digest with real sources and a
    # non-trivial usage record for cost tracking. The fetch is mocked to
    # return a descriptive title directly so this test makes no real network
    # call — the full resolution chain is covered separately below.
    provider = MagicMock(model_id="gemini-2.5-flash")
    web = MagicMock(title="G", uri="https://example.com/g")
    response = MagicMock(text="Findings here.")
    response.candidates = [
        MagicMock(grounding_metadata=MagicMock(grounding_chunks=[MagicMock(web=web)]))
    ]
    response.usage_metadata = MagicMock(
        prompt_token_count=100, candidates_token_count=200
    )
    provider.client.models.generate_content.return_value = response
    with patch(
        "agents.agent_linkedin_post._fetch_page_title",
        return_value=("Real Page Title", "https://example.com/g"),
    ):
        digest, usage = alp._research_gemini(provider, "Topic: X")
    assert digest.summary == "Findings here."
    assert digest.sources[0].url == "https://example.com/g"
    assert digest.sources[0].title == "G - Real Page Title"
    assert usage.model == "gemini-2.5-flash"


def test_research_gemini_exception_returns_none():
    # An API exception must soft-fail to (None, None), not propagate.
    provider = MagicMock(model_id="gemini-2.5-flash")
    provider.client.models.generate_content.side_effect = RuntimeError("boom")
    digest, usage = alp._research_gemini(provider, "Topic: X")
    assert digest is None
    assert usage is None


def test_research_gemini_empty_text_returns_none():
    # A response with no text must be treated as a failed research attempt.
    provider = MagicMock(model_id="gemini-2.5-flash")
    response = MagicMock(text="")
    provider.client.models.generate_content.return_value = response
    digest, usage = alp._research_gemini(provider, "Topic: X")
    assert digest is None


def test_research_gemini_passes_explicit_http_timeout():
    # Spec 042 amendment (2026-09-15) FR-031: Gemini's client expresses a
    # per-call timeout via GenerateContentConfig.http_options.timeout
    # (milliseconds), the same bounded-at-the-source guarantee as Claude/Grok.
    provider = MagicMock(model_id="gemini-2.5-flash")
    provider.client.models.generate_content.return_value = MagicMock(text="x")
    alp._research_gemini(provider, "Topic: X")
    _, kwargs = provider.client.models.generate_content.call_args
    assert kwargs["config"].http_options.timeout == int(
        alp._RESEARCH_TIMEOUT_SECONDS * 1000
    )


# -- _fetch_page_title (Spec 043, extended by Spec 044 FR-001/FR-014) --


def test_fetch_page_title_extracts_and_decodes_title():
    # SC-001: a real <title> tag must be extracted, HTML-entity-decoded, and
    # whitespace-collapsed, alongside the resolved URL.
    html_body = (
        "<html><head><title>What is Vibe coding  &amp; Why</title></head></html>"
    )
    with patch("agents.agent_linkedin_post.httpx.get") as mock_get:
        mock_get.return_value = MagicMock(text=html_body, url="https://example.com/r")
        title, resolved_url = alp._fetch_page_title("https://example.com/redirect")
    assert title == "What is Vibe coding & Why"
    assert resolved_url == "https://example.com/r"


def test_fetch_page_title_sends_a_user_agent_header():
    # Regression: confirmed live that Wikipedia (and likely other sites) return
    # HTTP 403 for requests with no User-Agent, which looked identical to "no
    # title found" until traced back to the real cause — a browser-like UA
    # must be sent on every request.
    with patch("agents.agent_linkedin_post.httpx.get") as mock_get:
        mock_get.return_value = MagicMock(text="<title>T</title>", url="https://x")
        alp._fetch_page_title("https://example.com/redirect")
    assert "User-Agent" in mock_get.call_args.kwargs["headers"]


def test_fetch_page_title_returns_none_and_original_url_on_request_exception():
    # SC-002: a timeout/connection error must degrade to (None, url), never
    # raise — no redirect could have completed, so the original URL is all
    # that's known.
    with patch(
        "agents.agent_linkedin_post.httpx.get", side_effect=httpx.TimeoutException("t")
    ):
        title, resolved_url = alp._fetch_page_title("https://example.com/redirect")
    assert title is None
    assert resolved_url == "https://example.com/redirect"


def test_fetch_page_title_returns_resolved_destination_url_on_non_2xx_status():
    # Spec 044 FR-014/SC-013: a non-2xx status after a successful redirect
    # must still surface the resolved destination URL (not the original
    # redirect-wrapper URL) so slug humanisation can use it.
    request = MagicMock()
    bad_response = MagicMock(url="https://real-destination.com/article")
    response = MagicMock(url="https://real-destination.com/article")
    response.raise_for_status.side_effect = httpx.HTTPStatusError(
        "403", request=request, response=bad_response
    )
    with patch("agents.agent_linkedin_post.httpx.get", return_value=response):
        title, resolved_url = alp._fetch_page_title("https://redirect.example/r")
    assert title is None
    assert resolved_url == "https://real-destination.com/article"


def test_fetch_page_title_returns_none_when_no_title_tag_or_meta():
    # SC-003: HTML with no <title> tag and no og:title/twitter:title meta
    # must degrade to None, not raise or return a garbage value.
    with patch("agents.agent_linkedin_post.httpx.get") as mock_get:
        mock_get.return_value = MagicMock(
            text="<html><body>no title here</body></html>", url="https://x"
        )
        title, _ = alp._fetch_page_title("https://example.com/redirect")
    assert title is None


def test_fetch_page_title_returns_none_for_empty_title_tag():
    # An empty <title></title> must not publish an empty string as a title.
    with patch("agents.agent_linkedin_post.httpx.get") as mock_get:
        mock_get.return_value = MagicMock(
            text="<html><head><title>   </title></head></html>", url="https://x"
        )
        title, _ = alp._fetch_page_title("https://example.com/redirect")
    assert title is None


def test_fetch_page_title_falls_back_to_og_title_when_title_tag_missing():
    # Spec 044 FR-001: a site that renders og:title for link previews but has
    # no <title> tag (common on bot-gated pages) must still yield a title.
    html_body = (
        '<html><head><meta property="og:title" content="Real Page Title"></head></html>'
    )
    with patch("agents.agent_linkedin_post.httpx.get") as mock_get:
        mock_get.return_value = MagicMock(text=html_body, url="https://x")
        title, _ = alp._fetch_page_title("https://example.com/gated")
    assert title == "Real Page Title"


def test_fetch_page_title_falls_back_to_twitter_title_when_others_missing():
    # Spec 044 FR-001: twitter:title is the last fetched-metadata signal
    # tried, after <title> and og:title both come up empty.
    html_body = (
        '<html><head><meta name="twitter:title" content="Twitter Title Here">'
        "</head></html>"
    )
    with patch("agents.agent_linkedin_post.httpx.get") as mock_get:
        mock_get.return_value = MagicMock(text=html_body, url="https://x")
        title, _ = alp._fetch_page_title("https://example.com/gated")
    assert title == "Twitter Title Here"


def test_fetch_page_title_prefers_title_tag_over_og_title():
    # <title> is tried first — a real og:title present alongside it must not
    # override the page's own <title> tag.
    html_body = (
        "<title>Real Title</title>"
        '<meta property="og:title" content="Different OG Title">'
    )
    with patch("agents.agent_linkedin_post.httpx.get") as mock_get:
        mock_get.return_value = MagicMock(text=html_body, url="https://x")
        title, _ = alp._fetch_page_title("https://example.com/a")
    assert title == "Real Title"


def test_fetch_page_title_reads_og_title_regardless_of_attribute_order():
    # Real-world meta tags don't always put `content` last — parsing must not
    # depend on attribute order.
    html_body = '<meta content="Order Independent Title" property="og:title">'
    with patch("agents.agent_linkedin_post.httpx.get") as mock_get:
        mock_get.return_value = MagicMock(text=html_body, url="https://x")
        title, _ = alp._fetch_page_title("https://example.com/a")
    assert title == "Order Independent Title"


# -- _domain_from_url (Spec 043 FR-001) --


def test_domain_from_url_strips_www_prefix():
    assert (
        alp._domain_from_url("https://www.ibm.com/think/topics/vibe-coding")
        == "ibm.com"
    )


def test_domain_from_url_leaves_bare_domain_unchanged():
    assert alp._domain_from_url("https://example.com/a") == "example.com"


def test_domain_from_url_falls_back_to_raw_url_when_unparseable():
    # An input with no parseable network location must not produce an empty
    # string — fall back to the raw URL itself.
    assert alp._domain_from_url("not-a-url") == "not-a-url"


# -- _is_descriptive_title (Spec 044 FR-002) --


def test_is_descriptive_title_rejects_bare_domain_label():
    # "Reddit" for reddit.com is exactly the pattern this spec eliminates.
    assert alp._is_descriptive_title("Reddit", "reddit.com") is False


def test_is_descriptive_title_rejects_full_domain_restated():
    # Gemini/Grok's raw seed titles are the full domain itself (e.g.
    # "reddit.com") — this must be rejected too, not just the bare label.
    assert alp._is_descriptive_title("reddit.com", "reddit.com") is False


def test_is_descriptive_title_rejects_empty_or_none():
    # An empty, None, or whitespace-only title must never be treated as a
    # real candidate, regardless of the domain it's checked against.
    assert alp._is_descriptive_title("", "reddit.com") is False
    assert alp._is_descriptive_title(None, "reddit.com") is False
    assert alp._is_descriptive_title("   ", "reddit.com") is False


def test_is_descriptive_title_accepts_label_within_a_longer_title():
    # Containing the domain label is not disqualifying — only the title
    # being *only* the label is.
    assert (
        alp._is_descriptive_title("TechCrunch: AI slop is everywhere", "techcrunch.com")
        is True
    )


def test_is_descriptive_title_accepts_short_substantive_title():
    # Brevity alone must not be disqualifying.
    assert alp._is_descriptive_title("AI Bubble", "fidelity.com") is True


# -- _humanize_slug (Spec 044 FR-003/FR-004) --


def test_humanize_slug_converts_descriptive_path_segment():
    # A real Facebook-style slug (from the spec's own failing example) must
    # turn into readable prose once separators become spaces.
    url = "https://www.facebook.com/newshour/posts/slop-defined-as-digital-content-of-low-quality/1326081292720447/"
    humanized = alp._humanize_slug(url)
    assert humanized == "Slop defined as digital content of low quality"


def test_humanize_slug_skips_trailing_numeric_id_for_earlier_segment():
    # A trailing numeric ID segment (e.g. a Facebook post ID) must be
    # skipped in favour of the earlier, descriptive segment.
    url = "https://x.com/a/gen-z-workers-sabotage-ai-rollout-backlash/1234567890/"
    humanized = alp._humanize_slug(url)
    assert humanized is not None
    assert "1234567890" not in humanized


def test_humanize_slug_rejects_pure_numeric_or_hex_like_segment():
    # SC: a ScienceDirect-style PII code has no real words at all.
    assert (
        alp._humanize_slug(
            "https://sciencedirect.com/science/article/abs/pii/S2666799123000436"
        )
        is None
    )


def test_humanize_slug_rejects_segment_below_minimum_word_count():
    # A short segment like "ai-bubble" (2 words) must not qualify on its own
    # when nothing else in the path does either.
    assert alp._humanize_slug("https://fidelity.com/ai-bubble") is None


def test_humanize_slug_returns_none_for_path_with_no_segments():
    # A bare-root URL (no path at all) has nothing to derive a slug from.
    assert alp._humanize_slug("https://reddit.com") is None
    assert alp._humanize_slug("https://reddit.com/") is None


# -- _split_source_titles_block (Spec 044 FR-007/FR-008/FR-010) --


def test_split_source_titles_block_extracts_url_title_pairs():
    # The marker must cleanly separate real summary prose from the
    # code-parseable url|title lines appended after it.
    text = (
        "Some real findings here.\n"
        "===SOURCE_TITLES===\n"
        "https://a.com/1 | A descriptive title for the first source\n"
        "https://b.com/2 | Another descriptive title\n"
    )
    summary, titles = alp._split_source_titles_block(text)
    assert summary == "Some real findings here."
    assert titles == {
        "https://a.com/1": "A descriptive title for the first source",
        "https://b.com/2": "Another descriptive title",
    }


def test_split_source_titles_block_missing_marker_returns_whole_text_and_empty_map():
    # FR: a missing block must not raise, and must leave the summary intact.
    summary, titles = alp._split_source_titles_block("Just findings, no block.")
    assert summary == "Just findings, no block."
    assert titles == {}


def test_split_source_titles_block_ignores_malformed_lines():
    # A line with no "|" delimiter must be skipped, not raise or corrupt
    # the parse of the well-formed lines around it.
    text = (
        "Findings.\n===SOURCE_TITLES===\nnot a valid line\n\n"
        "https://a.com/1 | Good title"
    )
    summary, titles = alp._split_source_titles_block(text)
    assert summary == "Findings."
    assert titles == {"https://a.com/1": "Good title"}


# -- _resolve_sources (Spec 044 — the shared title-resolution chain) --


def test_resolve_sources_uses_descriptive_raw_candidate_without_fetching():
    # Claude's already-good citation title must be used as-is, with no fetch.
    candidates = [("A Real Title", "https://x.com/a", "x.com")]
    with patch("agents.agent_linkedin_post._fetch_page_title") as mock_fetch:
        resolved = alp._resolve_sources(candidates, {}, do_fetch=False)
    mock_fetch.assert_not_called()
    assert resolved == [
        ResearchSource(title="x.com - A Real Title", url="https://x.com/a")
    ]


def test_resolve_sources_falls_through_to_fetch_when_raw_candidate_is_domain_only():
    # A raw candidate that's just the bare domain (Gemini/Grok's seed) must
    # be rejected at step 1 and rescued by a descriptive live fetch.
    candidates = [("x.com", "https://x.com/a", "x.com")]
    with patch(
        "agents.agent_linkedin_post._fetch_page_title",
        return_value=("Fetched Title", "https://x.com/a"),
    ):
        resolved = alp._resolve_sources(candidates, {}, do_fetch=True)
    assert resolved == [
        ResearchSource(title="x.com - Fetched Title", url="https://x.com/a")
    ]


def test_resolve_sources_falls_through_to_slug_when_fetch_fails():
    # When the live fetch yields nothing, the chain must still recover a
    # descriptive title from the URL's own path before giving up.
    url = "https://x.com/a/gen-z-workers-sabotage-ai-rollout-backlash/"
    candidates = [("x.com", url, "x.com")]
    with patch(
        "agents.agent_linkedin_post._fetch_page_title", return_value=(None, url)
    ):
        resolved = alp._resolve_sources(candidates, {}, do_fetch=True)
    assert len(resolved) == 1
    assert resolved[0].title.startswith("x.com - Gen z workers sabotage")


def test_resolve_sources_falls_through_to_provider_title_when_slug_fails():
    # A ScienceDirect-style PII-code URL has no rescuing slug — the
    # provider's own same-call title must be the last real signal tried.
    url = "https://sciencedirect.com/science/article/abs/pii/S2666799123000436"
    candidates = [("sciencedirect.com", url, "sciencedirect.com")]
    provider_titles = {url: "A peer-reviewed study on AI content detection"}
    with patch(
        "agents.agent_linkedin_post._fetch_page_title", return_value=(None, url)
    ):
        resolved = alp._resolve_sources(candidates, provider_titles, do_fetch=True)
    assert resolved == [
        ResearchSource(
            title="sciencedirect.com - A peer-reviewed study on AI content detection",
            url=url,
        )
    ]


def test_resolve_sources_ignores_provider_title_for_unverified_url():
    # Spec 044 FR-008: a provider-titles entry for a URL that isn't one of
    # the candidates must never rescue a different source.
    url = "https://sciencedirect.com/science/article/abs/pii/S2666799123000436"
    candidates = [("sciencedirect.com", url, "sciencedirect.com")]
    provider_titles = {"https://not-this-one.com/x": "Some title"}
    with patch(
        "agents.agent_linkedin_post._fetch_page_title", return_value=(None, url)
    ):
        resolved = alp._resolve_sources(candidates, provider_titles, do_fetch=True)
    assert resolved == []


def test_resolve_sources_drops_source_with_nothing_descriptive_anywhere():
    # Spec 044 FR-011: a bare-root URL with no rescuing signal must be
    # dropped, not published as a bare domain.
    candidates = [("reddit.com", "https://reddit.com", "reddit.com")]
    with patch(
        "agents.agent_linkedin_post._fetch_page_title",
        return_value=(None, "https://reddit.com"),
    ):
        resolved = alp._resolve_sources(candidates, {}, do_fetch=True)
    assert resolved == []


def test_resolve_sources_one_source_dropping_does_not_affect_others():
    # Sources are resolved independently — one source having nothing
    # descriptive must not affect another source's own resolution.
    good_url = "https://x.com/a"
    bad_url = "https://reddit.com"
    candidates = [
        ("Good Real Title", good_url, "x.com"),
        ("reddit.com", bad_url, "reddit.com"),
    ]
    with patch(
        "agents.agent_linkedin_post._fetch_page_title", return_value=(None, bad_url)
    ):
        resolved = alp._resolve_sources(candidates, {}, do_fetch=True)
    assert resolved == [ResearchSource(title="x.com - Good Real Title", url=good_url)]


def test_resolve_sources_empty_list_returns_empty_list():
    # No candidates must not raise or spin up a thread pool for nothing.
    assert alp._resolve_sources([], {}, do_fetch=True) == []


def test_resolve_sources_returns_when_one_fetch_hangs():
    # Spec 042 amendment (2026-09-15) FR-032: a title fetch that genuinely
    # never returns must not block this function past its own per-future
    # result(timeout=...) — same executor.shutdown(wait=True) hang mechanism
    # as research_all_panelists, in the nested title-fetch pool.
    candidates = [
        ("x.com", "https://x.com/a", "x.com"),
        ("y.com", "https://y.com/b", "y.com"),
    ]
    stuck = threading.Event()

    def _side_effect(url):
        if url == "https://x.com/a":
            stuck.wait(timeout=5)  # release valve — never set within the test
            return None, url
        return "Fetched Title", url

    try:
        with (
            patch(
                "agents.agent_linkedin_post._fetch_page_title",
                side_effect=_side_effect,
            ),
            patch.object(alp, "_TITLE_FETCH_TIMEOUT_SECONDS", 0.05),
        ):
            # _resolve_sources's own per-future wait is
            # _TITLE_FETCH_TIMEOUT_SECONDS + 2 (here ~2.05s) — deadline must
            # clear that plus scheduling slack, not just the patched constant.
            resolved = _call_with_deadline(
                alp._resolve_sources, candidates, {}, do_fetch=True, deadline=4.0
            )
    finally:
        stuck.set()  # release the stuck worker so it doesn't outlive the test
    urls = {s.url for s in resolved}
    assert "https://y.com/b" in urls


def test_research_claude_success_returns_digest_and_usage():
    # A successful Claude web-search call must extract text and citations.
    provider = MagicMock(model_id="claude-sonnet-4-6")
    citation = MagicMock(url="https://example.com/c", title="C")
    text_block = MagicMock(type="text", text="Claude findings.", citations=[citation])
    response = MagicMock(content=[text_block])
    response.usage = MagicMock(input_tokens=50, output_tokens=75)
    provider.client.messages.create.return_value = response
    digest, usage = alp._research_claude(provider, "Topic: X")
    assert digest.summary == "Claude findings."
    assert digest.sources[0].url == "https://example.com/c"
    assert usage.model == "claude-sonnet-4-6"


def test_research_claude_exception_returns_none():
    # An API exception must soft-fail rather than propagate.
    provider = MagicMock(model_id="claude-sonnet-4-6")
    provider.client.messages.create.side_effect = RuntimeError("boom")
    digest, usage = alp._research_claude(provider, "Topic: X")
    assert digest is None
    assert usage is None


def test_research_claude_passes_explicit_timeout():
    # Spec 042 amendment (2026-09-15) FR-031: the SDK call itself, not just
    # the caller's own wait, must be bounded — otherwise a stalled connection
    # can block the underlying thread forever regardless of any orchestration
    # timeout wrapped around it (the root cause of a real multi-hour hang).
    provider = MagicMock(model_id="claude-sonnet-4-6")
    provider.client.messages.create.return_value = MagicMock(
        content=[MagicMock(type="text", text="x", citations=[])],
        usage=MagicMock(input_tokens=1, output_tokens=1),
    )
    alp._research_claude(provider, "Topic: X")
    _, kwargs = provider.client.messages.create.call_args
    assert kwargs["timeout"] == alp._RESEARCH_TIMEOUT_SECONDS


def test_research_grok_success_returns_digest_and_usage():
    # A successful Grok Responses-API web_search call must extract text and
    # citations via output_text / output annotations. The fetch is mocked to
    # return a descriptive title directly so this test makes no real network
    # call — the full resolution chain is covered separately above.
    provider = MagicMock(model_id="grok-4.3")
    annotation = MagicMock(url="https://example.com/e", title="E")
    content = MagicMock(annotations=[annotation])
    item = MagicMock(content=[content])
    response = MagicMock(output=[item], output_text="Grok findings.")
    response.usage = MagicMock(input_tokens=40, output_tokens=60)
    provider.client.responses.create.return_value = response
    with patch(
        "agents.agent_linkedin_post._fetch_page_title",
        return_value=("Real Page Title", "https://example.com/e"),
    ):
        digest, usage = alp._research_grok(provider, "Topic: X")
    assert digest.summary == "Grok findings."
    assert digest.sources[0].url == "https://example.com/e"
    assert digest.sources[0].title == "example.com - Real Page Title"
    assert usage.model == "grok-4.3"


def test_research_grok_empty_output_text_returns_none():
    # No output_text must be treated as a failed research attempt.
    provider = MagicMock(model_id="grok-4.3")
    provider.client.responses.create.return_value = MagicMock(output_text="")
    digest, usage = alp._research_grok(provider, "Topic: X")
    assert digest is None


def test_research_grok_exception_returns_none():
    # An API exception (e.g. the confirmed-live HTTP 410 on the deprecated Live
    # Search path) must soft-fail rather than propagate.
    provider = MagicMock(model_id="grok-4.3")
    provider.client.responses.create.side_effect = RuntimeError("410 deprecated")
    digest, usage = alp._research_grok(provider, "Topic: X")
    assert digest is None
    assert usage is None


def test_research_grok_passes_explicit_timeout():
    # Spec 042 amendment (2026-09-15) FR-031: same bounded-at-the-source
    # guarantee as Claude's — an OpenAI-compatible client accepts its own
    # per-call timeout kwarg independent of any orchestration-level wait.
    provider = MagicMock(model_id="grok-4.3")
    provider.client.responses.create.return_value = MagicMock(
        output=[], output_text="x", usage=MagicMock(input_tokens=1, output_tokens=1)
    )
    alp._research_grok(provider, "Topic: X")
    _, kwargs = provider.client.responses.create.call_args
    assert kwargs["timeout"] == alp._RESEARCH_TIMEOUT_SECONDS


# -- _research_for_provider dispatch --


def test_research_for_provider_dispatches_by_type():
    # Each concrete provider type must route to its own research implementation
    # regardless of position in the panelist list.
    gemini = GeminiProvider("gemini-2.5-flash")
    claude = ClaudeProvider("claude-sonnet-4-6")
    grok = GrokProvider("grok-4.3")
    with (
        patch(
            "agents.agent_linkedin_post._research_gemini", return_value=(None, None)
        ) as m_gemini,
        patch(
            "agents.agent_linkedin_post._research_claude", return_value=(None, None)
        ) as m_claude,
        patch(
            "agents.agent_linkedin_post._research_grok", return_value=(None, None)
        ) as m_grok,
    ):
        alp._research_for_provider(gemini, "T", None)
        alp._research_for_provider(claude, "T", None)
        alp._research_for_provider(grok, "T", None)
    m_gemini.assert_called_once()
    m_claude.assert_called_once()
    m_grok.assert_called_once()


def test_research_for_provider_unknown_type_returns_none():
    # A provider type this feature doesn't recognise must degrade cleanly.
    digest, usage, duration = alp._research_for_provider(object(), "T", None)
    assert digest is None
    assert usage is None
    assert duration >= 0.0


def test_research_for_provider_reports_its_own_wall_time():
    # Regression: the duration must be measured inside this call, not by the
    # caller's fixed-order result-collection loop (which could see 0.0s for a
    # provider that finished before the caller got around to checking it).
    with patch(
        "agents.agent_linkedin_post._research_gemini", return_value=(None, None)
    ):
        _, _, duration = alp._research_for_provider(
            GeminiProvider("gemini-2.5-flash"), "T", None
        )
    assert duration >= 0.0


# -- research_all_panelists --


def test_research_all_panelists_runs_every_slot():
    # Every panelist slot's primary provider must get its own research attempt.
    providers = _panelist_providers()
    with patch(
        "agents.agent_linkedin_post._research_for_provider",
        return_value=(ResearchDigest(summary="s", sources=[]), None, 1.5),
    ) as mock_research:
        digests, telemetries = alp.research_all_panelists(
            providers, "Topic", None, [_provider("agg")]
        )
    assert mock_research.call_count == 3
    assert len(digests) == 3
    assert all(d is not None for d in digests)
    assert len(telemetries) == 3
    assert all(t.duration_seconds == 1.5 for t in telemetries)


def test_research_all_panelists_one_failure_yields_none_for_that_slot():
    # One provider failing must not affect the others' results.
    providers = _panelist_providers()

    def _side_effect(provider, topic, angles):
        if provider.model_id == "model-b":
            return None, None, 0.5
        return ResearchDigest(summary="ok", sources=[]), None, 1.0

    with patch(
        "agents.agent_linkedin_post._research_for_provider", side_effect=_side_effect
    ):
        digests, _ = alp.research_all_panelists(
            providers, "Topic", None, [_provider("agg")]
        )
    assert digests[0] is not None
    assert digests[1] is None
    assert digests[2] is not None


def test_research_all_panelists_filters_paywalled_source():
    # Spec 042 amendment 2 FR-026: a source whose domain is already cached as
    # paywalled must be stripped from its digest before the function returns.
    providers = _panelist_providers()
    digest = ResearchDigest(
        summary="s", sources=[ResearchSource(title="T", url="https://paywalled.com/a")]
    )
    with (
        patch(
            "agents.agent_linkedin_post._research_for_provider",
            return_value=(digest, None, 1.0),
        ),
        patch(
            "agents.agent_linkedin_post._load_cached_domains",
            return_value={"paywalled.com": {"paywalled": True, "reliability": "high"}},
        ),
        patch("agents.agent_linkedin_post._classify_domains_panel") as mock_classify,
    ):
        digests, _ = alp.research_all_panelists(
            providers, "Topic", None, [_provider("agg")]
        )
    mock_classify.assert_not_called()
    assert all(d.sources == [] for d in digests)


def test_research_all_panelists_classifies_and_caches_unknown_domain():
    # An unclassified domain must go through the classification panel, get
    # saved to the cache, and be excluded this run if classified low-quality.
    providers = _panelist_providers()
    digest = ResearchDigest(
        summary="s",
        sources=[ResearchSource(title="T", url="https://sketchy.example/a")],
    )
    with (
        patch(
            "agents.agent_linkedin_post._research_for_provider",
            return_value=(digest, None, 1.0),
        ),
        patch("agents.agent_linkedin_post._load_cached_domains", return_value={}),
        patch(
            "agents.agent_linkedin_post._classify_domains_panel",
            return_value=(
                {"sketchy.example": {"paywalled": False, "reliability": "low"}},
                AgentTelemetry(
                    agent_name="Domain Classification",
                    duration_seconds=1.0,
                    iterations=1,
                ),
            ),
        ) as mock_classify,
        patch("agents.agent_linkedin_post._save_classified_domains") as mock_save,
    ):
        digests, _ = alp.research_all_panelists(
            providers, "Topic", None, [_provider("agg")]
        )
    mock_classify.assert_called_once()
    assert mock_classify.call_args.args[0] == ["sketchy.example"]
    mock_save.assert_called_once_with(
        {"sketchy.example": {"paywalled": False, "reliability": "low"}}
    )
    assert all(d.sources == [] for d in digests)


def test_research_all_panelists_includes_classification_cost_in_telemetry():
    # Regression: the domain-classification panel's own real cost was being
    # silently dropped — confirmed live, where a genuine ~90s/$0.02 panel run
    # never appeared in the run's cost summary. Its telemetry must be
    # included in the returned list, not just the per-provider research ones.
    providers = _panelist_providers()
    digest = ResearchDigest(
        summary="s",
        sources=[ResearchSource(title="T", url="https://sketchy.example/a")],
    )
    classification_tel = AgentTelemetry(
        agent_name="Domain Classification", duration_seconds=42.0, iterations=3
    )
    with (
        patch(
            "agents.agent_linkedin_post._research_for_provider",
            return_value=(digest, None, 1.0),
        ),
        patch("agents.agent_linkedin_post._load_cached_domains", return_value={}),
        patch(
            "agents.agent_linkedin_post._classify_domains_panel",
            return_value=(
                {"sketchy.example": {"paywalled": False, "reliability": "low"}},
                classification_tel,
            ),
        ),
        patch("agents.agent_linkedin_post._save_classified_domains"),
    ):
        _, telemetries = alp.research_all_panelists(
            providers, "Topic", None, [_provider("agg")]
        )
    assert classification_tel in telemetries


def test_research_all_panelists_keeps_eligible_source():
    # A domain classified as neither paywalled nor low-reliability must survive.
    providers = _panelist_providers()
    source = ResearchSource(title="T", url="https://good.example/a")
    digest = ResearchDigest(summary="s", sources=[source])
    with (
        patch(
            "agents.agent_linkedin_post._research_for_provider",
            return_value=(digest, None, 1.0),
        ),
        patch(
            "agents.agent_linkedin_post._load_cached_domains",
            return_value={"good.example": {"paywalled": False, "reliability": "high"}},
        ),
        patch("agents.agent_linkedin_post._classify_domains_panel") as mock_classify,
    ):
        digests, _ = alp.research_all_panelists(
            providers, "Topic", None, [_provider("agg")]
        )
    mock_classify.assert_not_called()
    assert digests[0].sources == [source]


def test_research_all_panelists_returns_when_one_panelist_hangs():
    # Spec 042 amendment (2026-09-15) FR-032: a panelist call that genuinely
    # never returns (e.g. a stuck connection below any SDK-level timeout)
    # must not block this function past its own per-future
    # result(timeout=...) — reproduces the real multi-hour hang, where a
    # straggler thread kept executor.shutdown(wait=True) blocked forever.
    providers = _panelist_providers()
    stuck = threading.Event()

    def _side_effect(provider, topic, angles):
        if provider.model_id == "model-b":
            stuck.wait(timeout=5)  # release valve — never set within the test
            return None, None, 5.0
        return ResearchDigest(summary="ok", sources=[]), None, 0.01

    try:
        with (
            patch(
                "agents.agent_linkedin_post._research_for_provider",
                side_effect=_side_effect,
            ),
            patch.object(alp, "_RESEARCH_TIMEOUT_SECONDS", 0.05),
        ):
            digests, _ = _call_with_deadline(
                alp.research_all_panelists,
                providers,
                "Topic",
                None,
                [_provider("agg")],
            )
    finally:
        stuck.set()  # release the stuck worker so it doesn't outlive the test
    assert digests[0] is not None
    assert digests[1] is None
    assert digests[2] is not None


# -- _panelist_research_context --


def test_panelist_research_context_with_digest_includes_findings_and_sources():
    digest = ResearchDigest(
        summary="Some findings.",
        sources=[ResearchSource(title="T", url="https://x.com")],
    )
    context = alp._panelist_research_context(digest)
    assert "Some findings." in context
    assert "https://x.com" in context


def test_panelist_research_context_without_digest_forbids_fabricated_facts():
    # FR-005: an ungrounded panelist must be told plainly not to present
    # unverified claims as researched fact.
    context = alp._panelist_research_context(None)
    assert "No web search results were available" in context


# -- _plan_angles --


def _fake_loop_output(verdict: str) -> LoopOutput:
    return LoopOutput(
        verdict=verdict,
        log=ConversationLog(loop_name="x"),
        telemetry=AgentTelemetry(
            agent_name="LinkedIn Angle Planning", duration_seconds=1.0, iterations=2
        ),
    )


def test_plan_angles_includes_mandatory_operator_angles():
    # FR-007: operator-supplied angles must be marked mandatory in the shared
    # initial_input seen by every panelist.
    providers = _panelist_providers()
    digests = [None, None, None]
    with patch("agents.agent_linkedin_post.FairParallelPanel") as mock_cls:
        mock_cls.return_value.run.return_value = _fake_loop_output("ANGLE: A\nFOCUS: b")
        alp._plan_angles("Topic", digests, ["angle one"], providers, [_provider("agg")])
    initial_input = mock_cls.return_value.run.call_args.args[0]
    assert "angle one" in initial_input
    assert "MUST" in initial_input


def test_plan_angles_embeds_each_panelists_own_digest_in_its_own_prompt():
    # Each panelist's system prompt must carry its own research, not a shared one.
    providers = _panelist_providers()
    digests = [
        ResearchDigest(summary="Findings for A", sources=[]),
        None,
        ResearchDigest(summary="Findings for C", sources=[]),
    ]
    with patch("agents.agent_linkedin_post.FairParallelPanel") as mock_cls:
        mock_cls.return_value.run.return_value = _fake_loop_output("ANGLE: A\nFOCUS: b")
        alp._plan_angles("Topic", digests, None, providers, [_provider("agg")])
    _, kwargs = mock_cls.call_args
    prompts = [p.system_prompt for p in kwargs["panelists"]]
    assert "Findings for A" in prompts[0]
    assert "No web search results were available" in prompts[1]
    assert "Findings for C" in prompts[2]


def test_plan_angles_panelist_and_aggregator_use_2500_max_tokens():
    # Spec 052: 1200 was proven too tight for a round-2 peer-reactive
    # response (live truncation on gemini-2.5-flash) — both panelist and
    # aggregator configs must use the raised budget.
    providers = _panelist_providers()
    digests = [None, None, None]
    with patch("agents.agent_linkedin_post.FairParallelPanel") as mock_cls:
        mock_cls.return_value.run.return_value = _fake_loop_output("ANGLE: A\nFOCUS: b")
        alp._plan_angles("Topic", digests, None, providers, [_provider("agg")])
    _, kwargs = mock_cls.call_args
    assert all(p.max_tokens == 2500 for p in kwargs["panelists"])
    assert kwargs["aggregator"].max_tokens == 2500


def test_plan_angles_panel_failure_returns_none():
    # FR-008: total panel failure must soft-fail, not raise.
    providers = _panelist_providers()
    with patch("agents.agent_linkedin_post.FairParallelPanel") as mock_cls:
        mock_cls.return_value.run.side_effect = RuntimeError("all panelists failed")
        result, telemetry = alp._plan_angles(
            "Topic", [None, None, None], None, providers, [_provider("agg")]
        )
    assert result is None
    assert telemetry.agent_name == "LinkedIn Angle Planning"


# -- _write_article --


def test_write_article_uses_120s_panelist_timeout():
    # FR-009: the writing panel must override the 60s class default to 120s.
    providers = _panelist_providers()
    with patch("agents.agent_linkedin_post.FairParallelPanel") as mock_cls:
        mock_cls.return_value.run.return_value = _fake_loop_output(
            "===TITLE===\nT\n===BODY===\nB\n===COMMENT===\nC?\n===NOTIFICATION===\nN"
        )
        alp._write_article(
            "Topic",
            [None, None, None],
            "ANGLE: A",
            BRIEF,
            providers,
            [_provider("agg")],
            [],
        )
    _, kwargs = mock_cls.call_args
    assert kwargs["panelist_timeout"] == 120


def test_write_article_passes_round_validator():
    # Spec 042 amendment 2 FR-028: the writing panel must be constructed with
    # the citation round_validator, not left to enforce nothing mid-round.
    providers = _panelist_providers()
    with patch("agents.agent_linkedin_post.FairParallelPanel") as mock_cls:
        mock_cls.return_value.run.return_value = _fake_loop_output(
            "===TITLE===\nT\n===BODY===\nB\n===COMMENT===\nC?\n===NOTIFICATION===\nN"
        )
        alp._write_article(
            "Topic",
            [None, None, None],
            "ANGLE: A",
            BRIEF,
            providers,
            [_provider("agg")],
            [],
        )
    _, kwargs = mock_cls.call_args
    assert kwargs["round_validator"] is alp._citation_round_validator


def test_write_article_panelist_and_aggregator_use_4000_max_tokens():
    # Spec 053: a real run's run.log showed 3000 truncating once even though
    # it already carried the file's largest budget (a full 500-800 word
    # article per round) — both panelist and aggregator configs must use the
    # raised budget.
    providers = _panelist_providers()
    with patch("agents.agent_linkedin_post.FairParallelPanel") as mock_cls:
        mock_cls.return_value.run.return_value = _fake_loop_output(
            "===TITLE===\nT\n===BODY===\nB\n===COMMENT===\nC?\n===NOTIFICATION===\nN"
        )
        alp._write_article(
            "Topic",
            [None, None, None],
            "ANGLE: A",
            BRIEF,
            providers,
            [_provider("agg")],
            [],
        )
    _, kwargs = mock_cls.call_args
    assert all(p.max_tokens == 4000 for p in kwargs["panelists"])
    assert kwargs["aggregator"].max_tokens == 4000


def test_write_article_panel_failure_returns_none():
    providers = _panelist_providers()
    with patch("agents.agent_linkedin_post.FairParallelPanel") as mock_cls:
        mock_cls.return_value.run.side_effect = RuntimeError("all panelists failed")
        sections, telemetry = alp._write_article(
            "Topic",
            [None, None, None],
            "ANGLE: A",
            BRIEF,
            providers,
            [_provider("agg")],
            [],
        )
    assert sections is None
    assert telemetry.agent_name == "LinkedIn Article Writing"


# -- _merge_sources / _build_sources_section --


def test_merge_sources_dedupes_across_digests_and_skips_none():
    d1 = ResearchDigest(
        summary="", sources=[ResearchSource(title="A", url="https://x.com/1")]
    )
    d2 = None
    d3 = ResearchDigest(
        summary="",
        sources=[
            ResearchSource(title="A dup", url="https://x.com/1"),
            ResearchSource(title="B", url="https://x.com/2"),
        ],
    )
    merged = alp._merge_sources([d1, d2, d3])
    urls = [s.url for s in merged]
    assert urls == ["https://x.com/1", "https://x.com/2"]


def test_build_sources_section_empty_list_returns_empty_string():
    assert alp._build_sources_section([]) == ""


def test_build_sources_section_lists_every_source_as_markdown_link():
    sources = [ResearchSource(title="A", url="https://x.com/1")]
    section = alp._build_sources_section(sources)
    assert "[A](https://x.com/1)" in section


def test_build_sources_section_numbers_match_list_order():
    # Spec 042 amendment 2 FR-029.4: the visible numbering must match the
    # candidates' order exactly, so it lines up with in-text [N] markers.
    sources = [
        ResearchSource(title="First", url="https://x.com/1"),
        ResearchSource(title="Second", url="https://x.com/2"),
    ]
    section = alp._build_sources_section(sources)
    assert section.splitlines()[2].startswith("1. ")
    assert section.splitlines()[3].startswith("2. ")


# -- _build_citable_sources_block / _count_citations_per_section --


def test_build_citable_sources_block_empty_list_returns_empty_string():
    # No candidates at all must produce no block — nothing for the writer to
    # cite, so the prompt shouldn't imply otherwise.
    assert alp._build_citable_sources_block([]) == ""


def test_build_citable_sources_block_numbers_from_one():
    # FR-027: the citable list must be 1-based and stable, matching the
    # numbering the writer is told to cite against.
    sources = [
        ResearchSource(title="First", url="https://x.com/1"),
        ResearchSource(title="Second", url="https://x.com/2"),
    ]
    block = alp._build_citable_sources_block(sources)
    assert "[1] First (https://x.com/1)" in block
    assert "[2] Second (https://x.com/2)" in block


def test_count_citations_per_section_splits_on_h2_headings():
    # Each markdown H2 section is counted independently, so a validator can
    # tell a compliant section from one that over-cites.
    text = "## First\nCites [1] and [2] here.\n\n## Second\nCites [3] only."
    assert alp._count_citations_per_section(text) == [0, 2, 1]


# -- _citation_round_validator (Spec 042 amendment 2 FR-028) --


def test_citation_round_validator_flags_section_over_limit():
    # FR-028: a body section citing more than the per-section limit must
    # produce feedback for that panelist, naming the limit so it can comply.
    verdict = (
        "===TITLE===\nT\n===EXECUTIVE_SUMMARY===\nS\n===BODY===\n"
        "## Angle One\nCites [1], [2], and [3] — too many.\n"
        "===COMMENT===\nC?\n===NOTIFICATION===\nN"
    )
    feedback = alp._citation_round_validator({"pa": verdict})
    assert "pa" in feedback
    assert "2" in feedback["pa"]


def test_citation_round_validator_silent_when_within_limit():
    # A compliant panelist must get no feedback at all — the validator should
    # never nag a panelist that's already within the per-section limit.
    verdict = (
        "===TITLE===\nT\n===EXECUTIVE_SUMMARY===\nS\n===BODY===\n"
        "## Angle One\nCites [1] and [2] only.\n"
        "===COMMENT===\nC?\n===NOTIFICATION===\nN"
    )
    assert alp._citation_round_validator({"pa": verdict}) == {}


# -- _extract_and_renumber_citations (Spec 042 amendment 2 FR-029) --

_FIVE_CANDIDATES = [
    ResearchSource(title=f"S{i}", url=f"https://x.com/{i}") for i in range(1, 6)
]


def test_extract_and_renumber_citations_basic_renumbering():
    # SC-014: citing [2] then [5] (skipping [1]) must renumber to [1] then [2]
    # in the final text, matching the Sources list built from the same order.
    body = "First claim [2]. Second claim [5]."
    new_summary, new_body, sources = alp._extract_and_renumber_citations(
        "", body, _FIVE_CANDIDATES
    )
    assert "[1]" in new_body and "[2]" in new_body
    assert "[5]" not in new_body
    assert [s.url for s in sources] == ["https://x.com/2", "https://x.com/5"]


def test_extract_and_renumber_citations_strips_invalid_index():
    # SC-014: a citation number outside the candidate range must be stripped
    # entirely from the text, not left dangling or crash the pipeline.
    body = "Valid claim [2]. Bogus claim [99]."
    _, new_body, sources = alp._extract_and_renumber_citations(
        "", body, _FIVE_CANDIDATES
    )
    assert "[99]" not in new_body
    assert "[1]" in new_body
    assert len(sources) == 1


def test_extract_and_renumber_citations_caps_at_max_total():
    # SC-015: more than _MAX_TOTAL_CITATIONS distinct valid citations must be
    # truncated to the first N by first-appearance order.
    many_candidates = [
        ResearchSource(title=f"S{i}", url=f"https://x.com/{i}") for i in range(1, 20)
    ]
    body = " ".join(f"Claim [{i}]." for i in range(1, 18))
    _, new_body, sources = alp._extract_and_renumber_citations(
        "", body, many_candidates
    )
    assert len(sources) == alp._MAX_TOTAL_CITATIONS
    assert f"[{alp._MAX_TOTAL_CITATIONS}]" in new_body
    assert f"[{alp._MAX_TOTAL_CITATIONS + 1}]" not in new_body


def test_extract_and_renumber_citations_considers_summary_before_body():
    # A citation appearing first in the summary must be numbered [1], even if
    # the same source is cited again later in the body.
    summary = "Overview references [3] directly."
    body = "Body also cites [3] and introduces [1]."
    new_summary, new_body, sources = alp._extract_and_renumber_citations(
        summary, body, _FIVE_CANDIDATES
    )
    assert "[1]" in new_summary
    assert sources[0].url == "https://x.com/3"


def test_extract_and_renumber_citations_no_citations_yields_empty_sources():
    # No [N] markers anywhere must produce an empty Sources list, not an
    # error or a spurious entry.
    _, _, sources = alp._extract_and_renumber_citations("", "No citations here.", [])
    assert sources == []


# -- DuckDB domain cache (Spec 042 amendment 2 FR-025) --


def test_domain_cache_round_trip(tmp_path, monkeypatch):
    # A saved classification must be loadable afterward, from a fresh
    # connection, exactly as written.
    monkeypatch.setattr(alp, "_DOMAIN_CACHE_PATH", str(tmp_path / "cache.duckdb"))
    alp._save_classified_domains(
        {"nytimes.com": {"paywalled": True, "reliability": "high"}}
    )
    loaded = alp._load_cached_domains({"nytimes.com", "unknown.com"})
    assert loaded == {"nytimes.com": {"paywalled": True, "reliability": "high"}}


def test_load_cached_domains_empty_set_returns_empty_dict():
    # An empty query set must short-circuit rather than open a DB connection.
    assert alp._load_cached_domains(set()) == {}


def test_save_classified_domains_empty_dict_is_a_noop(tmp_path, monkeypatch):
    # Saving nothing must not even create the cache file — avoids an empty
    # DuckDB file appearing on disk for runs with no new domains to classify.
    monkeypatch.setattr(alp, "_DOMAIN_CACHE_PATH", str(tmp_path / "cache.duckdb"))
    alp._save_classified_domains({})
    assert not (tmp_path / "cache.duckdb").exists()


# -- _classify_domains_panel (Spec 042 amendment 2 FR-026.2) --


def test_classify_domains_panel_empty_list_returns_empty_dict():
    # No domains to classify must skip the panel entirely, not run an empty
    # deliberation.
    result, telemetry = alp._classify_domains_panel(
        [], _panelist_providers(), [_provider("agg")]
    )
    assert result == {}
    assert telemetry.agent_name == "Domain Classification"


def test_classify_domains_panel_uses_panel_timeout_and_iterations():
    # FR-026.2: the classification panel must use its own dedicated timeout
    # and iteration count, not whatever FairParallelPanel defaults to.
    with patch("agents.agent_linkedin_post.FairParallelPanel") as mock_cls:
        mock_cls.return_value.run.return_value = _fake_loop_output(
            '{"a.com": {"paywalled": false, "reliability": "high"}}'
        )
        alp._classify_domains_panel(
            ["a.com"], _panelist_providers(), [_provider("agg")]
        )
    _, kwargs = mock_cls.call_args
    assert kwargs["panelist_timeout"] == 90
    assert kwargs["iterations"] == 3


def test_classify_domains_panel_panelist_and_aggregator_use_2000_max_tokens():
    # Spec 053: a real run's run.log showed 1000 truncating 3 times in one
    # run (tighter than Angle Planning's already-proven-too-tight 1200, and
    # one more round) — both panelist and aggregator configs must use the
    # raised budget.
    with patch("agents.agent_linkedin_post.FairParallelPanel") as mock_cls:
        mock_cls.return_value.run.return_value = _fake_loop_output(
            '{"a.com": {"paywalled": false, "reliability": "high"}}'
        )
        alp._classify_domains_panel(
            ["a.com"], _panelist_providers(), [_provider("agg")]
        )
    _, kwargs = mock_cls.call_args
    assert all(p.max_tokens == 2000 for p in kwargs["panelists"])
    assert kwargs["aggregator"].max_tokens == 2000


def test_classify_domains_panel_parses_verdict_json():
    # A well-formed verdict must translate directly into the classification
    # dict callers rely on for filtering.
    with patch("agents.agent_linkedin_post.FairParallelPanel") as mock_cls:
        mock_cls.return_value.run.return_value = _fake_loop_output(
            '{"a.com": {"paywalled": true, "reliability": "low"}}'
        )
        result, _ = alp._classify_domains_panel(
            ["a.com"], _panelist_providers(), [_provider("agg")]
        )
    assert result == {"a.com": {"paywalled": True, "reliability": "low"}}


def test_classify_domains_panel_returns_real_telemetry_on_success():
    # Regression: the panel's own AgentTelemetry (and its real cost) must be
    # returned, not discarded — this was silently dropped before being caught
    # live (a real ~90s/$0.02 panel run never appeared in the cost summary).
    real_tel = AgentTelemetry(
        agent_name="Domain Classification", duration_seconds=42.0, iterations=3
    )
    loop_output = LoopOutput(
        verdict='{"a.com": {"paywalled": true, "reliability": "low"}}',
        log=ConversationLog(loop_name="x"),
        telemetry=real_tel,
    )
    with patch("agents.agent_linkedin_post.FairParallelPanel") as mock_cls:
        mock_cls.return_value.run.return_value = loop_output
        _, telemetry = alp._classify_domains_panel(
            ["a.com"], _panelist_providers(), [_provider("agg")]
        )
    assert telemetry is real_tel


def test_classify_domains_panel_fails_open_on_panel_exception():
    # SC-013: total panel failure must return {} (fail open), never raise —
    # the run must still be able to proceed with unclassified domains.
    with patch("agents.agent_linkedin_post.FairParallelPanel") as mock_cls:
        mock_cls.return_value.run.side_effect = RuntimeError("all panelists failed")
        result, telemetry = alp._classify_domains_panel(
            ["a.com"], _panelist_providers(), [_provider("agg")]
        )
    assert result == {}
    assert telemetry.agent_name == "Domain Classification"


def test_classify_domains_panel_fails_open_on_invalid_json():
    # A verdict that isn't valid JSON must also fail open, not crash the run.
    with patch("agents.agent_linkedin_post.FairParallelPanel") as mock_cls:
        mock_cls.return_value.run.return_value = _fake_loop_output("not json at all")
        result, _ = alp._classify_domains_panel(
            ["a.com"], _panelist_providers(), [_provider("agg")]
        )
    assert result == {}


def test_classify_domains_panel_skips_entries_with_bad_reliability_value():
    # A reliability value other than "high"/"low" must be rejected per-domain
    # rather than silently accepted or crashing the whole parse.
    with patch("agents.agent_linkedin_post.FairParallelPanel") as mock_cls:
        mock_cls.return_value.run.return_value = _fake_loop_output(
            '{"a.com": {"paywalled": false, "reliability": "medium"}}'
        )
        result, _ = alp._classify_domains_panel(
            ["a.com"], _panelist_providers(), [_provider("agg")]
        )
    assert result == {}


# -- _classify_domains_panel plain lines (Spec 058, domain_classification) --


def _classify(reply, domains):
    with patch("agents.agent_linkedin_post.FairParallelPanel") as mock_cls:
        mock_cls.return_value.run.return_value = _fake_loop_output(reply)
        result, _ = alp._classify_domains_panel(
            domains, _panelist_providers(), [_provider("agg")]
        )
    return result


def test_domain_classification_parses_one_line_per_domain():
    # Spec 058 FR-004: the canonical "domain: paywalled|free, high|low" lines must
    # translate into the classification dict callers rely on.
    result = _classify(
        "nytimes.com: paywalled, high\nsome-blog.com: free, low",
        ["nytimes.com", "some-blog.com"],
    )
    assert result == {
        "nytimes.com": {"paywalled": True, "reliability": "high"},
        "some-blog.com": {"paywalled": False, "reliability": "low"},
    }


def test_domain_classification_tolerates_bullets_case_spacing_and_order():
    # Spec 058 FR-004/FR-005: bullets, bold, odd case, extra spaces and reversed word
    # order must all read the same.
    reply = (
        "- nytimes.com:  Paywalled ,  HIGH\n"
        "* **some-blog.com**: low, free\n"
        "  other.org : FREE,high"
    )
    result = _classify(reply, ["nytimes.com", "some-blog.com", "other.org"])
    assert result["nytimes.com"] == {"paywalled": True, "reliability": "high"}
    assert result["some-blog.com"] == {"paywalled": False, "reliability": "low"}
    assert result["other.org"] == {"paywalled": False, "reliability": "high"}


def test_domain_classification_absent_domain_gets_default_and_is_named(caplog):
    # Spec 058 FR-004/FR-007: a domain with no readable line stays unclassified
    # (today's default) and the WARNING names that domain, not the whole panel.
    with caplog.at_level(logging.WARNING):
        result = _classify("a.com: free, high\nb.com: ???", ["a.com", "b.com"])
    assert "b.com" not in result
    assert result["a.com"] == {"paywalled": False, "reliability": "high"}
    assert any("b.com" in r.getMessage() for r in caplog.records)


def test_domain_classification_ignores_domains_that_were_not_asked_for():
    # Spec 058: a line for a domain outside the requested list must not enter the
    # cache, since prose lines can look like "word.word: text".
    result = _classify("a.com: free, high\ne.g: paywalled, low", ["a.com"])
    assert list(result) == ["a.com"]


def test_domain_classification_legacy_json_is_still_accepted():
    # Spec 058 FR-009: the pre-058 JSON reply keeps working.
    result = _classify(
        '{"a.com": {"paywalled": true, "reliability": "low"}}', ["a.com"]
    )
    assert result == {"a.com": {"paywalled": True, "reliability": "low"}}


def test_domain_classification_prompts_have_no_tags_or_json():
    # Spec 058 FR-001/FR-004: the prompts ask for plain lines, with no <verdict> tags
    # and no JSON example.
    for prompt in (
        alp._DOMAIN_CLASSIFIER_SYSTEM,
        alp._DOMAIN_CLASSIFIER_AGGREGATOR_SYSTEM,
    ):
        assert "<verdict>" not in prompt
        assert "JSON" not in prompt
    assert "paywalled" in alp._DOMAIN_CLASSIFIER_SYSTEM
    assert "PICK:" in alp._DOMAIN_CLASSIFIER_AGGREGATOR_SYSTEM


def test_domain_classification_panel_gets_its_own_format_reminder():
    # Spec 058 FR-008a: the retry reminder must describe the one-line-per-domain format.
    with patch("agents.agent_linkedin_post.FairParallelPanel") as mock_cls:
        mock_cls.return_value.run.return_value = _fake_loop_output("a.com: free, high")
        alp._classify_domains_panel(
            ["a.com"], _panelist_providers(), [_provider("agg")]
        )
    reminder = mock_cls.call_args.kwargs["format_reminder"]
    assert "one line per domain" in reminder


# -- _assemble_article --


def test_assemble_article_includes_disclosure_and_omits_empty_sources():
    sections = {"TITLE": "T", "BODY": "Body text.", "COMMENT": "Question?"}
    article = alp._assemble_article(
        sections, [], RunTelemetry(), researchers=["Claude"]
    )
    assert "independently researched" in article
    assert "## Sources" not in article


def test_assemble_article_includes_sources_section_when_present():
    sections = {"TITLE": "T", "BODY": "Body text.", "COMMENT": "Question?"}
    sources = [ResearchSource(title="A", url="https://x.com/1")]
    article = alp._assemble_article(
        sections, sources, RunTelemetry(), researchers=["Claude"]
    )
    assert "## Sources" in article
    assert "https://x.com/1" in article


def test_assemble_article_places_executive_summary_after_title_before_body():
    # FR-020/SC-008: when the writer panel supplies EXECUTIVE_SUMMARY, it must
    # appear as its own heading right after the title and before the body.
    sections = {
        "TITLE": "T",
        "EXECUTIVE_SUMMARY": "The short version of the whole argument.",
        "BODY": "Body text.",
        "COMMENT": "Question?",
    }
    article = alp._assemble_article(
        sections, [], RunTelemetry(), researchers=["Claude"]
    )
    assert article.index("## Executive Summary") > article.index("# T")
    assert article.index("The short version") > article.index("## Executive Summary")
    assert article.index("Body text.") > article.index("The short version")


def test_assemble_article_omits_executive_summary_heading_when_absent():
    # SC-009: no EXECUTIVE_SUMMARY key at all must not publish a blank heading.
    sections = {"TITLE": "T", "BODY": "Body text.", "COMMENT": "Question?"}
    article = alp._assemble_article(
        sections, [], RunTelemetry(), researchers=["Claude"]
    )
    assert "## Executive Summary" not in article


def test_assemble_article_omits_executive_summary_heading_when_blank():
    # SC-009: a present-but-empty/whitespace EXECUTIVE_SUMMARY is treated the
    # same as absent — never publish a heading with nothing under it.
    sections = {
        "TITLE": "T",
        "EXECUTIVE_SUMMARY": "   ",
        "BODY": "Body text.",
        "COMMENT": "Question?",
    }
    article = alp._assemble_article(
        sections, [], RunTelemetry(), researchers=["Claude"]
    )
    assert "## Executive Summary" not in article


def test_assemble_article_moves_metrics_and_disclosure_to_behind_the_scenes():
    # FR-022/SC-010: Pipeline Metrics and the disclosure must land inside the
    # Behind the Scenes section, at the bottom, not near the top of the article.
    sections = {"TITLE": "T", "BODY": "Body text.", "COMMENT": "Question?"}
    telemetry = RunTelemetry()
    article = alp._assemble_article(sections, [], telemetry, researchers=["Claude"])
    behind_scenes_index = article.index("Behind the Scenes")
    assert article.index("Pipeline Execution Metrics") > behind_scenes_index
    assert article.index("independently researched") > behind_scenes_index


def test_assemble_article_metrics_and_disclosure_no_longer_lead_the_article():
    # Regression guard for the specific bug being fixed: these two lines used to
    # sit immediately after the title — confirm they no longer come before the
    # body/Executive Summary content.
    sections = {
        "TITLE": "T",
        "EXECUTIVE_SUMMARY": "Summary text.",
        "BODY": "Body text.",
        "COMMENT": "Question?",
    }
    article = alp._assemble_article(
        sections, [], RunTelemetry(), researchers=["Claude"]
    )
    assert article.index("Summary text.") < article.index("Pipeline Execution Metrics")
    assert article.index("Body text.") < article.index("independently researched")


def test_assemble_article_full_section_order():
    # FR-023: end-to-end ordering — title, summary, body/closing, sources,
    # behind-the-scenes (metrics + disclosure last) — exactly in that order.
    sections = {
        "TITLE": "T",
        "EXECUTIVE_SUMMARY": "Summary text.",
        "BODY": "Body text.",
        "COMMENT": "Question?",
    }
    sources = [ResearchSource(title="A", url="https://x.com/1")]
    article = alp._assemble_article(
        sections, sources, RunTelemetry(), researchers=["Claude"]
    )
    indices = [
        article.index("# T"),
        article.index("## Executive Summary"),
        article.index("Body text."),
        article.index("## Sources"),
        article.index("Behind the Scenes"),
        article.index("Pipeline Execution Metrics"),
        article.index("independently researched"),
    ]
    assert indices == sorted(indices)


# -- _assemble_report (Spec 046: neutral, unbranded assembly) --


def test_assemble_report_neutral_title_fallback_when_title_empty():
    # FR-005: an empty writer TITLE must fall back to a neutral title, never
    # the Gata-branded "Gata's Panel Weighs In" default used by branded mode.
    sections = {"BODY": "Body text."}
    report = alp._assemble_report(
        sections, [], RunTelemetry(), "Some Topic", researchers=["Claude"]
    )
    assert "# Research Report: Some Topic" in report


def test_assemble_report_uses_writer_title_when_present():
    # A real writer-supplied title must still win over the neutral fallback.
    sections = {"TITLE": "A Real Title", "BODY": "Body text."}
    report = alp._assemble_report(
        sections, [], RunTelemetry(), "Some Topic", researchers=["Claude"]
    )
    assert "# A Real Title" in report


def test_assemble_report_omits_gata_branding():
    # FR-005: "fully neutral" means no Gata references, no closing/subscribe
    # block, and no "Behind the Scenes" tech-stack promo at all.
    sections = {"TITLE": "T", "BODY": "Body text.", "COMMENT": "Question?"}
    report = alp._assemble_report(
        sections, [], RunTelemetry(), "T", researchers=["Claude"]
    )
    assert "Gata" not in report
    assert "gata.the.reporter" not in report
    assert "Behind the Scenes" not in report


def test_assemble_report_keeps_metrics_and_disclosure():
    # FR-005: the factual metrics line and AI-authorship disclosure are
    # informational, not promotional — they stay even in neutral mode.
    sections = {"TITLE": "T", "BODY": "Body text."}
    report = alp._assemble_report(
        sections, [], RunTelemetry(), "T", researchers=["Claude"]
    )
    assert "Pipeline Execution Metrics" in report
    assert "independently researched" in report


def test_assemble_report_includes_sources_section_when_present():
    # A neutral report must still cite real sources — omitting them would be
    # less credible, not more neutral.
    sections = {"TITLE": "T", "BODY": "Body text."}
    sources = [ResearchSource(title="A", url="https://x.com/1")]
    report = alp._assemble_report(
        sections, sources, RunTelemetry(), "T", researchers=["Claude"]
    )
    assert "## Sources" in report
    assert "https://x.com/1" in report


def test_assemble_report_omits_sources_heading_when_empty():
    # An empty source list must not publish a blank Sources heading, same
    # discipline as the branded assembly path.
    sections = {"TITLE": "T", "BODY": "Body text."}
    report = alp._assemble_report(
        sections, [], RunTelemetry(), "T", researchers=["Claude"]
    )
    assert "## Sources" not in report


def test_assemble_report_places_executive_summary_after_title_before_body():
    # Section ordering must match the branded article's convention even
    # though the surrounding branding content differs.
    sections = {
        "TITLE": "T",
        "EXECUTIVE_SUMMARY": "The short version of the whole argument.",
        "BODY": "Body text.",
    }
    report = alp._assemble_report(
        sections, [], RunTelemetry(), "T", researchers=["Claude"]
    )
    assert report.index("## Executive Summary") > report.index("# T")
    assert report.index("The short version") > report.index("## Executive Summary")
    assert report.index("Body text.") > report.index("The short version")


# -- generate_linkedin_post: end-to-end soft-failure chaining --


def test_generate_linkedin_post_all_research_failure_returns_empty_and_skips_panels():
    # FR-008: total research failure must skip both panels entirely.
    providers = _panelist_providers()
    telemetry = RunTelemetry()
    with (
        patch(
            "agents.agent_linkedin_post.research_all_panelists",
            return_value=(
                [None, None, None],
                [AgentTelemetry(agent_name="r", duration_seconds=0, iterations=0)] * 3,
            ),
        ),
        patch("agents.agent_linkedin_post._plan_angles") as mock_plan,
        patch("agents.agent_linkedin_post._write_article") as mock_write,
    ):
        article, notification = alp.generate_linkedin_post(
            BRIEF, "Topic", telemetry, providers, [_provider("agg")]
        )
    assert article == ""
    assert notification == ""
    mock_plan.assert_not_called()
    mock_write.assert_not_called()


def test_generate_linkedin_post_angle_planning_failure_skips_writing():
    providers = _panelist_providers()
    telemetry = RunTelemetry()
    digest = ResearchDigest(summary="s", sources=[])
    with (
        patch(
            "agents.agent_linkedin_post.research_all_panelists",
            return_value=([digest, None, None], []),
        ),
        patch(
            "agents.agent_linkedin_post._plan_angles",
            return_value=(
                None,
                AgentTelemetry(agent_name="p", duration_seconds=0, iterations=0),
            ),
        ),
        patch("agents.agent_linkedin_post._write_article") as mock_write,
    ):
        article, notification = alp.generate_linkedin_post(
            BRIEF, "Topic", telemetry, providers, [_provider("agg")]
        )
    assert article == ""
    mock_write.assert_not_called()


def test_generate_linkedin_post_full_success_assembles_article():
    providers = _panelist_providers()
    telemetry = RunTelemetry()
    digest = ResearchDigest(
        summary="s", sources=[ResearchSource(title="A", url="https://x.com/1")]
    )
    sections = {
        "TITLE": "A Real Title",
        "BODY": "Real body citing [1] a source.",
        "COMMENT": "Question?",
        "NOTIFICATION": "Read this.",
    }
    with (
        patch(
            "agents.agent_linkedin_post.research_all_panelists",
            return_value=([digest, digest, digest], []),
        ),
        patch(
            "agents.agent_linkedin_post._plan_angles",
            return_value=(
                "ANGLE: A\nFOCUS: b",
                AgentTelemetry(agent_name="p", duration_seconds=0, iterations=1),
            ),
        ),
        patch(
            "agents.agent_linkedin_post._write_article",
            return_value=(
                sections,
                AgentTelemetry(agent_name="w", duration_seconds=0, iterations=1),
            ),
        ),
    ):
        article, notification = alp.generate_linkedin_post(
            BRIEF, "Topic", telemetry, providers, [_provider("agg")]
        )
    assert "A Real Title" in article
    assert "https://x.com/1" in article
    assert notification == "Read this."


def test_generate_linkedin_post_branded_false_produces_neutral_article():
    # Spec 046 FR-004/FR-005: branded=False must route through _assemble_report,
    # never producing Gata branding, even though every other stage is identical.
    providers = _panelist_providers()
    telemetry = RunTelemetry()
    digest = ResearchDigest(
        summary="s", sources=[ResearchSource(title="A", url="https://x.com/1")]
    )
    sections = {
        "TITLE": "A Real Title",
        "BODY": "Real body citing [1] a source.",
        "COMMENT": "Question?",
        "NOTIFICATION": "Read this.",
    }
    with (
        patch(
            "agents.agent_linkedin_post.research_all_panelists",
            return_value=([digest, digest, digest], []),
        ),
        patch(
            "agents.agent_linkedin_post._plan_angles",
            return_value=(
                "ANGLE: A\nFOCUS: b",
                AgentTelemetry(agent_name="p", duration_seconds=0, iterations=1),
            ),
        ),
        patch(
            "agents.agent_linkedin_post._write_article",
            return_value=(
                sections,
                AgentTelemetry(agent_name="w", duration_seconds=0, iterations=1),
            ),
        ),
    ):
        article, notification = alp.generate_linkedin_post(
            BRIEF, "Topic", telemetry, providers, [_provider("agg")], branded=False
        )
    assert "A Real Title" in article
    assert "Gata" not in article
    assert "Behind the Scenes" not in article
    # FR-006: the writer's NOTIFICATION is still returned to the caller — the
    # caller (run_pipeline), not this function, decides whether to discard it.
    assert notification == "Read this."


def test_generate_linkedin_post_branded_default_true_unchanged():
    # Regression guard: omitting `branded` must keep producing today's exact
    # Gata-branded article — this feature must not alter existing callers.
    providers = _panelist_providers()
    telemetry = RunTelemetry()
    digest = ResearchDigest(summary="s", sources=[])
    sections = {
        "TITLE": "A Real Title",
        "BODY": "Body.",
        "COMMENT": "Question?",
        "NOTIFICATION": "Read this.",
    }
    with (
        patch(
            "agents.agent_linkedin_post.research_all_panelists",
            return_value=([digest, digest, digest], []),
        ),
        patch(
            "agents.agent_linkedin_post._plan_angles",
            return_value=(
                "ANGLE: A\nFOCUS: b",
                AgentTelemetry(agent_name="p", duration_seconds=0, iterations=1),
            ),
        ),
        patch(
            "agents.agent_linkedin_post._write_article",
            return_value=(
                sections,
                AgentTelemetry(agent_name="w", duration_seconds=0, iterations=1),
            ),
        ),
    ):
        article, _ = alp.generate_linkedin_post(
            BRIEF, "Topic", telemetry, providers, [_provider("agg")]
        )
    assert "Behind the Scenes" in article


def test_generate_linkedin_post_strips_empty_angle_strings():
    # Edge case: empty/whitespace-only --angle entries must be dropped, not
    # passed through to the panels as if they were real angles.
    providers = _panelist_providers()
    telemetry = RunTelemetry()
    with patch(
        "agents.agent_linkedin_post.research_all_panelists",
        return_value=([None, None, None], []),
    ) as mock_research:
        alp.generate_linkedin_post(
            BRIEF, "Topic", telemetry, providers, [_provider("agg")], angles=["  ", ""]
        )
    call_angles = mock_research.call_args.args[2]
    assert call_angles is None


# ---------------------------------------------------------------------------
# research checkpoint (fix: paid research must survive a later failure)
# ---------------------------------------------------------------------------


def _digests_with_sources():
    return [
        ResearchDigest(
            summary="finding A",
            sources=[ResearchSource(title="Page A", url="https://a.example/x")],
        ),
        None,
        ResearchDigest(summary="finding C", sources=[]),
    ]


def test_research_is_saved_even_when_angle_planning_fails(tmp_path):
    # A run lost $0.42 of paid research because a later stage failed and nothing was
    # kept; the research digests must be on disk before angle planning starts.
    providers = _panelist_providers()
    with (
        patch(
            "agents.agent_linkedin_post.research_all_panelists",
            return_value=(_digests_with_sources(), []),
        ),
        patch(
            "agents.agent_linkedin_post._plan_angles",
            return_value=(
                None,
                AgentTelemetry(agent_name="p", duration_seconds=0, iterations=0),
            ),
        ),
    ):
        article, _ = alp.generate_linkedin_post(
            BRIEF,
            "Topic",
            RunTelemetry(),
            providers,
            [_provider("agg")],
            checkpoint_dir=tmp_path,
        )
    assert article == ""
    saved = json.loads((tmp_path / "linkedin_research.json").read_text())
    assert [d["provider"] for d in saved] == ["model-a", "model-b", "model-c"]
    assert saved[0]["summary"] == "finding A"
    assert saved[0]["sources"] == [{"title": "Page A", "url": "https://a.example/x"}]
    assert saved[1]["summary"] is None
    assert saved[1]["sources"] == []


def test_no_checkpoint_is_written_without_a_directory(tmp_path, monkeypatch):
    # By default nothing is written, so existing callers behave exactly as before.
    monkeypatch.chdir(tmp_path)
    providers = _panelist_providers()
    with patch(
        "agents.agent_linkedin_post.research_all_panelists",
        return_value=([None, None, None], []),
    ):
        alp.generate_linkedin_post(
            BRIEF, "Topic", RunTelemetry(), providers, [_provider("agg")]
        )
    assert not list(tmp_path.iterdir())


def test_a_failing_checkpoint_write_never_breaks_the_run(tmp_path):
    # Saving the checkpoint is best effort: when the target cannot be written the run
    # carries on instead of failing for a convenience file.
    blocker = tmp_path / "not_a_directory"
    blocker.write_text("x")
    providers = _panelist_providers()
    with (
        patch(
            "agents.agent_linkedin_post.research_all_panelists",
            return_value=(_digests_with_sources(), []),
        ),
        patch(
            "agents.agent_linkedin_post._plan_angles",
            return_value=(
                None,
                AgentTelemetry(agent_name="p", duration_seconds=0, iterations=0),
            ),
        ),
    ):
        article, _ = alp.generate_linkedin_post(
            BRIEF,
            "Topic",
            RunTelemetry(),
            providers,
            [_provider("agg")],
            checkpoint_dir=blocker / "sub",
        )
    assert article == ""


# ---------------------------------------------------------------------------
# Spec 042 amendment 2026-11-30: Gemini redirect links and an accurate disclosure
# ---------------------------------------------------------------------------

_WRAPPER = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/AB12"
_WRAPPER_2 = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/CD34"
_DESTINATION = "https://blog.redis.io/llm-router-architecture-best-practices/"


def _redirect_response(status: int, location: str | None = None) -> httpx.Response:
    headers = {"location": location} if location else {}
    return httpx.Response(status, headers=headers)


def test_resolve_redirect_link_returns_the_declared_destination_without_following():
    # FR-035: the destination is read from Google's own redirect, without visiting
    # the destination, so a slow or bot-gated site cannot hide its address.
    with patch(
        "agents.agent_linkedin_post.httpx.get",
        return_value=_redirect_response(302, _DESTINATION),
    ) as mock_get:
        assert alp._resolve_redirect_link(_WRAPPER) == _DESTINATION
    assert mock_get.call_args.kwargs["follow_redirects"] is False
    assert mock_get.call_args.kwargs["timeout"] == alp._TITLE_FETCH_TIMEOUT_SECONDS


@pytest.mark.parametrize(
    "response",
    [
        _redirect_response(200),
        _redirect_response(302),
        _redirect_response(302, _WRAPPER_2),
        _redirect_response(302, "/relative/path"),
        _redirect_response(302, "ftp://files.example/a"),
        _redirect_response(404, _DESTINATION),
    ],
)
def test_resolve_redirect_link_rejects_replies_without_a_usable_destination(response):
    # FR-035: anything but a redirect to an outside web address means the
    # destination is unknown, so the link must not be published.
    with patch("agents.agent_linkedin_post.httpx.get", return_value=response):
        assert alp._resolve_redirect_link(_WRAPPER) is None


def test_resolve_redirect_link_never_raises_on_a_network_error():
    # A network failure while resolving must cost one source, not the whole run.
    with patch(
        "agents.agent_linkedin_post.httpx.get", side_effect=httpx.ConnectError("down")
    ):
        assert alp._resolve_redirect_link(_WRAPPER) is None


def _resolve_wrappers(destinations, candidates, titles=None, fetched=None):
    with (
        patch(
            "agents.agent_linkedin_post._resolve_redirect_link",
            side_effect=destinations.get,
        ),
        patch(
            "agents.agent_linkedin_post._fetch_page_title",
            side_effect=lambda url: (fetched, url),
        ),
    ):
        return alp._resolve_sources(candidates, titles or {}, do_fetch=True)


def test_resolve_sources_publishes_the_destination_address_and_domain():
    # FR-034: readers must see the real website, both in the link and the title.
    resolved = _resolve_wrappers(
        {_WRAPPER: _DESTINATION},
        [("redis.io", _WRAPPER, "redis.io")],
        fetched="Router architecture best practices",
    )
    assert resolved == [
        ResearchSource(
            title="blog.redis.io - Router architecture best practices",
            url=_DESTINATION,
        )
    ]


def test_resolve_sources_never_uses_the_gemini_site_name_as_a_title():
    # Gemini supplies a bare site name ("redis.io"); on a subdomain it would look
    # descriptive and be published as the title, so it must be ignored.
    resolved = _resolve_wrappers(
        {_WRAPPER: _DESTINATION}, [("redis.io", _WRAPPER, "redis.io")]
    )
    assert resolved[0].title == "blog.redis.io - Llm router architecture best practices"


def test_resolve_sources_matches_the_provider_title_on_the_original_link():
    # Gemini lists its own titles against the redirect link, so that match must
    # still work after the published address changes.
    destination = "https://sciencedirect.com/science/pii/S2666799123000436"
    resolved = _resolve_wrappers(
        {_WRAPPER: destination},
        [("sciencedirect.com", _WRAPPER, "sciencedirect.com")],
        titles={_WRAPPER: "A peer-reviewed study on routing"},
    )
    assert resolved == [
        ResearchSource(
            title="sciencedirect.com - A peer-reviewed study on routing",
            url=destination,
        )
    ]


def test_resolve_sources_drops_and_logs_an_unresolved_redirect_link(caplog):
    # FR-035: a link whose destination is unknown cannot be judged, so it is
    # dropped even when the provider offered a title for it, and the log says so.
    with caplog.at_level(logging.WARNING):
        resolved = _resolve_wrappers(
            {},
            [("redis.io", _WRAPPER, "redis.io")],
            titles={_WRAPPER: "A real descriptive title from the provider"},
        )
    assert resolved == []
    assert _WRAPPER in caplog.text


def test_resolve_sources_keeps_a_destination_that_will_not_serve_its_title():
    # A destination that refuses or fails the title fetch is still a known address,
    # so the source survives with a title taken from its path.
    resolved = _resolve_wrappers(
        {_WRAPPER: _DESTINATION}, [("redis.io", _WRAPPER, "redis.io")]
    )
    assert [s.url for s in resolved] == [_DESTINATION]


def test_resolve_sources_lists_one_destination_once():
    # FR-034: two redirect links to the same page must not appear as two sources.
    resolved = _resolve_wrappers(
        {_WRAPPER: _DESTINATION, _WRAPPER_2: _DESTINATION},
        [("redis.io", _WRAPPER, "redis.io"), ("redis.io", _WRAPPER_2, "redis.io")],
    )
    assert len(resolved) == 1


def test_resolve_sources_uses_any_duplicate_link_that_can_title_the_page():
    # Merging duplicates must not lose the page when only the second redirect link
    # carries a usable provider title.
    destination = "https://sciencedirect.com/science/pii/S2666799123000436"
    resolved = _resolve_wrappers(
        {_WRAPPER: destination, _WRAPPER_2: destination},
        [
            ("sciencedirect.com", _WRAPPER, "sciencedirect.com"),
            ("sciencedirect.com", _WRAPPER_2, "sciencedirect.com"),
        ],
        titles={_WRAPPER_2: "A peer-reviewed study on routing"},
    )
    assert [s.url for s in resolved] == [destination]


def test_resolve_sources_does_not_resolve_ordinary_links():
    # Claude and Grok links are already real addresses and must be left alone.
    url = "https://x.com/a"
    with (
        patch("agents.agent_linkedin_post._resolve_redirect_link") as mock_resolve,
        patch(
            "agents.agent_linkedin_post._fetch_page_title",
            return_value=("Fetched Title", url),
        ),
    ):
        resolved = alp._resolve_sources([("x.com", url, "x.com")], {}, do_fetch=True)
    mock_resolve.assert_not_called()
    assert [s.url for s in resolved] == [url]


def _run_research_with_cache(tmp_path, monkeypatch, destination_reliability):
    monkeypatch.setattr(alp, "_DOMAIN_CACHE_PATH", str(tmp_path / "cache.duckdb"))
    # The verdict that silently excluded every Gemini source since 2026-08-29.
    cached = {alp._GROUNDING_REDIRECT_HOST: {"paywalled": False, "reliability": "low"}}
    if destination_reliability:
        cached["blog.redis.io"] = {
            "paywalled": False,
            "reliability": destination_reliability,
        }
    alp._save_classified_domains(cached)
    sources = _resolve_wrappers(
        {_WRAPPER: _DESTINATION}, [("redis.io", _WRAPPER, "redis.io")]
    )
    with (
        patch(
            "agents.agent_linkedin_post._research_for_provider",
            side_effect=lambda *args: (
                ResearchDigest(summary="s", sources=list(sources)),
                None,
                1.0,
            ),
        ),
        patch(
            "agents.agent_linkedin_post._classify_domains_panel",
            return_value=(
                {},
                AgentTelemetry(agent_name="c", duration_seconds=0, iterations=0),
            ),
        ) as mock_classify,
    ):
        digests, _ = alp.research_all_panelists(
            _panelist_providers(), "Topic", None, [_provider("agg")]
        )
    return digests, mock_classify


def test_redirected_source_survives_a_low_verdict_cached_for_the_redirect_host(
    tmp_path, monkeypatch
):
    # SC-022: the cached verdict on Google's redirect host must have no effect on a
    # source whose real website is acceptable.
    digests, mock_classify = _run_research_with_cache(tmp_path, monkeypatch, "high")
    mock_classify.assert_not_called()
    assert [s.url for s in digests[0].sources] == [_DESTINATION]


def test_redirected_source_is_excluded_by_its_destination_verdict(
    tmp_path, monkeypatch, caplog
):
    # SC-023: a poor destination site is still excluded, and the warning names it.
    with caplog.at_level(logging.WARNING):
        digests, _ = _run_research_with_cache(tmp_path, monkeypatch, "low")
    assert digests[0].sources == []
    assert "(blog.redis.io)" in caplog.text


def test_only_the_destination_domain_is_sent_for_classification(tmp_path, monkeypatch):
    # FR-036: the redirect host is never a source domain, so the panel is asked only
    # about the real website.
    _, mock_classify = _run_research_with_cache(tmp_path, monkeypatch, None)
    assert mock_classify.call_args.args[0] == ["blog.redis.io"]


@pytest.mark.parametrize(
    "researchers,expected",
    [
        (["Claude"], "one AI model (Claude), which performed its own web search"),
        (
            ["Claude", "Gemini"],
            "two AI models (Claude and Gemini), each performing its own web search",
        ),
        (
            ["Claude", "Gemini", "Grok"],
            "three AI models (Claude, Gemini, and Grok), each performing its own"
            " web search",
        ),
    ],
)
def test_disclosure_counts_and_names_the_researchers(researchers, expected):
    # FR-037/SC-024: the published claim must match who actually researched, and
    # must not say the researching panel and the drafting panel were the same.
    disclosure = alp._build_disclosure(researchers)
    assert expected in disclosure
    assert "same panel" not in disclosure
    assert "No human wrote this article's text." in disclosure


def _generate_with(model_ids, digests, branded=True):
    providers = [[_provider(model_id)] for model_id in model_ids]
    sections = {"TITLE": "T", "BODY": "Body citing [1].", "COMMENT": "Q?"}
    done = AgentTelemetry(agent_name="x", duration_seconds=0, iterations=1)
    with (
        patch(
            "agents.agent_linkedin_post.research_all_panelists",
            return_value=(digests, []),
        ),
        patch(
            "agents.agent_linkedin_post._plan_angles",
            return_value=("ANGLE: A\nFOCUS: b", done),
        ),
        patch(
            "agents.agent_linkedin_post._write_article",
            return_value=(dict(sections), done),
        ),
    ):
        article, _ = alp.generate_linkedin_post(
            BRIEF,
            "Topic",
            RunTelemetry(),
            providers,
            [_provider("agg")],
            branded=branded,
        )
    return article


@pytest.mark.parametrize("branded", [True, False])
def test_article_names_only_the_seats_that_returned_findings(branded):
    # FR-037: a failed researcher (Grok here) is not claimed, while one whose
    # sources were all lost (Gemini) still shaped the article and is named.
    digests = [
        ResearchDigest(
            summary="a", sources=[ResearchSource(title="A", url="https://x.com/1")]
        ),
        None,
        ResearchDigest(summary="c", sources=[]),
    ]
    article = _generate_with(
        ["claude-sonnet-5-5", "grok-4.3", "gemini-3.5-flash-lite"], digests, branded
    )
    assert "two AI models (Claude and Gemini)" in article


def test_article_names_a_provider_once_when_it_holds_two_seats():
    # Two seats on the same provider are one provider's research, not two.
    digest = ResearchDigest(summary="a", sources=[])
    article = _generate_with(
        ["gemini-3.5-flash-lite", "claude-sonnet-5-5", "gemini-3.8-flash"],
        [digest, digest, digest],
    )
    assert "two AI models (Claude and Gemini)" in article


def test_warns_when_a_researcher_keeps_no_source(caplog):
    # FR-038: losing every source of one researcher went unnoticed for weeks, so it
    # must be visible in the run log.
    with (
        patch(
            "agents.agent_linkedin_post._research_for_provider",
            return_value=(ResearchDigest(summary="s", sources=[]), None, 1.0),
        ),
        caplog.at_level(logging.WARNING),
    ):
        alp.research_all_panelists(
            _panelist_providers(), "Topic", None, [_provider("agg")]
        )
    assert "model-a returned findings but none of its sources survived" in caplog.text


def test_warns_when_the_article_has_no_sources_section(caplog):
    # FR-038: an article published without any source must be flagged to the operator.
    digest = ResearchDigest(summary="a", sources=[])
    with caplog.at_level(logging.WARNING):
        _generate_with(["claude-x", "grok-y", "gemini-z"], [digest, None, None])
    assert "no Sources section" in caplog.text


# ---------------------------------------------------------------------------
# research costs come from models.yaml (Spec 059 FR-025, FR-026)
# ---------------------------------------------------------------------------


def _price_every_provider():
    price = Price(1.0, 10.0, long=LongPrice(1000, 2.0, 20.0))
    model_catalog.activate(
        Catalog(
            {p: {"m": ModelRecord(price=price)} for p in ("claude", "gemini", "grok")}
        )
    )


def test_gemini_research_cost_counts_thinking_and_long_prices():
    # Research prompts grow long and think hard; both are billed.
    _price_every_provider()
    response = MagicMock(text="Findings.", candidates=[])
    response.usage_metadata = MagicMock(
        prompt_token_count=2000, candidates_token_count=100, thoughts_token_count=50
    )
    provider = MagicMock(model_id="m")
    provider.client.models.generate_content.return_value = response
    _, usage = alp._research_gemini(provider, "Topic: X")
    assert usage.output_tokens == 150
    assert usage.cost_usd == pytest.approx((2000 * 2.0 + 150 * 20.0) / 1e6)


def test_claude_research_cost_uses_the_long_price():
    # A search-heavy Claude prompt can cross the long-prompt threshold.
    _price_every_provider()
    block = MagicMock(type="text", text="Findings.", citations=[])
    response = MagicMock(content=[block])
    response.usage = MagicMock(input_tokens=2000, output_tokens=100)
    provider = MagicMock(model_id="m")
    provider.client.messages.create.return_value = response
    _, usage = alp._research_claude(provider, "Topic: X")
    assert usage.cost_usd == pytest.approx((2000 * 2.0 + 100 * 20.0) / 1e6)


def test_grok_research_cost_counts_reasoning_once():
    # xAI charges reasoning; whether it is already counted comes from the total.
    _price_every_provider()
    response = MagicMock(output=[], output_text="Findings.")
    response.usage = MagicMock(
        input_tokens=100,
        output_tokens=10,
        total_tokens=150,
        output_tokens_details=MagicMock(reasoning_tokens=40),
        spec=["input_tokens", "output_tokens", "total_tokens", "output_tokens_details"],
    )
    provider = MagicMock(model_id="m")
    provider.client.responses.create.return_value = response
    _, usage = alp._research_grok(provider, "Topic: X")
    assert usage.output_tokens == 50
    assert usage.cost_usd == pytest.approx((100 * 1.0 + 50 * 10.0) / 1e6)
