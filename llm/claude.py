from __future__ import annotations

import logging

import anthropic

from core import model_catalog
from core.types import TokenUsage
from llm.base import LLMProvider

logger = logging.getLogger(__name__)

# Panelists request low effort (spec 054 amendment A): Claude 5 models decide per
# request whether to think, and on real panel prompts Sonnet 5.5 spent 500-900
# thinking tokens (about half its output) while Opus 5.5 always thinks. Low effort
# removed the thinking in every measured Sonnet 5.5 call and cut output to ~700 tokens.
PANELIST_CLAUDE_EFFORT = "low"

_client: anthropic.Anthropic | None = None


def token_counts(response) -> tuple[int, int, int]:
    """(input, output, thinking) tokens; Claude counts thinking inside output."""
    usage = getattr(response, "usage", None)
    counts = (
        getattr(usage, "input_tokens", 0),
        getattr(usage, "output_tokens", 0),
    )
    in_tok, out_tok = (n if isinstance(n, int) else 0 for n in counts)
    return in_tok, out_tok, 0


def cost_of(model: str, response) -> float:
    """USD for one reply at the recorded price; unpriced models cost 0.0."""
    return model_catalog.cost("claude", model, *token_counts(response))


class ClaudeProvider(LLMProvider):
    def __init__(
        self,
        model: str,
        timeout: float | None = None,
        effort: str | None = None,
    ) -> None:
        self._model = model
        self._timeout = timeout
        # Only models that support effort keep the setting; the others reject it.
        record = model_catalog.active().get("claude", model)
        self._effort = effort if record is not None and record.effort else None

    @property
    def model_id(self) -> str:
        return self._model

    @property
    def timeout(self) -> float | None:
        return self._timeout

    @property
    def effort(self) -> str | None:
        return self._effort

    @property
    def client(self) -> anthropic.Anthropic:
        # Exposes the underlying client for agents that need special Claude config
        # (e.g. web search tool use) not expressible via generate() — mirrors
        # GeminiProvider.client (Spec 042 FR-002).
        global _client
        if _client is None:
            _client = anthropic.Anthropic()
        return _client

    def generate(
        self,
        system_prompt: str,
        messages: list[dict],
        max_tokens: int = 2048,
    ) -> tuple[str, TokenUsage]:
        global _client
        if _client is None:
            _client = anthropic.Anthropic()
        request = {
            "model": self._model,
            "max_tokens": max_tokens,
            "system": system_prompt,
            "messages": messages,
        }
        if self._effort:
            request["extra_body"] = {"output_config": {"effort": self._effort}}
        response = _client.messages.create(**request)
        if not response.content:
            raise RuntimeError(
                f"Claude returned empty content list for model {self._model}"
            )
        in_tok, out_tok, _ = token_counts(response)
        cost = cost_of(self._model, response)
        # Claude 5 models may start a reply with a thinking block, so the answer is
        # the text blocks, not simply the first block.
        text = "".join(
            block.text
            for block in response.content
            if getattr(block, "type", None) == "text"
        )
        stop_reason = getattr(response, "stop_reason", None)
        if not text:
            raise RuntimeError(
                f"Claude returned no text block for model {self._model}"
                f" (stop_reason={stop_reason}, output_tokens={out_tok},"
                f" ~${cost:.4f} billed)"
            )
        if stop_reason == "max_tokens":
            logger.warning(
                "claude: %s reply hit max_tokens=%d (output_tokens=%d) — thinking"
                " shares this budget, so the answer may be truncated",
                self._model,
                max_tokens,
                out_tok,
            )
        return text, TokenUsage(
            model=self._model,
            input_tokens=in_tok,
            output_tokens=out_tok,
            cost_usd=cost,
            stop_reason=stop_reason if isinstance(stop_reason, str) else None,
        )
