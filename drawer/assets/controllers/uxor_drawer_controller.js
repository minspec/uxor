import { Controller } from '@hotwired/stimulus';
import {
    DIALOG_CLOSING_ATTR,
    clearDialogTransition,
    closeDialogWithTransition,
    openDialogWithTransition,
} from '../lib/uxor-dialog.js';
import { isKeptOnCache } from '../lib/uxor-turbo.js';

/**
 * Opens a `Drawer`, a native `<dialog>` docked to a side of the viewport: modal by default (the page is
 * inert, focus is trapped, Escape or a click on the backdrop closes it) or beside the page.
 *
 * @target trigger             The elements opening the drawer, kept in sync through `aria-expanded`.
 * @target dialog              The `<dialog>` element.
 * @value  open                Whether the drawer is open when the controller connects.
 * @value  modal               Whether the drawer opens as a modal dialog.
 * @action open                Opens the drawer.
 * @action close               Closes the drawer.
 * @action closeOnClickOutside Closes the drawer when its backdrop is clicked.
 * @action closed              Syncs the triggers once the dialog has closed.
 */
const ENTER = 'data-drawer-enter';

export default class extends Controller {
    static targets = ['trigger', 'dialog'];
    static values = { open: Boolean, modal: { type: Boolean, default: true } };

    #wasOpen = null;
    #closing = null;

    connect() {
        if (this.dialogTarget.hasAttribute(DIALOG_CLOSING_ATTR)) {
            this.#closeNow();
        }
        if (null === this.#wasOpen && this.dialogTarget.open) {
            this.dialogTarget.close();
            this.closed();
        }
        if (this.#wasOpen ?? this.openValue) {
            this.#show(false);
        }
        document.addEventListener('turbo:before-cache', this.#closeBeforeCache);
    }

    disconnect() {
        document.removeEventListener('turbo:before-cache', this.#closeBeforeCache);
        this.#wasOpen = this.hasDialogTarget && this.dialogTarget.open && null === this.#closing;
        this.#closing = null;
        if (this.hasDialogTarget && this.dialogTarget.open) {
            this.#closeNow();
        }
    }

    open() {
        this.#show(true);
    }

    #show(animate) {
        this.#cancelClose();
        openDialogWithTransition(this.dialogTarget, ENTER, {
            animate,
            modal: this.modalValue,
            styleProp: 'translate',
        });
        this.triggerTargets.forEach((trigger) => trigger.setAttribute('aria-expanded', 'true'));
    }

    close() {
        if (null !== this.#closing) {
            return;
        }
        this.#closing = closeDialogWithTransition(
            this.dialogTarget,
            ['translate', 'opacity'],
            () => this.#closeNow(),
            (token) => this.#closing === token,
        );
    }

    closeOnClickOutside({ target }) {
        if (target === this.dialogTarget) {
            this.close();
        }
    }

    closed() {
        if (!this.dialogTarget.open) {
            this.#cancelClose();
            this.triggerTargets.forEach((trigger) => trigger.setAttribute('aria-expanded', 'false'));
        }
    }

    #cancelClose() {
        this.#closing = null;
        clearDialogTransition(this.dialogTarget, ENTER);
    }

    #closeBeforeCache = () => {
        if (this.dialogTarget.open && !isKeptOnCache(this.element)) {
            this.#closeNow();
        }
    };

    #closeNow() {
        this.dialogTarget.close();
        this.#cancelClose();
        this.closed();
    }
}
