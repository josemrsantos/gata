from __future__ import annotations

from google import genai
from google.genai import types as genai_types

from core import model_catalog
from core.types import TokenUsage
from llm.base import LLMProvider

_client: genai.Client | None = None


def compute_cost(
    model: str, input_tokens: int, output_tokens: int, text_tokens: int = 0
) -> float:
    """USD for one Gemini call.

    `text_tokens` is the part of `output_tokens` charged at the text-and-thinking
    price, which differs from the picture price on image models.
    """
    return model_catalog.cost("gemini", model, input_tokens, output_tokens, text_tokens)


def _count(value: object) -> int:
    return value if isinstance(value, int) else 0


def thinking_and_picture(response) -> tuple[int, int]:
    """(thinking tokens, output tokens the reply lists as picture)."""
    meta = getattr(response, "usage_metadata", None)
    details = getattr(meta, "candidates_tokens_details", None)
    picture = sum(
        _count(item.token_count)
        for item in (details if isinstance(details, list) else [])
        if getattr(item.modality, "name", item.modality) == "IMAGE"
    )
    answer = _count(getattr(meta, "candidates_token_count", 0))
    return _count(getattr(meta, "thoughts_token_count", 0)), min(picture, answer)


def token_counts(response) -> tuple[int, int, int]:
    """(input, output, text-priced output) tokens; output includes thinking.

    Google reports thinking apart from the answer's own tokens and charges both. In a
    reply holding a picture, only the tokens listed as picture have the picture price;
    the rest of the output has the text-and-thinking price.
    """
    meta = getattr(response, "usage_metadata", None)
    in_tok = _count(getattr(meta, "prompt_token_count", 0))
    thinking, picture = thinking_and_picture(response)
    out_tok = _count(getattr(meta, "candidates_token_count", 0)) + thinking
    return in_tok, out_tok, out_tok - picture if picture else thinking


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

    def compute_cost(
        self, input_tokens: int, output_tokens: int, text_tokens: int = 0
    ) -> float:
        """Return estimated USD cost for this model; unknown models cost 0.0."""
        return compute_cost(self._model, input_tokens, output_tokens, text_tokens)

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
        in_tok, out_tok, text_tok = token_counts(response)
        cost = self.compute_cost(in_tok, out_tok, text_tok)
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
