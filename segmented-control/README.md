# Segmented Control

An exclusive pill switcher with roving-tabindex keyboard navigation, RTL support, optional form input binding, and change events.

```twig {"preview":true}
<div class="flex flex-wrap items-center gap-4">
    <twig:SegmentedControl value="30d" label="Time period">
        <twig:SegmentedControl:Item value="7d">7 days</twig:SegmentedControl:Item>
        <twig:SegmentedControl:Item value="30d">30 days</twig:SegmentedControl:Item>
        <twig:SegmentedControl:Item value="90d">90 days</twig:SegmentedControl:Item>
    </twig:SegmentedControl>
    <twig:SegmentedControl value="monthly" size="sm" label="Billing interval">
        <twig:SegmentedControl:Item value="monthly">Monthly</twig:SegmentedControl:Item>
        <twig:SegmentedControl:Item value="annual">Annual</twig:SegmentedControl:Item>
    </twig:SegmentedControl>
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=segmented-control#recipes). To install `segmented-control` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

```twig
<twig:SegmentedControl name="billing_cycle" value="annual" label="Billing cycle" data-action="uxor-segmented-control:change->pricing#switch">
    <twig:SegmentedControl:Item value="monthly">Monthly</twig:SegmentedControl:Item>
    <twig:SegmentedControl:Item value="annual">Annual (save 20%)</twig:SegmentedControl:Item>
</twig:SegmentedControl>
```

- **Keyboard:** `ArrowLeft`, `ArrowRight` (flipped in RTL), `ArrowUp`, `ArrowDown`, `Home`, and `End` (without modifier keys) move focus and selection across enabled items; if the active item is disabled or removed, the tab stop recovers to the first enabled item.
- **Forms & events:** passing `name` keeps a hidden `<input>` synchronized, emits native `input` and `change`, and follows `form.reset()` (including `uxor-form-reset` after Turbo Back); selecting any item also dispatches `uxor-segmented-control:change` (`detail: { value }`).

## API Reference

::: api-reference
