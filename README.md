# Gata Newsroom

[![PyPI version](https://img.shields.io/pypi/v/gata)](https://pypi.org/project/gata/)

An automated multi-agent pipeline that transforms daily topics into a recurring satirical cartoon series starring **Gata**, a serious investigative calico cat who views all geopolitics through the lens of feline priorities.

## Install

```bash
pipx install gata
```

If `pipx` is not installed: `sudo apt install pipx && pipx ensurepath`

## Required API keys

Three LLM provider accounts are required before you can run Gata:

| Provider | Sign up | Environment variable |
|---|---|---|
| **Anthropic** | [console.anthropic.com](https://console.anthropic.com) | `ANTHROPIC_API_KEY` |
| **Google AI Studio** | [aistudio.google.com](https://aistudio.google.com) | `GEMINI_API_KEY` |
| **xAI** | [console.x.ai](https://console.x.ai) | `XAI_API_KEY` |

> **Auto-topic mode** (`pipeline.py` without `--topic`) also requires a
> [NewsAPI.org](https://newsapi.org) key in `NEWSAPI_ORG_KEY`.
> The `gata` command always requires a topic — Trend Scout is never used by it.

Export the keys in your shell, or place them in a `.env` file in the project root (it is
gitignored and never committed):

```bash
# Option A — shell environment
export ANTHROPIC_API_KEY=...
export GEMINI_API_KEY=...
export XAI_API_KEY=...
export NEWSAPI_ORG_KEY=...   # only needed for auto-topic mode

# Option B — .env file (loaded automatically on startup)
ANTHROPIC_API_KEY=your_key_here
GEMINI_API_KEY=your_key_here
XAI_API_KEY=your_key_here
NEWSAPI_ORG_KEY=your_key_here
```

## Quick start

```bash
gata "World Cup final: Argentina vs France"
```

This negotiates a cultural angle for the default audience (UK software engineers,
`uk-tech-engineers`), generates three independent cartoon concepts, picks the strongest
one, and saves one PNG to your working directory. Use `--audience` to pick other
audiences from `communities.yaml`, or `--infer-audiences` to have audiences guessed for
the topic (see the `gata` command below).

## How it works

Every command first checks that its configured models still exist (see
[Models](#models-providersyaml-and-modelsyaml)). The model names below are the
preferred defaults.

1. **Trend Scout** fetches today's top headlines for the community and ranks them by
   satirical potential; only used by `pipeline.py` when `--topic` is not supplied —
   the `gata` command always requires a topic and never invokes Trend Scout
2. **Cultural Strategist** — three Framers (Claude, Grok 4.20, Gemini) independently
   propose a cultural angle; Grok-4.3 (Resonator) aggregates and picks the sharpest one
3. **Satirist** — three Panelists (Claude, Grok 4.20, Gemini) independently generate a
   cartoon concept; Grok-4.3 (Aggregator) picks the strongest concept
4. **Image Generator** renders the approved concept into a PNG via a fallback chain of
   Gemini image models; overlays the Satirist-authored title as a dark banner at the top
   (suppressed with `--no-title`). When `--linkedin-post` is set and the layout is
   single-panel or horizontal, the saved file is corrected to exactly LinkedIn's
   1200x644 Article-cover size — cropped/resized before the title banner, then
   re-fitted afterward so the banner never pushes it off-size; a vertical multi-panel
   cartoon is left untouched
5. **Explainer** (opt-in via `--html`) — three Writers (Claude, Grok 4.20, Gemini)
   independently draft an HTML explanation page; Grok-4.3 (Editor) picks the best one;
   runs twice — once in the target language, once in English
6. **Bundle Writer** saves the full output package: image, conversation logs, prompt
   card, telemetry, and summary

## Agents

| Agent | Sub-agents | LLMs | What it does |
|---|---|---|---|
| **Trend Scout** | — | Gemini | Fetches today's headlines from NewsAPI.org and picks the top 3 ranked by satirical potential for the community |
| **Cultural Strategist** | Framer ×3, Resonator | Claude · Grok 4.20 (grok-4.20-0309-non-reasoning) · Gemini (Framers) · Grok-4.3 (Resonator/aggregator) | Three Framers independently propose a cultural angle and audience references; Resonator picks the sharpest one |
| **Satirist** | Panelist ×3, Aggregator | Claude · Grok 4.20 (grok-4.20-0309-non-reasoning) · Gemini (panelists) · Grok-4.3 (aggregator) | Three panelists independently generate a cartoon concept; Aggregator picks the strongest |
| **Image Generator** | — | Gemini image models | Renders the approved image prompt into a PNG; tries the `image` models of `providers.yaml` in order before failing; with `--linkedin-post` and a single-panel/horizontal layout, corrects the saved file to LinkedIn's exact 1200x644 cover size |
| **Image Evaluator** | — | Gemini vision models | Checks for LLM rendering artifacts and rates comedy; triggers regeneration up to 2 times on rejection |
| **Explainer** | Writer ×3, Editor | Claude · Grok 4.20 (grok-4.20-0309-non-reasoning) · Gemini (writers) · Grok-4.3 (editor/aggregator) | Three Writers independently draft HTML explanation pages (in-language + English); Editor picks the best per run |
| **LinkedIn Post** | Research (Gemini/Claude/Grok, independent) → Domain Classifier ×3 + Source Classifier → Angle Planner ×3 + Managing Editor → Writer ×3 + Managing Editor | Same panelist/aggregator chains as Satirist | Each panelist researches the topic with its own real web search; every newly-seen source domain is then classified for paywall/reliability by a dedicated panel (cached in a local `source_domains.duckdb`, so a domain is only ever judged once), and any paywalled or low-reliability domain is stripped before angle-planning or writing ever sees it. A Gemini source arrives as a Google redirect link, so it is judged and published by the real website it leads to (dropped if that cannot be found). Three panelists independently propose article angles (an optional `--angle` steers this), then three panelists draft a serious, non-satirical article — its own labelled Executive Summary leading the piece, citing sources inline as numbered footnotes (`[1]`, `[2]`, ...) against a shared candidate list, up to 15 total. A code-built, numbered Sources list (every source URL always code-verified — never LLM-authored — with a genuinely descriptive title resolved from fetched page data, its own URL, or, as a last resort, that source's own provider; anything with nothing descriptive is dropped, never published bare) matches those footnotes exactly. The disclosure names only the models whose research actually returned findings, and a warning is logged if one of them keeps no source or the article has none. Everything through here runs identically regardless of `--research-only`; only final assembly differs: `--linkedin-post` produces the Gata-branded `linkedin_post.md` (disclosure + pipeline metrics inside "Behind the Scenes"), while `--research-only` alone produces a neutral `research_report.md` with no Gata branding, closing block, or tech-stack promo |
| **Engagement Image Concept** | Panelist ×N, Art Director | Same provider chains as Satirist panelists/aggregator (or `providers.yaml`) | Deliberates one image-generation prompt that visually unifies an entire newsletter edition from its stories' text only (never their rendered images); rendered via the shared `ImageGeneration` class and pinned to LinkedIn's exact 1200x644 Article/Newsletter cover size. Runs before the Newsletter Editor call, on by default, skippable with `--no-image` |
| **Newsletter Editor** | — | The `newsletter` models of `providers.yaml`, tried in written order | Merges several stories' `linkedin_post.md` files into one newsletter-edition draft plus a network-facing notification teaser (`edition_notification.txt`), invoked via the standalone `newsletter_merge.py` script — not part of the `gata`/`pipeline.py` flow |

## `gata` command

The simplest way to run the pipeline. Give it any topic and it generates one satirical
cartoon, for the built-in default audience: UK software engineers (`uk-tech-engineers`).
Choose other audiences with `--audience`, or ask for topic-guessed audiences with
`--infer-audiences`.

```bash
# Generate cartoons for a news topic
gata "Interest rates stay high despite falling inflation"

# Any topic works — Gata will find the angle
gata "World Cup final: Argentina vs France"
gata "Tech layoffs hit Silicon Valley again"
gata "Portugal wins Eurovision"

# Choose the audiences yourself: names from communities.yaml in the current folder,
# one cartoon per audience, in the order given (replaces the default audience)
gata "Interest rates stay high" --audience uk-politics
gata "Interest rates stay high" --audience uk-politics --audience portuguese-adults

# Bring back the old behaviour: audiences guessed for the topic, plus the UK public
gata "World Cup final: Argentina vs France" --infer-audiences

# Skip the Cultural Strategist — feed the topic straight to the Satirist
gata "AI is replacing junior developers" --direct

# Also generate HTML explanation pages
gata "NATO summit in Brussels" --html

# Generate a researched (non-satirical) companion article alongside the cartoon
gata "Vibe coding in production" --linkedin-post
gata "Vibe coding in production" --linkedin-post --angle "where it should not be used" --angle "where it's fine as long as..."

# Research-only mode: skip the entire satirical pipeline (no cartoon, no image
# cost) and produce only a researched report — runs once, for the first selected audience
gata "AI regulation in the EU" --research-only
gata "AI regulation in the EU" --research-only --linkedin-post

# Image-prompt-only mode: run every text stage but skip the image — you get an
# image_prompt.txt to paste into Gemini yourself (no image or evaluator cost)
gata "AI regulation in the EU" --image-prompt-only
```

Output folder: `{cwd}/{topic_slug}/` — one PNG per audience (the default run writes
`uk-tech-engineers.png`), plus a bundle folder per image. `--audience` and
`--infer-audiences` cannot be combined. Run `gata --help` to see all options.

## `pipeline.py` — advanced usage

```bash
# Named community (exact match in communities.yaml; topic selected by Trend Scout)
python pipeline.py --community uk-politics

# Free-text community (no entry required in communities.yaml)
python pipeline.py --community "US community that dislikes Trump"
python pipeline.py --community "Communauté française qui critique Macron"

# Community + topic mode (topic supplied directly — no Trend Scout)
python pipeline.py --community uk-politics --topic "Number 10 is becoming available for rent, again."
python pipeline.py --community "Adeptos portugueses de futebol" --topic "O Ronaldo vai levar Portugal ao mundial"

# Random community and topic
python pipeline.py

# Manual mode (bypasses communities.yaml entirely)
python pipeline.py --topic "AI hype" --audience "developers" --language "English" --tone "dry wit"

# Multi-panel cartoon
python pipeline.py --community uk-politics --panels 3 --layout horizontal
python pipeline.py --community portuguese-adults --panels 2 --layout vertical

# HTML explanation pages + suppress title banner
python pipeline.py --community uk-politics --html --no-title

# Skip the Cultural Strategist (direct mode)
python pipeline.py --topic "AI hype" --audience "developers" --language "English" --direct

# Custom LLM provider chains via providers.yaml
python pipeline.py --community uk-politics --providers providers.yaml

# Researched (non-satirical) companion article, with operator-supplied angles
python pipeline.py --topic "Vibe coding in production" --audience "engineering leaders" --language English --tone neutral --direct --linkedin-post --angle "where it should not be used" --angle "where it's fine as long as..."

# Research-only mode: skip the entire satirical pipeline (no cartoon, no image
# cost) — produces research_report.md by default, or the branded
# linkedin_post.md when combined with --linkedin-post
python pipeline.py --topic "AI regulation in the EU" --audience "policy analysts" --language English --tone neutral --research-only
python pipeline.py --community uk-politics --research-only --linkedin-post
```

### Multi-panel flags

| Flag | Values | Default | Description |
|---|---|---|---|
| `--panels` | 1–4 | 1 | Number of panels in the cartoon strip |
| `--layout` | `horizontal`, `vertical` | `horizontal` | Panel arrangement direction |
| `--no-title` | — | off | Suppress the title banner overlaid at the top of the image |
| `--direct` | — | off | Skip the Cultural Strategist; feed topic straight to the Satirist |
| `--providers` | path | `./providers.yaml`, then `~/.gata/providers.yaml` | The [models file](#models-providersyaml-and-modelsyaml) to use; it is rewritten when a model or price changes. A path that does not exist is an error |
| `--linkedin-post` | — | off | Generate a researched LinkedIn article (`linkedin_post.md`) and notification snippet (`linkedin_notification.txt`) in the output bundle |
| `--angle` | text, repeatable | none | An angle the `--linkedin-post` article should explore (e.g. `--angle "X" --angle "Y"`); has no effect without `--linkedin-post` |
| `--research-only` | — | off | Skip the entire satirical pipeline (Cultural Strategist, Satirist, Image Generator, Image Evaluator) and produce only a researched report — neutral `research_report.md` by default, or the branded `linkedin_post.md` when combined with `--linkedin-post`. On the `gata` CLI, runs once using the first selected audience (the default, the first `--audience`, or the first inferred audience with `--infer-audiences`) instead of looping per audience |
| `--image-prompt-only` | — | off | Run every stage except image creation and evaluation. Each audience's bundle gets `image_prompt.txt` — a short header (title, picture size such as 1200x644 with `--linkedin-post`, a note that the title banner and crop are not applied), a separator line, then the exact request a normal run sends to Gemini — and the terminal says no image was auto-generated and where the file is. Warns if the request has no Gata description. Has no effect with `--research-only`. Available on both `gata` and `pipeline.py` |
| `--verbose` / `-v` | — | off | Show the full per-agent/per-model cost breakdown and `INFO`-level logs on screen (default: a single `TOTAL:` line and `WARNING`+ only). Full detail is always saved to `summary.txt` regardless of this flag |
| `--no-trace` | — | off | Do not write the [trace log](#trace-log). Available on `gata`, `pipeline.py` and `newsletter_merge.py` |

### Output bundle

Each run writes a bundle folder containing:

| File | Description |
|---|---|
| `cartoon.png` | The generated image |
| `agent0_log.txt` | Cultural Strategist negotiation history |
| `bc_log.txt` | Satirist panel exchange log |
| `prompt_card.txt` | The Satirist's cartoon concept (for a multi-panel cartoon this is the concept text, not the full request sent to Gemini — see `image_prompt.txt`) |
| `image_prompt.txt` | With `--image-prompt-only`: the full image request to paste into Gemini by hand, behind a short header and a separator line |
| `linkedin_research.json` | With `--linkedin-post`/`--research-only`: each provider's research findings and sources, saved as soon as research ends so a later failure does not lose them |
| `telemetry.json` | Per-agent timing, token counts, and cost (machine-readable) |
| `summary.txt` | Per-agent time, iterations, and cost (human-readable) |
| `explanation.html` | In-language explanation of the joke (`--html` only) |
| `deep_dive_en.html` | English operator deep-dive (`--html` only) |
| `linkedin_post.md` | Researched, non-satirical companion article — independently researched by Claude/Gemini/Grok (paywalled/low-reliability domains filtered before drafting), opening with a labelled Executive Summary and organised by agreed angles, citing sources inline as numbered footnotes against a code-built, matching Sources list (up to 15); the AI-authorship disclosure and pipeline metrics sit at the bottom, inside "Behind the Scenes" (`--linkedin-post` only). The disclosure counts and names only the models that really researched this run |
| `linkedin_notification.txt` | Serious push-notification teaser for LinkedIn followers (`--linkedin-post` only) |
| `research_report.md` | Neutral, unbranded researched report — same research/angle-planning/writing engine as `linkedin_post.md`, but no Gata branding, no closing/subscribe block, no "Behind the Scenes" tech-stack promo (`--research-only` without `--linkedin-post` only) |
| `run.log` | Every `WARNING`-and-above log message from that run, regardless of terminal verbosity — present only if the run logged at least one (omitted for a clean run; one left by an earlier run in the same folder is removed) |
| `trace_<date>_<time>.log` | The full [trace log](#trace-log) of the command (not written with `--no-trace`) |

In `--research-only` mode, `cartoon.png`, `agent0_log.txt`, `bc_log.txt`, and `prompt_card.txt` are never created — no cartoon is generated — and the bundle lives under `output/research/{topic_slug}_{timestamp}/` instead of an image-derived path.

## Trace log

Every `gata`, `pipeline.py` and `newsletter_merge.py` command writes one
`trace_YYYYMMDD_HHMMSS.log` file, on by default. It records, as the command runs:

- the version, command, options, working directory and configuration files read
- this program's messages at `DEBUG` level and the lines printed to the terminal
- every model call: full prompt and settings, full reply, tokens, estimated cost,
  duration, and any error or fallback
- one line per web request (method, address, result; never headers)
- how the command ended

| Command | Where the file goes |
|---|---|
| `pipeline.py` | the run's bundle folder |
| `gata`, one run (one audience, or `--research-only`) | the run's bundle folder |
| `gata`, two or more audiences | the topic folder |
| `newsletter_merge.py` | the edition folder |
| a command that stops before its folder is known | `~/.gata/logs/` |

API key values are masked, and images appear as type and size only. Earlier trace
files are never overwritten or deleted. They contain full prompts and articles, and
only the API keys are masked: `gata` writes into the current folder, so check before
committing one from another project. Use `--no-trace` to switch it off. The terminal
output is the same either way.

## Communities

Communities are defined in `communities.yaml`. Each community specifies a target
audience, output language, tone, seed topics, and optionally a default panel count.

| Community | Language | Tone |
|---|---|---|
| `uk-politics` | English | Dry British wit |
| `uk-tech-engineers` | English | Dry British wit |
| `portuguese-adults` | Portuguese | Sátira política afiada |
| `portuguese-politics` | Portuguese | Sátira política afiada |
| `us-startup-crowd` | English | Sarcastic Silicon Valley cynicism |

To add a new community, add an entry to `communities.yaml` — no code changes required.
`gata --audience NAME` accepts these community names (the file is read from the current
folder); `gata`'s default audience, `uk-tech-engineers`, is also built in, so a plain
`gata "topic"` works from any folder.

## Models (`providers.yaml` and `models.yaml`)

`providers.yaml` says which models each role uses; `models.yaml`, in the same folder,
records every model the three providers offer and its price. `gata`, `pipeline.py` and
`newsletter_merge.py` all read them, as does Trend Scout run on its own
(`python agents/trend_scout.py`). The file in use is the one named by `--providers`
(`pipeline.py` only), else `./providers.yaml`, else `~/.gata/providers.yaml`. If there
is none, `~/.gata/providers.yaml` is created from the preferred models.

```yaml
panelists:
  - # slot 1
    - {provider: claude, model: claude-sonnet-5-5}     # $2.00 in, $10.00 out per 1M tokens
    # - {provider: claude, model: claude-haiku-5-5}    # $0.10 in, $0.50 out
    # - {provider: grok, model: grok-4.7}              # $2.00 in, $6.00 out
    - {provider: gemini, model: gemini-3.5-flash-lite} # $0.30 in, $2.50 out per 1M tokens

aggregator:
  - {provider: grok, model: grok-4.3, timeout: 20.0}   # $1.25 in, $2.50 out per 1M tokens
```

**To change a default,** put a `#` in front of one line and remove it from another.
Each list is tried top to bottom, even across providers. Under the first line of each
list the program writes the alternatives: the newest stable model of each tier.

| Section | Used for | Providers |
|---|---|---|
| `panelists` (one list per slot) | Panels, article research, engagement-image idea, HTML explainer | any |
| `aggregator` | Panel decisions | any |
| `newsletter` | Newsletter merge, tried in written order | any |
| `audience` | Audience inference and mood | Gemini |
| `topics` | Topic discovery | Gemini |
| `image` | Image creation | Gemini |
| `image_check` | Image evaluation | Gemini |

A file with only `panelists` and `aggregator` works; the other sections are added.
`timeout` (seconds, optional) limits one call of a `panelists` or `aggregator` entry.
Claude panelists run at low reasoning effort on every model that supports it. A Grok
model in a panelist list should not also be in the aggregator list.

### The check at the start of a command

It takes about a second (never more than 20) and costs nothing. It reads each
provider's model list, Anthropic's and Google's price and retirement pages, and then:

- A model that **no longer exists** (not listed, shut down or redirected) is replaced
  by one of the same provider and tier that is stable (never a preview) and priced:
  the one announced to last longest, then the cheapest, then the newest. No approval is
  asked and a dearer replacement is allowed. The screen names both models and prices,
  and the file is rewritten with a note on the line.
- If nothing qualifies, the line is commented out and the next model is used. A role
  left with no model stops the command before any paid call.
- An **announced shutdown** prints one warning.
- If a provider **cannot be checked** (no key, no network, changed page), your models
  are used unchanged and a warning says what was skipped.

A mistyped model name counts as one that no longer exists. A rewrite keeps the header
comment, the order, every `timeout` and your active lines; other comments inside the
lists are replaced. Nothing is committed to git, and a run with nothing new writes
nothing. These warnings are also saved in each run's `run.log`.

### `models.yaml`

Refreshed by the check, and the only source of prices for cost reports and for choosing
replacements, including long-prompt prices and announced price changes. A missing
file is created from the copy shipped with the program (`core/models.yaml`); in this
repository the root `models.yaml` is a working file that git ignores. You may write a
`tier` for a model that has none (for example a Gemini model with no Flash or Pro in
its name) so that it can be picked as a replacement. A model with no known price can
still be chosen by hand; its calls count as $0.00, and the newsletter merge skips it.

## Comedy configuration (`humor.yaml`)

`humor.yaml` controls comedy style and agent personality. All fields default to off.

| Section | Field | Type | What it does |
|---|---|---|---|
| `framer` | `wordplay_scan` | bool | Framer actively looks for pun/wordplay opportunities |
| `framer` | `joke_types` | list | Menu of joke types the Framer chooses from |
| `framer` | `language_register` | string | Register for wordplay (`vernacular`, `formal`, …) |
| `framer` | `inconvenience` | 0–100 | How aggressively Framer surfaces uncomfortable truths |
| `satirist` | `preferred_style` | string | Tone commitment (`deadpan`, `absurdist`, …) |
| `satirist` | `avoid` | list | Joke types/styles to avoid |
| `satirist` | `subversion` | string | Subversion intensity (`high`, `medium`, `low`) |
| `satirist` | `joke_explanation` | bool | Add a `<joke_explanation>` block after each concept |
| `satirist` | `inconvenience` | 0–100 | How aggressively Satirist forces uncomfortable truths |

**Inconvenience levels:** 0 = off; 1–33 = mild nudge; 34–66 = medium push; 67–100 = maximum.

## Install from source (development)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e .
```

## Architecture

See [`docs/architecture.md`](docs/architecture.md) for agent diagrams and the
communication protocol framework.

## Status

| Stage | Name | Status |
|-------|------|--------|
| 1 | Core pipeline — Satirist/Co-Satirist creative loop + image generation | ✅ |
| 2 | Community config + model fallback chains | ✅ |
| 3 | Cultural Strategist (Framer + Resonator) | ✅ |
| 4 | Text Output Bundle (logs, HTML explanations, prompt card) | ✅ |
| 5 | Trend Scout — automated topic discovery via NewsAPI.org + Gemini | ✅ |
| 6 | Free-text community mode | ✅ |
| 7 | Multi-panel cartoon format — --panels and --layout | ✅ |
| 8 | Multi-audience CLI | ✅ |
| 9 | Run telemetry — per-agent timing, token counts, cost | ✅ |
| 10 | Dynamic audiences | ✅ |
| 11 | Mood layer | ✅ |
| 12 | Run summary | ✅ |
| 13 | Optional HTML output | ✅ |
| 14 | Image cost pricing | ✅ |
| 15 | Single main audience | ✅ |
| 16 | Clean logging | ✅ |
| 19 | Inference model fallback | ✅ |
| 20 | Auto layout | ✅ |
| 21 | Gemini Satirist | ✅ |
| 22 | Image Evaluator | ✅ |
| 23 | Evaluator fidelity | ✅ |
| 24 | LLM provider abstraction | ✅ |
| 25 | Grok integration | ✅ |
| 26 | Protocol framework + Parallel Panel | ✅ |
| 27 | Cartoon title banner + --no-title flag | ✅ |
| 29 | Grok as primary decider — Grok-3 aggregator across all ParallelPanel agents | ✅ |
| 30 | Documentation overhaul — README + architecture doc | ✅ |
| 32 | LLM provider configurability + cross-provider fallback via `providers.yaml` | ✅ |
| 33 | Enhanced cost reporting — per-model breakdown in telemetry summary | ✅ |
| 34 | FairParallelPanel — multi-round parallel protocol with peer sharing | ✅ |
| 35 | Direct Satirist mode — `--direct` flag bypasses Cultural Strategist | ✅ |
| 36 | Per-provider call timeout — optional `timeout` field in `providers.yaml` | ✅ |
| 38 | LinkedIn Newsletter companion post — `--linkedin-post` generates `linkedin_post.md` + `linkedin_notification.txt` | ✅ |
| 41 | Newsletter engagement image & notification — `newsletter_merge.py` auto-generates `engagement_image.png` (FairParallelPanel concept panel + shared `core/image_generation.py` renderer) and `edition_notification.txt` | ✅ |
| 42 | Researched LinkedIn article — `--linkedin-post` article is independently researched by Claude/Gemini/Grok (each with its own real web search), angle-planned and written via two `FairParallelPanel` stages, with a repeatable `--angle` flag and a code-built Sources list. *Amended 2026-08-29*: the article now opens with a labelled Executive Summary section, and the AI-authorship disclosure + pipeline metrics moved from right after the title to the bottom of the article, inside "Behind the Scenes". *Amended again 2026-08-29*: every source domain is now classified for paywall/reliability by a dedicated `FairParallelPanel` (cached in `source_domains.duckdb`, gitignored) before angle-planning or writing ever sees it; the article cites sources inline as numbered footnotes against a matching, capped (≤15) Sources list. *Amended 2026-09-15*: fixed a bug where a stalled provider or title-fetch call could hang the whole run indefinitely (a `ThreadPoolExecutor` used as a context manager blocked on shutdown even after giving up on that call's own timeout) — research/title-fetch calls now carry an explicit SDK-level timeout and no longer block on a straggler thread. *Amended 2026-11-30*: Gemini sources, all silently excluded because Google's redirect host was judged instead of the website, are now judged and published by their destination; the AI-authorship disclosure names only the models that researched the run | ✅ |
| 43 | Uniform source titles — every Sources-list entry reads as `domain - page title` regardless of provider; Gemini/Grok resolve it via a direct `httpx` fetch of the cited URL, Claude gets a domain prefix added to its own already-good title | ✅ |
| 44 | Descriptive source titles — a 4-step chain (fetched `<title>`/`og:title`/`twitter:title` → humanised URL-path slug → the source's own provider's same-call title → drop) replaces the single-tier fetch, so no source is ever published as a bare domain or the site's own name restated | ✅ |
| 45 | LinkedIn feature image size correction — `engagement_image.png` and, with `--linkedin-post` on a single-panel/horizontal cartoon, `cartoon.png` are corrected in Python (Gemini aspect-ratio hint + Pillow centre-crop/resize) to exactly LinkedIn's 1200x644 Article-cover size, so LinkedIn's own auto-crop never clips the image | ✅ |
| 46 | Research-only mode — `--research-only` skips the entire satirical pipeline (Cultural Strategist, Satirist, Image Generator, Image Evaluator) and runs only the research/angle-planning/writing engine, producing a neutral `research_report.md` by default or the branded `linkedin_post.md` when combined with `--linkedin-post`; on the `gata` CLI it runs once (first inferred audience) instead of once per audience | ✅ |
| 50 | Quieter default terminal output + persistent logging — the terminal now shows one-line progress markers plus a single `TOTAL:` line by default (the full per-agent/per-model breakdown moves behind a new `--verbose`/`-v` flag, which also unifies `pipeline.py`'s log level with `gata`'s); every run's own `WARNING`-and-above messages are persisted to a new `run.log` in its bundle, regardless of verbosity | ✅ |
| 50A | Full trace log — one detailed record per command (`gata`, `pipeline.py`, `newsletter_merge.py`), on by default: `DEBUG` messages, every model call with full prompt and reply, web requests and outcome, with API keys masked; `--no-trace` disables it; a stale `run.log` is removed on a re-run | ✅ |
| 52 | FairParallelPanel verdict truncation fix — `_extract_proposer_verdict()` recovers a response truncated before its closing `</verdict>` tag (max_tokens cutoff) instead of dropping the panelist; LinkedIn Angle Planning's `max_tokens` raised 1200→2500, the one call site with live-proven evidence | ✅ |
| 53 | LinkedIn Post panel `max_tokens` follow-up — a real run's persisted `run.log` showed the same truncation mechanism at two more `FairParallelPanel` call sites; Domain Classification's `max_tokens` raised 1000→2000 and LinkedIn Article Writing's raised 3000→4000 | ✅ |
| 54 | Model currency refresh II — defaults, fallback chains and cost tables updated to what each provider serves today (verified against official docs and one live call per default): Claude defaults move to `claude-sonnet-5-5` / `claude-opus-5-5`, Gemini Flash-Lite to `gemini-3.5-flash-lite`, the image chain to the stable `gemini-3.1-flash-image` → `gemini-3-pro-image`; Claude/Gemini/Grok price tables completed (and the `claude-sonnet-5` price corrected to $2/$10); constitution v1.3. *Amended 2026-11-30*: the retired `grok-build-0.1` panelist is replaced by `grok-4.20-0309-non-reasoning`, and the rerouted `gemini-2.5-flash` / `gemini-2.5-pro` by `gemini-3.5-flash-lite` / `gemini-3.8-flash` | ✅ |
| 55 | Single-audience default for `gata` — `gata "topic"` now generates one cartoon for the built-in `uk-tech-engineers` audience instead of guessing audiences and always adding the UK public; new repeatable `--audience NAME` (community names from `communities.yaml`, replaces the default) and `--infer-audiences` (restores the previous behaviour); `newsletter_merge.py` now defaults to reading the `uk-tech-engineers` audience folder (use `--audience uk` for older editions); named audiences get file-safe names | ✅ |
| 56 | Image-prompt-only mode — `--image-prompt-only` (on `gata` and `pipeline.py`) runs every stage except image creation and evaluation and saves the exact Gemini request as `image_prompt.txt` (header with size/title/banner notes, separator, request built by the same function a normal run uses) so it can be pasted into Gemini by hand; warns if the request lacks the Gata description; constitution v1.5 (§2 exception) | ✅ |
| 57 | Verdict tag tolerance — a panelist reply that is entirely valid JSON but lacks `<verdict>` tags (Gemini does this intermittently) is accepted instead of dropping the panelist, and an otherwise unusable reply gets one retry with a format reminder; cost of the retry is counted | ✅ |
| 58 | Tag-free, JSON-free panel responses — panelists just answer (no `<verdict>` tags), the aggregator writes `PICK: N` then its answer, the Satirist uses `LABEL: value` lines (`PANELS`/`LAYOUT`/`TITLE`/`PANEL n` with `SCENE`/`CAPTION`/`BEAT`) and Domain Classification uses one `domain: paywalled\|free, high\|low` line per domain; parsing tolerates label drift, emphasis, code fences and the old tags/JSON; every parse failure logs agent, round, model, stop reason, field, default applied and a 400-character excerpt to `run.log`; an unusable aggregator reply now gets the single retry too; constitution v1.6 (§3, §6) | ✅ |
| 59 | Automatic model selection — every command checks each provider's models, prices and retirement dates before its first model call; a discontinued model is replaced (same provider and tier, stable, priced; longest announced life, then cheapest) and reported; `providers.yaml` covers every role with prices and commented alternatives; new `models.yaml` is the only source of prices; thinking, reasoning and long-prompt prices are counted; constitution v1.8 | ✅ |
