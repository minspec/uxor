import { DialogController } from '../lib/uxor-dialog.js';

/**
 * Module-level LIFO registration stack for `Turbo.config.forms.confirm` so overlapping or out-of-order
 * connect/disconnect cycles across `:turbo="true"` dialogs never clobber a live handler or leave a
 * detached controller installed.
 */
const turboConfirmStack = [];
let hostTurboConfirm = null;

function dispatchTurboConfirm(message, element, submitter) {
    const active = turboConfirmStack.at(-1);
    if (active) {
        return active.ask(message, element, submitter);
    }
    return hostTurboConfirm ? hostTurboConfirm(message, element, submitter) : Promise.resolve(false);
}

function registerTurboConfirm(controller) {
    if (!window.Turbo?.config?.forms || turboConfirmStack.includes(controller)) {
        return;
    }
    if (0 === turboConfirmStack.length) {
        hostTurboConfirm = window.Turbo.config.forms.confirm;
        window.Turbo.config.forms.confirm = dispatchTurboConfirm;
    }
    turboConfirmStack.push(controller);
}

function unregisterTurboConfirm(controller) {
    const idx = turboConfirmStack.indexOf(controller);
    if (-1 === idx) {
        return;
    }
    turboConfirmStack.splice(idx, 1);
    if (0 === turboConfirmStack.length && window.Turbo?.config?.forms) {
        if (window.Turbo.config.forms.confirm === dispatchTurboConfirm && null !== hostTurboConfirm) {
            window.Turbo.config.forms.confirm = hostTurboConfirm;
        }
        hostTurboConfirm = null;
    }
}

/**
 * A native `<dialog>` confirmation prompt extending `DialogController`, with optional LIFO-safe
 * `Turbo.config.forms.confirm` integration (replacing `window.confirm()` on `data-turbo-confirm`),
 * immutable server-configured default copy, double-click guards, and safe cancel focus.
 *
 * @target dialog      The `<dialog>` element.
 * @target trigger     Optional trigger buttons kept in sync via `aria-expanded`.
 * @target title       Optional title element.
 * @target description Optional description element updated during dynamic `ask()` prompts.
 * @target cancel      The safe cancel button focused when opened or re-opened mid-close.
 * @target confirm     The confirm button when confirming programmatically or via Turbo.
 * @value  open               Whether the dialog opens on connect.
 * @value  turbo              When true, registers this dialog in the `Turbo.config.forms.confirm` stack while connected.
 * @value  defaultDescription Immutable server-configured default description restored after dynamic prompts.
 * @action open               Restores default description and opens the dialog.
 * @action confirm            Confirms an active prompt once, dispatches `uxor-confirm-dialog:confirm`, and closes.
 * @action cancel             Cancels an active prompt once, dispatches `uxor-confirm-dialog:cancel`, and closes.
 * @action handleEscape       Cancels on unmodified, non-composing Escape.
 * @action closeOnClickOutside Cancels when clicking strictly outside the dialog border box.
 */
export default class extends DialogController {
    static targets = ['dialog', 'trigger', 'title', 'description', 'cancel', 'confirm'];
    static values = {
        open: Boolean,
        turbo: Boolean,
        defaultDescription: String,
    };

    #resolver = null;
    #connected = false;

    dialogConfig() {
        return { ...super.dialogConfig(), enterAttr: 'data-confirm-enter' };
    }

    connect() {
        this.#connected = true;
        if (!this.hasDefaultDescriptionValue && this.hasDescriptionTarget) {
            this.defaultDescriptionValue = this.descriptionTarget.textContent ?? '';
        }
        super.connect();
        if (!this.isDialogOpen) {
            this.#restoreDefaultDescription();
        }
        if (this.turboValue) {
            registerTurboConfirm(this);
        }
    }

    disconnect() {
        this.#connected = false;
        unregisterTurboConfirm(this);
        this.#resolve(false);
        super.disconnect();
    }

    turboValueChanged(enabled) {
        if (!this.#connected) {
            return;
        }
        enabled ? registerTurboConfirm(this) : unregisterTurboConfirm(this);
    }

    open() {
        this.#resolve(false);
        this.#restoreDefaultDescription();
        super.open();
    }

    ask(message) {
        this.#resolve(false);
        if (this.hasDescriptionTarget) {
            this.descriptionTarget.textContent = message || this.defaultDescriptionValue;
        }
        this.openDialog(true);
        return new Promise((resolve) => {
            this.#resolver = resolve;
        });
    }

    confirm() {
        if (!this.isDialogOpen) {
            return;
        }
        this.dispatch('confirm');
        this.#resolve(true);
        this.close();
    }

    cancel() {
        if (!this.isDialogOpen) {
            return;
        }
        this.dispatch('cancel');
        this.#resolve(false);
        this.close();
    }

    onDialogDismiss() {
        this.cancel();
    }

    afterDialogOpen() {
        if (this.hasCancelTarget) {
            this.cancelTarget.focus({ preventScroll: true });
        }
    }

    beforeDialogCacheClose() {
        this.#resolve(false);
    }

    afterDialogClose() {
        this.#resolve(false);
        this.#restoreDefaultDescription();
    }

    #restoreDefaultDescription() {
        if (this.hasDescriptionTarget && this.hasDefaultDescriptionValue) {
            this.descriptionTarget.textContent = this.defaultDescriptionValue;
        }
    }

    #resolve(accepted) {
        const resolver = this.#resolver;
        this.#resolver = null;
        resolver?.(accepted);
    }
}
