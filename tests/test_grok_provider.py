from unittest.mock import MagicMock, patch

import pytest

from core import model_catalog
from core.model_catalog import Catalog, LongPrice, ModelRecord, Price
from llm.grok import GrokProvider, cost_of, token_counts


@pytest.fixture(autouse=True)
def _prices():
    # Costs come from models.yaml, so each test states its own prices.
    price = Price(1.25, 2.50, long=LongPrice(200_000, 2.5, 5.0))
    record = ModelRecord(price=price, aliases=["grok-4.3-latest"])
    model_catalog.activate(Catalog({"grok": {"grok-4.3": record}}))
    yield
    model_catalog.reset()


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _make_response(text: str, in_tok: int = 10, out_tok: int = 5) -> MagicMock:
    """Build a mock openai ChatCompletion response."""
    msg = MagicMock()
    msg.content = text
    choice = MagicMock()
    choice.message = msg
    usage = MagicMock()
    usage.prompt_tokens = in_tok
    usage.completion_tokens = out_tok
    resp = MagicMock()
    resp.choices = [choice]
    resp.usage = usage
    return resp


def _make_empty_response() -> MagicMock:
    """Build a mock response with no choices (empty content list)."""
    resp = MagicMock()
    resp.choices = []
    return resp


@pytest.fixture(autouse=True)
def _reset_grok_singleton():
    # Reset the module-level client singleton between tests so patches don't leak.
    import llm.grok as grok_mod

    original = grok_mod._client
    yield
    grok_mod._client = original


# ---------------------------------------------------------------------------
# model_id
# ---------------------------------------------------------------------------


def test_model_id_returns_constructor_argument():
    # GrokProvider.model_id must return exactly the model string passed at construction.
    provider = GrokProvider("grok-3")
    assert provider.model_id == "grok-3"


# ---------------------------------------------------------------------------
# client property (Spec 042 FR-002)
# ---------------------------------------------------------------------------


def test_client_property_returns_the_same_client_get_client_uses():
    # client must expose the same singleton generate() uses via _get_client(),
    # so agents needing raw SDK access (e.g. Live Search) share one client.
    provider = GrokProvider("grok-4.3")
    with patch("llm.grok._get_client") as mock_get_client:
        mock_get_client.return_value = "fake-client"
        assert provider.client == "fake-client"


# ---------------------------------------------------------------------------
# generate() — happy path
# ---------------------------------------------------------------------------


def test_generate_returns_text_and_token_usage():
    # generate() must return the response text and a populated TokenUsage on success.
    provider = GrokProvider("grok-3")
    fake_resp = _make_response("Gata proposes a spider diagram.", in_tok=20, out_tok=8)
    with patch("llm.grok._get_client") as mock_client_fn:
        mock_client_fn.return_value.chat.completions.create.return_value = fake_resp
        text, usage = provider.generate("system", [{"role": "user", "content": "go"}])
    assert text == "Gata proposes a spider diagram."
    assert usage.model == "grok-3"
    assert usage.input_tokens == 20
    assert usage.output_tokens == 8


def test_generate_prepends_system_message():
    # generate() must inject the system prompt as the first message so Grok receives it.
    provider = GrokProvider("grok-3")
    fake_resp = _make_response("ok")
    with patch("llm.grok._get_client") as mock_client_fn:
        mock_client_fn.return_value.chat.completions.create.return_value = fake_resp
        provider.generate("be satirical", [{"role": "user", "content": "topic"}])
    call_args = mock_client_fn.return_value.chat.completions.create.call_args
    messages = call_args.kwargs["messages"]
    assert messages[0] == {"role": "system", "content": "be satirical"}
    assert messages[1] == {"role": "user", "content": "topic"}


def test_generate_passes_max_tokens_to_api():
    # generate() must forward max_tokens to the API so long outputs are not truncated.
    provider = GrokProvider("grok-3")
    fake_resp = _make_response("ok")
    with patch("llm.grok._get_client") as mock_client_fn:
        mock_client_fn.return_value.chat.completions.create.return_value = fake_resp
        provider.generate("sys", [{"role": "user", "content": "q"}], max_tokens=4096)
    call_args = mock_client_fn.return_value.chat.completions.create.call_args
    assert call_args.kwargs["max_tokens"] == 4096


# ---------------------------------------------------------------------------
# generate() — empty choices guard
# ---------------------------------------------------------------------------


def test_generate_raises_runtime_error_on_empty_choices():
    # generate() must raise RuntimeError when the API returns no choices so the
    # DualPersonaLoop fallback chain can try the next provider.
    provider = GrokProvider("grok-3")
    with patch("llm.grok._get_client") as mock_client_fn:
        mock_client_fn.return_value.chat.completions.create.return_value = (
            _make_empty_response()
        )
        with pytest.raises(RuntimeError, match="empty choices"):
            provider.generate("sys", [{"role": "user", "content": "q"}])


def test_generate_raises_runtime_error_on_none_content():
    # generate() must raise RuntimeError when choices are non-empty but message.content
    # is None (tool-use-only response), so the fallback chain tries the next provider.
    provider = GrokProvider("grok-3")
    resp = MagicMock()
    choice = MagicMock()
    choice.message.content = None
    resp.choices = [choice]
    with patch("llm.grok._get_client") as mock_client_fn:
        mock_client_fn.return_value.chat.completions.create.return_value = resp
        with pytest.raises(RuntimeError, match="empty response content"):
            provider.generate("sys", [{"role": "user", "content": "q"}])


# ---------------------------------------------------------------------------
# cost calculation
# ---------------------------------------------------------------------------


