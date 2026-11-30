# Tasks: Quieter Default Terminal Output + Persistent Logging

**Input**: Design documents from `specs/050-quieter-terminal-output-and-logging/`
**Branch**: `050-quieter-terminal-output-and-logging`
**Prerequisites**: plan.md ✅, spec.md ✅

**Tests**: Constitution §9 mandates tests before implementation — no exceptions.

---

## Phase 1: Setup

- [x] T001 Confirm active git branch is `050-quieter-terminal-output-and-logging`

---

## Phase 2: bundle_writer additions (FR-001, FR-004)

### Tests — Write FIRST, Confirm FAILING

- [ ] T002 [P] In `tests/test_bundle_writer.py`: add
  `test_format_total_line_returns_only_total` — given a multi-agent
  telemetry, `format_total_line()` returns exactly one line matching
  `TOTAL: {duration}s — ${cost}`, no per-agent/per-model content
- [ ] T003 [P] In `tests/test_bundle_writer.py`: add
  `test_write_bundle_creates_run_log_when_lines_given` and
  `test_write_bundle_skips_run_log_when_lines_empty_or_none` for
  `write_bundle(log_lines=...)`

> **STOP**: Confirm T002–T003 FAIL before T004.

### Implementation

- [ ] T004 In `core/bundle_writer.py`: add `format_total_line(telemetry) ->
  str`; add `log_lines: list[str] | None = None` param to `write_bundle()`,
  writing `run.log` (one line per entry) when non-empty

> **STOP**: `python -m pytest tests/test_bundle_writer.py -v` — confirm all pass.

**Checkpoint**: `python -m pytest tests/test_bundle_writer.py -v`

---

## Phase 3: run_pipeline() verbose + log capture (FR-002, FR-003, FR-007, FR-008)

### Tests — Write FIRST, Confirm FAILING

- [ ] T005 [P] In `tests/test_pipeline.py`: add
  `test_run_pipeline_verbose_false_prints_total_line_only`,
  `test_run_pipeline_verbose_true_prints_full_summary` (mock
  `bundle_writer.format_summary`/`format_total_line` and assert which is
  printed)
- [ ] T006 [P] In `tests/test_pipeline.py`: add
  `test_run_pipeline_captures_warning_and_passes_to_write_bundle` (a
  mocked agent call that logs a WARNING must result in
  `write_bundle(log_lines=[...])` containing that message) and
  `test_run_pipeline_no_warnings_passes_empty_log_lines`
  and `test_run_pipeline_run_log_excludes_info_level` (an INFO-level log
  during the run must NOT appear in `log_lines`)

> **STOP**: Confirm T005–T006 FAIL before T007.

### Implementation

- [ ] T007 In `core/runner.py`: add a small `logging.Handler` subclass that
  appends formatted records to a list; add `verbose: bool = False` param to
  `run_pipeline()`; install the handler (level `WARNING`) on the root
  logger at the start of the `try` block, remove it in `finally`; pass
  captured lines to `bundle_writer.write_bundle(log_lines=...)`; final
  `print()` uses `format_summary(telemetry)` when `verbose` else
  `format_total_line(telemetry)`

> **STOP**: `python -m pytest tests/test_pipeline.py -v` — confirm all pass.

**Checkpoint**: `python -m pytest tests/test_pipeline.py -v`

---

## Phase 4: CLI flags + level unification (FR-005, FR-006)

### Tests — Write FIRST, Confirm FAILING

- [ ] T008 [P] In `tests/test_pipeline.py`: add
  `test_pipeline_verbose_flag_sets_info_level` and
  `test_pipeline_default_sets_warning_level` (assert the effective
  `logging.basicConfig` level chosen); add
  `test_pipeline_verbose_passed_to_run_pipeline` (all 4 mode branches, or
  at least manual mode as representative)
