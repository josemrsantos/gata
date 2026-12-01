# CHANGELOG

> **Renumbered 2026-12-01.** From the release written here as 1.32.0, the numbers in this
> file ran one ahead of the releases published to PyPI and GitHub, because the release
> tool works each number out from the commit messages and ignores the one written by
> hand. Headings from v1.31.2 to v1.35.0 now carry the published numbers. Before:
> 1.32.0, 1.32.1, 1.33.0, 1.34.0, 1.34.1, 1.35.0, 1.36.0. After: 1.31.2, 1.31.3,
> 1.32.0, 1.33.0, 1.33.1, 1.34.0, 1.35.0. Specs written before this keep the old numbers.

## v1.35.0 (2026-12-01)

### Features

* feat: models are checked, chosen and priced automatically

* **Check at the start.** `gata`, `pipeline.py` and `newsletter_merge.py` read each
  provider's model list, and Anthropic's and Google's price and retirement pages,
  before the first model call (about a second, never more than 20, no cost).
* **Replacement.** A model that no longer exists is replaced by one of the same provider
  and tier that is stable and priced — the one announced to last longest, then the
  cheapest, then the newest — and reported with both prices. No approval and no price
  limit. An announced shutdown warns. A provider that cannot be checked changes nothing.
* **`providers.yaml`.** Every role is now in it (`newsletter`, `audience`, `topics`,
  `image`, `image_check` are new), each active line shows its price, and alternatives
  are listed as comments: move a `#` to change a default. It is rewritten only when
  something changes, and created in `~/.gata/` when none exists. `gata` reads it now.
* **`models.yaml`.** New file beside it, the only source of prices.
* **Defaults.** `claude-haiku-4-5-20251001` → `claude-haiku-5-5`. The newsletter list is
  tried in the written order. The unused Claude fallback list is gone.
* **Cost reports are higher and closer to the bill.** Google thinking tokens and xAI
  reasoning tokens were not counted; in one test call `gemini-3.8-flash` returned 2
  answer tokens and 2,507 thinking tokens. Long-prompt prices and Google's 1 January
  2027 price change now apply by themselves, which replaces the manual price edit
  noted under v1.33.1.
* **Image costs.** Only the tokens a reply lists as picture are charged at the picture
  price; its other output was charged at that price too, which overstated one measured
  image by about $0.04. The summary footnote now says prices come from `models.yaml`.
* **Trend Scout on its own** (`python agents/trend_scout.py`) now runs the same check
  and uses the `topics` models of `providers.yaml`.
* **Governance.** Constitution v1.8 (§1): automatic replacement under stated rules.

## v1.34.0 (2026-11-30)

### Features

* feat: a full trace log of every command

* **Trace log.** `gata`, `pipeline.py` and `newsletter_merge.py` now write one
  `trace_<date>_<time>.log` per command, on by default: `DEBUG` messages, printed
  lines, every model call with its full prompt, reply, tokens, estimated cost and
  errors, one line per web request, and how the command ended. It is written as the
  command runs, so a stopped run keeps what happened.
* **Where.** The run's bundle folder; the topic folder for a `gata` run with several
  audiences; the edition folder for a newsletter merge; `~/.gata/logs/` when a command
  stops before its folder is known.
* **Safety.** API key values are masked, request headers are never recorded and images
  appear as type and size. The file holds full prompts and articles.
* **New option.** `--no-trace`. Terminal output is unchanged either way.
* **Fix.** A `run.log` left by an earlier run in the same folder is removed.
* **Governance.** Constitution v1.7 (§2): the trace log may record image requests.

## v1.33.1 (2026-11-30)

### Bug Fixes

* fix: replace retired and rerouted models, keep Gemini sources, and make the research claim true

* **Models.** `grok-build-0.1` reached end of life on 2026-11-19, so the Grok panel seat was
  being answered by Gemini and Grok research returned nothing. It is replaced by
  `grok-4.20-0309-non-reasoning` ($1.25 / $2.50 per million tokens). Google routes
  `gemini-2.5-flash` and `gemini-2.5-pro` elsewhere from 2026-12-01, so they are replaced by
  `gemini-3.5-flash-lite` ($0.30 / $2.50) and `gemini-3.8-flash` ($0.75 / $3.75), Google's own
  replacements (each one tier down). The two old Gemini names stay priced as their
  replacements; the `grok-build-0.1` price row is removed. An operator's own `providers.yaml`
  outside the repository is not changed.
* **Gemini sources.** Every Gemini source was excluded because Google's redirect host, cached as
  "low reliability", was judged instead of the website. Sources are now judged, titled and
  published by their destination address; a link with no destination is dropped.
* **Disclosure.** The article footer now counts and names only the models whose research
  returned findings, instead of always claiming Claude, Gemini and Grok. New warnings flag a
  model that keeps no source, and an article with no Sources section.
* **Dated follow-up.** On 2027-01-01 the `gemini-3.8-flash` and `gemini-2.5-pro` price rows in
  `llm/gemini.py` become $1.50 / $7.50.

## v1.33.0 (2026-10-27)

### Features

* feat: plain-text panel replies — no more `<verdict>` tags or JSON, and failures you can trace

Models kept ignoring the tags and the "return JSON" instruction. Each slip cost a retry, a lost
panelist or a noisy warning, and the warnings did not say which model had slipped.

* **No tags, no JSON.** Panelists just answer. The aggregator writes `PICK: N` and then its answer.
  The Satirist writes plain `LABEL: value` lines (`PANELS`, `LAYOUT`, `TITLE`, then one `PANEL n` block
  with `SCENE`, `CAPTION`, `BEAT`) — the same information the JSON held. Source-domain classification
  is one line per domain, e.g. `nytimes.com: paywalled, high`.
* **Forgiving readers.** Label drift (`Scene 1:`, `**CAPTION**:`, `## Panel 1`), bold, code fences and
  the old `<verdict>` tags or JSON are all still understood, so a model that ignores the new format
  does not lose its work.
* **Satirist rules.** The panel count is the number of `PANEL n` blocks. A panel without a `SCENE`, or
  (in a multi-panel cartoon) an empty `BEAT`, makes the reply unusable and triggers the one retry; a
  missing title becomes the topic, a missing caption is left empty, a missing layout is horizontal.
  Each fallback is logged.
* **Traceable failures.** Every parse failure or fallback writes a WARNING to `run.log` naming the
  panel, who answered, the round, the model, why the reply was cut off if the provider says so
  (`stop_reason`, output tokens), what was wrong, what we did, and the first 400 characters of the reply.
* **Retries.** The one retry now uses a reminder written for each agent's own format. An unusable
  aggregator reply gets the same single retry (new); a second failure is used as it is.
* Constitution v1.6: §3 and §6 describe the plain-text contract. `DualPersonaLoop` and `ParallelPanel`
  (unused by any agent) keep the old strict reader.

## v1.32.0 (2026-10-12)

### Features

* feat: `--image-prompt-only` — run everything except the picture, get the Gemini request as a file

Making the image is the slowest, most expensive and least reliable step, and you could never see what
Gemini was actually asked to draw. A real run lost Gata entirely — the concept failed to parse, the
request had no description of the cat, the picture showed a human, and three paid attempts were shipped.

* **New flag** `--image-prompt-only` on both `gata` and `pipeline.py`. All text stages run and the usual
  text bundle is written, but no image is made and the Image Evaluator does not run, so there is no
  image cost.
* **New file** `image_prompt.txt` in each audience's bundle folder: a short header (title, picture size
  such as 1200x644 with `--linkedin-post`, and a note that the title banner and crop are not applied),
  a line saying "paste everything below this line into Gemini", then the exact request a normal run
  sends. The terminal says no image was auto-generated and where the file is.
* **Same text as a real run.** The request is now built in one place that normal runs and this mode both
  use, so the file cannot drift from what Gemini really receives.
* **Warning when Gata is missing.** If the request does not contain the Gata description, you get a
  visible warning (the file is still written).
* With `--research-only` the flag does nothing (there is no image) and you are told so. `prompt_card.txt`
  is unchanged; the explanation pages and LinkedIn outputs still work.
* Constitution v1.5: §2 ("the image prompt is never written to disk") gains this one exception.

## v1.31.3 (2026-10-12)

### Fixes

* fix: spec 057 — a panelist that forgot the `<verdict>` tags is no longer dropped

In a real run Gemini answered the Satirist panel with correct JSON but no `<verdict>` tags, so it was
silently dropped for the rest of the run (the prompt says both "wrap in tags" and "only valid JSON").
Two fixes: a reply that is entirely valid JSON (plain or in a markdown fence) is now accepted as the
verdict, with a warning in `run.log`; and a reply that is still unusable gets one retry with a format
reminder before the panelist is dropped. The retry's cost is included in the run's cost report.


## v1.31.2 (2026-10-05)

### Fixes

* fix: run resilience — aggregator fallback, research checkpoint, title fit, test isolation

A real edition run (4 angles, `--html`, `--linkedin-post`) lost its LinkedIn post and explanation pages
when xAI answered 403 ("credits used / monthly spending limit"), and showed two more flaws. Fixed:

