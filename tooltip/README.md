# Tooltip

A short text shown while a control is hovered or focused, also announced as its description.

For this example, install the [button](../button/README.md) recipe and run `composer require symfony/ux-icons:^3.9`.

```twig {"preview":true}
<div class="flex gap-4 pt-12">
    <twig:Tooltip content="Saved 2 minutes ago" id="tooltip-saved">
        <twig:Button variant="outline">Saved</twig:Button>
    </twig:Tooltip>
    <twig:Tooltip content="Delete the draft" placement="bottom" id="tooltip-delete">
        <twig:Button variant="outline" size="icon" aria-label="Delete">
            <twig:ux:icon name="lucide:x" class="size-5" aria-hidden="true" />
        </twig:Button>
    </twig:Tooltip>
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://minspec.github.io/uxor/?recipe=tooltip#recipes). To install `tooltip` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

For this example, install the [button](../button/README.md) recipe.

```twig
<twig:Tooltip content="Text" placement="top | bottom | left | right">
    <twig:Button>Hover or focus me</twig:Button>
</twig:Tooltip>
```

Wrap a focusable element: the tooltip opens on hover and on keyboard focus, closes on Escape, and the element gets `aria-describedby`. Tooltips only describe; never put the only label of an icon button in one (give the button an `aria-label`).

The tooltip opens on its `placement` side, 8 pixels from the element, flips to the other side when it does not fit there (on `left` or `right` with room on neither side, as on a phone, it opens below the element, or above it), and stays inside the viewport, a border on the wrapper included (`data-placement` holds the side used). While open, it follows scroll and resize via `follow()` from the `floating` recipe's module (`assets/lib/uxor-floating.js`, shared with `dropdown` and `popover` and installed with `ux:install tooltip`) until hidden. Showing uses a subtle `opacity` and `translate` entrance transition (`--uxor-motion-duration-fast`, skipped under `prefers-reduced-motion`).

Without `id`, the tooltip gets a random one, which changes on every render. Inside a Live Component or a Turbo Frame, pass a stable `id` (e.g. `id="stock-{{ row.id }}"`) so a re-render keeps the same tooltip id.

## API Reference

::: api-reference
