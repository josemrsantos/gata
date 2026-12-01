# Gata Newsroom — Project Constitution

**Version**: 1.8
**Ratified**: 2026-06-22
**Ratified by**: Jose Santos (project lead)
**Status**: Active

**Amendment log**:
- v1.8 (2026-12-01) — Spec 059: §1 places preferred models in `providers.yaml`
  and model facts in `models.yaml`, and allows the program to replace a
  discontinued model automatically under stated rules. Approved by the project
  lead, 2026-12-01.
- v1.7 (2026-11-30) — Spec 050 amendment A: §2 allows the trace log to record the
  full image request, and states which bundle records already hold the image
  concept. Approved by the project lead, 2026-11-30.
- v1.6 (2026-10-27) — Spec 058: §3 and §6 no longer require the Satirist to wrap
  JSON in `<verdict>` tags. Panel replies are plain text, the aggregator writes a
  `PICK: N` line followed by its answer, and the Satirist's verdict is `LABEL: value`
  text with the same fields as the old JSON. Parsers tolerate legacy `<verdict>` tags
  and JSON. Approved by the project lead, 2026-10-27.
- v1.5 (2026-10-12) — Spec 056: §2 gains one exception — in `--image-prompt-only`
  mode no PNG is made and the full image request is written to `image_prompt.txt` in the
  run's bundle, at the operator's explicit request; every other mode still never writes
  the image prompt to disk. Approved by the project lead, 2026-10-12.
- v1.4 (2026-10-04) — Governance change (no spec): §1 and §6 no longer name specific
  models. §1 now states the SDK rules and the rules every default model must follow,
  and points at the code where defaults live; §6 describes the Grok aggregator and the
  Grok panelist by role. A routine provider model release therefore no longer needs a
  constitution amendment. Approved by the project lead, 2026-10-04.
- v1.3 (2026-10-04) — Spec 054: §1 model names refreshed to what each provider
  currently serves — primary creative model `claude-sonnet-4-6` →
  `claude-sonnet-5-5`; Gemini image primary `gemini-3.1-flash-image-preview`
  (documented as shut down 2026-06-25) → the stable `gemini-3.1-flash-image`, and
  the pointer to the image fallback chain corrected to `core/image_generation.py`.
  Gemini text models (`gemini-2.5-flash`, `gemini-2.5-pro`) and Grok (`grok-4.3`)
  are unchanged; §6 is untouched. Approved by the project lead, 2026-10-04.
- v1.2 (2026-08-03) — Spec 040: corrected §10's env var names to match actual code
  — `GROK_API_KEY` → `XAI_API_KEY` (see `llm/grok.py`), `NEWSAPI_KEY` →
  `NEWSAPI_ORG_KEY` (see `agents/trend_scout.py`, `agents/sources/newsapi.py`). Both
  had been wrong since the constitution's original ratification; no code changed,
  documentation-only correction.
- v1.1 (2026-07-27) — Spec 039: Grok default models updated from `grok-3` /
  `grok-3-mini` (confirmed retired, silently redirecting to and billing as
  `grok-4.3`) to `grok-4.3` (aggregator) / `grok-build-0.1` (panelist). §1 and §6
  updated.

---

## Preamble

This constitution governs all development decisions, implementation plans, and code
changes in the gata project. Every `plan.md` file must include a Constitution Check
table that gates implementation. A principle may be violated only when justified in
the plan's Complexity Tracking table and explicitly accepted by the project lead.

---

## Amendment Procedure

1. Propose the amendment in a GitHub issue or discussion.
2. Document the rationale and affected principles.
3. Obtain explicit approval from the project lead.
4. Update this file with the new version number, date, and amendment record.
5. Update any active `plan.md` files that reference the amended principle.

---

## Principles

### §1 — SDK and Model Rules

- SDKs: Claude via `import anthropic`; Gemini via `from google import genai`
  (google-genai package; never the deprecated `google-generativeai` package); Grok via
  `from openai import OpenAI` with `base_url="https://api.x.ai/v1"`
- No other LLM providers or SDKs without a constitution amendment
- Default models are NOT named in this constitution. Each role's preferred models
  are listed in `providers.yaml`, and `models.yaml` records each model's tier and
  prices
- Rules every default model changed in the repository must follow: (a) a model its
  provider currently serves, verified against official documentation plus one real
  call at the time of change; (b) the newest stable model of the same tier as the
  one it replaces — never a preview-only successor, and never a higher tier without
  the project lead's approval; (c) priced in `models.yaml`; (d) image generation
  uses stable models
- Automatic replacement: when a preferred model is discontinued, the program may
  replace it at the start of a command, without prior approval or a test call, only
  by a model of the same provider and tier that is stable (never a preview) and
  priced. Among those it takes the one announced to last longest, then the
  cheapest, then the newest, and reports the change with both prices. A Grok
  panelist is never an aggregator model
