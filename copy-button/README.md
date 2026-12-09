# Copy Button

A one-click clipboard button with visual check feedback, screen-reader live announcement, and Turbo cache cleanup.

```twig {"preview":true}
<div class="flex flex-wrap items-center gap-3">
    <code id="install-snippet" class="rounded-base border border-default bg-neutral-secondary-soft px-3 py-2 font-mono text-xs text-heading">php bin/console ux:install copy-button</code>
    <twig:CopyButton target="#install-snippet" />
    <twig:CopyButton value="https://example.com/docs/copy-button" :iconOnly="true" label="Copy docs link" />
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=copy-button#recipes). To install `copy-button` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

```twig
{# Copy a non-secret literal value #}
<twig:CopyButton value="https://example.com/invite/abc123" label="Copy link" copiedLabel="Link copied" />

{# Copy a one-time secret from an ephemeral target on a no-cache response #}
<div data-controller="uxor-ephemeral" class="flex items-center gap-2">
    <code id="webhook-secret">{{ webhookSecret }}</code>
    <twig:CopyButton target="#webhook-secret" :iconOnly="true" label="Copy secret" />
</div>
```

- **Secrets & `value` vs `target`:** `value` is rendered in a `data-uxor-copy-button-value-value` attribute and stays in Turbo cached snapshots — use it only for non-secret text (URLs, CLI commands, public IDs). For credentials or one-time secrets (such as API tokens), render the secret inside a `data-controller="uxor-ephemeral"` container on a `<meta name="turbo-cache-control" content="no-cache">` / `Cache-Control: no-store` response and point `CopyButton` at it with `target="#..."`.

- **Accessible feedback:** copies via `navigator.clipboard.writeText()` (with a modal-safe fallback), swaps the copy icon and label for `copiedLabel` while preserving custom block content, and writes `copiedLabel` into a visually hidden `aria-live="polite"` status element.
- **Turbo:** resets back to the resting state on `turbo:before-cache` (leaving promoted-frame and permanent elements undisturbed while on screen) and clears stale cached `"Copied"` state on `connect()`.

## API Reference

::: api-reference
