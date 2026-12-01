# Tasks: Automatic model selection (Spec 059)

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/files.md](contracts/files.md)

TDD (constitution §9): each test task is written and seen to fail before the task that
makes it pass. Every test has a one-sentence comment (RULE 3).

## Phase 1: Foundation — model facts and prices

- [X] T000 Live call to `claude-haiku-5-5` with and without effort `low`, before any file makes it a default (FR-028)
- [X] T001 Tests in `tests/test_model_catalog.py`: load and dump `models.yaml` (stable order, absent fields omitted); price in force by date (`later.from`); long prices only above the threshold; thinking price; lookup by alias; unknown model costs 0.0; invalid file raises `ValueError`; merge keeps a recorded tier and an unpublished price, overwrites fetched facts, marks missing models discontinued and unmarks returned ones (FR-019–FR-021, FR-025)
- [X] T002 Create `core/model_catalog.py` (`Price`, `ModelRecord`, `Catalog`, `load`, `dump`, `merge`, `cost`, `active`/`activate`/`reset`, shipped path)
- [X] T003 [P] Tests in `tests/test_claude_provider.py`, `tests/test_gemini_provider.py`, `tests/test_grok_provider.py`: costs come from the catalog; effort follows the record (FR-027); Gemini thoughts and Grok reasoning counted once as output, not added twice when already in the output count (FR-026)
- [X] T004 Replace the price tables in `llm/claude.py`, `llm/gemini.py`, `llm/grok.py` with catalog lookups and a `token_counts()` in each

## Phase 2: Foundation — sources

- [X] T005 Tests in `tests/test_provider_sources.py` with trimmed real page samples under `tests/data/`: list parsing and paging for the three providers; kind, tier and stability rules (FR-009); Claude price table including long prices; every Google price shape; both retirement pages including redirects; odd names ignored; empty or unreadable list is a failed check (FR-002, FR-003)
- [X] T006 Tests in `tests/test_provider_sources.py` for fetching: keys only in headers to their own host, no redirect followed with a key, missing key skips the check, Claude direct lookup of unlisted names, 10 s per request and 20 s overall with hanging sources, nothing raised to the caller (FR-006, FR-007, SC-003)
- [X] T007 Create `core/provider_sources.py` (parsers, fetch, `collect()`)

## Phase 3: User Story 1 — a run survives a discontinued model (P1)

**Independent test**: a temporary copy with a renamed model runs with one replacement.

- [X] T008 [US1] Tests in `tests/test_model_selection.py`: what counts as discontinued (FR-003, FR-004); candidate rules (FR-008, FR-009: tier from record else name, operator tier, Google named replacement); ranking (FR-010); Grok panelist never an aggregator model, aggregator first (FR-011); timeout kept (FR-012); one warning per announced shutdown (FR-005); no candidate: skipped, emptied list handling, needed role stops the command; no duplicate in a list; every shipped active model renamed in turn is replaced (SC-001)
- [X] T009 [P] [US1] Tests in `tests/test_roles.py` and `tests/test_providers_config.py`: new sections read, wrong provider rejected naming the section (FR-014), missing sections filled from the shipped file, file lookup order, provider building and effort for panelists
- [X] T010 [US1] Extend `core/types.py` and `core/config_loader.py`; create `core/roles.py` and `core/providers.yaml` (FR-013 preferred models, Haiku 5.5)
- [X] T011 [US1] Create `core/model_selection.py` (`prepare()`, rules, screen and debug lines; FR-001, FR-023, FR-024)
- [X] T012 [US1] Tests: agents take models from roles (`tests/test_agent_cultural_strategist.py`, `tests/test_trend_scout.py`, `tests/test_image_generation.py`, `tests/test_newsletter_merge.py`, `tests/test_agent_linkedin_post.py`, `tests/test_agent_image_evaluator.py`, `tests/test_bundle_writer.py`, `tests/test_agent_satirist.py`); newsletter chain follows written order and skips unpriced models; research and evaluator costs include thinking and long prices; no string value in the code of `agents/`, `core/`, `llm/`, `pipeline.py`, `newsletter_merge.py` is a model name; comments and docstrings are not read (SC-007)
- [X] T013 [US1] Change `core/runner.py`, `core/newsletter_merge.py`, `core/bundle_writer.py`, `core/image_generation.py`, `agents/agent_cultural_strategist.py`, `agents/trend_scout.py`, `agents/agent_linkedin_post.py`, `agents/agent_image_evaluator.py` to use roles and catalog costs
- [X] T014 [US1] Tests in `tests/test_trace.py`: usage line prices from the catalog and shows thinking tokens
- [X] T015 [US1] Update `core/trace.py`
- [X] T016 [US1] Tests in `tests/test_pipeline.py`, `tests/test_cli.py`, `tests/test_newsletter_merge.py`: one check per command before any model call, with the right needed roles; `gata` passes the file's models; missing `--providers` file errors; selection errors exit 1; selection warnings reach every `run.log`; `conftest.py` switches the check and network off
- [X] T017 [US1] Call the check from `pipeline.py`, `core/cli.py`, `newsletter_merge.py`; add notices to `run.log` in `core/runner.py`

