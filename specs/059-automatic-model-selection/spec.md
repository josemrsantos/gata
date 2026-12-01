# Feature Specification: Automatic model selection

**Spec**: `059-automatic-model-selection`
**Created**: 2026-12-01
**Status**: Approved 2026-12-01

## Problem

Model names and prices are written into about ten files, so every provider release
or retirement needs a manual refresh spec. A Grok model was unavailable in runs
two weeks running, and the operator could not tell whether the panels had used
only two models.

## Goal

Every command checks, before its first model call, that the models it is
configured to use still exist. A discontinued model is replaced by a stated rule
and reported. All model choices live in `providers.yaml`, all model facts and
prices in `models.yaml`, and the operator changes a default by moving a `#`.

## User Scenarios & Testing *(mandatory)*

### User Story 1 — A run survives a discontinued model (Priority: P1)

The operator starts any command. One configured model no longer exists. The
command picks the replacement, says so with both prices, updates
`providers.yaml`, and runs.

**Why this priority**: It is the failure that started this work.

**Independent Test**: In a temporary folder, copy `providers.yaml`, rename the
active `claude-sonnet-5-5` to `claude-sonnet-9-9`, which no provider lists, and
run
`python pipeline.py --community uk-tech-engineers --image-prompt-only --providers <copy>`.

**Acceptance Scenarios**:

1. **Given** an active model its provider no longer lists, **When** a command
   starts, **Then** it is replaced before any model call, one screen line names the
   role, both models and both prices, and `providers.yaml` shows the new model.
2. **Given** every configured model exists, **When** a command starts, **Then** no
   model changes.
3. **Given** a provider's model list cannot be fetched, **When** a command starts,
   **Then** that provider's configured models are used, a warning says the check
   was skipped, and no active model is changed.
4. **Given** a Grok panelist model is discontinued, **When** it is replaced,
   **Then** the replacement is not a model in the aggregator list.

---

### User Story 2 — Change a default by moving a `#` (Priority: P1)

The operator opens `providers.yaml`, sees each active model with its price and the
alternatives commented underneath, comments one line out and uncomments another.

**Why this priority**: It is how the operator stays in control of the choice.

**Independent Test**: Make that two-line edit and run any command with the trace
log on; the trace shows the newly uncommented model being called.

**Acceptance Scenarios**:

1. **Given** the generated file, **When** the operator comments the first line of a
   role and uncomments an alternative, **Then** the file is valid and that model is
   the role's first choice.
2. **Given** a hand change, **When** the next command runs, **Then** the choice is
   kept and the comments are refreshed around it.
3. **Given** nothing changed at the providers, **When** two commands run in a row,
   **Then** the second leaves both files byte for byte the same.

---

### User Story 3 — Prices that can be trusted (Priority: P2)

The operator opens `models.yaml` to compare every model and its price, and reads
cost reports built from the same prices.

**Why this priority**: Price decides replacements and the operator's own choices.

**Independent Test**: Compare three entries in `models.yaml` with the providers'
price pages, and one run's cost report with the token counts in its trace log.

**Acceptance Scenarios**:

1. **Given** a provider changes a price, **When** the next command runs, **Then**
   `models.yaml`, the comments in `providers.yaml` and cost reports use it.
2. **Given** a reply that reports thinking or reasoning tokens, **When** its cost
   is calculated, **Then** those tokens are charged at the output price.

---

### User Story 4 — Start without a configuration file (Priority: P2)

The operator runs a command where no `providers.yaml` can be found. The command
chooses models, creates the file, says where, and runs.

**Why this priority**: The operator asked for the file always to exist.

**Independent Test**: With an empty home folder, run
`gata "topic" --image-prompt-only` from an empty directory and open the file it
reports.

**Acceptance Scenarios**:

1. **Given** no `providers.yaml` anywhere, **When** a command starts, **Then**
   `~/.gata/providers.yaml` and `~/.gata/models.yaml` are created and one screen
   line names them.
