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

- **Turbo cache safety:** `uxor-password-input` forces the input back to `type="password"` on `turbo:before-cache` (leaving promoted-frame and permanent elements undisturbed while they stay on screen) and `disconnect()`, and clears any revealed password restored from a cached snapshot on `connect()`.
- **Strict CSP:** the strength meter toggles four semantic Tailwind bars via `data-level` (`0`–`4`) with zero inline `style` attributes.

## API Reference

::: api-reference
