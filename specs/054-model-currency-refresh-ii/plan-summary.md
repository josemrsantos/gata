# Plan Summary: Grok and Gemini model swap, Gemini sources, accurate footer

**Spec**: `054` Amendment B and `042` amendment of 2026-11-30 · **Date**: 2026-11-30 · **For**: human approval at gate G2
*The plan and tasks are the source of truth; if they disagree with this page, the plan wins and this page is regenerated.*

## 1. What and why
Replace three models: `grok-build-0.1` (dead since 19 November) and `gemini-2.5-flash` / `-pro` (rerouted by Google from 1 December).
Stop throwing away every Gemini source, and make the article footer name only the models that really researched it.
Without this, panels run without Grok, and articles claim research that did not happen.

## 2. What changes for you
- Panels are Claude + Grok + Gemini again. Grok research returns.
- Gemini sources can appear in the Sources list, linking to the real website instead of a Google redirect.
- The footer says "one", "two" or "three AI models" and names them. You get a warning when a model's sources are all lost, or an article has none.
- **Cost per run:** about $0.55 to $0.75 for a run like today's, without image creation (estimate), against $0.37 today with Grok missing. Past Grok research cost $0.16 to $0.21 a run; the new model is 25% dearer per token. Gemini 3.8 Flash prices double on 1 January.
- **Risk:** low to medium. New models may behave differently; live checks come before merge.
- **Undo:** revert one pull request. Newly judged websites stay in the local source cache.

| Role | Before | After |
|---|---|---|
| Grok panel seat and research | `grok-build-0.1` | `grok-4.20-0309-non-reasoning` |
| Gemini panel seat, research, inference, trend scout | `gemini-2.5-flash` | `gemini-3.5-flash-lite` |
| Gemini aggregator fallback and image evaluator | `gemini-2.5-pro` | `gemini-3.8-flash` |

## 3. Decisions I need from you
| # | Decision | My recommendation | Why |
|---|----------|-------------------|-----|
| 1 | Approve the plan, with a live-check spend cap of $2.00 | Approve | Expected spend is about $1.20: single calls per new model plus one full run |

## 4. Decisions already made
- Fixes first, then the detailed log (amend 050), then model selection (new 059). Your answers, 30 November.
- Grok replacement: longest-lived if published, else cheapest. Same.
- Google's two Gemini replacements, one tier down; Grok price exception. Approved at spec and analysis stages.
- Footer names every model whose research returned findings. Clarification 1.
- Publish the real website address; drop a source whose address cannot be found. Clarification 2.
- SC-025 reworded so it does not depend on the panel liking a particular site. Analysis fixes.

## 5. Scope
**In:** model names and prices in code and `providers.yaml`; Gemini source handling; footer; two warnings; docs; version 1.34.1.
**Out:** automatic model selection, the detailed log, correcting published articles, a Grok fallback for research, any change to `CLAUDE.md` or the constitution.

## 6. Cost and time
API: about $1.20, capped at $2.00; I stop and ask before exceeding it. No image is generated. Effort: 33 tasks, roughly one to two hours.

## 7. Verified vs assumed
**Verified:** Grok model missing from xAI's live list, replacement price from the same API; Gemini routing and prices from Google's pages; four of today's Gemini redirect links each reveal the real address; 884 tests pass and lint is clean before any change.
**Only assumed:** the three new models answer real prompts within their token budgets; Grok web research and Gemini search work on them; the new Grok research uses about as many tokens as the old; at least some Gemini websites will be judged reliable.

## 8. What would surprise you
- **A weaker Gemini model takes a panel seat** (Flash-Lite instead of Flash).
- **Your constitution's same-tier rule is knowingly broken** for all three swaps (recorded in the plan).
- **If Grok fails again**, `providers.yaml` still gives its seat to Gemini, so two Gemini voices can return until Spec 059.
- **Gemini sources may still all be excluded**, correctly, if the panel judges each website unreliable.
- **Unfixed (medium):** more websites now need judging; if that reply is cut off, the unjudged ones are published unfiltered. The live run checks for this.
- **Unfixed (low):** the live check shows $0 for the new Grok model until its price is added; the "Behind the Scenes" text still names all three models as a project description.
- **Costs are probably under-reported, and stay so:** Gemini thinking tokens are not counted, and Grok's higher price above 200,000 input tokens is not modelled. I suggest handling both in Spec 059.
- Only `pipeline.py` gets the full live run; `gata`'s built-in defaults are covered by tests.
- Edition 23 (today's run) keeps its inaccurate footer unless you edit or re-run it.

## 9. Detail
[054 spec](spec.md) · [054 plan](plan.md) · [054 tasks](tasks.md) · [research](research.md) · [042 spec](../042-researched-linkedin-article/spec.md) · [042 plan](../042-researched-linkedin-article/plan.md) · [042 tasks](../042-researched-linkedin-article/tasks.md)
Analyze result: 1 critical, 2 high and 2 medium findings fixed; 1 medium and 2 low open (section 8).