def test_generate_charges_the_recorded_price():
    # The cost report must follow models.yaml, the only source of prices.
    fake_resp = _make_response("x", in_tok=100_000, out_tok=1_000_000)
    with patch("llm.grok._get_client") as mock_client_fn:
        mock_client_fn.return_value.chat.completions.create.return_value = fake_resp
        _, usage = GrokProvider("grok-4.3-latest").generate(
            "s", [{"role": "user", "content": "q"}]
        )
    assert usage.cost_usd == pytest.approx(0.125 + 2.5)


def test_long_prompts_are_charged_at_the_higher_price():
    # xAI doubles its prices above the long-context threshold (FR-025).
    resp = _make_response("x", in_tok=1_000_000, out_tok=1_000_000)
    assert cost_of("grok-4.3", resp) == pytest.approx(7.5)


def test_generate_cost_defaults_to_zero_for_unknown_model():
    # generate() must return cost_usd=0.0 for unrecognised model IDs rather than crash.
    provider = GrokProvider("grok-99-mystery")
    fake_resp = _make_response("x", in_tok=100, out_tok=50)
    with patch("llm.grok._get_client") as mock_client_fn:
        mock_client_fn.return_value.chat.completions.create.return_value = fake_resp
        _, usage = provider.generate("s", [{"role": "user", "content": "q"}])
    assert usage.cost_usd == 0.0


# ---------------------------------------------------------------------------
# reasoning tokens (Spec 059 FR-026)
# ---------------------------------------------------------------------------


def _usage(**fields):
    resp = MagicMock()
    resp.usage = MagicMock(spec=list(fields))
    for name, value in fields.items():
        setattr(resp.usage, name, value)
    return resp


def test_chat_reasoning_tokens_are_added_to_the_output():
    # Real figures from 2026-11-30: xAI reports reasoning apart and charges it.
    resp = _usage(
        prompt_tokens=2310,
        completion_tokens=664,
        total_tokens=3473,
        completion_tokens_details=MagicMock(reasoning_tokens=499),
    )
    assert token_counts(resp) == (2310, 1163, 499)


def test_reasoning_already_in_the_output_is_not_counted_twice():
    # When the total shows the output holds the reasoning, adding it would overcharge.
    resp = _usage(
        input_tokens=100,
        output_tokens=50,
        total_tokens=150,
        output_tokens_details=MagicMock(reasoning_tokens=30),
    )
    assert token_counts(resp) == (100, 50, 30)


def test_research_reply_reasoning_reported_apart_is_added():
    # The research request's reply shape must be counted by the same rule.
    resp = _usage(
        input_tokens=100,
        output_tokens=50,
        total_tokens=180,
        output_tokens_details=MagicMock(reasoning_tokens=30),
    )
    assert token_counts(resp) == (100, 80, 30)


# ---------------------------------------------------------------------------
# provider fallback via DualPersonaLoop
# ---------------------------------------------------------------------------


def test_grok_provider_failure_falls_through_to_next_provider():
    # When GrokProvider.generate() raises, DualPersonaLoop must try the next provider
    # rather than propagating the exception — ensuring Gemini fallback works.
    from core.types import PersonaConfig, TokenUsage
    from llm.dual_loop import DualPersonaLoop

    # real GrokProvider wired to fail; mocks simulate fallback and reviewer
    grok = GrokProvider("grok-3")
    fallback = MagicMock()
    fallback.model_id = "gemini-2.5-flash"
    _fallback_usage = TokenUsage(
        model="gemini-2.5-flash", input_tokens=5, output_tokens=3, cost_usd=0.0
    )
    fallback.generate.return_value = (
        "<verdict>approved concept</verdict>",
        _fallback_usage,
    )
    reviewer = MagicMock()
    reviewer.model_id = "claude-sonnet-4-6"
    _reviewer_usage = TokenUsage(
        model="claude-sonnet-4-6", input_tokens=5, output_tokens=3, cost_usd=0.0
    )
    reviewer.generate.return_value = ("<verdict>APPROVED</verdict>", _reviewer_usage)
    proposer_cfg = PersonaConfig(
        name="Co-Satirist",
        providers=[grok, fallback],
        system_prompt="propose",
    )
    reviewer_cfg = PersonaConfig(
        name="Satirist",
        providers=[reviewer],
        system_prompt="review",
    )
    with patch("llm.grok._get_client") as mock_client_fn:
        mock_client_fn.return_value.chat.completions.create.side_effect = RuntimeError(
            "network error"
        )
        loop = DualPersonaLoop(proposer_cfg, reviewer_cfg, max_iterations=1)
        result = loop.run("initial brief")
    assert result.verdict == "approved concept"
    assert fallback.generate.call_count == 1


def test_generate_reports_the_finish_reason_in_token_usage():
    # Spec 058 FR-008 (provider): Grok's finish_reason ("length" = truncated) must
    # reach TokenUsage.stop_reason so truncation shows in the parse-failure log.
    import llm.grok as grok_mod

    resp = _make_response("cut off")
    resp.choices[0].finish_reason = "length"
    grok_mod._client = MagicMock()
    grok_mod._client.chat.completions.create.return_value = resp
    _, usage = GrokProvider("grok-4.3").generate(
        "sys", [{"role": "user", "content": "x"}]
    )
    assert usage.stop_reason == "length"


def test_generate_stop_reason_is_none_when_not_a_string():
    # Spec 058: a missing or non-string finish_reason must leave stop_reason as None.
    import llm.grok as grok_mod

    resp = _make_response("fine")
    resp.choices[0].finish_reason = None
    grok_mod._client = MagicMock()
    grok_mod._client.chat.completions.create.return_value = resp
    _, usage = GrokProvider("grok-4.3").generate(
        "sys", [{"role": "user", "content": "x"}]
    )
    assert usage.stop_reason is None
