> ## AI Agent Context
> - Full documentation index: https://aistudio.google.com/llms.txt
> - Gemini Docs MCP server (consistent live info): https://gemini-api-docs-mcp.dev
> - Coding agent skills & setup guide: https://aistudio.google.com/docs/coding-agents.md

# Gemini deprecations

This page lists the known deprecation schedules for [stable
(GA)](/docs/models#stable) and [preview](/docs/models#preview) models and for
managed agents in the Gemini API. A "**deprecation**" is the announcement that
we no longer provide support for a model, and that it will be "**shut down**" in
the near future. Once a model is "**shutdown**", it is completely turned off, and
the endpoint is no longer available.

Deprecation announcements are made on the [Release notes](/docs/changelog) page,
and the announced earliest shutdown dates are tracked on this page. To pick an upgrade target for your workload, see [Choosing a model](/docs/choosing-a-model#upgrade-paths).
Already-shutdown models and agents are listed under the **Deprecated models**
and **Deprecated agents** sections.

{% callout type="note" %}
  Note: The **shutdown dates listed in the table indicate the *earliest possible
  dates* on which a model might be retired**. We will communicate the exact
  shutdown date to users with advance notice to ensure a smooth transition to a
  replacement model.

{% /callout %}

## Gemini 4 models  {% id="gemini-4-models" %}

{% table %}
  * Model
  * Release date
  * Shutdown date
  * Recommended replacement

  ---

  * `gemini-4-neon`
  * November 18, 2026
  * No shutdown date announced
  * 

  ---

  * `gemini-4-hydrogen`
  * November 12, 2026
  * No shutdown date announced
  * 

  ---

  * `gemini-4-carbon`
  * November 10, 2026
  * No shutdown date announced
  * 

  ---

  * `gemini-4-argon`
  * October 13, 2026
  * No shutdown date announced
  * 
{% /table %}

## Gemini 3 models  {% id="gemini-3-models" %}

{% table %}
  * Model
  * Release date
  * Shutdown date
  * Recommended replacement

  ---

  * `gemini-3.8-flash-tts`
  * September 22, 2026
  * No shutdown date announced
  * 

  ---

  * `gemini-3.8-flash-lite-tts`
  * September 22, 2026
  * No shutdown date announced
  * 

  ---

  * `gemini-3.8-live`
  * September 15, 2026
  * No shutdown date announced
  * 

  ---

  * `gemini-3.8-live-extended-thinking`
  * September 15, 2026
  * No shutdown date announced
  * 

  ---

  * `gemini-3.8-flash`
  * September 2, 2026
  * No shutdown date announced
  * 

  ---

  * `gemini-3.7-flash`
  * August 13, 2026
  * N/A
  * `gemini-3.8-flash` (`gemini-3.7-flash` is no longer available in Google AI Studio; the endpoint is not shutting down and automatically routes API requests to `gemini-3.8-flash`)

  ---

  * `gemini-3.6-flash`
  * July 21, 2026
  * No shutdown date announced
  * 

  ---

  * `gemini-3.5-flash-lite`
  * July 21, 2026
  * No shutdown date announced
  * 

  ---

  * `gemini-3.5-flash`
  * May 19, 2026
  * N/A
  * `gemini-3.6-flash` (`gemini-3.5-flash` is no longer available in Google AI Studio; the endpoint is not shutting down and automatically routes API requests to `gemini-3.6-flash`)

  ---

  * `gemini-3.1-flash-lite`
  * May 7, 2026
  * May 7, 2027
  * `gemini-3.5-flash-lite`
{% /table %}

### Preview models  {% id="gemini-3-preview-models" %}

{% table %}
  * Model
  * Release date
  * Shutdown date
  * Recommended replacement

  ---

  * `gemini-3.1-flash-tts-preview`
  * February 26, 2026
  * December 18, 2026
  * `gemini-3.8-flash-tts` or `gemini-3.8-flash-lite-tts`

  ---

  * `gemini-3.1-pro-preview`
  * February 19, 2026
  * No shutdown date announced
  * 

  ---

  * `gemini-3-flash-preview`
  * December 17, 2025
  * No shutdown date announced
  * `gemini-3.6-flash`
{% /table %}

### Deprecated models  {% id="gemini-3-deprecated-models" %}

{% table %}
  * Model
  * Release date
  * Shutdown date
  * Recommended replacement

  ---

  * `gemini-3-pro-preview`
  * November 18, 2025
  * March 9, 2026
  * `gemini-3.1-pro-preview`

  ---

  * `gemini-3.1-flash-lite-preview`
  * March 3, 2026
  * May 25, 2026
  * `gemini-3.1-flash-lite`
{% /table %}

## Gemini 2.5 Pro models  {% id="gemini-2.5-pro-models" %}

{% callout type="caution" %}
  `gemini-2.5-pro` is deprecated and is no longer available to select in Google AI
  Studio. Access through the API is limited to existing users who have actively
  used it in the past. Effective December 1, 2026, all API requests to
  `gemini-2.5-pro` will automatically route to
  [`gemini-3.8-flash`](/docs/models/gemini-3.8-flash) and be billed at
  [Gemini 3.8 Flash rates](/docs/pricing#gemini-3.8-flash). Review the breaking
  API changes in the
  [Gemini 3.8 Flash migration guide](/docs/whats-new-gemini-3.8#migrate-to-gemini-3-8-flash)
  before December 1, 2026.

{% /callout %}

{% table %}
  * Model
  * Release date
  * Shutdown date
  * Recommended replacement

  ---

  * `gemini-2.5-pro`
  * June 17, 2025
  * December 1, 2026
  * `gemini-3.8-flash` (`gemini-2.5-pro` is no longer available in Google AI Studio; effective December 1, 2026, API requests to `gemini-2.5-pro` will automatically route to `gemini-3.8-flash`)
{% /table %}

### Deprecated models  {% id="gemini-2.5-pro-deprecated-models" %}

{% table %}
  * Model
  * Release date
  * Shutdown date
  * Recommended replacement

  ---

  * `gemini-2.5-computer-use-preview-10-2025`
  * October 7, 2025
  * July 28, 2026
  * `gemini-3.8-flash`

  ---

  * `gemini-2.5-pro-preview-03-25`
  * March 3, 2025
  * December 2, 2025
  * `gemini-3.8-flash`

  ---

  * `gemini-2.5-pro-preview-05-06`
  * May 6, 2025
  * December 2, 2025
  * `gemini-3.8-flash`

  ---

  * `gemini-2.5-pro-preview-06-05`
  * June 5, 2025
  * December 2, 2025
  * `gemini-3.8-flash`
{% /table %}

## Nano Banana models  {% id="nano-banana-models" %}

{% table %}
  * Model
  * Release date
  * Shutdown date
  * Recommended replacement

  ---

  * `gemini-nano-banana-2.1`
  * October 6, 2026
  * No shutdown date announced
  * 

  ---

  * `gemini-3.1-flash-lite-image`
  * June 30, 2026
  * No shutdown date announced
  * 

  ---

  * `gemini-3.1-flash-image`
  * May 28, 2026
  * No shutdown date announced
  * `gemini-nano-banana-2.1`

  ---

  * `gemini-3-pro-image`
  * May 28, 2026
  * No shutdown date announced
  * 

  ---

  * `gemini-2.5-flash-image`
  * October 2, 2025
  * March 15, 2027
  * `gemini-3.1-flash-lite-image`
{% /table %}

### Deprecated models  {% id="nano-banana-deprecated-models" %}

{% table %}
  * Model
  * Release date
  * Shutdown date
  * Recommended replacement

  ---

  * `gemini-3.1-flash-image-preview`
  * February 26, 2026
  * June 25, 2026
  * `gemini-nano-banana-2.1`

  ---

  * `gemini-3-pro-image-preview`
  * November 20, 2025
  * June 25, 2026
  * `gemini-3-pro-image`

  ---

  * `gemini-2.5-flash-image-preview`
  * May 7, 2025
  * January 15, 2026
  * `gemini-nano-banana-2.1`

  ---

  * `gemini-2.0-flash-preview-image-generation`
  * May 7, 2025
  * November 14, 2025
  * `gemini-nano-banana-2.1`
{% /table %}

## Gemini Omni Flash models  {% id="gemini-omni-flash-models" %}

{% table %}
  * Model
  * Release date
  * Shutdown date
  * Recommended replacement

  ---

  * `gemini-omni-1.2-flash`
  * November 5, 2026
  * No shutdown date announced
  * 

  ---

  * `gemini-omni-1.1-flash`
  * August 27, 2026
  * December 3, 2026
  * `gemini-omni-1.2-flash` (Effective December 3, 2026, the endpoint is
    automatically routing API requests to
    `gemini-omni-1.2-flash`)
{% /table %}

### Deprecated models  {% id="gemini-omni-flash-deprecated-models" %}

{% table %}
  * Model
  * Release date
  * Shutdown date
  * Recommended replacement

  ---

  * `gemini-omni-flash-preview`
  * June 30, 2026
  * October 22, 2026
  * `gemini-omni-1.2-flash`
{% /table %}

## Genie models  {% id="genie-models" %}

{% table %}
  * Model
  * Release date
  * Shutdown date
  * Recommended replacement

  ---

  * [`genie-4`](/docs/models/genie-4)
  * November 19, 2026
  * No shutdown date announced
  * 
{% /table %}

