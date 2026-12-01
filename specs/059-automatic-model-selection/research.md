# Research: Automatic model selection (Spec 059)

Facts checked on 2026-12-01 against saved copies of every source.

## R1. Model lists

| Provider | Request | What it gives | Notes |
|----------|---------|---------------|-------|
| Claude | `GET /v1/models?limit=100`, headers `x-api-key`, `anthropic-version` | `id`, `display_name`, `line`, `lifecycle`, `retires_at`, `created_at`, `capabilities.effort.supported` | Paged (`has_more`, `last_id`). No aliases: an unlisted name is asked for with `GET /v1/models/{name}` (404 = does not exist) |
| Google | `GET v1beta/models?pageSize=200`, header `x-goog-api-key` | `name` (`models/…`), `supportedGenerationMethods` | Paged (`nextPageToken`). No release dates, tiers or prices |
| Grok | `GET /v1/language-models`, `Authorization: Bearer` | `id`, `aliases`, `created`, modalities, prices (12500 = $1.25 per 1M), long-context prices and threshold | |

## R2. Pages

- **Claude prices**: the first table under `## Model pricing`; columns named in the
  header row. Rows are matched to models by display name. A name may carry
  "(for prompts up to N tokens)" / "(for prompts over N tokens)" (long prices) or a
  link in brackets (ignored). Later tables (batch) repeat names and are not read.
- **Claude retirement**: the "Model status" table (`API model name | Current state |
  Deprecated | Tentative retirement date`). "Not sooner than …" and "To be
  announced" are no date. "Retired" means shut down. "Recommended replacement" tables
  give replacements.
- **Google prices**: one `## Name {% id="…" %}` section per model; the model names are
  the backticked names above the first rule (`{% hr /%}`). The first price table is
  the Standard tier; the paid column is the third cell. Shapes seen: `$X`;
  `$X (text / image / …)`; `$X through <date>.` / `$Y starting <date>.`;
  `$X, prompts <= 200k tokens` / `$Y, prompts > 200k`; image models
  `$X (text and thinking)` / `$Y (images)`; `$X per image` (not a token price: left
  unpriced).
- **Google retirement**: `{% table %}` blocks of `Model | Release date | Shutdown date
  | Recommended replacement`. "No shutdown date announced" and "N/A" are no date. A
  replacement cell saying requests are routed means redirected: from the "effective"
  date if one is given, otherwise now.

## R3. Decisions

**Date-dependent prices** — A record keeps the price in force and, when the page
announces one, the later price with its start date; cost calculation switches on that
date even if no check has run since. *Alternative rejected*: keep only today's price
(stale after 1 January 2027 when offline, against FR-025).

**Image models' thinking tokens** — Google prices image output and "text and
thinking" output differently. Thinking tokens are counted once, as output tokens, at
the text-and-thinking price. *Alternative rejected*: the image price (would overcharge
up to 20 times).

**Image replies' other output** — A real reply on 2026-12-01 had 1,768 output tokens,
1,120 of them listed as picture and no thinking count. The rest is charged at the
text-and-thinking price (FR-030). This follows the price page ($60 pictures, $3 text
and thinking; $0.067 per 1K picture = 1,120 tokens); no bill has been compared.

**Reasoning tokens** — Whether a reply's output count already includes reasoning is
read from its own totals: they are added only when
`total ≥ input + output + reasoning`. Seen in a real chat reply (2310 + 664 + 499 =
3473: not included). This protects the Responses API, whose behaviour is checked in
the live run.

**Time limit** — All requests run in daemon threads with a shared 20-second deadline;
each request is read in pieces and abandoned after 10 seconds. A thread pool was
rejected because its threads are joined at exit, so a hung source could still delay
the command.

**Keys** — Requests that carry a key do not follow redirects (custom key headers would
be forwarded to the new host).

**Shipped files** — `core/providers.yaml` (preferred models) and `core/models.yaml`
(model facts) are package data. The repository's root `providers.yaml` stays the
operator's file. The `models.yaml` written beside it is a working file and is ignored
by git; it can be deleted at any time and is recreated from the shipped copy.
*Alternative rejected*: committing a second copy of `models.yaml` that every price
change would dirty. This is flagged for the PR review.

**A recorded tier is never recomputed** — so a tier written by the operator survives
(FR-021). A tier is computed only for a record that has none.

**Current model** (for alternatives, FR-015) — not discontinued and with no announced
shutdown date.

**Rewrite test** — `providers.yaml` is rewritten when the lines the program manages
(active entries with their comments, alternatives, discontinued lines, section names)
differ from what it would write; a hand-written comment alone causes no rewrite.
`models.yaml` is rewritten when its parsed content differs.

**Where selection results live** — `core/roles.py` holds the command's chosen models;
agents read their role from it, so no function signature carries model names through
the pipeline. Before any selection it serves the shipped preferred models.
