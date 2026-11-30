from __future__ import annotations

from google import genai
from google.genai import types as genai_types

from core.types import TokenUsage
from llm.base import LLMProvider

_COST_PER_M: dict[str, tuple[float, float]] = {
    "gemini-3.8-flash": (0.75, 3.75),  # promotional rate through 2026-12-31
    "gemini-3.5-flash": (1.50, 9.00),
    "gemini-3.5-flash-lite": (0.30, 2.50),
    # From 2026-12-01 Google answers these two names with gemini-3.8-flash and
    # gemini-3.5-flash-lite, so they are priced as those replacements (spec 054
    # amendment B). The gemini-2.5-pro row follows the gemini-3.8-flash row.
    "gemini-2.5-pro": (0.75, 3.75),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "gemini-3.1-pro-preview": (2.00, 12.00),
    # Image model rates (per-million token equivalent; see spec 014)
    "gemini-3.1-flash-image-preview": (0.50, 60.00),
    "gemini-3.1-flash-image": (0.50, 60.00),
    "gemini-3-pro-image-preview": (2.00, 120.00),
    "gemini-3-pro-image": (2.00, 120.00),
    "gemini-2.5-flash-image": (0.30, 30.23),
}
# gemini-3.8-flash is $0.75/$3.75 only through 2026-12-31, then $1.50/$7.50 —
# update that row and the gemini-2.5-pro alias after the promotion ends (spec 054
# research.md, dated follow-ups).
# gemini-2.0-flash (and -lite) were shut down by Google on 2026-06-01 (spec 039) —
# deliberately no longer listed; any reference to it is a dead default, not a
# valid custom-config target.
# The two -image-preview names and gemini-2.5-flash-image are documented as shut
# down but still answered a live call on 2026-10-04 (spec 054), so they stay priced
# even though no default chain uses them any more.

_client: genai.Client | None = None


def compute_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    """Return estimated USD cost for one Gemini call; unknown models cost 0.0."""
    rates = _COST_PER_M.get(model, (0.0, 0.0))
    return (input_tokens * rates[0] + output_tokens * rates[1]) / 1_000_000


def _get_client() -> genai.Client:
    global _client
    if _client is None:
        _client = genai.Client()
    return _client


def _finish_reason(response) -> str | None:
    # Spec 058: the first candidate's finish reason (an enum such as MAX_TOKENS), as
    # text; None when the response carries none, so logging never fails on it.
    candidates = getattr(response, "candidates", None)
    if not candidates:
        return None
    reason = getattr(candidates[0], "finish_reason", None)
    name = getattr(reason, "name", reason)
    return name if isinstance(name, str) else None


def get_gemini_client() -> genai.Client:
    """Return the shared Gemini client, initialising it on first call."""
    return _get_client()


class GeminiProvider(LLMProvider):
    def __init__(self, model: str, timeout: float | None = None) -> None:
        self._model = model
        self._timeout = timeout

    @property
    def model_id(self) -> str:
        return self._model

    @property
    def timeout(self) -> float | None:
        return self._timeout

    def compute_cost(self, input_tokens: int, output_tokens: int) -> float:
        """Return estimated USD cost for this model; unknown models cost 0.0."""
        return compute_cost(self._model, input_tokens, output_tokens)

    @property
    def client(self) -> genai.Client:
        # Exposes the underlying client for agents that need special Gemini config
        # (e.g. search grounding, image evaluation) not expressible via generate().
        return _get_client()

    def generate(
        self,
        system_prompt: str,
        messages: list[dict],
        max_tokens: int = 2048,
    ) -> tuple[str, TokenUsage]:
        client = _get_client()
        prompt = "\n\n".join(
            f"{'Assistant' if m['role'] == 'assistant' else 'User'}: {m['content']}"
            for m in messages
        )
        response = client.models.generate_content(
            model=self._model,
            contents=prompt,
            config=genai_types.GenerateContentConfig(
                system_instruction=system_prompt,
                max_output_tokens=max_tokens,
                temperature=0.2,
            ),
        )
        meta = getattr(response, "usage_metadata", None)
        in_tok = getattr(meta, "prompt_token_count", 0) or 0
        out_tok = getattr(meta, "candidates_token_count", 0) or 0
        cost = self.compute_cost(in_tok, out_tok)
        text = response.text
        if not text:
            # Gemini returns None/empty when output is entirely thinking tokens;
            # raise so the fallback chain tries the next provider.
            raise RuntimeError(
                f"GeminiProvider: empty response text for model {self._model}"
            )
        return text, TokenUsage(
            model=self._model,
            input_tokens=in_tok,
            output_tokens=out_tok,
            cost_usd=cost,
            stop_reason=_finish_reason(response),
        )
