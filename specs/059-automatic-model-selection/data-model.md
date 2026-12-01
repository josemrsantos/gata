# Data model (Spec 059)

## Price

| Field | Type | Rule |
|-------|------|------|
| `input`, `output` | float | USD per 1M tokens, short prompts |
| `thinking` | float, optional | only where thinking has its own price; else `output` |
| `long` | `{above, input, output}`, optional | used for both when input tokens > `above` |
| `later` | `{from, input, output, thinking?, long?}`, optional | replaces the above from date `from` |

## Model record

Keyed by provider and model name.

| Field | Type | Rule |
|-------|------|------|
| `kind` | `text` \| `image` | other kinds of model (audio, video, embeddings) are not recorded |
| `tier` | string, optional | absent = unclear, never picked automatically; never recomputed once present |
| `stable` | bool | false for preview, experimental, beta, `-latest` |
| `price` | Price, optional | absent = unpriced, never picked automatically |
| `released` | date, optional | |
| `shutdown` | date, optional | announced date only |
| `replacement` | string, optional | the provider's named replacement |
| `effort` | bool | Claude: supports the effort setting |
| `aliases` | list of strings | other names for the same model |
| `discontinued` | bool | marked, never deleted |

## Role entry

`ModelSpec(provider, model, timeout)` (existing). `ProvidersConfig` gains
`newsletter`, `audience`, `topics`, `image`, `image_check` (lists, empty when the file
has no such section).

| Section | Kind | Providers |
|---------|------|-----------|
| `panelists` (list of slots), `aggregator`, `newsletter` | text | claude, gemini, grok |
| `audience`, `topics`, `image_check` | text | gemini |
| `image` | image | gemini |

## Fetch result (one per provider)

| Field | Meaning |
|-------|---------|
| `listed` | model facts from the list, or none when the check failed |
| `prices` | facts from the price source, or none when unreadable |
| `retirement` | facts from the retirement page, or none when unreadable |
| `problems` | one sentence per thing that could not be checked |
| `unknown` | names whose direct lookup could not be answered (kept as they are) |

## Entry status → action

| Status | Action |
|--------|--------|
| provider check failed, or name unknown | keep |
| listed, not shut down | keep; warn once if a future shutdown is announced |
| not listed, or shut down / redirected per retirement page | replace; if nothing qualifies, comment out (or keep the line when the list would be empty) and skip in this run |