2. **Given** `--providers` names a file that does not exist, **When** the command
   starts, **Then** it stops with an error, as today.

---

### Edge Cases

- Provider's list is empty or cannot be understood → treated as a failed check.
- Price page cannot be read, or one model's price is missing from it → last known
  price is kept and a warning is shown.
- Retirement page cannot be read → availability comes from the model list alone;
  recorded retirement dates are kept.
- A provider's API key is missing → its check is skipped with a warning.
- Discontinued model with no qualifying replacement → it is skipped, a warning is
  shown, and the next model in its list is used. Its line is commented out in the
  file with the reason.
- That would leave a list empty → the file keeps the line. A panelist slot is left
  out of the run if another slot remains; any other role the command needs stops
  the command before any paid call, naming the role.
- Replacement already in the same list → it is not added twice; the next
  qualifying model is taken.
- Two commands run at once → each file is replaced in one step, never half written.
- A file cannot be written → warning; the run uses its selection anyway.
- `providers.yaml` is invalid → error as today; nothing is rewritten.
- A hand-edited file puts a Grok model in a panelist list and the aggregator list
  → warning; the operator's choice is kept.
- An existing `providers.yaml` with only `panelists` and `aggregator` → it works,
  and the missing role sections are added.
- A hand-chosen model with no known price → used, with a warning that its calls
  count as $0.00; the newsletter merge, which needs a price for its cost limit,
  skips it.

## Requirements *(mandatory)*

### Checking models

- **FR-001**: `pipeline.py`, `gata` and `newsletter_merge.py` MUST check models
  once per command, before its first model call, for every role.
- **FR-002**: The check MUST read each provider's own model list. For Claude and
  Google it MUST also read the price page and the retirement page; for Grok,
  prices come with the model list.

| Provider | Model list | Prices | Retirement dates |
|----------|-----------|--------|------------------|
| Claude | Anthropic models API | `platform.claude.com/docs/en/about-claude/pricing.md` | `platform.claude.com/docs/en/about-claude/model-deprecations.md` |
| Google | Gemini models API | `ai.google.dev/gemini-api/docs/pricing.md.txt` | `ai.google.dev/gemini-api/docs/deprecations.md.txt` |
| Grok | `api.x.ai/v1/language-models` | same response | none found |

- **FR-003**: A model exists if its provider lists it by name or alias; Claude's
  list has no aliases, so an unlisted Claude name is also asked for directly. A
  model is **discontinued** if a successfully read list shows it does not exist, or
  its provider's retirement page says it is shut down, its shutdown date has
  arrived, or its requests are redirected. A "not sooner than" date never
  discontinues a model.
- **FR-004**: A failed check MUST never change an active model.
- **FR-005**: An active model with an announced future shutdown MUST produce one
  warning with the date.
- **FR-006**: Each request MUST give up after 10 seconds, and the whole check
  after 20, even if every source hangs.
- **FR-007**: Each API key MUST be sent only to its own provider and never inside
  a web address. Page contents are data: only model names, prices and dates are
  taken from them, and a model can be selected only if the provider's own list
  contains it.

### Choosing a replacement

- **FR-008**: A replacement MUST be from the same provider, able to do the role
  (text or image creation), of the same tier, stable (not preview, experimental or
  a floating "latest" name), priced, not discontinued and not already in the list.
- **FR-009**: Tier is: for Claude, the line its model list states; for Google,
  Flash-Lite, Flash or Pro in the name (image models likewise), or being the
  replacement Google itself names; for Grok, all general text models (not
  multi-agent or media models) are one tier.
  A model whose tier is unclear is listed and never picked automatically, unless
  the operator writes a tier for it in `models.yaml`. A discontinued model's tier
  comes from its record, otherwise from its name; if neither shows it, nothing
  replaces it.
- **FR-010**: Among qualifying models the choice is: no announced shutdown date,
  otherwise the later date; then the cheapest (input plus output price per million
  tokens, short prompts); then the newest release; then name order.
