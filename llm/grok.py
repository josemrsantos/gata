from __future__ import annotations

import os

import openai

from core.types import TokenUsage
from llm.base import LLMProvider

_COST_PER_M: dict[str, tuple[float, float]] = {
    "grok-4.7": (2.00, 6.00),
    "grok-4.6": (2.00, 6.00),
    "grok-4.5": (2.00, 6.00),
    "grok-4.3": (1.25, 2.50),
    "grok-4.20-0309-non-reasoning": (1.25, 2.50),
    # grok-3, grok-3-mini, grok-3-fast, and grok-3-mini-fast are retired (spec 039).
    # Confirmed by a live API call (re-confirmed 2026-10-04, spec 054: xAI reports
    # model grok-4.3 for grok-3 and grok-3-mini): all four now silently redirect to
    # and bill as grok-4.3, so they are kept here as priced aliases at that rate
    # rather than deleted — a leftover custom providers.yaml entry still gets a
    # real cost instead of a silent $0.00.
    "grok-3": (1.25, 2.50),
    "grok-3-mini": (1.25, 2.50),
    "grok-3-fast": (1.25, 2.50),
    "grok-3-mini-fast": (1.25, 2.50),
}

_client: openai.OpenAI | None = None


def _get_client() -> openai.OpenAI:
    global _client
    if _client is None:
        _client = openai.OpenAI(
            api_key=os.environ["XAI_API_KEY"],
            base_url="https://api.x.ai/v1",
        )
    return _client


class GrokProvider(LLMProvider):
    def __init__(self, model: str, timeout: float | None = None) -> None:
        self._model = model
        self._timeout = timeout

    @property
    def model_id(self) -> str:
        return self._model

    @property
    def timeout(self) -> float | None:
        return self._timeout

    @property
    def client(self) -> openai.OpenAI:
        # Exposes the underlying client for agents that need special Grok config
        # (e.g. Live Search) not expressible via generate() — mirrors
        # GeminiProvider.client (Spec 042 FR-002).
        return _get_client()

    def generate(
        self,
        system_prompt: str,
        messages: list[dict],
        max_tokens: int = 2048,
    ) -> tuple[str, TokenUsage]:
        client = _get_client()
        full_messages = [{"role": "system", "content": system_prompt}, *messages]
        response = client.chat.completions.create(
            model=self._model,
            messages=full_messages,
            max_tokens=max_tokens,
        )
        if not response.choices:
            raise RuntimeError(
                f"Grok returned empty choices list for model {self._model}"
            )
        text = response.choices[0].message.content
        if not text:
            # None content (tool_use only response) must raise so the fallback
            # chain tries the next provider instead of passing "" downstream.
            raise RuntimeError(
                f"GrokProvider: empty response content for model {self._model}"
            )
        usage = response.usage
        in_tok = getattr(usage, "prompt_tokens", 0) or 0
        out_tok = getattr(usage, "completion_tokens", 0) or 0
        rates = _COST_PER_M.get(self._model, (0.0, 0.0))
        cost = (in_tok * rates[0] + out_tok * rates[1]) / 1_000_000
        finish_reason = getattr(response.choices[0], "finish_reason", None)
        return text, TokenUsage(
            model=self._model,
            input_tokens=in_tok,
            output_tokens=out_tok,
            cost_usd=cost,
            stop_reason=finish_reason if isinstance(finish_reason, str) else None,
        )
