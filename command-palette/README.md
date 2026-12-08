# Command Palette

A `Cmd+K` / `Ctrl+K` quick-search and command modal built on native `<dialog>`, with live client filtering, keyboard navigation, and Turbo cache cleanup.

```twig {"preview":true}
<twig:CommandPalette id="preview-palette">
    <twig:CommandPalette:Group heading="Navigation">
        <twig:CommandPalette:Item href="#" keywords="home overview metrics" shortcut="G D">
            <twig:ux:icon name="lucide:layout-grid" class="size-4 shrink-0 text-body" aria-hidden="true" />
            <span>Dashboard</span>
        </twig:CommandPalette:Item>
        <twig:CommandPalette:Item href="#" keywords="sales billing invoices" shortcut="G O">
            <twig:ux:icon name="lucide:shopping-cart" class="size-4 shrink-0 text-body" aria-hidden="true" />
            <span>Orders</span>
        </twig:CommandPalette:Item>
    </twig:CommandPalette:Group>
    <twig:CommandPalette:Group heading="Account">
        <twig:CommandPalette:Item href="#" keywords="settings user">
            <twig:ux:icon name="lucide:user" class="size-4 shrink-0 text-body" aria-hidden="true" />
            <span>Profile settings</span>
        </twig:CommandPalette:Item>
    </twig:CommandPalette:Group>
</twig:CommandPalette>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=command-palette#recipes). To install `command-palette` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

Place `<twig:CommandPalette>` in the `navbar_search` block of `layouts/app.html.twig`:

```twig
{% block navbar_search %}
    <twig:CommandPalette id="app-palette">
        <twig:CommandPalette:Group heading="Quick actions">
            <twig:CommandPalette:Item href="{{ path('app_dashboard') }}" keywords="home">Dashboard</twig:CommandPalette:Item>
            <twig:CommandPalette:Item href="{{ path('app_settings_profile') }}" keywords="account">Settings</twig:CommandPalette:Item>
        </twig:CommandPalette:Group>
    </twig:CommandPalette>
{% endblock %}
```

- **Keyboard:** press `Cmd+K` / `Ctrl+K` to toggle (ignored when another handler already prevented it or another modal `<dialog>` is open), type to filter across text and `keywords`, use `ArrowUp` / `ArrowDown` to move selection, `Enter` or click to run the active item and close the palette, and `Esc` to close.
- **Turbo:** closes and clears the filter input on `turbo:before-cache` (keeping `data-turbo-permanent` palettes open across visits) so cached snapshots start closed.

Dialog entrance and exit transitions use the shared `dialog` recipe (`assets/lib/uxor-dialog.js`), installed automatically with `command-palette`.

## API Reference

::: api-reference
