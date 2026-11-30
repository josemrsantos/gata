from __future__ import annotations

import concurrent.futures
import logging
import time
from typing import Callable

from core import trace
from core.types import (
    AgentTelemetry,
    ConversationLog,
    ConversationTurn,
    LoopOutput,
    PersonaConfig,
    TokenUsage,
)
from llm.base import ConversationProtocol
from llm.reply_parsing import ParseContext, log_parse_issue, split_pick, unwrap_reply

logger = logging.getLogger(__name__)

# Spec 058: agents with a specific format pass their own reminder; this generic one
# only names no tags or JSON, since the panel no longer asks for either.
_FORMAT_REMINDER = (
    "Your last reply could not be used. Reply again with the same content in the"
    " format originally requested."
)


class FairParallelPanel(ConversationProtocol):
    """Multi-round parallel panel with peer-response sharing between rounds.

    Round 1: all panelists respond independently, in parallel threads.
    Rounds 2-N: each surviving panelist sees its peers' previous verdicts before
    responding; they run in parallel with a per-slot timeout that preserves Spec 032
    cross-provider fallback chains (primary provider + fallbacks share the budget).
    Final: aggregator LLM picks the best concept from all survivors' last responses.
    """

    def __init__(
        self,
        panelists: list[PersonaConfig],
        aggregator: PersonaConfig,
        panel_name: str = "",
        iterations: int = 2,
        panelist_timeout: float = 60.0,
        round_validator: Callable[[dict[str, str]], dict[str, str]] | None = None,
        reply_check: Callable[[str], str | None] | None = None,
        format_reminder: str = _FORMAT_REMINDER,
    ) -> None:
        self._panelists = panelists
        self._aggregator = aggregator
        self._panel_name = panel_name
        self._iterations = iterations
        self._panelist_timeout = panelist_timeout
        # Opt-in only (Spec 042 amendment) — None for every caller that doesn't
        # pass it, so existing panels (Cultural Strategist, Satirist, etc.) are
        # provably unaffected. Called after each non-final round with
        # {panelist_name: verdict_content}; any entry in its returned dict is
        # appended as extra guidance to that panelist's next-round prompt.
        self._round_validator = round_validator
        # Spec 058: reply_check(reply) returns None when a reply is usable, else a
        # short reason; None (the default) means only an empty reply is unusable.
        self._reply_check = reply_check
        self._format_reminder = format_reminder

    def _context(
        self, persona: PersonaConfig, round_num: int, usage: TokenUsage
    ) -> ParseContext:
        # usage.model names the model that really answered, even after a fallback.
        return ParseContext(
            agent=self._panel_name,
            role=persona.name,
            round=round_num,
            model=usage.model,
            stop_reason=usage.stop_reason,
            output_tokens=usage.output_tokens,
            max_tokens=persona.max_tokens,
        )

    def _read_reply(
        self,
        response: str,
        ctx: ParseContext,
        prepare: Callable[[str], str],
    ) -> str:
        verdict = unwrap_reply(prepare(response), ctx)
        reason = self._reply_check(verdict) if self._reply_check else None
        if reason:
            raise ValueError(reason)
        return verdict

    def _resolve_reply(
        self,
        persona: PersonaConfig,
        messages: list[dict],
        response: str,
        usage: TokenUsage,
        round_num: int,
        prepare: Callable[[str], str] = lambda text: text,
        fatal: bool = True,
    ) -> tuple[str, str, TokenUsage, list[TokenUsage]]:
        """Turn a reply into its answer, with one retry if it is unusable.

        Returns (answer, raw reply, usage of the reply used, usages of earlier paid
        calls). A second unusable reply raises ValueError when `fatal`; otherwise
        the reply is used as it is and the agent's own parser decides (Spec 058).
        """
        ctx = self._context(persona, round_num, usage)
        try:
            return self._read_reply(response, ctx, prepare), response, usage, []
        except ValueError as exc:
            log_parse_issue(ctx, str(exc), "one retry", response)
        if response.strip():
            retry_messages = messages + [
                {"role": "assistant", "content": response},
                {"role": "user", "content": self._format_reminder},
            ]
        else:
            # An empty assistant turn is rejected by the APIs; ask again as before.
            retry_messages = messages
        paid = [usage]
        response, usage = self._call_persona(persona, retry_messages)
        ctx = self._context(persona, round_num, usage)
        try:
            return self._read_reply(response, ctx, prepare), response, usage, paid
        except ValueError as exc:
            log_parse_issue(
                ctx,
                str(exc),
                "panelist dropped" if fatal else "the reply as is",
                response,
            )
            if fatal:
                raise
        answer = prepare(response).strip()
        if not answer:
            raise RuntimeError(f"{persona.name}: empty reply after retry") from None
        return answer, response, usage, paid

    def _call_persona(
        self,
        persona: PersonaConfig,
        messages: list[dict],
    ) -> tuple[str, TokenUsage]:
        for provider in persona.providers:
            try:
                if provider.timeout is None:
                    # No per-provider timeout — call directly, no executor overhead.
                    return provider.generate(
                        persona.system_prompt, messages, max_tokens=persona.max_tokens
                    )
                # Per-provider timeout set — wrap in a 1-worker executor so a stalled
                # call is abandoned and the next provider gets its own fresh budget.
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
                    future = ex.submit(
                        provider.generate,
                        persona.system_prompt,
                        messages,
                        max_tokens=persona.max_tokens,
                    )
                    return future.result(timeout=provider.timeout)
            except concurrent.futures.TimeoutError:
                logger.warning(
                    "%s: provider %s exceeded %ss — trying next provider",
                    persona.name,
                    provider.model_id,
                    provider.timeout,
                )
            except Exception as exc:
                logger.warning(
                    "%s: provider %s failed — %s — trying next provider",
                    persona.name,
                    provider.model_id,
                    exc,
                )
        raise RuntimeError(f"all providers exhausted for {persona.name}")

    def _build_peer_prompt(
        self,
        initial_input: str,
        my_previous_response: str,
        peers: list[tuple[str, str]],
        extra_feedback: str | None = None,
    ) -> str:
        lines = [
            "Original request:",
            initial_input,
            "",
            "Your previous proposal:",
            my_previous_response,
            "",
            "Other panelists proposed:",
            "",
        ]
        for name, verdict_content in peers:
            lines.append(f"--- Panelist: {name} ---")
            lines.append(verdict_content)
            lines.append("")
        if extra_feedback:
            lines.append(extra_feedback)
            lines.append("")
        lines.append(
            "Given the perspectives above, please revise your proposal or confirm"
            " it stands."
        )
        lines.append("Reply in the same format as before.")
        return "\n".join(lines)

    @trace.in_step
    def run(self, initial_input: str) -> LoopOutput:
        start = time.monotonic()
        log = ConversationLog(loop_name=self._panel_name)
        token_calls: list[TokenUsage] = []
        logger.info(
            "%s: starting fair parallel panel (%d panelists, %d iteration(s))",
            self._panel_name,
            len(self._panelists),
            self._iterations,
        )
        # active: panelists still in the exchange. final_results: name -> last
        # successful (verdict_content, raw_response, usage) for aggregation.
        active: list[PersonaConfig] = list(self._panelists)
        final_results: dict[str, tuple[str, str, TokenUsage]] = {}
        # Populated by round_validator (if set) after each non-final round —
        # {panelist_name: extra_feedback} folded into that panelist's next prompt.
        round_feedback: dict[str, str] = {}
        for round_num in range(1, self._iterations + 1):
            if not active:
                # All panelists dropped; stop iterating but still aggregate survivors.
                break
            logger.debug(
                "%s: round %d — %d panelist(s) active",
                self._panel_name,
                round_num,
                len(active),
            )
            # Round 1 uses the original prompt; later rounds use peer-aware prompts.
            if round_num == 1:
                messages_per = [
                    [{"role": "user", "content": initial_input}] for _ in active
                ]
            else:
                messages_per = []
                for panelist in active:
                    my_prev_raw = final_results[panelist.name][1]
                    peers = [
                        (other.name, final_results[other.name][0])
                        for other in active
                        if other.name != panelist.name
                    ]
                    extra_feedback = round_feedback.get(panelist.name)
                    if peers:
                        prompt = self._build_peer_prompt(
                            initial_input, my_prev_raw, peers, extra_feedback
                        )
                    elif extra_feedback:
                        # Single survivor — no peers; re-state the original
                        # request plus the validator's feedback.
                        prompt = f"{initial_input}\n\n{extra_feedback}"
                    else:
                        # Single survivor — no peers; re-state the original request.
                        prompt = initial_input
                    messages_per.append([{"role": "user", "content": prompt}])
            # Submit all panelists concurrently; collect within the slot timeout.
            with concurrent.futures.ThreadPoolExecutor(
                max_workers=len(active)
            ) as executor:
                futures = [
                    executor.submit(self._call_persona, panelist, messages)
                    for panelist, messages in zip(active, messages_per)
                ]
                new_active: list[PersonaConfig] = []
                for panelist, messages, future in zip(active, messages_per, futures):
                    try:
                        response, usage = future.result(timeout=self._panelist_timeout)
                        # Spec 057/058: one retry for an unusable reply before the
                        # panelist is dropped; the unusable first call was paid for.
                        verdict_content, response, usage, paid = self._resolve_reply(
                            panelist, messages, response, usage, round_num
                        )
                        token_calls.extend(paid)
                        token_calls.append(usage)
                        final_results[panelist.name] = (
                            verdict_content,
                            response,
                            usage,
                        )
                        log.turns.append(
                            ConversationTurn(
                                iteration=round_num,
                                role=panelist.name,
                                text=response,
                                verdict="",
                            )
                        )
                        new_active.append(panelist)
                        logger.debug(
                            "%s: panelist %s completed round %d",
                            self._panel_name,
                            panelist.name,
                            round_num,
                        )
                    except concurrent.futures.TimeoutError:
                        logger.warning(
                            "%s: panelist %s timed out in round %d"
                            " — dropping from subsequent rounds",
                            self._panel_name,
                            panelist.name,
                            round_num,
                        )
                    except Exception as exc:
                        logger.warning(
                            "%s: panelist %s failed in round %d — %s"
                            " — dropping from subsequent rounds",
                            self._panel_name,
                            panelist.name,
                            round_num,
                            exc,
                        )
            active = new_active
            # Run the validator (if any) after every non-final round, so its
            # feedback is ready before the next round's prompts are built.
            if self._round_validator is not None and round_num < self._iterations:
                round_feedback = self._round_validator(
                    {p.name: final_results[p.name][0] for p in active}
                )
        if not final_results:
            raise RuntimeError(f"{self._panel_name}: all panelists failed")
        # Aggregate: build numbered concept list from each panelist's last response.
        lines = [f"Topic: {initial_input}", ""]
        for i, (name, (verdict_content, _, _)) in enumerate(final_results.items(), 1):
            lines.append(f"CONCEPT {i} ({name}):")
            lines.append(verdict_content)
            lines.append("")
        aggregation_message = "\n".join(lines).strip()
        agg_messages = [{"role": "user", "content": aggregation_message}]
        aggregator_response, agg_usage = self._call_persona(
            self._aggregator, agg_messages
        )
        # The aggregator's PICK line is not part of the answer; a second unusable
        # reply is used as it is (fatal=False) so the agent's own parser decides.
        final_verdict, aggregator_response, agg_usage, agg_paid = self._resolve_reply(
            self._aggregator,
            agg_messages,
            aggregator_response,
            agg_usage,
            self._iterations,
            prepare=lambda text: split_pick(text)[1],
            fatal=False,
        )
        token_calls.extend(agg_paid)
        token_calls.append(agg_usage)
        pick_number = split_pick(aggregator_response)[0]
        pick_label = f"PICK: {pick_number}" if pick_number is not None else "PICK: ?"
        log.turns.append(
            ConversationTurn(
                iteration=self._iterations,
                role="Aggregator",
                text=aggregator_response,
                verdict=pick_label,
            )
        )
        # Wrap all round and aggregator call records into a single telemetry entry.
        telemetry = AgentTelemetry(
            agent_name=self._panel_name,
            duration_seconds=time.monotonic() - start,
            iterations=self._iterations,
            calls=token_calls,
        )
        logger.info(
            "%s: complete — aggregator selected from %d concept(s)",
            self._panel_name,
            len(final_results),
        )
        return LoopOutput(verdict=final_verdict, log=log, telemetry=telemetry)
