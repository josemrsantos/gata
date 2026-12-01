from __future__ import annotations

import os

import openai

from core import model_catalog
from core.types import TokenUsage
from llm.base import LLMProvider

_client: openai.OpenAI | None = None


def _get_client() -> openai.OpenAI:
    global _client
    if _client is None:
        _client = openai.OpenAI(
            api_key=os.environ["XAI_API_KEY"],
            base_url="https://api.x.ai/v1",
        )
    return _client


def token_counts(response) -> tuple[int, int, int]:
    """(input, output, reasoning) tokens; output includes reasoning.

    Handles both of xAI's reply shapes. Whether the output count already holds the
    reasoning tokens is read from the reply's own total.
    """
    usage = getattr(response, "usage", None)
    chat = isinstance(getattr(usage, "prompt_tokens", None), int)
    names = (
        ("prompt_tokens", "completion_tokens", "completion_tokens_details")
        if chat
        else ("input_tokens", "output_tokens", "output_tokens_details")
    )
    details = getattr(usage, names[2], None)
    counts = (
        getattr(usage, names[0], 0),
        getattr(usage, names[1], 0),
        getattr(details, "reasoning_tokens", 0),
        getattr(usage, "total_tokens", 0),
    )
    in_tok, out_tok, reasoning, total = (
        n if isinstance(n, int) else 0 for n in counts
    )
    if reasoning and total >= in_tok + out_tok + reasoning:
        out_tok += reasoning
    return in_tok, out_tok, reasoning


def cost_of(model: str, response) -> float:
    """USD for one reply at the recorded price; unpriced models cost 0.0."""
    return model_catalog.cost("grok", model, *token_counts(response))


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
        in_tok, out_tok, _ = token_counts(response)
        cost = cost_of(self._model, response)
        finish_reason = getattr(response.choices[0], "finish_reason", None)
        return text, TokenUsage(
            model=self._model,
            input_tokens=in_tok,
            output_tokens=out_tok,
            cost_usd=cost,
            stop_reason=finish_reason if isinstance(finish_reason, str) else None,
        )