- [ ] T009 [P] In `tests/test_cli.py`: add the same trio of tests for
  `gata` — verbose flag sets INFO, default sets WARNING,
  `verbose=args.verbose` reaches `run_pipeline` in both the research-only
  branch and the per-audience loop; add
  `test_per_audience_run_log_isolation` (two audiences' mocked
  `run_pipeline` calls must each receive their own distinct `log_lines`,
  not a shared/accumulated list) — likely satisfied automatically by T007's
  per-call handler scoping, but assert it explicitly here

> **STOP**: Confirm T008–T009 FAIL before T010.

### Implementation

- [ ] T010 [US] In `pipeline.py`: add `--verbose`/`-v` flag; `logging.
  basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
  ...)`; pass `verbose=args.verbose` to every `run_pipeline()` call (all 4
  mode branches)
- [ ] T011 [US] In `core/cli.py`: add `--verbose`/`-v` flag; same level
  logic; pass `verbose=args.verbose` to both the research-only branch's
  and the per-audience loop's `run_pipeline()` calls

> **STOP**: `python -m pytest tests/test_pipeline.py tests/test_cli.py -v` — confirm all pass.

**Checkpoint**: `python -m pytest tests/test_pipeline.py tests/test_cli.py -v`

---

## Phase 5: Polish & Cross-Cutting Concerns (RULE 6, 15, 17)

- [ ] T012 Run `python -m pytest tests/ -v` — confirm zero failures
- [ ] T013 [P] Run `ruff check . --fix` and `ruff format .`; confirm
  `ruff check .` exits 0
- [ ] T014 [P] Update `README.md`: document `--verbose`/`-v` on both entry
  points, and the new `run.log` bundle file
- [ ] T015 [P] Update `docs/architecture.md`: note the quiet-default
  terminal behaviour and the new per-run `run.log` capture point
- [ ] T016 [P] Add a new `CHANGELOG.md` entry
- [ ] T017 [P] Bump version in `pyproject.toml`/`core/__version__.py`
  (1.28.1 → 1.29.0)
- [ ] T018 Update `CLAUDE.md`'s Completed Stages table: add a row for `050`
- [ ] T019 Remove the Spec 050 item from `TODO.md` as part of this same PR
  (RULE 19)

---

## Phase 6: Real End-to-End Verification (operator request, no image generation)

- [ ] T020 Run 1: `gata "<real topic>" --research-only` (default, quiet) —
  confirm terminal shows progress markers + single `TOTAL:` line (no
  per-agent/per-model breakdown), and inspect the bundle for `run.log`
  (present iff a WARNING was logged) alongside the unaffected
  `summary.txt`/`telemetry.json`
- [ ] T021 Run 2: same command with `--verbose` — confirm terminal shows
  the full per-agent/per-model breakdown and `INFO`-level log lines,
  matching today's pre-this-spec behaviour

---

## Summary

| Phase | Tasks | Notes |
|-------|-------|-------|
| 1 Setup | T001 | Branch hygiene |
| 2 bundle_writer | T002–T004 | `format_total_line` + `run.log` writing |
| 3 run_pipeline | T005–T007 | `verbose` param + log capture handler |
| 4 CLI flags | T008–T011 | `--verbose` on both entry points |
| 5 Polish | T012–T019 | Full suite + ruff + docs + CHANGELOG + version + CLAUDE.md + TODO.md |
| 6 Verify | T020–T021 | 2 real runs (quiet vs. verbose), no image generation |
| **Total** | **21 tasks** | |

---

## Amendment A (2026-11-30) — full trace log

**Branch**: `050-trace-log` | **Prerequisites**: plan.md and spec.md, Amendment A.
Tests are written first and seen to fail (constitution §9); every test has a
one-line comment (RULE 3).

### Phase 7: Setup

- [x] T022 Confirm branch `050-trace-log` and a passing baseline (`pytest tests`)
- [x] T023 Add `tests/conftest.py`: tracing disallowed by default for every test;
  a `traced` fixture allows it with the fallback folder under `tmp_path` (SC-017).
  It needs `core/trace.py`, so the suite fails until T032

