# Quickstart: Spec 050 Amendment A — live checks

Prerequisites: `source set_gata.sh`. Cap for all runs: $2.00. Never print a key.

1. **Pipeline** (about $0.50): a `communities.yaml` community with news sources,
   `uv run python pipeline.py --community NAME --linkedin-post --image-prompt-only`
2. **gata, two audiences, real images** (about $0.50): in a temporary folder holding
   a copy of `communities.yaml`,
   `gata "topic" --audience A --audience B`
3. **Newsletter merge** (about $0.20): copy one edition folder to a temporary
   folder, then `uv run python newsletter_merge.py COPY`

Expected for each:

- one new `trace_*.log` in the folder given by FR-012, none left in `~/.gata/logs/`
- opening and closing lines; outcome "success"
- every `telemetry.json` call has a REQUEST and a REPLY with that model
- web request lines for each provider contacted
- zero occurrences of any key value (count only, never print them)
- no long base64 runs
- terminal output looks as before
