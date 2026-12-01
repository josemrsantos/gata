# Implementation Plan: Automatic model selection

**Branch**: `059-automatic-model-selection` | **Date**: 2026-12-01 | **Spec**: [spec.md](spec.md)
**Input**: Feature specification from `specs/059-automatic-model-selection/spec.md`

## Summary

Each command starts by reading the three providers' model lists and the Claude and
Google price and retirement pages, updating `models.yaml`, replacing discontinued
models by fixed rules and rewriting `providers.yaml`. The chosen models are held in
one place that every agent reads, and every cost is calculated from the recorded
prices, so no model name or price remains in program code.

## Technical Context

**Language/Version**: Python 3.10+
**Primary Dependencies**: `httpx`, `pyyaml` (both already required); no new ones
**Storage**: two YAML files beside each other
**Testing**: pytest with mocks; all network access replaced in tests
**Target Platform**: Linux/macOS CLI
**Project Type**: CLI pipeline
**Performance Goals**: check under 10 s normally, never over 20 s
**Constraints**: ruff `line-length=88`; keys sent only to their own provider; page
contents are data
**Scale/Scope**: 4 new modules, about 15 files changed

## Constitution Check

| # | Principle | Status | Note |
|---|-----------|--------|------|
| 1 | SDK and Model Rules | ✅ | Amended to v1.8 by this spec (wording approved with the spec); no new provider or SDK. Lists and pages are read with `httpx` |
| 2 | Image Output Rule | ✅ | Writing unchanged; only the model list's source changes |
| 3 | Output Contract | ✅ | Untouched |
| 4 | Character Rules | ✅ | Untouched |
| 5 | Visual Style Rules | ✅ | Untouched |
| 6 | Verdict Format and Iteration Rules | ✅ | Grok panelist kept distinct from the aggregator (FR-011) |
| 7 | Language Rule | ✅ | Untouched |
| 8 | Project Structure | ✅ | New modules and two data files in `core/`, listed below |
| 9 | Testing Rules | ✅ | TDD; no network |
| 10 | Secrets and Security | ✅ | Keys from the environment, in headers only, no redirects with keys; never written to files |
| 11 | Development Stages | ✅ | Own branch, PR |
| 12 | Code Quality | ✅ | ruff |
| 13 | Logging | ✅ | One-line warnings for the operator, DEBUG for reasons |

**Constitution Check result**: all gates pass.

## Project Structure

### Documentation (this feature)

```text
specs/059-automatic-model-selection/
├── spec.md, plan.md, research.md, data-model.md, quickstart.md, tasks.md
├── contracts/files.md
└── checklists/requirements.md
```

### Source Code Changes

```text
core/model_catalog.py    ADD     model records, models.yaml load/save, price lookup, cost
core/provider_sources.py ADD     fetch and parse lists, prices and retirement pages
core/model_selection.py  ADD     the command-start check, replacement rules, reporting
core/providers_file.py   ADD     write providers.yaml with prices and alternatives
core/roles.py            ADD     the command's chosen models; finding the file; building providers
core/providers.yaml      ADD     shipped preferred models
core/models.yaml         ADD     shipped model facts (generated from the real sources)
core/types.py            EXTEND  five new role lists on ProvidersConfig
core/config_loader.py    EXTEND  read the new sections, reject wrong providers
core/runner.py           MODIFY  chains removed; models from roles
core/newsletter_merge.py MODIFY  chain from the newsletter role, in written order
core/bundle_writer.py    MODIFY  explainer fallback from roles
core/image_generation.py MODIFY  image models from roles; thinking tokens
core/trace.py            MODIFY  prices from the catalog; thinking and reasoning shown
core/cli.py              MODIFY  check at start; reads providers.yaml
pipeline.py              MODIFY  check before topic discovery
newsletter_merge.py      MODIFY  check at start
llm/claude.py, gemini.py, grok.py  MODIFY  price tables removed; token counting
agents/agent_cultural_strategist.py, trend_scout.py, agent_linkedin_post.py,
agents/agent_image_evaluator.py    MODIFY  models from roles; shared cost function
providers.yaml           MODIFY  all roles, new layout, Haiku 5.5
pyproject.toml           MODIFY  package data; version 1.36.0
.gitignore               MODIFY  root models.yaml
tests/                   ADD/MODIFY
README.md, docs/architecture.md, CHANGELOG.md, CLAUDE.md, TODO.md,
.specify/memory/constitution.md    MODIFY
```

**Structure Decision**: four small modules by job (facts, fetching, rules, file
writing) so each can be tested with data alone. A single "selection" module was
rejected as too large; moving provider code into per-provider classes is the separate
refactor.

## Design notes

- **Order at command start**: load the file in use (shipped preferred models fill
  missing sections) → load `models.yaml` → fetch → update records → choose
  (aggregator first) → write files → activate → stop if a needed role is empty.
- **Needed roles**: panelists and aggregator for `pipeline.py` and `gata`; `topics`
  when a topic must be found or a community inferred; `audience` when the Cultural
  Strategist runs or `--infer-audiences`; `image` and `image_check` unless no image is
  made; `newsletter` for the merge, plus panelists, aggregator and `image` with an
  engagement image.
- **Run log**: the check's warnings are kept in `core/roles.py` and written at the top
  of every `run.log` of the command.
- **Tests**: `conftest.py` switches the check off for entry-point tests (no network,
  no file writes), as it does for the trace log.