- **FR-011**: A Grok model in a panelist list MUST never also be in the aggregator
  list. The aggregator is chosen first.
- **FR-012**: A replacement keeps the entry's `timeout`. No approval is asked and
  no price-increase limit applies.

### `providers.yaml`

- **FR-013**: It MUST list every model role. `gata`, `pipeline.py` and
  `newsletter_merge.py` MUST all take their models from it.

| Section | Used for | Providers | Preferred models, in order |
|---------|----------|-----------|----------------------------|
| `panelists` (3 slots) | Panels, article research, engagement-image idea, HTML explainer | any | as today, with `claude-haiku-4-5-20251001` → `claude-haiku-5-5` |
| `aggregator` | Panel decisions | any | `grok-4.3`, `claude-sonnet-5-5`, `gemini-3.8-flash` |
| `newsletter` | Newsletter merge, tried in written order | any | `gemini-3.1-flash-lite`, `gemini-3.5-flash-lite`, `gemini-3.8-flash`, `gemini-3.1-pro-preview`, `claude-haiku-5-5`, `grok-4.20-0309-non-reasoning`, `grok-4.3`, `grok-4.5`, `claude-sonnet-5-5`, `claude-opus-5-5` |
| `audience` | Audience inference and mood | Google | `gemini-3.5-flash-lite`, `gemini-3.8-flash` |
| `topics` | Topic discovery | Google | `gemini-3.5-flash-lite` |
| `image` | Image creation | Google | `gemini-3.1-flash-image`, `gemini-3-pro-image` |
| `image_check` | Image evaluation | Google | `gemini-3.8-flash`, `gemini-3.5-flash-lite` |

  Two roles named in the questions get no section: research has no models of its
  own (it uses each panelist slot's first choice), and the "general text" list in
  the code is used by no run, so it is removed.

- **FR-014**: A model of a provider a section cannot use MUST be rejected with an
  error naming the section.
- **FR-015**: Every active line MUST show its price. Under the first active line of
  each list (each panelist slot counts as a list), the alternatives MUST appear as
  commented lines: the newest stable, priced, current model of each tier from every
  provider the section can use, leaving out any already active in that list or
  barred by FR-011. One model is one line, so one `#` switches it:

```yaml
panelists:
  - # slot 1
    - {provider: claude, model: claude-sonnet-5-5}              # $2.00 in, $10.00 out per 1M tokens
    # - {provider: claude, model: claude-haiku-5-5}             # $0.10 in, $0.50 out
    # - {provider: claude, model: claude-opus-5-5}              # $4.00 in, $20.00 out
    # - {provider: claude, model: claude-fable-5-2}             # $8.00 in, $40.00 out
    # - {provider: gemini, model: gemini-3.8-flash}             # $0.75 in, $3.75 out
    # - {provider: grok, model: grok-4.7}                       # $2.00 in, $6.00 out
    - {provider: gemini, model: gemini-3.5-flash-lite}          # $0.30 in, $2.50 out
    - {provider: grok, model: grok-4.20-0309-non-reasoning}     # $1.25 in, $2.50 out
```

- **FR-016**: The file in use (including one named by `--providers`) MUST be
  rewritten only when its content would change: a replacement, a changed price or
  alternative, or a missing section. An active model changes only when it is
  discontinued. A replaced line notes the old model and the date.
- **FR-017**: A rewrite MUST keep the header comment, the order, every `timeout` and
  every active entry that is not discontinued. Notes on replaced lines and lines
  commented out as discontinued also stay. Other hand-written comments are
  replaced. Nothing is committed to git.
- **FR-018**: When no file is found in the usual places, the command MUST create
  `~/.gata/providers.yaml` from the preferred models, after selection.

### `models.yaml`

- **FR-019**: It sits in the same folder as the `providers.yaml` in use and is
  created there if absent, from a copy shipped with the program.
- **FR-020**: It MUST record every text model the three providers list, and
  Google's image-creation models: provider, name, kind, tier, stable or not, prices
  including long-prompt prices, release date and shutdown date where published,
  named replacement, effort support, and whether it is discontinued. Discontinued
  models stay, marked.
- **FR-021**: Fetched facts overwrite recorded ones. A tier written by the operator,
  and a recorded price the provider's page does not give, are kept. It is rewritten
  only when its content would change.
- **FR-022**: It MUST be the only source of prices; the price tables and model
  lists in the code are removed.

### Reporting and costs

- **FR-023**: At default screen output the command MUST print one line for each
  replacement, skipped check, upcoming shutdown and file created or rewritten, and
  nothing else about selection.
- **FR-024**: The trace log MUST record the models chosen for every role, why each
  replacement was chosen, and which candidates were rejected. Selection warnings
  MUST also reach each `run.log` the command writes.
- **FR-025**: Costs MUST use the price in force on the run date, including a
  provider's higher long-prompt price when a request crosses its threshold.
- **FR-026**: Google thinking tokens and Grok reasoning tokens MUST be counted
  once, as output tokens. (The Grok part was not in the questions. A trace from
  2026-11-30 shows reasoning tokens reported separately and charged: for one reply
  xAI charged $0.0057 and the program's method gives $0.0045.)
- **FR-027**: The low-effort setting for Claude panelists MUST apply to every
  Claude model whose model list says it supports effort.
- **FR-028**: Before `claude-haiku-5-5` becomes a default it MUST answer one real
  call, including with the panelist effort setting.

### Key Entities

- **Role**: One job that needs a model; a section of `providers.yaml`.
- **Preferred model**: An active line in a role; used while it exists.
- **Model record**: One entry in `models.yaml`.
- **Tier**: The class within a provider inside which one model may replace another.

### Added at PR review (2026-12-01)

The project lead asked for these three findings of PR #52 to be fixed in it.

- **FR-029**: The cost footnote of a run summary MUST say that figures are estimates
  based on the token prices recorded in `models.yaml`.
- **FR-030**: Where an image reply lists how many of its output tokens are picture,
  only those are charged at the picture price; the rest of the output, thinking
  included, at the text-and-thinking price. The trace entry shows the picture count.
  A reply without that breakdown is charged at the picture price.
- **FR-031**: Trend Scout run on its own (`python agents/trend_scout.py`) MUST follow
  FR-001 and take its models from the `topics` section.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: With any one active model renamed to a non-existent name of the same
  tier, every command still completes, and its screen output names the change.
- **SC-002**: Changing a role's default takes exactly two edited lines in one file.
- **SC-003**: With all sources answering, the check adds under 10 seconds; with all
  of them hanging, no more than 20.
- **SC-004**: With all sources failing, every command runs with the same models as
  its file lists.
- **SC-005**: A second run with unchanged provider data modifies no file.
- **SC-006**: For a real run, each call's reported cost is within 1% of the tokens
  in its trace entry (input, output, thinking and reasoning) multiplied by the
  recorded prices. Web search fees and cached-input discounts are not counted.
- **SC-007**: No model name in program code decides which model is called, what it
  costs or how it is configured; those come from the two files.
- **SC-008**: Automated tests make no network calls.

## Approved wording changes

Approving this spec approves the following.

### Constitution §1 (version 1.7 → 1.8)

Replace the last three bullets of §1 ("Default models are NOT named…", "Rules every
default model must follow…", "Changing defaults…") with:

> - Default models are NOT named in this constitution. Each role's preferred models
>   are listed in `providers.yaml`, and `models.yaml` records each model's tier and
>   prices
> - Rules every default model changed in the repository must follow: (a) a model its
>   provider currently serves, verified against official documentation plus one real
>   call at the time of change; (b) the newest stable model of the same tier as the
>   one it replaces — never a preview-only successor, and never a higher tier without
>   the project lead's approval; (c) priced in `models.yaml`; (d) image generation
>   uses stable models
> - Automatic replacement: when a preferred model is discontinued, the program may
>   replace it at the start of a command, without prior approval or a test call, only
>   by a model of the same provider and tier that is stable (never a preview) and
>   priced. Among those it takes the one announced to last longest, then the
>   cheapest, then the newest, and reports the change with both prices. A Grok
>   panelist is never an aggregator model
> - Changing defaults under these rules, by a person or automatically, needs no
>   amendment; changing these rules does

Amendment log entry:

> v1.8 (date of approval) — Spec 059: §1 places preferred models in `providers.yaml`
> and model facts in `models.yaml`, and allows the program to replace a
> discontinued model automatically under stated rules. Approved by the project
> lead, (date of approval).

Amendment record row:

> | 1.8 | (date of approval) | §1 | Preferred models in `providers.yaml`, facts and prices in `models.yaml`; automatic replacement of discontinued models allowed under stated rules (Spec 059) | Jose Santos |

### CLAUDE.md

Add to the Completed Stages table:

> | 059 | Automatic model selection — every command checks each provider's models, prices and retirement dates before its first model call; a discontinued model is replaced (same provider and tier, stable, priced; longest announced life, then cheapest) and reported; `providers.yaml` covers every model role with prices and commented alternatives and is rewritten or created as needed; new `models.yaml` is the only source of prices; thinking, reasoning and long-prompt prices counted; `claude-haiku-4-5-20251001` → `claude-haiku-5-5`; constitution v1.8 (§1) | ✅ |

### TODO.md

- Remove the whole "Automatic model selection" item.
- In "Provider abstraction refactor", replace the bullet "What remains after
  automatic model selection (Spec 059), which may already have moved some model
  lists into config." with:

> - Spec 059 put every role's model list in `providers.yaml` and every price in
>   `models.yaml`; what remains is moving each provider's code into its class.

## Paid live calls

Estimated **$1.00**, capped at **$2.00** (list prices). Model lists and pages are
free.

| Check | Estimate |
|-------|----------|
| `claude-haiku-5-5` test calls | under $0.01 |
| Article run with one forced replacement (`--image-prompt-only`) | $0.40 |
| `gata` run, one audience, with image | $0.40 (was $0.83 for two when every image was rejected) |
| Newsletter merge on a temporary copy | $0.16 |

## What does NOT change

- No new LLM provider; OpenAI is not used and its price page is not read.
- Agent prompts, panel topology and the order of fallbacks.
- No option to turn the check off.
- Web search fees and cached-input discounts are still not counted in cost
  reports.
- Provider code stays where it is (the provider abstraction refactor is separate).

## Assumptions

- Provider pages keep roughly their present layout; when one changes, the check
  keeps the last known facts and warns, and a person updates the reader.
- No standing Grok retirement page was found, so Grok replacements are decided by
  price and release date.
- Every text model can do every text role, including web search and reading images.
- A replacement that passes the rules may still behave differently; if its call
  fails, the existing fallback order applies.
- The newsletter list is tried as written. Today the code sorts it by price; the
  starting order is today's, with Haiku 5.5 in its price position.
- Reading prices on each run replaces the planned manual price edit for Google's
  1 January 2027 change.
- This ships as version 1.36.0 with README, architecture notes and changelog
  updated.

## Decisions on record

- 2026-11-30: new spec 059 implementing the whole TODO item; check at the start of
  every run; preferred model if it exists, else longest announced life, else
  cheapest; same tier; no previews; Grok panelist differs from aggregator; new
  `models.yaml`; `gata` reads `providers.yaml`.
- 2026-12-01: all recommendations to nine questions accepted (Google prices not
  OpenAI; every role in `providers.yaml`; alternatives per role; retirement pages;
  tier rule; meaning of discontinued; write only on change; `models.yaml` as only
  price source; switch to Haiku 5.5), except that a missing `providers.yaml` is
  created.