- Changing defaults under these rules, by a person or automatically, needs no
  amendment; changing these rules does

### §2 — Image Output Rule

- Image binary is extracted from `response.candidates[0].content.parts` by
  checking `part.inline_data`
- The raw binary from `inline_data.data` is written atomically to disk using
  `tempfile.NamedTemporaryFile` + `os.replace()`
- The only picture persisted is the final PNG. Text about the image is written to
  disk only as follows: (a) the trace log (Spec 050) records the full image request
  with every other model call, unless `--no-trace` is given; (b) the run's bundle
  records (`prompt_card.txt`, `bc_log.txt` and the optional HTML pages) may hold the
  image concept the request is built from; (c) in `--image-prompt-only` mode no PNG
  is made, and the full image request is written to `image_prompt.txt` in the run's
  bundle at the operator's explicit request. No other file holds the image request.
- A partial or corrupt image file MUST NOT be left on disk if generation fails

### §3 — Output Contract

- Panel replies are plain text: the whole reply is the answer, with no wrapper tags
  and no JSON
- An aggregator reply is a `PICK: N` line followed by the chosen answer
- The Satirist's cartoon concept is `LABEL: value` text (see §6 for the labels)
- No XML tags are used for inter-agent communication
- Parsers are tolerant: they accept label drift, markdown emphasis and a surrounding
  code fence, and still accept the legacy `<verdict>…</verdict>` wrapper and a
  wholly-JSON reply
- Every parse failure or fallback is logged as a WARNING naming the agent, round,
  provider and model, the failed field, the default applied and an excerpt of the
  reply (`llm/reply_parsing.py`)

### §4 — Character Rules

The following description of Gata MUST appear verbatim (never paraphrased, never
abbreviated) in every single-panel image prompt. For multi-panel runs it is appended
once to the composite prompt:

> Gata is a domestic shorthair calico-tabby mix: white chest, muzzle, and paws;
> dark grey/black tabby stripes; orange/ginger patches on back. She has a small
> dark spot on the bridge of her pink nose. She wears a simple dark leather collar
> with a gold/brass nameplate engraved "GATA". Her demeanour is serious,
> investigative, slightly tired, and highly intelligent. She never wears human
> clothes or accessories — no hats, glasses, pens, or clothing of any kind.

Any code or prompt that references Gata's appearance MUST copy this paragraph
character-for-character. Test coverage MUST assert the verbatim string is present.

### §5 — Visual Style Rules

Every image prompt MUST enforce the following aesthetic:

- **Colour palette**: greyscale background; Gata in full colour (Selective Color
  style)
- **Setting**: 1970s newspaper newsroom — fluorescent lights, heavy metal desks,
  background figures
- **The board**: dark chalkboard, hand-drawn white sketches; heading ALWAYS reads
  "ON THE SPOT" translated into the output language; never in English when the
  output language is not English
- **Attachments**: masking tape only — never pins
- **Style descriptor**: "single-panel satirical cartoon" for one panel; "N-panel
  comic strip" for multi-panel; minimalist charcoal-on-chalkboard style;
  high-contrast; dry one-line caption at the bottom
- **Never reference**: copyrighted artists or characters; describe visual
  characteristics only

### §6 — Satirist Verdict Format and Iteration Rules

The Satirist's verdict is `LABEL: value` text with this shape (a value runs until the
next label):

```text
PANELS: <integer 1–4>
LAYOUT: horizontal | vertical
TITLE: <punchy 3–8 word editorial headline in the output language>
PANEL 1
SCENE: ...
CAPTION: ...
BEAT: ...
PANEL 2
...
```

The panel count is the number of `PANEL n` blocks. Every panel needs a `SCENE`, and
every panel of a multi-panel cartoon needs a non-empty `BEAT`; a missing `TITLE`,
`CAPTION` or `LAYOUT` falls back to a default and is logged.

Iteration rules:

- Maximum 5 iterations per Satirist/Co-Satirist exchange
- The Grok aggregator model is the aggregator/decider across all `ParallelPanel`
  agents. The Grok panelist participates alongside Claude and Gemini and is kept
  deliberately distinct from the aggregator model (a different model, never the same). The Final Say Protocol
  (acknowledge → override rationale → synthesis) is expressed in Grok's aggregator
  prompt rather than in the DualPersonaLoop.
- Gemini (as Co-Satirist or critic) cannot force rejection past iteration 5
- The ParallelPanel topology (Claude + a Grok panelist + Gemini as independent
  panelists; the Grok aggregator as decider) is the current implementation for Satirist,
  Cultural Strategist, and Explainer agents

### §7 — Language Rule

- The output language is specified in the strategy brief (`output_language` field)
- ALL text visible in the generated cartoon — captions, chalkboard heading, board
  text, title overlay — MUST be in the output language
- No English leakage when the output language is not English
- The Co-Satirist (Gemini) performs a language check on every iteration; English
  leakage causes `approved = False` regardless of other feedback