* **Aggregator fallback.** `gata`'s built-in aggregator was Grok only, so one Grok outage failed every
  panel's final step (source classification, angle planning, the HTML editor). It is now Grok, then
  Claude, then Gemini — the same order `providers.yaml` already used. The newsletter merge uses the same chain.
* **Research checkpoint.** The paid web research ($0.42 of a $0.61 run) was thrown away when a later stage
  failed. `--linkedin-post` / `--research-only` now save each provider's findings and sources to
  `linkedin_research.json` in the run's bundle folder as soon as the research ends.
* **Long titles are no longer clipped.** A long title on a narrow, vertical cartoon ran past the right
  edge ("Hook" lost its k). The title now shrinks until it fits.
* **Tests no longer write into `output/`.** The `pipeline.py` tests left zero-telemetry "runs" in your
  real output folder; they now run from a temporary folder.

## v1.31.1 (2026-10-04)

### Fixes

* fix: spec 054 amendment — Claude 5 models crashed when a reply started with a thinking block

The new default Claude models (`claude-sonnet-5-5`, `claude-opus-5-5`) decide per request whether
to think, and a reply that thinks begins with a thinking block. `ClaudeProvider` assumed the first
block was text, so those replies raised an error and the Claude panelist was dropped from the
panel — on real prompts Sonnet 5.5 thought on every Satirist call, and Opus 5.5 on every call.
The verification in 1.30.0 used a trivial prompt that models answer without thinking, so it missed this.

* `ClaudeProvider` now returns the text blocks of a reply and ignores thinking blocks; a reply with no
  text raises an error that names the model, stop reason and the billed tokens and cost (a crashed call
  is still billed, but was invisible in the cost report). A reply that stopped at `max_tokens` is logged
  as a warning.
* Claude panelists now run at `effort: low` on the models that support it, which removed the thinking in
  every measured Sonnet 5.5 call and roughly halved a Satirist call's cost ($0.017 → $0.009). The aggregator,
  newsletter editor and research calls are unchanged; Haiku 4.5, which does not support the setting, is not sent it.
  Joke quality at low effort has not been measured.
* Correction to 1.31.0: a cartoon run costs about $0.25 (typical $0.17–$0.37) and about two minutes, measured
  over 28 earlier runs — not $0.13–$0.20.

## v1.31.0 (2026-10-04)

### Changes

* feat: spec 055 — single-audience default for `gata`

`gata "<topic>"` used to guess several audiences for the topic with Gemini and then
always add a "UK public" audience, so a typical run paid for about two cartoons. It now
generates one cartoon, for the built-in `uk-tech-engineers` audience (British software
engineers and developers, English, dry British wit), with no audience-guessing call.
A one-audience run costs roughly $0.25 (typical $0.17–$0.37) and takes about two minutes
(measured over 28 earlier cartoon runs), so the default saves about that much per run.

* New repeatable `--audience NAME` option: names of communities in `communities.yaml`
  (read from the current folder). It replaces the default, runs one cartoon per
  distinct name in the order given, and rejects an unknown or empty name before any
  paid call, listing the valid names. Named audiences get file-safe names.
* New `--infer-audiences` option restores the previous behaviour exactly (audiences
  guessed for the topic, with the UK public added when none is UK). It cannot be
  combined with `--audience`.
* `--research-only` runs once, for the first selected audience (the default, the first
  `--audience` value, or the first guessed audience with `--infer-audiences`).
* `newsletter_merge.py` now defaults to reading each story's `uk-tech-engineers`
  folder, so it finds default `gata` output; use `--audience uk` for editions built
  before this change.
* This supersedes, for default runs, the rule from specs 010 and 015 that a UK audience
  is always present; both still describe the behaviour under `--infer-audiences`.

## v1.30.0 (2026-10-04)

### Changes

* feat: spec 054 — model currency refresh II (defaults, fallback chains, cost tables)

Providers keep releasing and retiring models, so the built-in defaults and the
cost tables had drifted. Each default was checked against the provider's official
documentation and then with one short real call per model (results recorded in
`specs/054-model-currency-refresh-ii/research.md`). What changed:

* Claude defaults move to the newest model of the same tier: `claude-sonnet-4-6`
  → `claude-sonnet-5-5` and `claude-opus-4-7` → `claude-opus-5-5`. Haiku 4.5 has
  no newer model and stays.
* Gemini: only Flash-Lite moves (`gemini-2.5-flash-lite` → `gemini-3.5-flash-lite`),
  because that model now returns 404 for our key. `gemini-2.5-flash` and
  `gemini-2.5-pro` still work and are unchanged.
* The image chain is now `gemini-3.1-flash-image` → `gemini-3-pro-image`. The
  `-preview` image names and `gemini-2.5-flash-image` are documented as shut down
  (they still answered a live call, so they keep a price entry).
* Grok is unchanged (`grok-4.3` aggregator, `grok-build-0.1` panelist); the old
  `grok-3*` names still redirect to and bill as `grok-4.3`.
* Cost tables now price every non-retired Claude model, plus the new Gemini and Grok
  models. This also fixes `claude-sonnet-5`, which was priced at $3/$15 instead of
  its real $2/$10, and stops the new defaults from reporting a $0.00 cost.
* Constitution §1 amended to v1.3 so its model names match the code.

Dated follow-ups: re-check Haiku 4.5 after 2026-10-15; remove the Opus 4.5 price
rows after 2026-11-24 and the Sonnet 4.5 rows after 2026-11-30; update
`gemini-3.8-flash` to $1.50/$7.50 after 2026-12-31.

## v1.29.2 (2026-09-15)

### Fixes

* fix: spec 042 amendment — `--linkedin-post` research/title-fetch executor hang

A real `--linkedin-post` run hung for over two and a half hours (process
alive, near-zero CPU) after logging timeout warnings for all three research
providers. Root cause: `research_all_panelists()` and `_resolve_sources()`'s
title-fetch step both used `concurrent.futures.ThreadPoolExecutor` as a
context manager while also giving up on individual futures via
`future.result(timeout=...)` — exiting the `with` block still blocks on
`shutdown(wait=True)` until every submitted thread returns, including ones
already logged as timed out. Fixed by (1) passing an explicit per-call
`timeout` directly to the underlying Claude/Grok/Gemini SDK calls, so the
network operation itself is bounded, and (2) replacing both `with`-managed
executors with an explicit `shutdown(wait=False, cancel_futures=True)`
after each result-collection loop, so a straggler thread can no longer
block the caller.


## v1.29.1 (2026-09-03)

### Fixes

* fix: spec 053 — LinkedIn Post panel `max_tokens` follow-up

