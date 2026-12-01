from unittest.mock import MagicMock

import pytest

import llm.claude as claude_mod
from core import model_catalog
from core.model_catalog import Catalog, LongPrice, ModelRecord, Price
from llm.claude import ClaudeProvider

_EFFORT = "claude-sonnet-5-5"


@pytest.fixture(autouse=True)
def _prices():
    # Costs and effort come from models.yaml, so each test states its own facts.
    model_catalog.activate(
        Catalog(
            {
                "claude": {
                    _EFFORT: ModelRecord(price=Price(2.0, 10.0), effort=True),
                    "claude-opus-5-5": ModelRecord(price=Price(4.0, 20.0), effort=True),
                    "claude-no-effort": ModelRecord(price=Price(1.0, 5.0)),
                    "claude-long": ModelRecord(
                        price=Price(0.1, 0.5, long=LongPrice(100_000, 0.5, 2.5))
                    ),
                }
            }
        )
    )
    yield
    model_catalog.reset()


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _make_response(text: str, in_tok: int = 10, out_tok: int = 5) -> MagicMock:
    """Build a mock anthropic Message response."""
    block = MagicMock()
    block.type = "text"
    block.text = text
    usage = MagicMock()
    usage.input_tokens = in_tok
    usage.output_tokens = out_tok
    resp = MagicMock()
    resp.content = [block]
    resp.usage = usage
    resp.stop_reason = "end_turn"
    return resp


@pytest.fixture(autouse=True)
def _reset_claude_singleton():
    # Reset the module-level client singleton between tests so mocks don't leak.
    import llm.claude as claude_mod

    original = claude_mod._client
    yield
    claude_mod._client = original


# ---------------------------------------------------------------------------
# model_id
# ---------------------------------------------------------------------------


def test_model_id_returns_constructor_argument():
    # ClaudeProvider.model_id must return exactly the constructor's model string.
    provider = ClaudeProvider("claude-sonnet-4-6")
    assert provider.model_id == "claude-sonnet-4-6"


# ---------------------------------------------------------------------------
# client property (Spec 042 FR-002)
# ---------------------------------------------------------------------------


def test_client_property_returns_the_singleton_anthropic_client():
    # client must expose the same lazily-created singleton generate() uses, so
    # agents needing raw SDK access (e.g. web search tool use) share one client.
    import llm.claude as claude_mod

    provider = ClaudeProvider("claude-sonnet-4-6")
    claude_mod._client = None
    client = provider.client
    assert client is claude_mod._client
    # A second access must not create a new client.
    assert provider.client is client


# ---------------------------------------------------------------------------
# generate() — happy path
# ---------------------------------------------------------------------------


def test_generate_returns_text_and_token_usage():
    # generate() must return the response text and a populated TokenUsage on success.
    import llm.claude as claude_mod

    provider = ClaudeProvider("claude-sonnet-4-6")
    claude_mod._client = MagicMock()
    claude_mod._client.messages.create.return_value = _make_response(
        "Gata proposes a spider diagram.", in_tok=20, out_tok=8
    )
    text, usage = provider.generate("system", [{"role": "user", "content": "go"}])
    assert text == "Gata proposes a spider diagram."
    assert usage.model == "claude-sonnet-4-6"
    assert usage.input_tokens == 20
    assert usage.output_tokens == 8


def test_generate_raises_runtime_error_on_empty_content():
    # generate() must raise RuntimeError when the API returns an empty content list
    # so the fallback chain can try the next provider.
    import llm.claude as claude_mod

    provider = ClaudeProvider("claude-sonnet-4-6")
    claude_mod._client = MagicMock()
    resp = MagicMock()
    resp.content = []
    claude_mod._client.messages.create.return_value = resp
    with pytest.raises(RuntimeError, match="empty content"):
        provider.generate("sys", [{"role": "user", "content": "q"}])


# ---------------------------------------------------------------------------
# cost calculation — current, correctly priced models
# ---------------------------------------------------------------------------


def test_generate_charges_the_recorded_price():
    # The cost report must follow models.yaml, the only source of prices.
    claude_mod._client = MagicMock()
    claude_mod._client.messages.create.return_value = _make_response(
        "x", in_tok=1_000_000, out_tok=1_000_000
    )
    _, usage = ClaudeProvider(_EFFORT).generate("s", [{"role": "user", "content": "q"}])
    assert usage.cost_usd == pytest.approx(12.00)


def test_generate_charges_the_long_prompt_price_above_the_threshold():
    # A request longer than the threshold is billed at the higher price (FR-025).
    claude_mod._client = MagicMock()
    claude_mod._client.messages.create.return_value = _make_response(
        "x", in_tok=200_000, out_tok=1_000_000
    )
    _, usage = ClaudeProvider("claude-long").generate(
        "s", [{"role": "user", "content": "q"}]
    )
    assert usage.cost_usd == pytest.approx(0.1 + 2.5)


def test_generate_cost_defaults_to_zero_for_unknown_model():
    # generate() must return cost_usd=0.0 for unrecognised model IDs rather than crash.
    import llm.claude as claude_mod

    provider = ClaudeProvider("claude-99-mystery")
    claude_mod._client = MagicMock()
    claude_mod._client.messages.create.return_value = _make_response(
        "x", in_tok=100, out_tok=50
    )
    _, usage = provider.generate("s", [{"role": "user", "content": "q"}])
    assert usage.cost_usd == 0.0


