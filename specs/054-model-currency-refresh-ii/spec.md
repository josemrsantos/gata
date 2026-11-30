# Feature Specification: Model currency refresh II

**Spec**: `054-model-currency-refresh-ii`
**Created**: 2026-10-04
**Status**: Draft

## Problem

Providers keep releasing and retiring models, so the default models, fallback
chains and pricing tables drift out of date. A retired model can make a run fail
or silently redirect to (and bill as) a different model, and stale prices make
the run-cost report wrong. Spec 039 corrected this once; it has drifted again.

## Goal

When this feature is done, every default model, fallback chain entry and price
for Claude, Gemini and Grok reflects what each provider currently offers and
charges, no retired model is referenced by default, and the constitution's
model rules match the code.

## Clarifications

### Session 2026-10-04

- Q: Upgrade policy for defaults → A: newest model of the same tier (cost-stable)
- Q: Retired names in cost tables → A: keep as priced alias only if the provider still bills that name
- Q: How to prove refreshed defaults work (SC-004)? → A: official documentation plus one short real call per distinct default model, run once manually and recorded in the plan (not part of the test suite)
- Q: Should fallback chain order change? (FR-003) → A: no; keep each chain's provider order and swap each model in place for its same-tier successor
- Q: Re-measure recommended timeouts? (FR-006) → A: no; carry each existing recommended value over to its successor model unchanged; timeouts stay commented out (no default sets one)
- Q: Preview-only or no newer model in a tier? (FR-002, FR-008) → A: stay on the current stable model unless the successor is stable; record the reason in the plan
- Q: Gemini Flash / Flash-Lite move? → A: approved only if the live check shows gemini-2.5 no longer works for our key; otherwise stay and report to the project lead
- Q: Grok aggregator tier? → A: xAI has no tier names; keep grok-4.3 (aggregator) and grok-build-0.1 (panelist) unchanged

## User Scenarios & Testing *(mandatory)*

### User Story 1 — Runs use current, available models (Priority: P1)

An operator runs the pipeline or the `gata` CLI with no model configuration and
every default model they get is one the provider currently serves.

**Why this priority**: A retired default breaks or mis-bills every run.

**Independent Test**: `python -m pytest tests/ -q` passes, and a default run
completes with no "model not found" or retired-model warning in `run.log`.

**Acceptance Scenarios**:

1. **Given** no `providers.yaml` override, **When** a run starts, **Then** every
   default panelist, aggregator, inference, image and newsletter model is a
   currently available model for its provider.
2. **Given** a fallback chain, **When** its first model fails, **Then** the
   next entry is also a currently available model.

---

### User Story 2 — Cost reports show correct prices (Priority: P2)

An operator reads the run cost summary and the per-model breakdown and trusts
the figures.

**Why this priority**: Cost reporting is the only spending visibility there is.

**Independent Test**: A unit test per provider asserts each default model has a
price entry equal to the provider's published price at the verification date.

**Acceptance Scenarios**:

1. **Given** a default model, **When** a call is costed, **Then** the rate used
   equals the provider's current published rate for input and output tokens.
2. **Given** a model with no price entry, **When** it is used, **Then** the
   existing unpriced-model behaviour is unchanged.

---

### User Story 3 — Governance matches the code (Priority: P3)

The project lead reads the constitution and finds the same model names the code
uses.

**Why this priority**: §1 hardcodes model names; leaving it stale breaks the
Constitution Check gate for every later plan.

**Independent Test**: Every model name in the constitution's §1 (and §6 if changed)
appears in the default configuration, and no default model is absent from §1.

**Acceptance Scenarios**:

1. **Given** the amended constitution, **When** compared with the defaults,
   **Then** they agree.

---

### Edge Cases

- The same-tier successor is only a preview → the default stays on the current
  stable model; the plan records "no change (preview only)". A successor that
  is stable replaces the default.
- A retired model name still appears in an operator's own `providers.yaml` →
  behaviour unchanged by this spec (operator config is not rewritten).
- A provider's price page and its API disagree → the official pricing page at
  the verification date wins, and the source is recorded in the plan.
- No newer model exists for a tier → the current model stays; "no change" is a
  valid verified outcome.
- A refresh would make the Grok panelist and the aggregator the same model →
  not allowed; constitution §6 keeps them deliberately distinct, so one of them
  keeps its previous distinct model or the conflict goes to the project lead.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The project MUST record, per provider, the current model list and
  published prices, each verified against the provider's official documentation
  on a stated date (not from memory), and MUST confirm each distinct default
  model with one short real call run once manually (not in the test suite);
  the result is recorded in the research record.
- **FR-002**: Every built-in default model (panelists, aggregators, inference
  chain, trend-scout, image generation chain, newsletter chains) MUST be a
  currently available model.
