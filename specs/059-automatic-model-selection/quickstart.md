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
