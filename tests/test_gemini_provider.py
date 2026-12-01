from unittest.mock import MagicMock, patch

import pytest

from core import model_catalog
from core.model_catalog import Catalog, ModelRecord, Price
from llm.gemini import GeminiProvider, compute_cost


@pytest.fixture(autouse=True)
def _prices():
    # Costs come from models.yaml, so each test states its own prices.
    model_catalog.activate(
        Catalog(
            {
                "gemini": {
                    "gemini-2.5-flash": ModelRecord(price=Price(0.3, 2.5)),
                    "gemini-image": ModelRecord(
                        kind="image", price=Price(0.5, 60.0, thinking=3.0)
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
    """Build a mock genai GenerateContentResponse."""
    resp = MagicMock()
    resp.text = text
    meta = MagicMock()
    meta.prompt_token_count = in_tok
    meta.candidates_token_count = out_tok
    resp.usage_metadata = meta
    return resp


# ---------------------------------------------------------------------------
# model_id
# ---------------------------------------------------------------------------


def test_model_id_returns_constructor_argument():
    # GeminiProvider.model_id must return exactly the constructor's model string.
    provider = GeminiProvider("gemini-2.5-flash")
    assert provider.model_id == "gemini-2.5-flash"


# ---------------------------------------------------------------------------
# generate() — happy path
# ---------------------------------------------------------------------------


def test_generate_returns_text_and_token_usage():
    # generate() must return the response text and a populated TokenUsage on success.
    provider = GeminiProvider("gemini-2.5-flash")
    fake_resp = _make_response("Gata proposes a spider diagram.", in_tok=20, out_tok=8)
    with patch("llm.gemini._get_client") as mock_client_fn:
        mock_client_fn.return_value.models.generate_content.return_value = fake_resp
        text, usage = provider.generate("system", [{"role": "user", "content": "go"}])
    assert text == "Gata proposes a spider diagram."
    assert usage.model == "gemini-2.5-flash"
    assert usage.input_tokens == 20
    assert usage.output_tokens == 8


def test_generate_raises_runtime_error_on_empty_text():
    # generate() must raise RuntimeError when the response text is empty/None (all
    # thinking tokens), so the fallback chain tries the next provider.
    provider = GeminiProvider("gemini-2.5-flash")
    fake_resp = _make_response(None)
    with patch("llm.gemini._get_client") as mock_client_fn:
        mock_client_fn.return_value.models.generate_content.return_value = fake_resp
        try:
            provider.generate("sys", [{"role": "user", "content": "q"}])
            raise AssertionError("expected RuntimeError")
        except RuntimeError as exc:
            assert "empty response text" in str(exc)


# ---------------------------------------------------------------------------
# cost calculation
# ---------------------------------------------------------------------------


def test_compute_cost_for_gemini_2_5_flash():
    # compute_cost() must use gemini-2.5-flash's current rate ($0.30/$2.50/MTok).
    cost = compute_cost("gemini-2.5-flash", 1_000_000, 1_000_000)
    assert abs(cost - 2.80) < 0.001  # $0.30 input + $2.50 output


def test_compute_cost_defaults_to_zero_for_unknown_model():
    # compute_cost() must return 0.0 for unrecognised model IDs rather than crash.
    assert compute_cost("gemini-99-mystery", 100, 50) == 0.0


# ---------------------------------------------------------------------------
# thinking tokens (Spec 059 FR-026)
# ---------------------------------------------------------------------------


def _thinking_response(thoughts):
    resp = _make_response("x", in_tok=1_000_000, out_tok=600_000)
    resp.usage_metadata.thoughts_token_count = thoughts
    return resp


def test_thinking_tokens_are_counted_once_as_output():
    # Google reports thinking separately and charges it, so costs must include it.
    with patch("llm.gemini._get_client") as mock_client_fn:
        mock_client_fn.return_value.models.generate_content.return_value = (
            _thinking_response(400_000)
        )
        _, usage = GeminiProvider("gemini-2.5-flash").generate(
            "s", [{"role": "user", "content": "q"}]
        )
    assert usage.output_tokens == 1_000_000
    assert usage.cost_usd == pytest.approx(0.3 + 2.5)


def test_image_model_thinking_is_charged_at_the_text_price():
    # Image output costs far more than thinking, which must not be billed as image.
    cost = compute_cost("gemini-image", 0, 1_000_000, 400_000)
    assert cost == pytest.approx(0.6 * 60.0 + 0.4 * 3.0)


def test_generate_reports_the_finish_reason_in_token_usage():
    # Spec 058 FR-008 (provider): Gemini's finish reason (an enum with a name) must
    # reach TokenUsage.stop_reason so MAX_TOKENS truncation is visible in the log.
    provider = GeminiProvider("gemini-2.5-flash")
    fake_resp = _make_response("cut off")
    finish = MagicMock()
    finish.name = "MAX_TOKENS"
    fake_resp.candidates = [MagicMock(finish_reason=finish)]
    with patch("llm.gemini._get_client") as mock_client_fn:
        mock_client_fn.return_value.models.generate_content.return_value = fake_resp
        _, usage = provider.generate("system", [{"role": "user", "content": "go"}])
    assert usage.stop_reason == "MAX_TOKENS"


def test_generate_stop_reason_is_none_without_candidates():
    # Spec 058: a response with no candidates must leave stop_reason as None.
    provider = GeminiProvider("gemini-2.5-flash")
    fake_resp = _make_response("fine")
    fake_resp.candidates = None
    with patch("llm.gemini._get_client") as mock_client_fn:
        mock_client_fn.return_value.models.generate_content.return_value = fake_resp
        _, usage = provider.generate("system", [{"role": "user", "content": "go"}])
    assert usage.stop_reason is None
