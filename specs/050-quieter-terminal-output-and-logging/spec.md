# Spec 050 — Quieter Default Terminal Output + Persistent Logging

> **Note (2026-11-30)**: everything above "Amendment A" is the original spec,
> already built and merged; its header status was never updated. It concerns the
> terminal and `run.log`. The full trace log, on by default, is in
> [Amendment A](#amendment-a-2026-11-30--full-trace-log).

**Stage**: 050
**Branch**: `050-quieter-terminal-output-and-logging`
**Status**: Draft — awaiting approval
**Dependency**: none

---

## Problem

A real run's terminal output buries the signal an operator actually wants
(did it succeed, what did it cost, where did the output land) under two
kinds of noise:

1. A full per-agent, per-model token/cost breakdown
   (`core.bundle_writer.format_summary()`, printed unconditionally at the
   end of every `run_pipeline()` call in `core/runner.py:254`) — useful for
   deep debugging, but it duplicates `summary.txt`, which is already saved
   to every bundle.
2. WARNING-level log noise (SDK nags, panelist retries, excluded-source
   classifications) — already routed to stderr today (confirmed:
   `logging.basicConfig()`'s default stream), so `2>/dev/null` already
   hides it, but nothing captures it for later. A retrospective audit of
   `FairParallelPanel` panelist drop-offs (Spec 052) hit a dead end for
   exactly this reason: the real failure detail (timeout vs. exception) was
   logged but never persisted, so the actual root cause couldn't be
   confirmed until a live warning happened to be pasted into a conversation
   by hand.

Separately, the two entry points aren't symmetric today: `pipeline.py`
calls `logging.basicConfig(level=logging.INFO, ...)`, while `core/cli.py`
(`gata`) calls it with `level=logging.WARNING`. `pipeline.py` is therefore
already noisier by default than `gata`, with no way to quiet it.

## Goal

1. **Quiet default terminal output**: keep today's single-line progress
   markers (`"Cultural Strategist..."`, `"Satirist/Co-Satirist..."`, etc. —
   a low-noise "something is happening" signal) but collapse the full
   per-agent/per-model breakdown down to a single `TOTAL: {duration}s —
   ${cost}` line. `summary.txt` in the bundle keeps the full detail,
   unconditionally, regardless of this flag — nothing is lost, only the
   terminal gets quieter.
2. **`--verbose`/`-v` flag** (both `pipeline.py` and `gata`) restores
   today's exact terminal behaviour: the full per-agent/per-model
   breakdown printed, and `INFO`-level (not just `WARNING`-level) log
   messages shown on-screen.
3. **Unify both entry points** to the same quiet-by-default baseline:
   `pipeline.py`'s `logging.basicConfig` moves from `level=logging.INFO` to
   `level=logging.WARNING` by default (matching `gata` today), with
   `--verbose` restoring `INFO` on both.
4. **Persistent per-run log file**: every `run_pipeline()` call captures
   its own `WARNING`-and-above log records (regardless of the terminal
   verbosity level chosen above) and writes them to `run.log` inside that
   run's own bundle directory — the same place `summary.txt` and
   `telemetry.json` already live. Omitted entirely when a run produces no
   `WARNING`-or-above records, matching the existing bundle convention
   (e.g. `prompt_card.txt` omitted when there's no prompt).

## Behaviour

### Terminal, quiet (default)

```
  Cultural Strategist...
  Satirist/Co-Satirist...
  Image Generator...
  Image Evaluator...
TOTAL: 45.2s — $0.1234

All 2 image(s) saved to ./output_dir
```

### Terminal, `--verbose`

Identical to today's full output: every per-agent line, every indented
per-model token/cost sub-line, and `INFO`-level log lines (`"credentials
loaded..."`, `"manual mode: topic=..."`, etc.) all shown.

### Bundle directory, either mode

`summary.txt` and `telemetry.json` are written exactly as today,
unconditionally, full detail — this flag only ever affects the terminal
and the new `run.log`, never the bundle's own saved files. `run.log` is
new: present only when that run logged at least one `WARNING`-or-above
message, containing those formatted log lines (not `INFO`/`DEBUG`).

## Requirements

- **FR-001**: `core.bundle_writer` gains `format_total_line(telemetry) ->
  str`, returning just the `TOTAL: ...` line (same computation
  `format_summary()` already does, no per-agent loop).
- **FR-002**: `run_pipeline()` gains a `verbose: bool = False` parameter.
  Its final `print(...)` call (`core/runner.py:254`) uses
  `format_summary()` when `verbose=True`, `format_total_line()` otherwise.
  Progress-marker `print()` calls (lines 117-222) are unaffected by this
  flag — they print in both modes, unchanged.
- **FR-003**: `run_pipeline()` installs an in-memory logging handler
  (capturing `WARNING`-and-above formatted records on the root logger) at
  the start of its `try` block and removes it in the `finally` block,
  regardless of `verbose`. The captured lines are passed to
  `bundle_writer.write_bundle(..., log_lines=...)`.
- **FR-004**: `bundle_writer.write_bundle()` gains a `log_lines: list[str]
  | None = None` parameter; when non-empty, writes `run.log` in the bundle
  directory (same `_write_text` pattern as every other bundle file).
- **FR-005**: Both `pipeline.py` and `core/cli.py` (`gata`) gain a
  `--verbose`/`-v` flag (`action="store_true"`, default `False`), passed
  through to `run_pipeline(verbose=...)`.
- **FR-006**: `pipeline.py`'s `logging.basicConfig()` call changes from
  `level=logging.INFO` to `level=logging.WARNING if not args.verbose else
  logging.INFO` — matching `core/cli.py`'s existing level, now
  symmetrically controllable on both entry points. `core/cli.py`'s own
  `logging.basicConfig()` call gains the same `--verbose`-controlled level.
- **FR-007**: The per-run log handler (FR-003) captures only `WARNING` and
  above — `INFO`/`DEBUG` records are never written to `run.log`, regardless
  of `--verbose` (verbose only affects the *terminal*, not what's
  persisted).
- **FR-008**: In `core/cli.py`'s multi-audience loop, each `run_pipeline()`
  call installs/removes its own handler independently (FR-003 is scoped
  inside `run_pipeline()` itself) — one audience's warnings never leak into
  another audience's `run.log`.

## Key Entities

- No new persistent types — `log_lines` is a plain `list[str]` of already-
  formatted log messages, not a new dataclass.

## Success Criteria

1. Given `verbose=False` (default), `run_pipeline()`'s final print is a
   single `TOTAL: ...` line — no per-agent/per-model sub-lines appear.
2. Given `verbose=True`, the final print matches today's exact
   `format_summary()` output byte-for-byte (regression guard).
3. `summary.txt`/`telemetry.json` content is identical regardless of
   `verbose` — this flag never touches what's saved to the bundle, only
   what's printed and what additionally goes to `run.log`.
4. Given a run that logs at least one `WARNING`, `run.log` exists in the
   bundle directory and contains that message; given a run with zero
   `WARNING`-or-above messages, no `run.log` is created.
5. `run.log` never contains `INFO`- or `DEBUG`-level lines, in either mode.
6. Given `--verbose` is NOT passed, `pipeline.py`'s console shows no
   `INFO`-level lines (e.g. `"credentials loaded..."`) — only `WARNING`+;
   given `--verbose` IS passed, `INFO`-level lines appear, matching
   `pipeline.py`'s current default behaviour today.
7. In `core/cli.py`'s multi-audience loop, each audience's bundle's
   `run.log` contains only that audience's own warnings, never another
   audience's.
8. `python -m pytest tests/` — zero failures.
9. `ruff check . && ruff format .` — exit 0.

## What does NOT change

- `core/cli.py`'s other `print()` calls (credentials-loaded line, humor-
  config-loaded line, per-audience progress header, grand-total summary,
  "Report saved to..."/"All N images saved to...") are unaffected by
  `--verbose` — they're already lightweight, single-line status messages,
  not per-agent/per-model noise, and stay as-is in both modes.
- `_format_grand_total()`'s output (one line per audience + a TOTAL line)
  is already compact — not touched by this spec.
- WARNING-level messages continue to go to stderr as they do today
  (unaffected default `logging.basicConfig` stream) — `run.log` is an
  *additional* capture, not a replacement for stderr.
- No new dependency — the in-memory log handler is a small
  `logging.Handler` subclass using only the stdlib.

## Assumptions

- "Persistent per-run log file inside the bundle" was the explicit,
  confirmed choice over a single rolling `output/gata.log` — accepting the
  buffering complexity (capture in memory, flush once the bundle directory
  is known) as the cost of one-file-per-run tidiness.
- `--verbose`/`-v` restores *today's exact* output — not a new third
  intermediate verbosity tier.

---

## Amendment A (2026-11-30) — full trace log

**Branch**: `050-trace-log` · **Status**: Approved 2026-11-30 ·
**Target version**: 1.35.0

### Problem

When a run goes wrong there is too little to trace it. For two consecutive weeks a
retired model was replaced by a fallback, and working out what had run needed
terminal output pasted by hand. `run.log` holds only warnings, is written when a
run ends, leaves out earlier steps such as audience inference, and the newsletter
merge writes none. There is no complete record of what was sent to each model and
what came back.

### Goal

Every command leaves one detailed record of everything it did, on by default.

### Clarifications (2026-11-30)

- Q: On or off by default, and how detailed? → On by default, at DEBUG level.
- Q: One file per command, or one per audience? → One per command, so audience
  inference and other early steps are included. It lives in the run's output
  folder, or in `~/.gata/logs/` if the command fails before that folder exists.
- Q: Keep earlier trace files when a folder is reused? → Yes. Date and time are in
  each name; nothing is deleted automatically.
- Q: How much from third-party libraries? → Their request lines, warnings and
  errors, but not their internal debug output.
- Q: Fix the old `run.log` left behind by a re-run with no warnings? → Yes.
- Also agreed: a new file separate from `run.log`; terminal output and `run.log`
  unchanged; all three commands; full prompts and replies; API keys masked; images
  noted by type and size; written as the run progresses; `--no-trace` to disable.

### User scenarios & testing

1. **Trace a bad run (P1).** An operator finds a model missing from a result. They
   open the run's trace file and see each model call in order: what was asked,
   which model answered or why it failed, which fallback took over, what it cost.
   *Independent test*: force one model to fail in a mocked run and find the
   failure, the fallback and both requests in the file.
2. **Keep secrets out (P1).** An operator shares a trace file. No API key appears
   in it. *Independent test*: run with known dummy keys, including one sent inside
   a web address and one quoted by an error, and search the file for them.
3. **Run that never finishes (P2).** A run is stopped or crashes. The file still
   holds everything up to that point, including requests still waiting for a reply.
   *Independent test*: interrupt a mocked run during a model call.
4. **Switch it off (P3).** With `--no-trace`, no trace file is created.

### Requirements

**Which commands, and where the file goes**

- **FR-009**: `pipeline.py`, `gata` and `newsletter_merge.py` each write exactly
  one trace file per command, by default.
- **FR-010**: All three accept `--no-trace`. With it, no trace file is created
  anywhere and everything else behaves the same.
- **FR-011**: The file is named `trace_YYYYMMDD_HHMMSS.log` from the local time the
  command started. An existing file is never overwritten (a number is added to the
  name if needed), and no trace file is ever deleted automatically.
- **FR-012**: The file ends up in the command's output folder:

  | Command | Folder |
  |---|---|
  | `pipeline.py` | the run folder |
  | `gata` producing one run (one audience, or research-only) | the run folder |
  | `gata` with two or more audiences to run, even if some fail | the topic folder |
  | `newsletter_merge.py` | the edition folder |
  | any command that ends before its folder is determined | `~/.gata/logs/` |

  Records made before the folder is determined are in the same file, and no copy
  is left in `~/.gata/logs/` once the file is in the output folder.
- **FR-013**: The file is written as the command runs. Each record is on disk
  before the command moves on, so a stopped or crashed command leaves everything
  up to that point.

**What it contains**

- **FR-014**: It opens with the program version, the command and its options, the
  working directory, the start time and which configuration files were used (or
  that built-in defaults were). It closes with how the command ended (success,
  failure or interrupted), its duration, its total cost where known and its output
  folder. An unexpected error is recorded with its full traceback. A command that
  is killed outright cannot write the closing part.
- **FR-015**: Each record carries a timestamp, a level and the part of the program
  it came from. All of this program's own messages at DEBUG and above are recorded,
  with or without `--verbose`, as are the progress and result messages it prints.
- **FR-016**: Every model call is recorded, including retries, failed attempts,
  fallbacks and calls abandoned on timeout. The request is recorded when sent:
  provider, model, calling step, full instructions and messages, and settings such
  as output limit, timeout and tools. The outcome is recorded when it arrives:
  full reply text, returned source links, stop reason, tokens, cost where known
  and duration, or the error. Replies are never shortened.
- **FR-017**: Request and outcome share an identifier, and records from calls
  running in parallel never mix inside one another.
- **FR-018**: Images and other binary data, sent or received, appear as type and
  size only.
- **FR-019**: Every web request made by the program or its libraries appears as one
  line with its method, address and outcome. Request headers are not recorded.
- **FR-020**: From third-party libraries, only those request lines, warnings and
  errors are recorded.

**Safety**

- **FR-021**: The value of each API key the program can read
  (`ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `XAI_API_KEY`,
  `NEWSAPI_ORG_KEY`) is replaced by a placeholder naming the key, wherever it would
  appear: the command line, web addresses (including encoded), error messages,
  tracebacks or model text. This holds from the first record, including for keys
  loaded from a `.env` file.
- **FR-022**: If the trace file cannot be written or moved, the command continues
  and shows one warning. A file that cannot be moved stays where it is.

**What must not change, and the `run.log` fix**

- **FR-023**: Apart from `--help` listing the new option and the warning in
  FR-022, terminal output, `run.log` content and every other output file are the
  same with or without the trace. FR-007 still applies to `run.log`.
- **FR-024**: A run removes any earlier `run.log` from its run folder when it
  starts using that folder, so a `run.log` present afterwards belongs to that run.

### Key entities

- **Trace file**: the full record of one command.
- **Model call record**: a request and its outcome, linked by an identifier.

### Edge cases

- Two commands started in the same second write two separate files.
- A command rejected while its options are being read (a mistyped option, or
  `--help`) writes no trace. Any later rejection, such as a missing key or
  conflicting options, does.
- A call abandoned on timeout may never report an outcome if the command ends
  first; its request is still there.
- Text in any language is stored readably.

### Success criteria

- **SC-010**: Each of the three commands leaves exactly one new trace file in the
  folder given by FR-012; with `--no-trace` it leaves none.
- **SC-011**: Every model call listed in a run's `telemetry.json` has a matching
  request and outcome in the trace; calls not listed there (such as audience
  inference) appear too.
- **SC-012**: Searching every trace file from the tests and the live checks for
  each key value finds nothing.
- **SC-013**: A run stopped by an error or interrupt leaves a trace holding the
  last request sent and how the run ended.
- **SC-014**: Terminal output and other output files match with and without the
  trace.
- **SC-015**: Two runs into one folder leave two trace files, and if the second has
  no warnings, no `run.log`.
- **SC-016**: No trace file contains image data.
- **SC-017**: All tests pass without writing outside temporary folders, and lint
  passes.

### Out of scope

- Running `agents/trend_scout.py` on its own (its work inside `pipeline.py` is
  traced).
- Size limits, automatic clean-up, or a tool to read trace files.
- Other files left over from an earlier run in a reused folder.
- Any change to terminal output or to the format of `run.log`.

### Cost of paid live calls

| Check | Estimate |
|---|---|
| One `pipeline.py` community-mode run with `--linkedin-post --image-prompt-only` | $0.50 |
| One `gata` run for two audiences, creating real images, in a temporary folder | $0.50 |
| One newsletter merge on a temporary copy of an edition | $0.20 |

About **$1.20**, capped at **$2.00**. Only the first has comparable past runs
($0.18–0.92 for an article run); the other two are not based on measurements.

### Governance changes (approved with this spec)

**1. Constitution, version 1.6 → 1.7.** Without this, recording full requests
breaks §2. In §2, this bullet:

```text
- The image prompt text is NEVER written to disk; only the final PNG is persisted —
  with one exception: in `--image-prompt-only` mode no PNG is made, and the full image
  request is written to `image_prompt.txt` in the run's bundle at the operator's
  explicit request. No other mode writes the image prompt.
```

is replaced by:

```text
- The only picture persisted is the final PNG. Text about the image is written to
  disk only as follows: (a) the trace log (Spec 050) records the full image request
  with every other model call, unless `--no-trace` is given; (b) the run's bundle
  records (`prompt_card.txt`, `bc_log.txt` and the optional HTML pages) may hold the
  image concept the request is built from; (c) in `--image-prompt-only` mode no PNG
  is made, and the full image request is written to `image_prompt.txt` in the run's
  bundle at the operator's explicit request. No other file holds the image request.
```

Item (b) describes files the program already writes, which the current wording
does not allow for.

Amendment log entry (dated on approval):

```text
- v1.7 (YYYY-MM-DD) — Spec 050 amendment A: §2 allows the trace log to record the
  full image request, and states which bundle records already hold the image
  concept. Approved by the project lead, YYYY-MM-DD.
```

The amendment record table gains the matching 1.7 row (principle §2), and the
header version becomes 1.7.

**2. `CLAUDE.md`, row 050 of "Completed Stages"** gains this ending, in the
implementation PR:

```text
; amendment A (1.35.0): one full trace log per command, on by default (`--no-trace` to disable), API keys masked; stale `run.log` removed on re-run
```

**3. `TODO.md`**: no change.

### Assumptions and risks

- Trace files contain full prompts, research and articles. In this repository
  `output/` is ignored by git, but `gata` writes into the current folder, so a trace
  could be committed from another project.
- Only the exact values of the listed keys are masked; any other sensitive text
  typed into a topic or option is recorded as typed.
- File sizes have not been measured, and nothing limits their growth.
- The existing earlier choice to buffer `run.log` in memory is unchanged.
