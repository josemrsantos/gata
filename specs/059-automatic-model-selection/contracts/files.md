# File and screen contracts (Spec 059)

## `providers.yaml`

```yaml
# <header comment, kept as found>

panelists:
  - # slot 1
    - {provider: claude, model: claude-sonnet-5-5}              # $2.00 in, $10.00 out per 1M tokens
    # - {provider: claude, model: claude-haiku-5-5}             # $0.10 in, $0.50 out
    - {provider: gemini, model: gemini-3.5-flash-lite}          # $0.30 in, $2.50 out per 1M tokens
  - # slot 2
    - {provider: grok, model: grok-4.20-0309-non-reasoning, timeout: 12.0}  # $1.25 in, $2.50 out per 1M tokens

aggregator:
  - {provider: grok, model: grok-4.3}                           # $1.25 in, $2.50 out per 1M tokens
```

Further sections: `newsletter`, `audience`, `topics`, `image`, `image_check`.

- Active line: `- {provider: P, model: M[, timeout: T]}  # <price> per 1M tokens`,
  or `# price unknown`.
- Replaced line: the comment ends `; replaced <old> on <YYYY-MM-DD>`.
- Alternative: `# - {...}  # <price>`, only under the first active line of a list.
- Discontinued, nothing to replace it:
  `# - {...}  # discontinued <YYYY-MM-DD>: no qualifying replacement`.
- Any YAML layout is accepted on reading; the layout above is what is written.

## `models.yaml`

```yaml
# <header comment>
claude:
  claude-haiku-5-5:
    kind: text
    tier: haiku
    stable: true
    price:
      input: 0.1
      output: 0.5
      long: {above: 100000, input: 0.5, output: 2.5}
    released: 2026-10-07
    effort: true
gemini: {}
grok: {}
```

Absent fields are omitted. Names are sorted.

## Screen lines (default output)

One line each, as warnings:

```text
model replaced in <role>: <old> ($a/$b) -> <new> ($c/$d) per 1M tokens — <old> is discontinued
no replacement for <old> in <role> — <what happens>
<model> is announced to shut down on <date>
model check skipped for <provider>: <reason>
<provider> prices could not be read: <reason> — keeping the recorded prices
wrote <path>
```

Further warnings: a configured model with no known price; a Grok model both in a
panelist list and the aggregator list; a file that cannot be written or read.

## Command errors

- `providers config not found: <path>` (`--providers`, unchanged).
- `no usable model for <role> — …` before any paid call; exit code 1.