A real `--research-only` run's persisted `run.log` (Spec 050) showed the
same truncation mechanism Spec 052 fixed at Angle Planning recurring at two
other `agents/agent_linkedin_post.py` `FairParallelPanel` call sites:
Domain Classification (`max_tokens=1000`, 3 truncations in one run) and
LinkedIn Article Writing (`max_tokens=3000`, 1 truncation despite already
carrying the file's largest budget). Spec 052's recovery fallback meant no
panelist was lost and no content was broken, but this proactively raises
both budgets — Domain Classification 1000 → 2000, Article Writing 3000 →
4000 — to reduce how often that recovery path is needed.


## v1.29.0 (2026-09-01)

### Features

* feat: spec 050 — quieter default terminal output + persistent logging

The terminal was dominated by ~20+ WARNING lines and a full per-agent/
per-model cost breakdown, burying whether a run succeeded and where its
output landed. `run_pipeline()`'s final print is now a single
`TOTAL: {duration}s — ${cost}` line by default (progress markers like
"Cultural Strategist..." stay, as a lightweight liveness signal); a new
`--verbose`/`-v` flag on both `pipeline.py` and `gata` restores today's
full per-agent/per-model breakdown plus `INFO`-level logs on screen.
`summary.txt`/`telemetry.json` are completely unaffected — full detail is
always saved to the bundle regardless of this flag.

`pipeline.py`'s `logging.basicConfig` level also moves from an
unconditional `INFO` to `WARNING` by default, unifying it with `gata`'s
existing default — `--verbose` restores `INFO` on both.

Separately: every `run_pipeline()` call now captures its own
`WARNING`-and-above log records (via a small in-memory handler installed
for the duration of that call) and persists them to a new `run.log` inside
that run's bundle directory, regardless of terminal verbosity — present
only when a run actually logged something, same omission convention as
every other optional bundle file. This closes the exact gap that stalled
the Spec 052 investigation: the real failure detail behind a WARNING was
previously visible only in a terminal that was long gone by the time
anyone went looking.


## v1.28.1 (2026-08-31)

### Fixes

* fix: spec 052 — FairParallelPanel verdict truncation drops a panelist

A retrospective audit of 92 persisted FairParallelPanel transcripts found
that in 29 of them (~32%), gemini-2.5-flash — and only gemini-2.5-flash —
produced a valid round-1 response and then silently vanished from round 2
onward. A live LinkedIn Angle Planning run root-caused it: round 2's
peer-reactive prompt produces a longer response, which was getting cut off
by `max_tokens` before the closing `</verdict>` tag, and the shared
`_extract_proposer_verdict()` parser required both an opening and closing
tag — treating the truncation as a hard protocol violation and dropping the
panelist entirely, discarding an otherwise-complete, good-faith response.

Two fixes:
- `_extract_proposer_verdict()` (shared by DualPersonaLoop, FairParallelPanel,
  and the legacy ParallelPanel) now recovers the content after an opening
  `<verdict>` tag when the closing tag is missing, logging a WARNING instead
  of raising. A response with no opening tag at all is unchanged — still a
  hard failure, since that's a genuine protocol violation, not a truncation.
- LinkedIn Angle Planning's panelist/aggregator `max_tokens` raised from
  1200 to 2500 — the one call site with live-proven evidence its budget was
  too tight for a round-2 response.

Deliberately not touched: Cultural Strategist's and Satirist's `max_tokens`
(the default 2048) — their historical drops are a well-supported hypothesis,
not proven, since the actual failure reason was never persisted to a log
file (see the upcoming Spec 050 persistent-logging work). The shared parser
fix protects them regardless of which mechanism turns out to be the cause.


## v1.28.0 (2026-08-30)

### Features

* feat: spec 046 — research-only mode

Adds `--research-only` to both `pipeline.py` and the `gata` CLI. When set, the
entire satirical pipeline (Cultural Strategist, Satirist, Image Generator,
Image Evaluator) is skipped entirely — no cartoon, no image cost, no concept
generation — and only the researched-article engine (Spec 042) runs, against
a minimal EnrichedBrief built directly from the topic (the same construction
`--direct` already used, now shared via a `core.runner._minimal_brief()`
helper).

- By default this produces a new, fully neutral, unbranded `research_report.md`
  in the output bundle — no Gata references, no closing/subscribe block, no
  "Behind the Scenes" tech-stack promo, just the article, Sources, Pipeline
  Metrics, and the AI-authorship disclosure.
- Combined with `--linkedin-post`, it instead produces the existing
  Gata-branded `linkedin_post.md` / `linkedin_notification.txt` — for the
  first time reachable without any cartoon concept behind it, since that
  article generation never actually depended on one.
- `agent_linkedin_post.generate_linkedin_post()` gains a `branded: bool = True`
  parameter controlling only final assembly; every research/angle-planning/
  citation-writing stage is identical regardless, so exactly one expensive
  panel run happens per invocation, never two.
- On the `gata` CLI, `--research-only` runs the pipeline exactly once (using
  only the first inferred audience) instead of once per inferred audience,
  since a single report has no per-audience image variants.
- Bundle location is independent of any image path: `output/research/
  {topic_slug}_{timestamp}/`.


## v1.27.0 (2026-08-29)

### Features

* feat: spec 042 amendment 2 — curated, paywall-free, numbered references

Sources previously published were the full deduplicated union of every
panelist's own research, regardless of paywall status, outlet quality, or
whether the final article actually referenced them. This amends spec 042
in place (CLAUDE.md RULE 18 — Living Spec, evolving the same Sources feature
043/044/045-adjacent work already built on) to:

- Steer research queries toward academic/reputable sources up front.
- Classify every newly-seen source domain (paywalled?, reliability
  high/low) via a dedicated FairParallelPanel — a panel decision, not a
  single model's call, cross-checked and cached indefinitely in a new
  gitignored source_domains.duckdb (never fully loaded into memory).
  Filtering happens immediately after research, before angle-planning or
  writing ever sees a bad domain's sources — the earliest point possible,
  since each provider's own search tool is a server-side black box with no
  earlier hook to gate against.
- Give the writing panel a shared numbered candidate list and have it cite
  inline as [N], for real footnote-style credibility. FairParallelPanel
  gains an optional round_validator hook (None for every other caller —
  Cultural Strategist, Satirist, Explainer, Engagement Image Concept, and
  this feature's own research/angle-planning stages are unaffected) that
  nudges a panelist mid-deliberation if any section over-cites.
- After writing, code determines which numbers were actually cited, drops
  invalid/hallucinated indices, caps at 15 distinct sources, renumbers
  sequentially, and rewrites the text and Sources list to match exactly.

Found and fixed during live verification: the classification panel's own
real cost (a full 3-panelist, 3-iteration deliberation) was being silently
dropped from telemetry — confirmed live where a ~$0.02/29s panel run never
appeared in the cost summary. Fixed by threading its AgentTelemetry through
_classify_domains_panel's return value instead of discarding it.

Re-verified live afterward: a real --linkedin-post run produced a
linkedin_post.md with 8 real academic/institutional sources (Stanford HAI,
WEF, arXiv, Microsoft Research, MIT, Morgan Stanley), zero sketchy domains,
in-text [1]-[8] footnotes matching the Sources list exactly, and the
Domain Classification panel's real cost correctly appearing in the total.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_017gnFjKirSKfCU2Kqa1mCSN ([`e7c52a8`](https://github.com/josemrsantos/gata/commit/e7c52a8f5139934c726e055c427b7abef3f70ce6))


## v1.26.0 (2026-08-29)

### Documentation

* docs: CLAUDE.md — add RULE 18, default to spec-kit's Living Spec model

Prior practice (specs 043/044/045) followed spec-kit's "Flow-Forward" model —
a new spec number per incremental change, preserving each prior spec's exact
historical record. Going forward, an evolution of an already-shipped, still-
active spec defaults to spec-kit's other documented model, "Living Spec":
amend that spec's own spec.md/plan.md in place instead. A new spec number is
reserved for genuinely new capability or an explicit ask to preserve history
for a specific change. Forward-looking only — specs 043/044/045 are not being
retroactively folded back into 041/042.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_017gnFjKirSKfCU2Kqa1mCSN ([`22c6aa2`](https://github.com/josemrsantos/gata/commit/22c6aa2b8f0137b780f04fb3f3684c4b6fa76773))

* docs: mark specs 043, 044, 045 complete in CLAUDE.md

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_017gnFjKirSKfCU2Kqa1mCSN ([`16596f4`](https://github.com/josemrsantos/gata/commit/16596f4925e6ed5fa9aebd21366f0fcd0e37aae8))

### Features

* feat: spec 042 amendment — Executive Summary + reordered meta content

linkedin_post.md required a fixed manual cleanup pass before every publish:
moving the Pipeline Metrics line and the AI-authorship disclosure from right
after the title down to the bottom of the article, and adding an "Executive
Summary" heading above the unlabeled lead paragraph. This amends spec 042 in
place (CLAUDE.md RULE 18 — Living Spec, since this evolves an already-shipped
feature rather than adding new capability) so the generated file already
matches what actually gets published.

The writer panel's <verdict> contract gains a fifth marker,
===EXECUTIVE_SUMMARY===, parsed the same way as the existing four — chosen
over a code-side heuristic split of BODY on its first heading, which would
have silently depended on markdown structure the prompt encourages but never
guarantees. _assemble_article no longer prepends the disclosure to the body;
both it and the Pipeline Metrics line are now appended to the end of the
static "Behind the Scenes" section instead. New order: title -> Executive
Summary -> body/closing -> Sources -> Behind the Scenes (ending with metrics
+ disclosure).

Verified live end-to-end (real Claude/Gemini/Grok calls, required since the
marker contract changed): confirmed the generated linkedin_post.md matches
the new order exactly, with the Executive Summary reading as a genuine
standalone paragraph and the banner/disclosure intact at the bottom.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_017gnFjKirSKfCU2Kqa1mCSN ([`33e119f`](https://github.com/josemrsantos/gata/commit/33e119f3df7e12b3e473319e68176005bf9b2866))


## v1.25.0 (2026-08-28)

### Features

* feat: spec 045 — LinkedIn feature image size correction

engagement_image.png and, when --linkedin-post is set on a single-panel or
horizontal-layout cartoon, the per-story cartoon.png too, were saved at
whatever resolution Gemini happened to return (typically 1408x768), not
LinkedIn's documented Article/Newsletter cover spec of 1200x644. LinkedIn's
own auto-crop then clipped parts of the image on upload.

ImageGeneration.generate() gains an opt-in target_size parameter. When set,
the Gemini call gets a best-effort image_config.aspect_ratio hint (the
closest of Gemini's fixed presets), but the real guarantee comes from
Pillow: the returned image is centre-cropped (never stretched) to the
target ratio, then resized to the exact target size, before the atomic
write. core/newsletter_merge.py always passes target_size=(1200, 644) for
engagement_image.png; core/runner.py passes it for the per-story cartoon
only when generate_linkedin_post is True and the chosen layout is
horizontal — a vertical multi-panel cartoon would be mutilated by a
landscape crop, so that case is left untouched.

Found and fixed during live end-to-end verification: the title banner is
added *after* the size correction and grows the canvas height, so a
titled cartoon was still landing off-size (1200x695, not 1200x644) even
with the fix in place. generate() now re-checks and re-fits the file to
target_size a second time, after the overlay, right before returning —
confirmed live afterwards with a real --linkedin-post run producing an
exact 1200x644 file with the banner intact.

The initial plan (and initial implementation) wired target_size only into
the engagement_image.png path, on the incorrect assumption that it was the
image LinkedIn covers come from. A live pipeline.py --linkedin-post run
(done for spec review) showed the per-story cartoon.png is the image
actually in use; spec.md/plan.md were revised mid-implementation to add
the second call site.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_017gnFjKirSKfCU2Kqa1mCSN ([`084ea4d`](https://github.com/josemrsantos/gata/commit/084ea4dd5f34f70ca0b8c30db1803ffab62e9703))


## v1.24.0 (2026-08-24)

### Documentation

* docs: sync README + architecture for spec 044

README: describe the Sources list's four-signal resolution chain and
dropping in the LinkedIn Post agent row; add Status row 44.

docs/architecture.md: rewrite the Sources-list section's spec-043 note to
describe the extended spec-044 chain (og:title/twitter:title, URL-slug
humanisation, provider-supplied same-call title, dropping as the final
fallback) — dropping replaces the old bare-domain final fallback, since a
bare domain is exactly the pattern this spec eliminates.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_0165dEUHdP1jGaVxmASxCb4r ([`f8331c8`](https://github.com/josemrsantos/gata/commit/f8331c87cd98a8c17a6cbaa38f2e1faf09f3ea39))

### Features

* feat: spec 044 — descriptive source titles, with dropping as the last resort

Spec 043 got every source to read as "domain - title", but real runs still
published bare domains (medium.com, facebook.com, sciencedirect.com,
fidelity.com) or a domain plus the site's own name restated
(reddit.com - Reddit) whenever the single <title>-tag fetch failed or
returned something non-descriptive — common on bot-gated sites.

Every source now resolves through a four-step chain, shared uniformly
across Claude, Gemini, and Grok: (1) its own raw candidate title, (2) a live
fetch's <title>, then og:title, then twitter:title — many bot-gated sites
still render these for link-preview purposes even when they block the main
page; (3) a humanised URL-path slug, since sites like Medium and Facebook
encode the real post text directly in their URL; (4) a title the source's
own provider supplies in the *same* research call, via a
===SOURCE_TITLES=== block appended to its normal response — no second
call, no extra cost or latency, and never trusted for a URL it didn't
already verify citing. A title is rejected as non-descriptive whenever it's
empty or amounts to nothing but the domain itself (label or full form). A
source for which none of the four steps yields anything descriptive is
dropped from the published list rather than published under a bare or
domain-label-only title.

agents/agent_linkedin_post.py: _fetch_page_title now returns
(title, resolved_url) and also captures the redirect-resolved destination
URL even when that destination then fails, so slug humanisation never falls
back to a redirect-wrapper URL. _enrich_source_titles_via_fetch is removed,
replaced by the shared _resolve_sources.

Real bug found and fixed while verifying this live, the same way Spec 043's
Wikipedia-403 issue was: a fetch through Gemini's own grounding-redirect
host (vertexaisearch.cloud.google.com) that failed before any redirect
resolved was silently causing _humanize_slug to treat that host's own
opaque base64-ish path as if it were real page content, publishing noise as
a "title". Fixed with _is_unresolved_redirect_wrapper — the slug step is
now skipped whenever a fetch never actually escaped that host, falling
through to the provider-supplied title instead. Re-verified live afterwards
against a fresh 53-source real run: every source reads as a real
domain - descriptive title, none bare or domain-label-only.

Test suite grew from 53 to 78 tests for this module, all mocked per
Constitution §9.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_0165dEUHdP1jGaVxmASxCb4r ([`88b7d8b`](https://github.com/josemrsantos/gata/commit/88b7d8b6cc457220de9c4f82dea1c61070e9de07))


## v1.23.1 (2026-08-12)

### Bug Fixes

* fix: spec 043 — uniform source titles across all three providers

Every entry in the LinkedIn Post Sources list now reads as "domain - page
title", regardless of which provider found it. Before this fix the three were
visually inconsistent: Gemini's grounding API only ever returns a bare domain
(its .title field is literally e.g. "ibm.com"), Grok's citation "title" field
turned out to be the in-text footnote number rather than a real title, and
only Claude already returned a good title with no domain prefix.

Gemini and Grok now share a fetch-based resolver: a direct httpx GET
(following redirects) against the cited URL, parsing the destination page's
<title> tag. Claude needs no fetch — its own title is already good, so this
just prepends the parsed domain to it. Any failure anywhere (timeout,
non-2xx, missing/empty title) falls back to the bare domain alone; this is a
cosmetic layer, never a new failure mode for the underlying research.

Real bug found and fixed while verifying this live: Wikipedia (and likely
other sites) return HTTP 403 for requests with no User-Agent header, which
was silently indistinguishable from "no title found" until traced back to
the real cause. A single failed fetch against the exact real Wikipedia URL a
prior test run had actually cited is what surfaced this — not a hypothetical
edge case. Fixed by sending a browser-like User-Agent on every fetch;
re-verified live afterwards that the same URL now resolves correctly
("en.wikipedia.org - Vibe coding - Wikipedia"). This matters beyond this one
site: Wikipedia citations show up constantly in real research results, so
without this fix a meaningful fraction of sources would have silently kept
their bare-domain fallback instead of getting a real title.

22 new/updated tests. Verified live against real URLs for all three
providers' code paths (Gemini redirect URL, a direct URL simulating Grok's
case, and Claude's citation-based path).

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com> ([`0650418`](https://github.com/josemrsantos/gata/commit/065041808cf97a65c947378efd5e8cfe9386a077))

### Documentation

* docs: sync README + architecture for spec 043

README: add Status row 43.

docs/architecture.md: rewrite the LinkedIn Post section's source-title note to
cover all three providers (previously described the Gemini-only version of
this fix) — the shared fetch resolver for Gemini/Grok, the domain-prefix-only
path for Claude, and the Wikipedia User-Agent finding.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com> ([`6013405`](https://github.com/josemrsantos/gata/commit/60134057d0f545b7d62b1fca6c77389e72f27613))


## v1.23.0 (2026-08-11)

### Documentation

* docs: mark spec 042 complete in CLAUDE.md

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com> ([`f50d4b0`](https://github.com/josemrsantos/gata/commit/f50d4b060c3ae8321adfc226cd96ea3dc4e439c3))

* docs: sync README + architecture for spec 042

README: rewrite the LinkedIn Post agent table row for the new
research/angle-planning/writing pipeline; add --angle to the flags table and
CLI examples on both gata and pipeline.py; update the linkedin_post.md /
linkedin_notification.txt output-bundle descriptions; add Status row 42.

docs/architecture.md: rewrite the LinkedIn Post section (independent
per-provider research, the two FairParallelPanel stages, code-built Sources
list, AI-authorship disclosure); note the LinkedIn Post panels as a third
FairParallelPanel consumer alongside Cultural Strategist/Satirist/Explainer
and Spec 041's Engagement Image Concept; list --linkedin-post/--angle in the
Entry points flag summary.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com> ([`18e3a28`](https://github.com/josemrsantos/gata/commit/18e3a2881edcbc2feb803904096690afe07d798e))

### Features

* feat: spec 042 — researched LinkedIn article

--linkedin-post now generates a serious, non-satirical companion article
instead of a second joke — the cartoon carries the humor, the text carries
substance. Four stages, all using the existing panelist/aggregator providers:

1. Independent research — each of the three panelist providers performs its
   own real web search (Gemini's Google Search grounding, Claude's
   web_search_20250305 tool, xAI's Agent Tools web_search tool), run in
   parallel with a 120s timeout each. One provider failing doesn't abort the
   run: that panelist proceeds ungrounded, explicitly told not to present
   unverified claims as fact. Only total failure across all three soft-fails
   the whole feature.
2. Angle planning — a FairParallelPanel run where each panelist proposes
   angles from its own research; a new repeatable --angle flag (gata and
   pipeline.py) makes operator-supplied angles mandatory in the final set.
3. Writing — a second FairParallelPanel run (panelist_timeout=120) drafting
   the article from the agreed angles, each panelist drawing on its own
   research embedded in its own system prompt — FairParallelPanel itself is
   unmodified.
4. Assembly — a code-inserted AI-authorship disclosure and a Sources list
   built entirely from the deduplicated union of every panelist's real
   sources, never parsed from or trusted to LLM output.

ClaudeProvider and GrokProvider each gain a `client` property mirroring
GeminiProvider's existing one, so this feature can make provider-specific
search calls without touching generate()'s shared interface.

Found and fixed during real end-to-end testing: a missing <verdict> wrapping
instruction that failed every writing-panel response; xAI's Live Search being
fully deprecated (confirmed via a live HTTP 410) and rebuilt against xAI's
current Responses API; xAI's citation "title" field actually being the
footnote index, not a page title; and a per-provider research duration
measured at the wrong point in a parallel-results loop.

68 new/updated tests. Verified end-to-end against a real topic with two
operator-supplied angles.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com> ([`5a2be95`](https://github.com/josemrsantos/gata/commit/5a2be952de3a9b2962eb65754c9da16f537fb0c2))


## v1.22.0 (2026-08-10)

### Documentation

* docs: CLAUDE.md — RULE 8 approval gate + mark spec 041 complete

RULE 8: nothing may be added to or removed from TODO.md without the
developer's express approval of that specific change — agreeing on an idea is
not approval to write it to the file.

Completed Stages: add row 041; refresh the "as of" date; the "Active stage"
line pointed at Spec 030 (stale since 2026-07-27) and now points at TODO.md
instead of naming a specific stage.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com> ([`ab5f85b`](https://github.com/josemrsantos/gata/commit/ab5f85b431b8e6a8dd2e6447ea242adfcbe3c1c9))

* docs: sync README + architecture for spec 041

README: add Engagement Image Concept to the Agents table; update Newsletter
Editor's row for the new notification output; add Status row 41.

docs/architecture.md:
- Newsletter Merge section: describe the two new steps, --no-image flag,
  updated input/output example tree
- Newsletter Editor: document the ARTICLE/NOTIFICATION marker split and
  parse_merge_response()'s lenient parsing
- New Engagement Image Concept agent section
- Image Generator: note the core/image_generation.py extraction shared by
  both rendering paths
- FairParallelPanel: note reuse by the Engagement Image Concept step

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com> ([`c355f5c`](https://github.com/josemrsantos/gata/commit/c355f5ca5d82127c6c8de4cf2ec73851cbf8b044))

### Features

* feat: spec 041 — newsletter engagement image & notification

newsletter_merge.py automatically produces, on by default:

1. engagement_image.png — a FairParallelPanel deliberation (same protocol as
   Cultural Strategist/Satirist) proposes a single image-generation prompt that
   visually unifies the edition from its stories' text only, never their
   rendered images. Panelists are named by model_id, aggregator is "Art
   Director". Rendered via a shared core/image_generation.py ImageGeneration
   class extracted from agents/agent_image_generator.py, so the per-story and
   per-edition paths render through identical code.

2. edition_notification.txt — a short, catchy network-facing teaser for
   LinkedIn's "notify your network" field, in Gata's voice, ending with a
   subscribe call to action. Generated as a second ===NOTIFICATION=== section
   in the existing merge-text call rather than a new LLM call.

Both steps fail soft: a failed image or notification step still leaves
merged_linkedin_post.md written, with a warning logged.

agents/agent_image_generator.generate() drops its unused `brief` parameter
(dead code — never read in the function body) as part of the extraction;
core/runner.py's sole call site is updated to match. New --no-image flag on
newsletter_merge.py skips both new steps with zero added cost.

68 new/updated tests. Verified end-to-end against a real 3-story edition
fixture, including the mandatory Constitution §5 visual style (greyscale
background, Gata in Selective Color, 1970s newsroom, ON THE SPOT chalkboard)
now enforced in the engagement-image panelist/aggregator prompts.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com> ([`12a260b`](https://github.com/josemrsantos/gata/commit/12a260bc97868afd665e573f381ad2de0e2e17ed))


## v1.21.0 (2026-08-03)

### Documentation

* docs: mark spec 039 complete in CLAUDE.md

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com> ([`50936fd`](https://github.com/josemrsantos/gata/commit/50936fdefe59c0c5d597e373bb182d8a34266c0f))

### Features

* feat: spec 040 — newsletter edition merge

Adds a standalone script, newsletter_merge.py, that merges two or more
already-generated stories' linkedin_post.md files into one newsletter-edition
draft, replacing the manual copy-paste-into-Gemini step used until now.

Story order comes from a mandatory leading number on each story folder
(01_story-name, ...) rather than from timestamps or a model guess. The merge
itself is one LLM call (text only, no images) made through a new
"Newsletter Editor" agent (agents/agent_newsletter_editor.py), attempted
against a cost-ordered fallback chain: every active Gemini text model
cheapest-first, then Claude/Grok cheapest-first if every Gemini option fails.

Before calling, core/newsletter_merge.py sums each story's stored
"Image Generator" cost from its own telemetry.json (all iterations) and adds
a conservative estimate for the merge call itself, using the priciest model
in the whole chain so the total is never an undercount. The model is
instructed to append that total, with a note that human review time isn't
included, as the last line of the document — the output is always a draft,
never auto-published.

No existing pipeline file is touched (pipeline.py, core/cli.py, core/runner.py
unchanged) — this is an additive, separately-invoked tool.

Also, while fixing a credential-name bug caught in self-review:
- Amends constitution to v1.2 (§10): corrects GROK_API_KEY -> XAI_API_KEY and
  NEWSAPI_KEY -> NEWSAPI_ORG_KEY, matching the names the code has always
  actually used (documentation-only correction, no code changed).
- README.md: adds the previously-missing "LinkedIn Post" agent row (spec 038
  gap) and a new "Newsletter Editor" row.
- docs/architecture.md: adds the "Newsletter Merge" entry-point section and
  the "Newsletter Editor" agent section.
- CLAUDE.md RULE 6: now also covers docs/architecture.md, not just README.md,
  for the standing "check docs for staleness on every change" habit.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com> ([`88e157c`](https://github.com/josemrsantos/gata/commit/88e157c16b1d2a2a551c6bc0d6c6194f41efff96))


## v1.20.1 (2026-07-27)


## v1.20.0 (2026-07-04)

### Bug Fixes

* fix: spec 039 — provider pricing & model currency refresh

Corrects stale _COST_PER_M rates for Claude/Gemini and swaps default Grok
models off grok-3/grok-3-mini after confirming via a live API check that both
are retired and now silently redirect to grok-4.3 — the same model, which had
collapsed the aggregator/panelist distinction from Spec 029. Also replaces
gemini-2.0-flash (shut down 2026-06-01) in the last-resort Gemini fallback.
Amends constitution to v1.1 (§1, §6) and bumps to v1.21.0.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com> ([`f48547a`](https://github.com/josemrsantos/gata/commit/f48547a29eab6df7966c2ea1a6039af5d6c5833d))

### Documentation

* docs: sync CHANGELOG, README, architecture + add RULE 17

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`0cab587`](https://github.com/josemrsantos/gata/commit/0cab58772feb51de50e88b25643b50e10328daff))

* docs: sync CHANGELOG, README, architecture + add RULE 17

CHANGELOG: add v1.19.0 entry for spec 036 (per-provider timeout).

README:
- gata CLI: add --direct example
- pipeline.py: add --direct and --providers examples; expand flags table
- Add providers.yaml section (cross-provider fallback, timeout field)
- Status table: add specs 032–036

docs/architecture.md:
- Cultural Strategist, Satirist, Explainer: ParallelPanel → FairParallelPanel
- Protocol section: rename "ParallelPanel (current)" to "FairParallelPanel (current)";
  add peer-sharing round diagram, per-provider timeout note, parallel threads note;
  demote ParallelPanel to "legacy" with one-line description
- Entry points: add --direct and --providers flag descriptions
- Mock example: update patch target to FairParallelPanel

CLAUDE.md: add RULE 17 — CHANGELOG, README, and docs/architecture.md are
hard gates before any spec PR merges, not optional checks.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`a44570c`](https://github.com/josemrsantos/gata/commit/a44570ce174c1a6d0de8a43c0e05703d0e3ae8ec))

### Features

* feat: spec 038 — LinkedIn Newsletter companion post via --linkedin-post (#15)

Add --linkedin-post flag to pipeline.py (and core/cli.py). When set, a new
LinkedIn Post agent generates a fully structured five-section Markdown article
(linkedin_post.md) and a push-notification snippet (linkedin_notification.txt)
in Gata's sardonic voice, saved to the output bundle after the pipeline completes.

The agent calls the aggregator LLM once with five ===MARKER===-delimited sections:
TITLE, MESSAGE, COMMENT, PUNCHLINE, NOTIFICATION. The article assembles real
telemetry values into the Section 2 caption and appends a static closing block
(repost appeal, comment question, story-idea invite, subscribe link, email) so the
output is launch-ready with no manual editing.

LLM failure is non-fatal — other bundle artifacts are unaffected. The LinkedIn Post
agent appears in the telemetry summary with its own timing and cost line.

Co-authored-by: Claude Sonnet 4.6 <noreply@anthropic.com> ([`74c53a7`](https://github.com/josemrsantos/gata/commit/74c53a72445b902c6c22aa0bb3b7117b713b5d53))


## v1.19.0 (2026-06-30)

### Documentation

* docs: mark spec 036 complete in CLAUDE.md

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`4d955fe`](https://github.com/josemrsantos/gata/commit/4d955fe99c0c633b89928e5c92502c3a97e3f7d3))

### Features

* feat: spec 036 — per-provider call timeout via providers.yaml

feat: spec 036 — per-provider call timeout via providers.yaml ([`5376db5`](https://github.com/josemrsantos/gata/commit/5376db5dcdfef48b647b5b862328b8ac0a7c3dec))

* feat: spec 036 — per-provider call timeout via providers.yaml

Add optional `timeout` field (float, seconds) to each provider entry in
providers.yaml. When set, FairParallelPanel wraps that provider's generate()
call in a 1-worker ThreadPoolExecutor and abandons it if it exceeds the budget,
then tries the next provider with its own fresh budget.

When `timeout` is absent (default), the direct-call path is used with zero
executor overhead — no regression for existing setups.

Changes: ModelSpec.timeout, LLMProvider.timeout (abstract property),
ClaudeProvider/GeminiProvider/GrokProvider gains timeout arg,
_build_provider() passes timeout=spec.timeout, _call_persona() reads
provider.timeout. 7 new tests (3 config-loader, 4 fair-parallel-panel).
414 tests passing.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`6e97832`](https://github.com/josemrsantos/gata/commit/6e978329a1c1f45c86c2b42eef9d20fd173e5e80))

### Unknown

* Create LICENSE ([`fdc8b03`](https://github.com/josemrsantos/gata/commit/fdc8b03f5b1326891a4ca0657024e6eeecc3c21f))


## v1.18.0 (2026-06-28)

### Documentation

* docs: mark spec 035 complete in CLAUDE.md

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`7266dce`](https://github.com/josemrsantos/gata/commit/7266dcea9452c05117d67f2ae107bc97ef2b7fd2))

### Features

* feat: spec 035 — --direct flag bypasses Cultural Strategist

feat: spec 035 — --direct flag bypasses Cultural Strategist ([`6dd5c61`](https://github.com/josemrsantos/gata/commit/6dd5c6135a81f813f510f26e1bcce4706580d037))

* feat: spec 035 — --direct flag bypasses Cultural Strategist

Add --direct to both pipeline.py and the gata CLI (core/cli.py).
When set, run_pipeline() builds a minimal EnrichedBrief from the topic
and seed brief, skipping the Cultural Strategist entirely — no cost,
no latency, no enrichment drift. All downstream agents unchanged.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`57e7b1d`](https://github.com/josemrsantos/gata/commit/57e7b1dca012be30eea76372b9568d26d53cec72))


## v1.17.0 (2026-06-28)

### Documentation

* docs: mark specs 032, 033, 034 complete in CLAUDE.md

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`2667c7f`](https://github.com/josemrsantos/gata/commit/2667c7f5b1cb5778a602f1854b1eea2b6e61b264))

### Features

* feat: spec 034 — FairParallelPanel multi-round parallel protocol

feat: spec 034 — FairParallelPanel multi-round parallel protocol ([`03d84ce`](https://github.com/josemrsantos/gata/commit/03d84ce6a3c8ef61610eead6f72c18e406ef0195))

* feat: spec 034 — FairParallelPanel multi-round parallel protocol

Replaces ParallelPanel in all agents with FairParallelPanel: panelists
run concurrently in parallel threads, share peer verdicts between rounds
(default 2 iterations), and are dropped on timeout or failure so a slow
provider never blocks the panel. 60s slot budget preserves Spec 032
cross-provider fallback chains.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`9374bc7`](https://github.com/josemrsantos/gata/commit/9374bc7b17ccb350c8141202d485853a74cdacab))


## v1.16.0 (2026-06-27)

### Features

* feat: spec 033 — per-model cost breakdown in telemetry summary

- format_summary() now shows an indented sub-line per LLM model under each agent
- Multiple calls to the same model within one agent are aggregated (tokens + cost summed)
- Disclaimer added as last line: cost figures are estimates based on listed token pricing
- 7 new tests covering aggregation, ordering, no-calls graceful degradation, disclaimer
- Version bumped to 1.16.0

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`b21accf`](https://github.com/josemrsantos/gata/commit/b21accf0b3d1f73e0407b46b2961735adda9efbc))


## v1.15.0 (2026-06-27)

### Documentation

* docs: fix gata CLI — topic is mandatory, Trend Scout only used by pipeline.py

gata always requires a positional topic argument; running it without one is an
error. Auto-topic mode (Trend Scout) is a pipeline.py-only feature. The
architecture entry-points diagram and README incorrectly implied gata could
run without a topic and would delegate to Trend Scout.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`ed066ed`](https://github.com/josemrsantos/gata/commit/ed066ed68c69eb9c9bb2213bc1db368b155057f5))

* docs: correct all input/output examples against real pipeline output

- Gata CLI: remove cartoon.png from audience subfolders (PNG is at topic level)
- Cultural Strategist: output format corrected to CULTURAL ANGLE:/REFERENCES:/JOKE TYPE:
- Image Generator: input is a single continuous scene string, not separate labelled sections
- Image Generator: output path corrected to gata CLI format
- Explainer HTML: remove accidental Portuguese phrase from English explanation
- Bundle Writer: diagram removes cartoon.png (written by Image Generator, not BW);
  input clarified as output_path pointer; summary uses Satirist/Co-Satirist agent name;
  Trend Scout absent from summary note added (bypassed in --topic mode)

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`8ec065b`](https://github.com/josemrsantos/gata/commit/8ec065b66765bdc4a5dfe5845e5773b42bbc68b3))

* docs: add input/output examples to all agents and Gata CLI

Each section in docs/architecture.md now has a concrete Example block using
the same scenario (UK PM resignation) end-to-end so the data flow across
agents is coherent. Bundle Writer example corrected to show PNG at output_path
and bundle folder as its sibling directory.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`d134269`](https://github.com/josemrsantos/gata/commit/d1342692972f9549a5cb2688429c6d51f687cedb))

* docs: add Gata CLI entry-point section to architecture doc

Adds an 'Entry points' section between the HLD and Agents, with a decision
diagram showing the --topic (direct) vs auto-topic (Trend Scout) paths and
audience inference. Matches the GT node the user added to the HLD.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`876e091`](https://github.com/josemrsantos/gata/commit/876e091e1f775405d15251158db56577c954eee5))

* docs: Stage 030 — documentation overhaul (README + architecture)

README restructured: install-first, three required API keys with links
immediately after, then usage and reference. docs/architecture.md rewritten
with HLD agent graph, per-agent detailed diagrams, ParallelPanel and
DualPersonaLoop protocol explanations, and a guide for adding new protocols.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`063cd1f`](https://github.com/josemrsantos/gata/commit/063cd1f6cd0f500a127d6baf431c45ba7d2a5cba))

### Features

* feat: spec 032 — LLM provider configurability + cross-provider fallback

- New providers.yaml config declares panelist/aggregator LLM chains per role
- Each panelist slot is an ordered fallback list; if the primary provider fails,
  the next provider in the slot is tried automatically (cross-provider fallback)
- Auto-discovery: ./providers.yaml loaded first, then ~/.gata/providers.yaml,
  then hardcoded defaults — no flag needed for the common case
- --providers PATH flag for explicit override
- Agent signatures updated: panelist_providers is now list[list[LLMProvider]]
- New ModelSpec / ProvidersConfig dataclasses in core/types.py
- load_providers_config() added to core/config_loader.py
- _build_provider() factory added to core/runner.py
- bundle_writer.write_bundle() forwards provider config to agent_explainer
- 19 new tests in tests/test_providers_config.py
- Version bumped to 1.15.0

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`855dce9`](https://github.com/josemrsantos/gata/commit/855dce9d0dd18dd121a91d5ccf36abc4507f01fe))


## v1.14.0 (2026-06-22)

### Features

* feat: Stage 029 — Grok-3 as primary decider across all ParallelPanel agents

Cultural Strategist and Explainer converted from DualPersonaLoop to
ParallelPanel. Grok-3 is now the aggregator/decider in all three panel
agents (Satirist, Cultural Strategist, Explainer); Grok-3-mini participates
as panelist alongside Claude and Gemini, keeping judge and proposer distinct.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`d7d7bb7`](https://github.com/josemrsantos/gata/commit/d7d7bb783c58447f4e8d1d73a7e3fee19a30ddcf))


## v1.13.0 (2026-06-22)

### Documentation

* docs: update README for Stage 027 — cartoon title banner + --no-title flag

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`a133c29`](https://github.com/josemrsantos/gata/commit/a133c29b735e8fb2b3a90418e0d488399a6b7b31))

### Features

* feat: Stage 027 — Satirist-authored title overlaid as dark banner on generated images

Adds a punchy 3-8 word title to every cartoon: the Satirist includes a
"title" field in its JSON output; agent_image_generator overlays it as a
dark banner at the top of the saved image using Pillow. Falls back to the
raw topic string if the Satirist omits the title. --no-title flag in both
pipeline.py and core/cli.py suppresses the banner. 351 tests passing.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`b570b38`](https://github.com/josemrsantos/gata/commit/b570b38bd8e5ecc334e96acbde779d32a63fd3dc))


## v1.12.0 (2026-06-21)

### Features

* feat: Stage 026 — LLM Communication Protocol Framework + Parallel Panel

feat: Stage 026 — LLM Communication Protocol Framework + Parallel Panel ([`26e3ca1`](https://github.com/josemrsantos/gata/commit/26e3ca16fbe7f48a6743460a466f8c96ef3a68ab))

* feat: Stage 026 — LLM Communication Protocol Framework + Parallel Panel

Introduces ConversationProtocol ABC as the shared interface for all
conversation topologies. DualPersonaLoop now inherits it (no behaviour
change). New ParallelPanel topology runs Claude, Grok, and Gemini as
independent satirists; an Aggregator (Claude) picks the strongest concept.
Replaces the DualPersonaLoop in agent_satirist.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`1febdf8`](https://github.com/josemrsantos/gata/commit/1febdf89dc3bfa68c70f3259cb0278159d2683d6))


## v1.11.0 (2026-06-21)

### Documentation

* docs: add spec 024 — LLM provider abstraction + project restructure

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`cc91f39`](https://github.com/josemrsantos/gata/commit/cc91f391d9e093b5bee734bdaa2dd8ec7b0bdfaf))

* docs: remove "ad-hoc" from RULE 5

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`6ab736a`](https://github.com/josemrsantos/gata/commit/6ab736a32cf411976e4cb2b9503e139049d7cfa8))

* docs: remove implemented items from TODO.md

Remove 5 completed stages (multi-audience CLI, post-generation image
review, Gemini co-satirist, image evaluator, fidelity check). Also
update the fact-check gate description to reflect the current
Satirist/Co-Satirist architecture (no longer references B/C or Claude).

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`2eda305`](https://github.com/josemrsantos/gata/commit/2eda3050949353d8112609dd2757685d45ed6678))

* docs: backfill specs for stages 019–023

Add spec.md files for all stages completed since spec 016:
- 019: inference model fallback + agent rename
- 020: auto-layout (Satirist chooses panel count/direction)
- 021: Gemini-only Satirist/Co-Satirist loop
- 022: Image Evaluator agent
- 023: Image Evaluator concept fidelity check

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`32023ed`](https://github.com/josemrsantos/gata/commit/32023ed5c0a888f48b709db31921370bbf5a423d))

### Features

* feat: Stage 025 — Grok integration as Co-Satirist primary

Adds GrokProvider (llm/grok.py) using the xAI OpenAI-compatible API.
Grok-3 becomes the Co-Satirist primary; Gemini Flash / 2.0-Flash are
fallbacks. Cost table covers grok-3, grok-3-mini, grok-3-fast,
grok-3-mini-fast. 10 new unit tests added (test_grok_provider.py).

Also fixes two bugs surfaced by live testing:
- GeminiProvider.generate() now raises RuntimeError on empty response.text
  (Gemini 2.5-pro returns None for thinking-only turns) so the fallback
  chain can try the next provider instead of passing "" downstream.
- GrokProvider.generate() applies the same guard for empty message.content.

README updated: Co-Satirist LLM, XAI_API_KEY added to env-vars table.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`531278e`](https://github.com/josemrsantos/gata/commit/531278ec62069aef41a8782d773c1640c13a17b3))

### Refactoring

* refactor: Stage 024 — LLM provider abstraction + project restructure

Introduces llm/ package (LLMProvider ABC, ClaudeProvider, GeminiProvider,
DualPersonaLoop) and core/ package (types, config_loader, runner, bundle_writer,
humor_utils, cli, __version__). agents/ now contains only Gata agents.

Post-review fixes applied:
- DualPersonaLoop final-say suffix uses .replace() not .format() to prevent
  KeyError when reviewer LLM output contains curly braces
- GeminiProvider.generate() now forwards max_output_tokens to GenerateContentConfig
  so PersonaConfig.max_tokens=8192 (Explainer Writer) is honoured
- ClaudeProvider.generate() guards against empty content list (IndexError)
- GeminiProvider.generate() uses self.compute_cost() instead of inline formula
- Expose get_gemini_client() publicly; infer_audiences/infer_mood/trend_scout
  call it directly instead of creating throwaway GeminiProvider wrappers
- _GEMINI_EVAL_CHAIN aliased to _GEMINI_PRO_CHAIN (identical model lists)
- README agent table updated: Satirist now uses Claude (was Gemini)

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`4cfbe0e`](https://github.com/josemrsantos/gata/commit/4cfbe0e535c46749c5d036f03c112c7ff343db6f))

* refactor: simplify _resolve_layout using explicit argparse defaults

Set --panels default to 1 and --layout default to 'horizontal' so args
always carry real values; remove the now-dead community config fallback
and the None-sentinel checks from _resolve_layout.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`39d9b19`](https://github.com/josemrsantos/gata/commit/39d9b19c0be6f6fdc3e57cddae47b28511c64ee9))

### Unknown

* 2.1.1

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`eb8fc9f`](https://github.com/josemrsantos/gata/commit/eb8fc9f8f6c7e687063a32f1d024efcb2d1c680c))

* docs+test: Stage 025 code review — fix stale README and add missing guard test

- Fix 8 stale "Critic" references in README (Tech Stack, narrative, stage table,
  bundle docs, .env/.export/Actions setup examples)
- Add XAI_API_KEY to all three setup examples (.env, Option B export, GitHub Actions)
- Add test_generate_raises_runtime_error_on_none_content covering the if-not-text
  guard (non-empty choices, None message.content path)
- Fix RULE 14: replace bare blank line inside test function body with inline comment

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`988c3ef`](https://github.com/josemrsantos/gata/commit/988c3ef13303c9a25bab350f1d50bc91e17e12d2))

* 2.1.0

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`70fe61b`](https://github.com/josemrsantos/gata/commit/70fe61b9984828877c21bb809b738e930a008c61))

* 2.0.0

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`e583624`](https://github.com/josemrsantos/gata/commit/e5836245f7970d014fc2ab473bd4f6b341a2d5f7))

* 1.10.1

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`92643dc`](https://github.com/josemrsantos/gata/commit/92643dc63d6e569d55c46a18476c049f7327c06a))


## v1.10.0 (2026-06-19)

### Features

* feat: Stage 023 — concept fidelity check in Image Evaluator

Extend the evaluator prompt with an explicit fidelity check that
distinguishes between thematically plausible and actually correct
images. The model is now instructed that thematic similarity is not
sufficient, given a concrete counter-example (British weather cycle
instead of the approved chicken-joke spider diagram), and told to
prefix wrong-concept rejections as "Fidelity failure: intended [X],
image shows [Y]" so failures are diagnosable in logs.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`646e926`](https://github.com/josemrsantos/gata/commit/646e92690dc6e604272be8550f63779c8a0c3c9d))


## v1.9.0 (2026-06-19)

### Features

* feat: Stage 022 — Image Evaluator agent

After image generation, a Gemini vision model checks for LLM rendering
artifacts (duplicate text, garbled text, character failures) and rates
whether the cartoon is genuinely funny for the target audience. Rejects
trigger regeneration up to 2 times before accepting the last image.
Fails open on parse error or model exhaustion so the pipeline is never
blocked.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`8a58038`](https://github.com/josemrsantos/gata/commit/8a58038c84a2983e7ab76988b862b12d7bf76092))


## v1.8.0 (2026-06-18)

### Features

* feat: Stage 021 — Gemini-only Satirist/Co-Satirist loop

Replace Claude with Gemini in the Satirist role. Both agents are now
Gemini-based co-collaborators chasing the funniest possible concept
rather than creator vs. gatekeeper. The Co-Satirist can propose an
improved JSON concept in NEEDS REVISION; APPROVED terminates the loop.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`b3936f4`](https://github.com/josemrsantos/gata/commit/b3936f4b9c40aa71f8db5007c6b8be72e3da22cb))


## v1.7.0 (2026-06-18)

### Features

* feat: auto-layout — Satirist/Critic decides panel count and direction

The Satirist now always outputs structured JSON that includes panels (1–4)
and layout (horizontal/vertical) alongside the cartoon concept. When no
explicit --panels override is given, the agent chooses the format that best
fits the narrative: 1-panel for punch-at-a-glance, 2 for setup/punchline,
3 for escalation, etc. Callers can still force a specific layout by passing
layout_override.

  - agent_satirist: unified JSON output format, auto-layout prompt, new
    _parse_verdict(), run() returns 4-tuple including CartoonLayout
  - runner: unpacks chosen_layout from Satirist and passes it to image gen
  - pipeline: _resolve_layout() returns None (auto) when no --panels flag
    and community panels ≤ 1 (the default); _panel_filename_prefix handles None

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`cdddb26`](https://github.com/josemrsantos/gata/commit/cdddb267f3f5d0fc59716108232693b76f9bf360))


## v1.6.2 (2026-06-18)

### Bug Fixes

* fix: rename Agent 0 → Cultural Strategist, B/C → Satirist/Critic (RULE 9)

Single-char and numeric agent names violate RULE 9. All occurrences of
"Agent 0" and "B/C" replaced with their human-readable names across
source files, test fixtures, and log assertions.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`97ed51a`](https://github.com/josemrsantos/gata/commit/97ed51a5baccc58bcabf4393d3b8cb03ad24d21c))

* fix: add model fallback chain to infer_audiences and infer_mood

Both functions previously used a single gemini-2.5-flash call and gave up
immediately on any failure (including transient 503 overloads). They now
try gemini-2.5-flash → gemini-2.5-pro → gemini-2.0-flash in order, logging
each per-model failure at DEBUG and only surfacing a WARNING when all
models are exhausted — matching the retry pattern used by every other agent.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`2b56b3d`](https://github.com/josemrsantos/gata/commit/2b56b3dbb30f884d5edf625d4614c8b1217cf1b8))


## v1.6.1 (2026-06-18)

### Bug Fixes

* fix: replace logger.info with print() in CLI output for human-friendly display

Timestamps and [module] prefixes made gata output read like server logs.
Fix: basicConfig raised to WARNING (silences all agent INFO); user-visible
lines converted to print() so there are no prefixes or timestamps.

- cli.py: basicConfig to WARNING; all logger.info → print(); remove redundant
  audiences summary line; grand total only shown for 2+ audiences
- runner.py: agent start messages and run summary → print()
- agent_image_generator: "rendering" and "saved" demoted to DEBUG (info is
  already in the run summary printed by runner.py)
- test: update log-level assertion to DEBUG to match new image generator level

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`4649f4f`](https://github.com/josemrsantos/gata/commit/4649f4f275ee33ff3a470d10542ac70cc83780e6))


## v1.6.0 (2026-06-18)

### Documentation

* docs: update README with stages 12-15, richer gata examples, and synced TODO list

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`7a8932c`](https://github.com/josemrsantos/gata/commit/7a8932c307ca319c9a65dc10c8493b76f36b5584))

### Features

* feat: clean logging output — silence SDK noise, add agent start/done INFO

Operators can now see per-agent start, completion, cost, and grand total
without HTTP-level SDK chatter obscuring the output.

- Silence httpx, httpcore, google.genai, google_genai, anthropic to WARNING
  in both cli.py and pipeline.py entry points
- dual_loop: per-iteration verdict demoted to DEBUG; add start + completion
  INFO (e.g. "Agent 0: complete — approved after 2 iteration(s)")
- agent_image_generator: full prompt and per-model logs demoted to DEBUG;
  add concise "rendering (N chars)" start and "saved — model=X cost=$Y" done
- runner: add "Cultural Strategist: analyzing topic..." and
  "Satirist/Critic: creating concept..." start logs; remove now-redundant
  "creative loop complete" and "done: cartoon saved" lines
- cli: cleaner [1/2] audience header; grand total now shown as === run summary ===
- Update FR-010 test to match new completion-at-INFO contract

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`8b1c511`](https://github.com/josemrsantos/gata/commit/8b1c51153d3d26c86946979e33571c8e08a3cf26))


## v1.5.0 (2026-06-16)

### Features

* feat: reduce default audience inference to single main audience + UK

Previously generated 2–4 images per topic run; now generates one image
for the most relevant inferred audience plus one for the UK public.
Cuts API cost and run time roughly in half for the typical single-post use case.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`40dbbbe`](https://github.com/josemrsantos/gata/commit/40dbbbede53662a818cdc4b47cca0c20bfd2f2b8))


## v1.4.0 (2026-06-16)


## v1.5.1 (2026-06-16)

### Bug Fixes

* fix: record real image token counts and non-zero cost in telemetry (v1.5.1)

Image generation cost was always $0.00 because output_tokens was hardcoded to 0
and all image models had (0.0, 0.0) rates. Now reads candidates_token_count from
usage_metadata (same guard as dual_loop.py) and prices the five image models
against verified Gemini API rates.

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`cef49c4`](https://github.com/josemrsantos/gata/commit/cef49c46112882c827b24d485ce881251465fada))

### Features

* feat: make HTML explanation output opt-in via --html (v1.5.0)

explanation.html and deep_dive_en.html cost an extra Claude + Gemini
round trip on every run regardless of whether anyone reads them. Add
a --html flag (default off) to gata and pipeline.py; bundle_writer
only calls agent_explainer when explicitly requested. ([`5d29f35`](https://github.com/josemrsantos/gata/commit/5d29f352d50102fc84793e5dddbdc48484ab06ae))

* feat: add human-readable run summary — per-agent time/iterations/cost rollup (v1.4.0)

telemetry.json already captured this data but was machine-readable only.
write_bundle() now also writes summary.txt, and the multi-audience gata
CLI writes a grand-total summary.txt across all audiences — the numbers
needed for an announcement post without parsing JSON by hand. ([`1ef7d8d`](https://github.com/josemrsantos/gata/commit/1ef7d8dffcc24c1d1dc1496bee98bfe4348d5ffe))


## v1.3.0 (2026-06-14)

### Documentation

* docs: recommend pipx for CLI install; keep pip for library/venv use

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`8e80995`](https://github.com/josemrsantos/gata/commit/8e80995d632bc967139843012f8cfe4d15e99ba7))

### Features

* feat: add mood layer — Gemini web-grounded cultural temperature for Framer (v1.3.0)

- agents/types.py: add MoodBrief dataclass
- agents/agent_cultural_strategist.py: add infer_mood() using Gemini with
  Google Search grounding; inject MoodBrief into Framer initial input in run()
- pyproject.toml + agents/__version__.py: bump to 1.3.0
- specs/011-mood-layer/spec.md: feature specification

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`e1e21b0`](https://github.com/josemrsantos/gata/commit/e1e21b02008d64dd2d2a0d276087d85fa4cbea84))


## v1.2.0 (2026-06-14)

### Features

* feat: infer audiences dynamically from topic via Gemini (v1.2.0)

- agents/types.py: add AudienceProfile dataclass
- agents/agent_cultural_strategist.py: add infer_audiences(topic) — single
  Gemini call to identify relevant audiences, languages, and comedy norms;
  falls back to swiss/qatar/global on parse failure
- agents/cli.py: replace hardcoded _AUDIENCES with infer_audiences() call;
  _ensure_uk() guarantees UK audience is always in the final list
- pyproject.toml + agents/__version__.py: bump to 1.2.0
- specs/010-dynamic-audiences/spec.md: feature specification

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`f96a316`](https://github.com/josemrsantos/gata/commit/f96a31634eca9872deea1bba27c603de9f724109))


## v1.1.0 (2026-06-14)

### Features

* feat: add run telemetry — per-agent timing, token counts, cost estimate (v1.1.0)

- agents/types.py: add TokenUsage, AgentTelemetry, RunTelemetry, compute_cost()
  and pricing table; extend LoopOutput with telemetry field
- agents/dual_loop.py: _call_model/_call_persona return (text, TokenUsage);
  DualPersonaLoop.run() accumulates calls and attaches AgentTelemetry to LoopOutput
- agents/agent_cultural_strategist.py: run() returns AgentTelemetry as third element
- agents/agent_satirist.py: run() returns AgentTelemetry as third element
- agents/agent_image_generator.py: track timing; generate() returns (path, AgentTelemetry)
- agents/runner.py: collect RunTelemetry from all agents, pass to bundle_writer
- agents/bundle_writer.py: accept RunTelemetry, write telemetry.json to bundle
- pyproject.toml + agents/__version__.py: bump to 1.1.0

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`0b2090e`](https://github.com/josemrsantos/gata/commit/0b2090ef60205762b7d050c0abd21a9c88b6c9e9))


## v1.0.0 (2026-06-14)

### Bug Fixes

* fix: bump version to 0.1.1 to avoid PyPI filename reuse error

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`1c472e8`](https://github.com/josemrsantos/gata/commit/1c472e8eb52ecf760023965d4a3c9af2d24b7b67))

* fix: add build-system config and agents/__init__.py to fix PyPI build

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`a94cac1`](https://github.com/josemrsantos/gata/commit/a94cac13b0dc54e93d9a74d7d52e6961947acced))

* fix: add missing PEP 621 fields (license, authors, readme) for PyPI publishing

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`1bed314`](https://github.com/josemrsantos/gata/commit/1bed314978f693d1321edfa6c6d4941ad1978430))

### Documentation

* docs: add PyPI badge and pip install instructions to README

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`c932d16`](https://github.com/josemrsantos/gata/commit/c932d168d1b44ca79b804c79ae48dc95d31a37a2))

### Features

* feat: add gata CLI entry point — generates 3 audience-adapted cartoons from a topic

- agents/runner.py: extract run_pipeline() from pipeline._run_pipeline
- agents/cli.py: new gata console-script (Swiss German, Arabic, English audiences)
- pipeline.py: import run_pipeline from agents.runner; remove duplicate definition
- pyproject.toml: add [project.scripts] gata entry point, bump version to 1.0.0
- agents/__version__.py: bump to 1.0.0
- README.md: document gata command and quick-start section
- TODO.md: add multi-audience CLI item
- specs/008-multi-audience-cli/spec.md: full feature specification

Co-Authored-By: Claude Sonnet 4.6 <noreply@anthropic.com> ([`54a67fe`](https://github.com/josemrsantos/gata/commit/54a67fe49fbe077a1133ac184c254bba4ad10701))

### Unknown

* Initial commit - Rename repo to just gata ([`54ea7be`](https://github.com/josemrsantos/gata/commit/54ea7bea785f6c7bb4bdf82309d4fb1800792d31))
