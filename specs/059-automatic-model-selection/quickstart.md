# Quickstart: checking Spec 059

```bash
source set_gata.sh
python -m pytest tests/ -q        # no network, no cost
ruff check . && ruff format --check .
```

Live checks (paid, capped at $2.00 in total; copy the files, never use the originals):

1. `claude-haiku-5-5` answers a call, with and without effort `low`.
2. Forced replacement: in a temporary copy of `providers.yaml`, rename
   `claude-sonnet-5-5` to `claude-sonnet-9-9`, then
   `python pipeline.py --community uk-tech-engineers --image-prompt-only --linkedin-post --providers <copy>`.
   Expect one "model replaced" line, the copy rewritten, `models.yaml` beside it.
3. Run the same command's check again: neither file changes (free if stopped after
   the check, or compare checksums after run 4).
4. `gata "<topic>"` from an empty folder with a temporary `HOME`: both files created
   under `<HOME>/.gata`.
5. `python newsletter_merge.py <temporary copy of an edition>`.

For each paid run compare the cost report with the trace: tokens (input, output,
thinking, reasoning) times the prices in `models.yaml` (SC-006).

## Results, 2026-12-01 (temporary copies; about $0.78 of the $2.00 cap)

| Check | Result |
|-------|--------|
| `claude-haiku-5-5`, default and low effort, web search tool offered | Answered; under $0.01 |
| Check only, one model renamed | 1.0 s; one line replaced; second run 0.6 s and both files byte for byte the same |
| Article run, `--image-prompt-only --linkedin-post`, same renaming | Completed, $0.34; replacement in `run.log`; 43 of 43 call costs match tokens × recorded prices |
| `gata`, one audience with image, empty home folder | Completed, $0.19; both files created and named; 17 of 17 costs match |
| Newsletter merge, two copies of one story | Completed, $0.17; 9 of 9 costs match |
| Every source unreachable (broken proxy) | Same models as the file; `models.yaml` equals the shipped copy; one stale price comment corrected |
| xAI research-style reply (`responses`) | Output count already includes reasoning (145, of which 144, total = input + output); not added again |
| One image after FR-030 | $0.0684 for 12 in, 1,522 out (1,120 picture) |
| `python agents/trend_scout.py` after FR-031 | Check ran, `models.yaml` created, topics listed |
| `gemini-3.8-flash` reply | 2 answer tokens, 2,507 thinking tokens, reported apart; counted |
