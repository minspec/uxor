import { Controller } from '@hotwired/stimulus';
import {
    DIALOG_CLOSING_ATTR,
    clearDialogTransition,
    closeDialogWithTransition,
    openDialogWithTransition,
} from '../lib/uxor-dialog.js';
import { isKeptOnCache } from '../lib/uxor-turbo.js';

const ENTER = 'data-confirm-enter';

/**
 * A native `<dialog>` confirmation prompt with reduced-motion-safe entrance/exit transitions, optional
 * `Turbo.config.forms.confirm` integration (replacing `window.confirm()` on `data-turbo-confirm`), and
 * Turbo cache safety.
 *
 * @target dialog      The `<dialog>` element.
 * @target trigger     Optional trigger button kept in sync via `aria-expanded`.
 * @target title       Optional title element updated for dynamic Turbo confirmations.
 * @target description Optional description element updated with the `data-turbo-confirm` message.
 * @target confirm     The confirm button when confirming programmatically or via Turbo.
 * @value  open        Whether the dialog opens on connect.
 * @value  turbo       When true, registers this dialog as `Turbo.config.forms.confirm` while connected.
 * @action open        Opens the dialog.
 * @action confirm     Confirms a pending Turbo/programmatic prompt, dispatches `uxor-confirm-dialog:confirm`, and closes.
 * @action cancel      Cancels a pending prompt and closes.
 * @action closeOnClickOutside Closes when clicking the backdrop outside the dialog panel.
 */
export default class extends Controller {
    static targets = ['dialog', 'trigger', 'title', 'description', 'confirm'];
    static values = {
        open: Boolean,
        turbo: Boolean,
    };

    #closing = null;
    #resolver = null;
    #previousTurboConfirm = null;
    #defaultDescription = '';

    connect() {
        if (this.hasDescriptionTarget) {
            this.#defaultDescription = this.descriptionTarget.textContent ?? '';
        }
        if (this.dialogTarget.hasAttribute(DIALOG_CLOSING_ATTR) || this.dialogTarget.open) {
            this.#closeNow(false);
        }
        if (this.openValue) {
            this.#show(false);
        }
        if (this.turboValue && window.Turbo?.config?.forms) {
            this.#previousTurboConfirm = window.Turbo.config.forms.confirm;
            window.Turbo.config.forms.confirm = (message) => this.ask(message);
        }
        document.addEventListener('turbo:before-cache', this.#closeBeforeCache);
    }

    disconnect() {
        document.removeEventListener('turbo:before-cache', this.#closeBeforeCache);
        if (this.turboValue && window.Turbo?.config?.forms && null !== this.#previousTurboConfirm) {
            window.Turbo.config.forms.confirm = this.#previousTurboConfirm;
            this.#previousTurboConfirm = null;
        }
        this.#resolve(false);
        if (this.hasDialogTarget && this.dialogTarget.open) {
            this.#closeNow(false);
        }
    }

    open() {
        this.#resolve(false);
        if (this.hasDescriptionTarget) {
            this.descriptionTarget.textContent = this.#defaultDescription;
        }
        this.#show(true);
    }

    ask(message) {
        this.#resolve(false);
        if (this.hasDescriptionTarget) {
            this.descriptionTarget.textContent = message || this.#defaultDescription;
        }
        this.#show(true);
        return new Promise((resolve) => {
            this.#resolver = resolve;
        });
    }

    confirm() {
        this.dispatch('confirm');
        this.#resolve(true);
        this.#closeAnimated();
    }

    cancel() {
        this.dispatch('cancel');
        this.#resolve(false);
        this.#closeAnimated();
    }

    closeOnClickOutside({ target }) {
        if (target === this.dialogTarget) {
            this.cancel();
        }
    }

    #show(animate) {
        this.#cancelClose();
        openDialogWithTransition(this.dialogTarget, ENTER, { animate });
        if (this.hasTriggerTarget) {
            this.triggerTarget.setAttribute('aria-expanded', 'true');
        }
    }

    #closeAnimated() {
        if (null !== this.#closing) {
            return;
        }
        this.#closing = closeDialogWithTransition(
            this.dialogTarget,
            ['opacity', 'scale'],
            () => this.#closeNow(true),
            (token) => this.#closing === token,
        );
    }

    #cancelClose() {
        this.#closing = null;
        clearDialogTransition(this.dialogTarget, ENTER);
    }

    #closeNow(restoreDefaultDescription = true) {
        this.dialogTarget.close();
        this.#cancelClose();
        if (this.hasTriggerTarget) {
            this.triggerTarget.setAttribute('aria-expanded', 'false');
        }
        if (restoreDefaultDescription && this.hasDescriptionTarget) {
            this.descriptionTarget.textContent = this.#defaultDescription;
        }
    }

    #resolve(accepted) {
        const resolver = this.#resolver;
        this.#resolver = null;
        resolver?.(accepted);
    }

    #closeBeforeCache = () => {
        if (this.dialogTarget.open && !isKeptOnCache(this.element)) {
            this.#resolve(false);
            this.#closeNow(true);
        }
    };
}