- **FR-003**: Fallback chains MUST keep their existing provider order, with each
  model swapped in place for its same-tier successor, and MUST NOT contain a
  retired model. Reordering a chain is out of scope for this feature.
- **FR-004**: The cost tables for all three providers MUST hold the verified
  current input/output rates for every default model.
- **FR-005**: Retired model names MUST be removed from defaults. A retired name
  is kept in the cost tables as a priced alias only where the provider still
  bills that name (as Spec 039 did for the old `grok-3` names); otherwise it is
  dropped.
- **FR-006**: The provider config file's built-in defaults MUST reflect the
  refreshed models. Its recommended-timeout comments carry each existing value
  over unchanged to the successor model; no timeout is re-measured or enabled
  by default.
- **FR-007**: The constitution MUST be amended (§1 model names, and §6 only if
  a Grok model changes; version bump, amendment log) in this feature, only after
  the project lead's explicit approval.
- **FR-008**: Each default MUST be replaced by the newest STABLE model of the
  SAME tier (cost-stable); a default is never moved up to a higher tier or to
  a preview-only successor by this feature. Exceptions approved by the project
  lead: (a) Gemini Flash and Flash-Lite move only if the live check shows the
  2.5 model no longer works; (b) Grok has no tier names, so `grok-4.3` and
  `grok-build-0.1` stay. Each swap or "no change" MUST state its tier and
  reason in the research record.
- **FR-009**: Existing tests and docs that cite replaced model names or prices
  MUST be updated so the suite passes with zero failures.
- **FR-010**: `README.md`, `docs/architecture.md` and `CHANGELOG.md` MUST be
  updated for any changed model name or price table (RULE 17), and this item
  MUST be removed from `TODO.md` in the same PR (RULE 19).

### Key Entities

- **Default model assignment**: a provider/model pair in a role (panelist,
  aggregator, inference, image, newsletter) with an ordered fallback.
- **Price entry**: a model's input and output rate per million tokens (image
  models also an image-output rate).
- **Verification record**: the date and official source for each model and
  price claim.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of built-in default models are confirmed current by the
  provider's own documentation on the verification date.
- **SC-002**: 0 retired models remain in any built-in default or fallback chain.
- **SC-003**: 100% of default models have a price entry equal to the published
  rate on the verification date.
- **SC-004**: Each distinct default model answers one short real test call
  without a model-not-found or retired-model error, and the result is recorded
  in the research record.
- **SC-005**: The test suite passes with 0 failures and `ruff check .` exits 0.
- **SC-006**: Every model name in the constitution's §1 (and §6 if changed) matches
  the defaults.

## What does NOT change

- Pipeline stages, agent roles, protocols and CLI flags.
- The order of providers inside any fallback chain.
- Prompts, character and style rules (§4, §5) and the verdict schema (§3, §6).
- Operator-supplied `providers.yaml` files are never rewritten.
- The set of providers (Claude, Gemini, Grok only; §1 forbids others).
- Spec 039's historical record is left as it is.

## Assumptions

- Today's date for verification is 2026-10-04; each claim is dated.
- "Current" means served by the provider's official API and not announced as
  retired; a preview model is kept only where it is already the default and
  no stable successor exists.
- This is a new Flow-Forward spec per RULE 18, confirmed by the project lead.
- The next stage is numbered 054, the next free number after 053.
- The constitution amendment follows its Amendment Procedure and needs the
  project lead's explicit approval before it is written.

---

## Amendment A (2026-10-04) — Claude 5 thinking blocks

*Living-spec amendment (RULE 18): a defect in what this spec shipped, found by the first
real run after merge. Approved by the project lead on 2026-10-04.*

### Problem

The new Claude defaults (`claude-sonnet-5-5`, `claude-opus-5-5`) decide per request whether
to think, and a reply that thinks starts with a thinking block. `ClaudeProvider` read
`response.content[0].text`, so those replies crashed and the Claude panelist was dropped.
Measured on real prompts: Sonnet 5.5 thought on 6 of 6 Satirist prompts and 1 of 3 round-2
framer prompts; Opus 5.5 thought on every call. The original verification used a trivial
"ping" prompt, which models answer without thinking, so it missed this.

### Requirements

- **FR-011**: `ClaudeProvider` MUST return the concatenated text blocks of a reply, in order,
  ignoring thinking blocks, and MUST raise an error naming the model, stop reason, output
  tokens and approximate billed cost when a reply has no text block.
- **FR-012**: Claude panelists MUST request `effort: low` on models that support the
  parameter (`claude-sonnet-5-5`, `claude-opus-5-5`, `claude-sonnet-5`, `claude-opus-5`);
  the setting MUST NOT be sent to models that do not support it (for example Haiku 4.5), and
  MUST NOT apply to the aggregator, the newsletter editor or research calls.
- **FR-013**: A reply that stopped at `max_tokens` MUST be logged as a warning, because
  thinking tokens share that budget.
