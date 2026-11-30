# Research: Spec 050 Amendment A — full trace log

Checked on 2026-11-30 against the installed versions (anthropic 0.109.1,
openai 2.43.0, google-genai 2.8.0, httpx 0.28.1).

## 1. Seeing every model call

- **Decision**: wrap `Messages.create`, `Completions.create`, `Responses.create`
  and `Models.generate_content` on their classes for the length of a session.
- **Rationale**: the program calls models from about a dozen places, only some
  through `LLMProvider.generate()`. Offline check: real clients expose exactly
  these classes.
- **Rejected**: editing each call site (easy to miss one); recording raw web
  traffic (includes headers, binary bodies and retries, hard to read).

## 2. Seeing every web request

- **Decision**: wrap `httpx.Client.send`.
- **Rationale**: none of the three SDK client subclasses overrides it, and direct
  `httpx.get` calls pass through it. It also sees failures, which the library's own
  request log line does not.
- **Rejected**: the `httpx` logger (misses failed requests and would need its level
  changed).

## 3. Capturing DEBUG without changing the terminal

- **Decision**: wrap `Logger.isEnabledFor` and `Logger.handle`.
- **Rationale**: adding a root handler would turn `logging.basicConfig()` into a
  no-op and silence the last-resort handler used by early errors. Raising logger
  levels would print DEBUG records through the existing handler.

## 4. Where the calling step comes from

- **Decision**: a current step name set by the protocols' `run()`, plus the project
  frames of the calling thread.
- **Rationale**: panel calls run in worker threads whose frames do not name the
  agent; panels run one at a time, so one current step is enough.

## 5. Format

- **Decision**: plain text; one record per line, model calls as indented blocks
  with multi-line text kept as written.
- **Rejected**: JSON lines (prompts become unreadable); YAML (escapes text with
  trailing spaces).

## 6. Masking

- **Decision**: replace key values in the finished text of each record.
- **Rationale**: offline test with a dummy key showed the web library formats full
  addresses, and the news service key is sent in the address. Replacing in the
  final text covers every source.

## 7. Live checks (2026-11-30)

Costs are the traces' own list-price estimates. Total **$1.37** of the $2.00 cap.

| Run | Cost | Model calls | File | Result |
|---|---|---|---|---|
| Newsletter merge, temporary copy of two stories | $0.16 | 9 | 193 KB, edition folder | success |
| `pipeline.py --community uk-tech-engineers --linkedin-post --image-prompt-only` | $0.38 | 43 | 486 KB, run folder | success |
| `gata`, two audiences, real images, temporary folder | $0.83 | 42 | 396 KB, topic folder | success |

- Every call in `telemetry.json` had a traced reply (41 of 41 and 40 of 40).
- Zero occurrences of any key value. The news service key appeared in a web
  address and was masked.
- Nothing left in `~/.gata/logs/`; no value failed to be described.
- Three first attempts at the merge were rejected before any model call (a missing
  post, a single story, no image cost) and were traced as failures. The last needed
  an image cost added to the temporary telemetry copies.
- **Found and fixed**: Claude "thinking" signatures (encoded blobs, about 1,500
  characters) were written out in the pipeline run. A test reproduces it. The later
  `gata` run produced no such block, so the fix is covered by the test only.
- The `gata` estimate was $0.50: the image evaluator rejected all three attempts
  for both audiences.
