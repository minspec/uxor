# Accordion

Vertically stacked disclosure sections that expand and collapse in place, with WAI-ARIA keyboard navigation and reduced-motion transitions.

```twig {"preview":true}
<twig:Accordion idPrefix="faq-preview" class="max-w-xl">
    <twig:Accordion:Item value="install" :open="true">
        <twig:Accordion:Trigger>How does UXor install components?</twig:Accordion:Trigger>
        <twig:Accordion:Content>
            Symfony UX Toolkit copies each recipe's Twig templates and Stimulus controllers straight into your project so you own and customize every file.
        </twig:Accordion:Content>
    </twig:Accordion:Item>
    <twig:Accordion:Item value="runtime">
        <twig:Accordion:Trigger>Does it require Node.js in production?</twig:Accordion:Trigger>
        <twig:Accordion:Content>
            No. CSS builds through TailwindBundle's standalone CLI and JavaScript ships as native ES modules via AssetMapper.
        </twig:Accordion:Content>
    </twig:Accordion:Item>
    <twig:Accordion:Item value="motion">
        <twig:Accordion:Trigger>How is reduced motion handled?</twig:Accordion:Trigger>
        <twig:Accordion:Content>
            Chevron rotation and panel opacity fade honor the theme's motion tokens and stop immediately under reduced motion.
        </twig:Accordion:Content>
    </twig:Accordion:Item>
</twig:Accordion>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=accordion#recipes). To install `accordion` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

```twig
<twig:Accordion :multiple="true" idPrefix="settings-sections">
    <twig:Accordion:Item value="general" :open="true">
        <twig:Accordion:Trigger>General</twig:Accordion:Trigger>
        <twig:Accordion:Content>Workspace name and default locale.</twig:Accordion:Content>
    </twig:Accordion:Item>
    <twig:Accordion:Item value="security">
        <twig:Accordion:Trigger>Security</twig:Accordion:Trigger>
        <twig:Accordion:Content>Password policy and active sessions.</twig:Accordion:Content>
    </twig:Accordion:Item>
</twig:Accordion>
```

- **Single vs. multiple:** by default (`multiple=false`), expanding one item collapses the others (and `connect()` keeps at most one item open). Pass `:multiple="true"` to let items stay open independently.
- **Headings & events:** pass `headingLevel` (`h2`–`h6`, default `h3`) to match the page outline. Toggling an item dispatches `uxor-accordion:toggle` (`detail: { value, open }`).
- **Keyboard:** `ArrowUp`, `ArrowDown`, `Home`, and `End` (without modifier keys) move focus between enabled triggers; `Enter` or `Space` toggles the focused section.

## Examples

### Flush multiple

```twig {"preview":true}
<twig:Accordion variant="flush" :multiple="true" idPrefix="flush-preview" class="max-w-xl">
    <twig:Accordion:Item value="a" :open="true">
        <twig:Accordion:Trigger>Billing cycle</twig:Accordion:Trigger>
        <twig:Accordion:Content>Invoices generate on the first business day of each month.</twig:Accordion:Content>
    </twig:Accordion:Item>
    <twig:Accordion:Item value="b" :open="true">
        <twig:Accordion:Trigger>Cancellation</twig:Accordion:Trigger>
        <twig:Accordion:Content>Downgrade or cancel at any time; access continues through the end of the period.</twig:Accordion:Content>
    </twig:Accordion:Item>
</twig:Accordion>
```

## API Reference

::: api-reference