## Phase 4: User Story 2 — change a default by moving a `#` (P1)

**Independent test**: a two-line edit changes the model called; a second run changes nothing.

- [X] T018 [US2] Tests in `tests/test_providers_file.py`: layout of the contract; price on every active line; alternatives per tier and provider under the first active line, without active or barred models (FR-015); header, order, timeouts, replaced notes and discontinued lines kept; rewrite only on change, hand comments alone ignored; moving a `#` stays valid and is kept; second run byte-identical; atomic write, symlink and permissions kept; unwritable file warns; invalid file never rewritten (FR-016, FR-017, SC-002, SC-005)
- [X] T019 [US2] Create `core/providers_file.py` and wire it into `core/model_selection.py`

## Phase 5: User Story 3 — prices that can be trusted (P2)

**Independent test**: entries match the price pages; reports match trace tokens.

- [X] T020 [US3] Tests in `tests/test_model_selection.py`: `models.yaml` created beside the file in use from the shipped copy, refreshed, rewritten only on change, invalid file left alone with a warning; unreadable price or retirement page keeps recorded facts and warns; a configured model whose price a page no longer gives keeps it and warns; configured model without any price warns once; `models.yaml` replaced in one step; Grok overlap warning
- [X] T021 [US3] Complete `core/model_selection.py`; generate `core/models.yaml` from the real sources (free calls); package data in `pyproject.toml`; root `models.yaml` in `.gitignore`
- [X] T022 [US3] Tests in `tests/test_default_models.py`: shipped preferred models match FR-013, each is priced, tiered where needed and not discontinued in the shipped `models.yaml`; root `providers.yaml` loads

## Phase 6: User Story 4 — start without a configuration file (P2)

**Independent test**: empty `HOME` and folder: both files created and named.

- [X] T023 [US4] Tests in `tests/test_model_selection.py`: no file anywhere creates `~/.gata/providers.yaml` and `models.yaml` after selection with the shipped header; failure to write still runs; explicit missing path errors (FR-018)
- [X] T024 [US4] Complete creation in `core/model_selection.py`

## Phase 7: Live checks, documents, release

- [X] T025 Update the root `providers.yaml`: new header text, then the program's own writer
- [X] T026 Live runs of [quickstart.md](quickstart.md) on temporary copies, total at most $2.00; check SC-003, SC-005, SC-006; record results in `quickstart.md`
- [X] T027 [P] Constitution v1.8 §1, log and record (approved wording, dated 2026-12-01); update `tests/test_constitution_models.py` (a file §1 names may sit at the root or in `core/`, because the root `models.yaml` is a working file)
- [X] T028 [P] `CLAUDE.md` row; `TODO.md` removal and replaced bullet (approved wording)
- [X] T029 [P] `README.md`, `docs/architecture.md`, `CHANGELOG.md`; version 1.36.0 in `pyproject.toml` and `core/__version__.py`
- [X] T030 Full tests, `ruff check .`, `ruff format`, build the wheel and confirm both data files are inside; three self-review passes
- [X] T031 Push the branch and open the PR (do not merge)

## Dependencies

T001–T007 first. US1 (T008–T017) needs them. US2 (T018–T019) needs T011. US3 and US4
extend the same module and follow US2. Phase 7 is last.

## Parallel opportunities

Little: most tasks share `core/model_selection.py` or its facts. Marked [P] tasks touch
separate files. One person works through them in order.

## Implementation strategy

US1 alone fixes the failure that started the work; US2 completes the P1 behaviour; US3
and US4 add trust and first-run comfort. All ship in one PR.

## Analyze findings (2026-12-01), all fixed here

| ID | Severity | Finding | Fix |
|----|----------|---------|-----|
| F1 | HIGH | The Haiku 5.5 test call came after the task that makes it a default (FR-028) | T000 added first |
| F2 | MEDIUM | The existing test needing every file §1 names at the root would fail on a fresh checkout | T027 |
| F3 | MEDIUM | data-model recorded an `other` kind, more than FR-020 asks | data-model.md corrected |
| F4 | LOW | A price dropped by a page, and one-step writing of `models.yaml`, had no stated test | T020 |
| F5 | LOW | The SC-007 check did not say whether comments count | T012 |

## Added at PR review (2026-12-01), tests first

- [X] T032 Cost footnote names `models.yaml` (FR-029): `tests/test_bundle_writer.py`, `core/bundle_writer.py`
- [X] T033 Picture tokens priced apart (FR-030): `tests/test_gemini_provider.py`, `tests/test_image_generation.py`, `tests/test_trace.py`, `llm/gemini.py`, `core/trace.py`
- [X] T034 Stand-alone Trend Scout runs the check (FR-031): `tests/test_trend_scout.py`, `agents/trend_scout.py`
- [X] T035 One live image and one live Trend Scout run; documents and PR updated
