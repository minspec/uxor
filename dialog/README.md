# Dialog

The shared `DialogController` lifecycle and native `<dialog>` entrance and exit transitions used by `modal`, `drawer`, `command-palette`, and `confirm-dialog`, in one JavaScript module.

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=dialog#recipes). To install `dialog` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

Installed automatically with the recipes that animate native `<dialog>` overlays (`modal`, `drawer`, `command-palette`, and `confirm-dialog`). Install it yourself only for a Stimulus controller of your own. The recipe copies `assets/lib/uxor-dialog.js` (which imports `@hotwired/stimulus` and `./uxor-turbo.js`, declaring `turbo` as a recipe dependency), imported by relative path:

```js
import { DialogController } from '../lib/uxor-dialog.js';

export default class extends DialogController {
    static targets = ['trigger', 'dialog'];
    static values = { open: Boolean };

    dialogConfig() {
        return {
            dialog: () => (this.hasDialogTarget ? this.dialogTarget : null),
            triggers: () => this.triggerTargets,
            initialOpen: () => this.openValue,
            enterAttr: 'data-panel-enter',
            exitProperties: ['opacity', 'scale'],
        };
    }
}
```

Extend `DialogController` to inherit enter/exit transitions, outside-rect backdrop dismissal, Escape/`cancel` handling, trigger `aria-expanded` sync, and `turbo:before-cache` cleanup. The lower-level helpers `openDialogWithTransition` and `closeDialogWithTransition` remain exported for custom controllers managing their own `<dialog>` lifecycle.

It exports:

- `DialogController`: base Stimulus controller unifying enter/exit transitions, outside-rect `pointerdown`+`click` backdrop hit-testing (ignoring interior padding clicks and drag-out selections), native `cancel`/`close` synchronization, `data-turbo-permanent` reconnect state, optional Live-morph demotion recovery (`reopenIfMoved`), `turbo:before-cache` cleanup, and plural trigger `aria-expanded` synchronization.
- `isOutsideDialog(dialog, event)`: whether a pointer/mouse event falls strictly outside a modal `<dialog>` border box.
- `DIALOG_CLOSING_ATTR`: `'data-closing'`, the attribute toggled while an exit transition runs.
- `openDialogWithTransition(dialog, enterAttr, options)`: opens a `<dialog>` (`modal: true` by default, closing first if demoted to the opposite modality) and resolves its entrance style before removing `enterAttr` so transitions run consistently across Chromium, Firefox, and WebKit.
- `clearDialogTransition(dialog, enterAttr)`: removes `data-closing` and `enterAttr`.
- `startDialogExit(dialog, properties)`: sets `data-closing` and returns only the panel (`properties`) and `::backdrop` (`background-color`) Web Animations to wait for, returning an empty list under `prefers-reduced-motion: reduce`.
- `closeDialogWithTransition(dialog, properties, onFinish, isCurrent)`: calls `onFinish()` synchronously when no exit animations run, or once all matching exit animations settle if `isCurrent(token)` still holds.