- **FR-014**: The live verification MUST use a realistic prompt per default model, not a
  trivial one, and MUST confirm text is returned.

### Success criteria

- **SC-007**: Each Claude default returns text on a real Satirist-sized prompt (0 crashes).
- **SC-008**: With panelist effort, Sonnet 5.5 produces no thinking on the measured prompts.
- **SC-009**: A reply with a leading thinking block, several text blocks or no text block is
  handled as FR-011 states, covered by tests.

### Clarifications (2026-10-04)

- Q: Fix only the crash, or also lower thinking for Claude panelists? → A: both — effort low
  for the Claude panelists (the lead chose this over measuring quality first).

### What does NOT change

Model choices, prices, chain order, the aggregator, the newsletter editor, LinkedIn research
(which reads the client directly), and every non-Claude provider.

### Assumptions

- Joke quality at low effort is not measured; the lead accepted that risk and can revisit it.
- Truncation warnings ("missing closing `</verdict>` tag") are a separate, older issue: 39
  occurred in runs from before this spec, and no measured Claude call hit `max_tokens`.

---

## Amendment B (2026-11-30) — retired Grok panelist and Gemini 2.5 models

*Living-spec amendment (RULE 18), confirmed by the project lead on 2026-11-30.*

### Problem

`grok-build-0.1`, the default Grok panelist, reached end of life on 2026-11-19. Every
call to it fails. With the repository's `providers.yaml`, the Grok seat then falls back
to the Gemini model that already holds its own seat, so panels run with two Gemini
voices and no Grok panelist; with the built-in defaults the seat has no fallback and is
dropped. Grok research, which has no fallback, returns nothing. Separately, Google's
deprecations page says that from 2026-12-01 requests to `gemini-2.5-flash` are routed to
`gemini-3.5-flash-lite` and requests to `gemini-2.5-pro` to `gemini-3.8-flash`, so a
different model would answer under the old name and some costs would be reported wrong.

### Requirements

- **FR-015**: Every built-in default and fallback entry naming a model below MUST name
  its replacement, including the repository's `providers.yaml` and its comments:

  | Retired or rerouted | Replacement | Price per million tokens (input / output) |
  |---|---|---|
  | `grok-build-0.1` | `grok-4.20-0309-non-reasoning` | $1.25 / $2.50 |
  | `gemini-2.5-flash` | `gemini-3.5-flash-lite` | $0.30 / $2.50 |
  | `gemini-2.5-pro` | `gemini-3.8-flash` | $0.75 / $3.75 to 2026-12-31, then $1.50 / $7.50 |

- **FR-016**: Chain order is kept (FR-003). Where a swap would list the same model twice
  in one chain, the later entry is removed.
- **FR-017**: Each replacement MUST have a verified price entry. The `grok-build-0.1`
  entry is removed because the model is no longer served. The two Gemini 2.5 names stay
  as priced aliases at the rate of the model they are routed to, so an operator's own
  configuration still reports a correct cost.
- **FR-018**: Before merge, each replacement MUST answer one real call with a realistic
  prompt within the budget its role allows (as FR-014), and each replacement that does
  web research MUST also complete one real research call that returns text and sources.
- **FR-019**: The Grok panelist MUST remain a different model from the Grok aggregator
  (constitution §6).
- **FR-020**: `README.md`, `docs/architecture.md`, `CHANGELOG.md` and the version MUST
  be updated for the changed model names and prices (RULE 15, RULE 17).

### Success criteria

- **SC-010**: A real default run logs 0 "model not found" warnings, and its Grok panel
  seat and Grok research are answered by a Grok model.
- **SC-011**: 0 built-in defaults name any of the three replaced models.
- **SC-012**: The test suite passes with 0 failures and `ruff check .` exits 0.

### Edge cases

- A replacement fails its live check → the work stops and goes to the project lead.
- An operator's own configuration file outside the repository still names an old model
  → it is not rewritten by this amendment (Spec 059 will cover that).

### Constitution note

§1(b) asks for the newest stable model of the same tier. Both Gemini replacements
follow Google's own routing instead, which moves each one down a tier (Flash →
Flash-Lite, Pro → Flash). The project lead accepted Google's replacements on
2026-11-30; the plan records this in Complexity Tracking.
The Grok replacement does not meet §1(b) either: it is not the newest Grok model and
costs more than the one it replaces ($1.25 / $2.50 against $1.00 / $2.00). It is the
cheapest model listed that §6 allows (newer ones cost $2.00 / $6.00); the project lead
accepted this on 2026-11-30.
This amendment supersedes FR-008's exceptions (a) and (b), which kept the Gemini 2.5
models and `grok-build-0.1`.

### What does NOT change

Claude and image models, the Grok aggregator, provider order in every chain, prompts,
pipeline stages and CLI flags.
