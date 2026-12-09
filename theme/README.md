# Theme

UXor's light and dark color roles, including text on solid fills, as one stylesheet for `assets/styles/app.css`.

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=theme#recipes). To install `theme` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

The recipe copies `assets/styles/uxor.css`, UXor's theme stylesheet. A role is a named color used through utilities such as `bg-brand`, `text-heading` or `border-default`. The file defines the roles (`@theme`), their dark values (`.dark`), the `dark:` variant (`@custom-variant dark`), low-specificity base form-control defaults (native inputs, selects, checkboxes, radios, file buttons and ranges), motion tokens, and Turbo Drive's progress bar color.

Import it after Tailwind in `assets/styles/app.css`, and put your project's own overrides in a separate stylesheet (such as `assets/styles/theme.css`) imported after `uxor.css`:

```css
@import "tailwindcss";

@import "./uxor.css";
@import "./theme.css";

/* The templates of your app (Tailwind scans the project root by default; list them if you build from elsewhere) */
@source "../../templates";
```

Keeping `assets/styles/uxor.css` unmodified lets you reinstall `theme` cleanly on UXor updates while keeping your overrides in `assets/styles/theme.css`.

### Customizing the theme

All brand roles (`brand`, `brand-strong`, `brand-medium`, `brand-subtle`, `brand-soft`, `brand-softer`, `fg-brand`, `fg-brand-strong`) derive from a single `--uxor-brand` seed via `color-mix(in oklch, ...)`. Change that one property in `assets/styles/theme.css` to re-theme both light and dark modes:

```css
:root {
    --uxor-brand: #0f766e;
}
```

Any Tailwind palette variable (such as `var(--color-emerald-700)`) or hex/OKLCH color works. In `.dark`, UXor lifts `--uxor-brand` slightly for dark surfaces while keeping text and control contrast intact. You can still override `--color-brand` (in `@theme` or `.dark`), `--font-sans`, `--radius-base`, or any individual role directly:

```css
@theme {
    --font-sans: 'Plus Jakarta Sans', ui-sans-serif, system-ui, sans-serif;
    --radius-base: 8px;
}

.dark {
    --color-brand: #14b8a6;
}
```

In light mode, surface and border aliases (`neutral-primary-soft`, `default-medium`, etc.) chain to their base role (`--color-neutral-primary`, `--color-default`), so overriding the base role updates its light-mode steps together while still allowing per-step overrides.

### Form controls and motion

Native form controls live in `@layer base` with element-level specificity (`input:where(...)`, matching Tailwind Preflight) and no `!important`, so base controls work on plain HTML inputs while component classes and consumer rules override them cleanly. Customize the native icons or motion tokens on `:root` in `assets/styles/theme.css`:

- `--uxor-select-chevron`, `--uxor-checkbox-check`, `--uxor-checkbox-indeterminate`: SVG `url(...)` values used by native selects and checkboxes. Checkboxes render their mark as a CSS mask colored by `--color-fg-on-brand`.
- `--uxor-motion-duration-normal` (`150ms`): `Modal`, `Drawer`, `CommandPalette`, and `ConfirmDialog` panels and backdrops, alert dismissals, toast entrances and exits, `Accordion`/`SideNav`/`NavMenu`/`Sidebar` chevrons, sidebar collapse, `Progress` bar width, chart animations, optional page entrances, and change-cue fade-out.
- `--uxor-motion-duration-fast` (`100ms`): `.uxor-transition-*` helpers (colors, buttons, popovers/dropdowns, tooltips), `Tabs`/`Accordion`/`Stepper`/`SideNav`/`NavMenu` panel fades, `Toggle`, `Table` rows, `.uxor-pending-status` reveals, and short feedback.
- `--uxor-motion-duration-subtle` (`60ms`): fast server-swapped panel entrances such as Markdown Editor Write/Preview.
- `--uxor-motion-ease-out` (`ease-out`): CSS entrances.
- `--uxor-loading-delay` (`200ms`): delay before `.uxor-pending-status` reveals a local pending label (used by `DataTable`, `DataTableLive` and `MarkdownEditor`).
- `--uxor-change-cue-hold` (`400ms`): hold time before an opted-in single-record change cue (`uxor-change-cue`) fades out over `--uxor-motion-duration-normal`.

Use a duration such as `120ms`, `0.12s` or `0ms`. The recipes respect the operating system’s reduced-motion preference.

### Dark mode

Dark mode is class based: the `.dark` overrides and the `dark:` variant apply below an element with the `dark` class, normally `<html class="dark">`. The `theme-toggle` recipe switches it and documents a snippet that sets it before the first paint.

The browser's own controls follow the theme too: the file sets `color-scheme: light` on the page and `color-scheme: dark` on the `dark` element, so a native select's menu, a date field's picker and the scrollbars match the theme on screen, not the system's, when the user chose the other one.

### On-fill roles

Text on a solid fill, such as a brand button, an indicator, a calendar's selected day, the active pill tab, a tooltip, a checkbox mark or an avatar group's count, uses the `fg-on-*` role of that fill: `text-fg-on-brand` on `bg-brand`, and `fg-on-success`, `fg-on-danger`, `fg-on-warning` and `fg-on-dark` on theirs. The toggle's knob is `bg-knob`. Every on-fill role defaults to white and is inherited by `.dark`.

With a light brand color, white text on it is hard to read. Override `--color-fg-on-brand` in `assets/styles/theme.css` once in `@theme` (and optionally in `.dark` if the dark brand fill differs):

```css
@theme {
    --color-fg-on-brand: var(--color-gray-900);
}
```

Every component that puts text or marks on the brand fill follows. Check that it reaches 4.5:1 on your brand color, and on its hover color (`brand-strong`), in both themes.

### Chart series

`chart-1` to `chart-6` color the series of a chart, in that order, and `chart-other` any series after the sixth.
Each one reaches 3:1 on the page and in a card, in both themes, and neighbors stay apart for the common color vision
deficiencies. The `chart` recipe applies them; use them yourself as `bg-chart-1`, `text-chart-2`…

### Contrast

In both themes, text roles reach a contrast of 4.5:1 on the backgrounds they are meant for (the `fg-on-*` roles on their fills), and the focus ring 3:1. Keep small `fg-brand` text off `brand-soft` backgrounds: in dark mode that pair is below 4.5:1, so use `fg-brand-strong` there.
