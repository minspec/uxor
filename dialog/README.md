# Dialog

The native `<dialog>` entrance and exit transitions shared by UXor's modal and drawer controllers, in one JavaScript module.

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=dialog#recipes). To install `dialog` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

Installed automatically with the recipes that animate native `<dialog>` overlays (`modal`, `drawer`, and any interactive dialogs built on the same pattern). Install it yourself only for a Stimulus controller of your own. The recipe copies `assets/lib/uxor-dialog.js`, a dependency-free ES module imported by relative path:

```js
import { Controller } from '@hotwired/stimulus';
import {
    DIALOG_CLOSING_ATTR,
    clearDialogTransition,
    closeDialogWithTransition,
    openDialogWithTransition,
} from '../lib/uxor-dialog.js';

export default class extends Controller {
    static targets = ['dialog'];
    #closing = null;

    open() {
        this.#closing = null;
        clearDialogTransition(this.dialogTarget, 'data-panel-enter');
        openDialogWithTransition(this.dialogTarget, 'data-panel-enter');
    }

    close() {
        if (null !== this.#closing) {
            return;
        }
        this.#closing = closeDialogWithTransition(
            this.dialogTarget,
            ['opacity', 'scale'],
            () => {
                this.dialogTarget.close();
                this.#closing = null;
                clearDialogTransition(this.dialogTarget, 'data-panel-enter');
            },
            (token) => this.#closing === token,
        );
    }
}
```

It exports:

- `DialogController`: base Stimulus controller unifying enter/exit transitions, outside-rect `pointerdown`+`click` backdrop hit-testing (ignoring interior padding clicks and drag-out selections), native `cancel`/`close` synchronization, `data-turbo-permanent` reconnect state, optional Live-morph demotion recovery (`reopenIfMoved`), `turbo:before-cache` cleanup, and plural trigger `aria-expanded` synchronization.
- `isOutsideDialog(dialog, event)`: whether a pointer/mouse event falls strictly outside a modal `<dialog>` border box.
- `DIALOG_CLOSING_ATTR`: `'data-closing'`, the attribute toggled while an exit transition runs.
- `openDialogWithTransition(dialog, enterAttr, options)`: opens a `<dialog>` (`modal: true` by default, closing first if demoted to the opposite modality) and resolves its entrance style before removing `enterAttr` so transitions run consistently across Chromium, Firefox, and WebKit.
- `clearDialogTransition(dialog, enterAttr)`: removes `data-closing` and `enterAttr`.
- `startDialogExit(dialog, properties)`: sets `data-closing` and returns only the panel (`properties`) and `::backdrop` (`background-color`) Web Animations to wait for, returning an empty list under `prefers-reduced-motion: reduce`.
- `closeDialogWithTransition(dialog, properties, onFinish, isCurrent)`: calls `onFinish()` synchronously when no exit animations run, or once all matching exit animations settle if `isCurrent(token)` still holds.