### §8 — Project Structure

Approved source directories (additive changes only within these):

```
agents/        — agent implementations and data types
core/          — runner, CLI, config loader, bundle writer, utilities
llm/           — LLM provider abstraction, conversation protocols
tests/         — pytest test suite (mirrors source structure)
specs/         — per-stage Speckit artifacts (committed to git)
.specify/      — Speckit governance (constitution, templates)
```

Rules:

- No new top-level directories without a constitution amendment
- No new packages inside `agents/`, `core/`, or `llm/` without a plan.md entry
  in the Project Structure section
- All changes must be additive; existing public interfaces are not broken without
  explicit deprecation and approval

### §9 — Testing Rules

- Test framework: `pytest` with `unittest.mock`
- ALL SDK and API calls must be mocked in tests; zero real API calls during test
  runs
- Tests are written BEFORE the corresponding implementation (TDD); test tasks
  appear before implementation tasks in every `tasks.md`
- Every test function MUST have a plain-English comment at its top (one sentence)
  explaining what the test checks and why it matters (RULE 3 in CLAUDE.md)
- `python -m pytest tests/` must pass with zero failures before any stage is
  considered complete

### §10 — Secrets and Security

- API keys are loaded exclusively from environment variables:
  `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `XAI_API_KEY`, `NEWSAPI_ORG_KEY`
- Load via `source set_gata.sh` (RULE 16 in CLAUDE.md)
- API keys are NEVER hardcoded in source files, test files, or configuration files
- `set_gata.sh` and any `.env` files are gitignored
- `output/` directory (generated images) is gitignored

### §11 — Development Stages

- Stages are numbered with a 3-digit prefix: `001`, `002`, … `027`, `028`, …
- Each stage lives on its own git branch named `NNN-feature-slug`
- No stage work on `main`; all stage work merges via pull request
- Stages are sequential; work on stage N+1 does not begin until stage N is merged
  to `main`
- Completed stages (001–027) are fully merged into `main` as of 2026-06-22
- Next stage: `028-*` (name agreed at start of stage)

### §12 — Code Quality

- `ruff check .` must exit 0 before any task is marked complete
- `ruff format .` must be run on all modified files before commit
- `ruff` configuration: `line-length = 88`, `target-version = "py310"` (defined
  in `pyproject.toml`)
- No bare `print()` calls in `agents/`, `core/`, or `llm/`; use the `logging`
  module

### §13 — Logging

- `logger = logging.getLogger(__name__)` at the top of every agent module
- Log severity levels: `DEBUG` for per-call detail, `INFO` for phase transitions,
  `WARNING` for recoverable failures, `ERROR` for unrecoverable failures
- Log messages include structured context: model name, iteration number, agent
  name as appropriate
- No bare `print()` in `agents/`, `core/`, or `llm/`; `print()` is permitted
  only in `pipeline.py` for user-facing progress output

---

## Amendment Record

| Version | Date | Principle | Change | Approved by |
|---------|------|-----------|--------|-------------|
| 1.0 | 2026-06-22 | All | Initial ratification | Jose Santos |
| 1.1 | 2026-06-22 | §6 | Grok-3 replaces Claude as aggregator across all ParallelPanel agents; Grok-3-mini becomes the Grok panelist | Jose Santos |
| 1.2 | 2026-08-03 | §10 | Corrected env var names to match code: `GROK_API_KEY` → `XAI_API_KEY`, `NEWSAPI_KEY` → `NEWSAPI_ORG_KEY` | Jose Santos |
| 1.3 | 2026-10-04 | §1 | Model names refreshed (Spec 054): Claude primary `claude-sonnet-5-5`; Gemini image primary `gemini-3.1-flash-image`; image-chain pointer corrected to `core/image_generation.py`; Gemini text and Grok unchanged | Jose Santos |
| 1.4 | 2026-10-04 | §1, §6 | Models no longer named: §1 states SDK rules and default-model rules and points at the code; §6 describes Grok roles (aggregator vs distinct panelist) instead of model names. Governance change, no spec | Jose Santos |
| 1.5 | 2026-10-12 | §2 | Exception: `--image-prompt-only` writes the full image request to `image_prompt.txt`; every other mode still never writes the image prompt (Spec 056) | Jose Santos |
| 1.6 | 2026-10-27 | §3, §6 | Panel replies are plain text, aggregator uses `PICK: N`, Satirist verdict is `LABEL: value` text (same fields as the old JSON); legacy `<verdict>`/JSON still tolerated by parsers (Spec 058) | Jose Santos |
| 1.7 | 2026-11-30 | §2 | The trace log records the full image request (Spec 050 amendment A); bundle records that already hold the image concept are stated | Jose Santos |
| 1.8 | 2026-12-01 | §1 | Preferred models in `providers.yaml`, facts and prices in `models.yaml`; automatic replacement of discontinued models allowed under stated rules (Spec 059) | Jose Santos |