# ---------------------------------------------------------------------------
# content blocks and effort (spec 054 amendment A)
# ---------------------------------------------------------------------------


def _typed_block(block_type: str, text: str = "") -> MagicMock:
    # A response content block like the SDK's: a thinking block has no .text.
    block = MagicMock(spec=["type"] if block_type == "thinking" else ["type", "text"])
    block.type = block_type
    if block_type != "thinking":
        block.text = text
    return block


def _response_with(blocks, stop_reason="end_turn", out_tok=5) -> MagicMock:
    resp = _make_response("unused", out_tok=out_tok)
    resp.content = blocks
    resp.stop_reason = stop_reason
    return resp


def _generate_with(provider, response):
    claude_mod._client = MagicMock()
    claude_mod._client.messages.create.return_value = response
    return provider.generate("s", [{"role": "user", "content": "q"}])


def test_generate_skips_a_leading_thinking_block():
    # Claude 5.5 models may start a reply with a thinking block; the answer text
    # must still be returned instead of crashing on the missing .text.
    response = _response_with(
        [_typed_block("thinking"), _typed_block("text", "ANSWER")]
    )
    text, _ = _generate_with(ClaudeProvider("claude-sonnet-5-5"), response)
    assert text == "ANSWER"


def test_generate_joins_several_text_blocks_in_order():
    # A reply split into several text blocks must come back as one string, in order.
    response = _response_with([_typed_block("text", "A"), _typed_block("text", "B")])
    text, _ = _generate_with(ClaudeProvider("claude-sonnet-5-5"), response)
    assert text == "AB"


def test_generate_without_any_text_block_raises_a_clear_error():
    # A reply with no text block (for example thinking that ran out of tokens) must
    # raise an error naming the model and stop reason so the fallback chain moves on.
    response = _response_with([_typed_block("thinking")], stop_reason="max_tokens")
    with pytest.raises(RuntimeError) as exc:
        _generate_with(ClaudeProvider("claude-sonnet-5-5"), response)
    assert "claude-sonnet-5-5" in str(exc.value)
    assert "max_tokens" in str(exc.value)


def test_generate_warns_when_the_reply_hit_max_tokens(caplog):
    # A reply cut off at max_tokens must be visible in the log, because thinking
    # tokens share the budget and a truncated answer would otherwise look normal.
    response = _response_with(
        [_typed_block("text", "cut off")], stop_reason="max_tokens"
    )
    with caplog.at_level("WARNING", logger="llm.claude"):
        text, _ = _generate_with(ClaudeProvider("claude-sonnet-5-5"), response)
    assert text == "cut off"
    assert "max_tokens" in caplog.text


def test_generate_passes_low_effort_for_models_that_support_it():
    # A provider created with effort="low" must send output_config.effort=low on
    # Sonnet 5.5, which is how the panelists keep thinking short and cheap.
    provider = ClaudeProvider("claude-sonnet-5-5", effort="low")
    _generate_with(provider, _make_response("x"))
    kwargs = claude_mod._client.messages.create.call_args.kwargs
    assert kwargs["extra_body"] == {"output_config": {"effort": "low"}}
    assert provider.effort == "low"


def test_generate_sends_no_effort_by_default():
    # Without an effort setting the request must be exactly what it was before.
    _generate_with(ClaudeProvider("claude-sonnet-5-5"), _make_response("x"))
    assert "extra_body" not in claude_mod._client.messages.create.call_args.kwargs


def test_effort_is_ignored_for_models_that_do_not_support_it():
    # Haiku 4.5 does not support the effort parameter, so asking for it must not add
    # the field (the API would reject the request).
    provider = ClaudeProvider("claude-haiku-4-5-20251001", effort="low")
    _generate_with(provider, _make_response("x"))
    assert "extra_body" not in claude_mod._client.messages.create.call_args.kwargs
    assert provider.effort is None


def test_effort_follows_the_models_record_not_its_name():
    # Any Claude model whose list says it supports effort gets it (FR-027).
    new = ModelRecord(effort=True)
    model_catalog.active().models["claude"]["claude-next-9"] = new
    assert ClaudeProvider("claude-next-9", effort="low").effort == "low"
    assert ClaudeProvider("claude-no-effort", effort="low").effort is None


def test_generate_reports_the_stop_reason_in_token_usage():
    # Spec 058 FR-008 (provider): the stop reason must reach TokenUsage so a truncated
    # reply (max_tokens) can be told apart from one that ignored the format.
    resp = _make_response("cut off")
    resp.stop_reason = "max_tokens"
    _, usage = _generate_with(ClaudeProvider("claude-sonnet-5-5"), resp)
    assert usage.stop_reason == "max_tokens"


def test_generate_stop_reason_is_none_when_not_a_string():
    # Spec 058: an absent or odd stop reason must leave stop_reason None, not crash.
    resp = _make_response("fine")
    resp.stop_reason = None
    _, usage = _generate_with(ClaudeProvider("claude-sonnet-5-5"), resp)
    assert usage.stop_reason is None
