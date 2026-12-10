# Toggle

A binary switch control built on a native checkbox input, with an optional label and a sliding knob that respects reduced motion.

```twig {"preview":true}
<twig:Toggle id="checked" value="" checked>
    Toggle me
</twig:Toggle>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=toggle#recipes). To install `toggle` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

```twig
<twig:Toggle>
    Label
</twig:Toggle>
```

The knob slides (`translate`); under `prefers-reduced-motion` it moves at once. When `content` is empty (for example when an external `<label for="…">` labels the switch), the trailing label span and its `ms-3` margin are omitted.

## Examples

### Disabled

Apply the disabled attribute to disallow the users from making any further selections.

```twig {"preview":true}
<div class="flex flex-col gap-3">
    <twig:Toggle value="" disabled>
        Toggle me
    </twig:Toggle>

    <twig:Toggle value="" checked disabled>
        Toggle me
    </twig:Toggle>
</div>
```

## API Reference

::: api-reference