### Phase 8: Tests (write first, confirm failing)

- [x] T024 [US1] In `tests/test_trace.py`: DEBUG messages from project loggers are
  recorded with time, level and source while terminal handlers receive exactly what
  they did before; third-party below WARNING excluded, warnings included
  (FR-015, FR-020, FR-023)
- [x] T025 [US1] In `tests/test_trace.py`: each wrapped SDK method records request
  before the call and outcome after with a shared id, step, tokens and cost; errors,
  fallback and a call that never returns; parallel calls do not interleave; binary
  and encrypted data become type and size; header fields are dropped; non-English
  text stays readable; a model with no listed price shows cost "unknown"; wrappers
  target the classes real clients use and are removed afterwards
  (FR-016–FR-019, SC-016)
- [x] T026 [US1] In `tests/test_trace.py`: every web request, redirect hop and
  failure gives one line, without headers; printed lines are recorded once
  (FR-015, FR-019)
- [x] T027 [US2] In `tests/test_trace.py`: all five key values masked in the header,
  messages, addresses (encoded too), errors, tracebacks and model text, including
  keys set after the session starts (FR-021, SC-012)
- [x] T028 [US3] In `tests/test_trace.py`: records are on disk immediately; interrupt,
  error and non-zero exit give the right closing lines and traceback; the error is
  re-raised (FR-013, FR-014, SC-013)
- [x] T029 [US1] In `tests/test_trace.py`: file name, no overwrite, move to the output
  folder with nothing left behind, first folder wins for run folders, unwritable file
  or failed move warns once and the run continues (FR-011, FR-012, FR-022)
- [x] T030 [US4] In `tests/test_trace.py`: the three entry points — folder for each
  row of FR-012, early rejection traced to the fallback folder, `--help` untraced,
  `--no-trace` creates nothing, terminal output identical with and without
  (FR-009, FR-010, FR-012, FR-023, SC-010, SC-014)
- [x] T031 [US1] In `tests/test_trace.py`: panel, parallel and dual-loop calls carry
  their step name; `run_pipeline()` removes an earlier `run.log` and writes a new
  one only on warnings; configuration files read are recorded (FR-014, FR-016,
  FR-024, SC-015)

### Phase 9: Implementation

- [x] T032 [US1] Create `core/trace.py`: session, file, masking, logger, stream, SDK
  and web wrappers, step names, folder handling, failure handling
- [x] T033 [P] [US1] Add `@trace.in_step` to `run()` in `llm/fair_parallel_panel.py`,
  `llm/parallel_panel.py`, `llm/dual_loop.py`
- [x] T034 [US3] In `core/runner.py`: `use_run_folder()`, remove stale `run.log`,
  log providers used; in `core/config_loader.py`: log each file read
- [x] T035 [US4] In `pipeline.py`, `core/cli.py`, `newsletter_merge.py`: add
  `--no-trace`, move the body after option parsing into a session; set the topic
  folder (2+ audiences) and the edition folder
- [x] T036 `pytest tests`, `ruff check .`, `ruff format` on changed files

### Phase 10: Documents and governance

- [x] T037 [P] `.specify/memory/constitution.md` to v1.7 with the approved wording
- [x] T038 [P] `README.md` and `docs/architecture.md`: trace log, `--no-trace`
- [x] T039 [P] `CHANGELOG.md` v1.35.0; version in `pyproject.toml`,
  `core/__version__.py`, `uv.lock`; approved row ending in `CLAUDE.md`

### Phase 11: Verification and PR

- [x] T040 Live checks from `quickstart.md` (cap $2.00); record results in
  `research.md`
- [x] T041 Self-review three times, commit, push, open the PR listing analyze
  findings, deviations, cost and what was not verified

### Dependencies

T023 → T024–T031 → T032 → T033–T035 → T036 → T037–T039 → T040 → T041.
T022–T029 deliver the record itself; T030, T035 make it available from the commands.
