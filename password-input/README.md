# Password Input

A password field with an accessible show/hide toggle, optional live strength meter, and automatic masking before Turbo caches the page.

```twig {"preview":true}
<div class="w-full max-w-sm space-y-4">
    <div class="space-y-1.5">
        <twig:Label for="preview-current-password">Current password</twig:Label>
        <twig:PasswordInput id="preview-current-password" name="current_password" placeholder="Enter your password" />
    </div>
    <div class="space-y-1.5">
        <twig:Label for="preview-new-password">New password</twig:Label>
        <twig:PasswordInput id="preview-new-password" name="new_password" autocomplete="new-password" placeholder="Create a strong password" :showStrength="true" />
    </div>
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=password-input#recipes). To install `password-input` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

```twig
<twig:FormField for="new_password" label="New password" help="Use at least 12 characters with mixed case, digits, and a symbol.">
    <twig:PasswordInput id="new_password" name="new_password" autocomplete="new-password" :showStrength="true" :required="true" />
</twig:FormField>
```

- **Form, Turbo & bfcache safety:** `uxor-password-input` re-masks the field on form `submit` (preventing browsers from saving revealed passwords in autofill history), resets visibility and strength on `form.reset()`, forces the input back to `type="password"` on `turbo:before-cache` across full Drive navigations (exempting only promoted-frame caching while the page stays on screen, never `data-turbo-permanent` ancestors), clears and re-masks revealed passwords on `pagehide` and persisted `pageshow` (native browser bfcache), and clears and re-masks any revealed password restored from a cached snapshot on `connect()`.
- **Accessibility & Strict CSP:** the visibility toggle swaps `aria-label` without stealing focus from the button; the optional strength meter links via `aria-describedby`, supports localized `strengthLabels`, and toggles four semantic Tailwind bars via `data-level` (`0`–`4`) with zero inline `style` attributes.

## API Reference

::: api-reference
