# Copy Button

A one-click clipboard button with visual check feedback, screen-reader live announcement, and Turbo cache cleanup.

```twig {"preview":true}
<div class="flex flex-wrap items-center gap-3">
    <code id="install-snippet" class="rounded-base border border-default bg-neutral-secondary-soft px-3 py-2 font-mono text-xs text-heading">php bin/console ux:install copy-button</code>
    <twig:CopyButton target="#install-snippet" />
    <twig:CopyButton value="uxor_live_token_example" :iconOnly="true" label="Copy API token" />
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=copy-button#recipes). To install `copy-button` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

```twig
{# Copy a literal value #}
<twig:CopyButton value="https://example.com/invite/abc123" label="Copy link" copiedLabel="Link copied" />

{# Copy from another element's text or input value #}
<twig:CopyButton target="#webhook-secret" :iconOnly="true" label="Copy secret" />
```

- **Accessible feedback:** copies via `navigator.clipboard.writeText()` (with a modal-safe fallback), swaps the copy icon and label for `copiedLabel` while preserving custom block content, and writes `copiedLabel` into a visually hidden `aria-live="polite"` status element.
- **Turbo:** resets back to the resting state on `turbo:before-cache` (leaving promoted-frame and permanent elements undisturbed while on screen) and clears stale cached `"Copied"` state on `connect()`.

## API Reference

::: api-reference
