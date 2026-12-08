import { Controller } from '@hotwired/stimulus';
import {
    DIALOG_CLOSING_ATTR,
    clearDialogTransition,
    closeDialogWithTransition,
    openDialogWithTransition,
} from '../lib/uxor-dialog.js';
import { isKeptOnCache } from '../lib/uxor-turbo.js';

/**
 * The mark a controller leaves on the dialog it showed as a modal, removed when it closes it: state of the dialog
 * itself, not of the module. A morph moves an open dialog into a new container: with `moveBefore` it stays modal,
 * without it (WebKit) it leaves the top layer, open but no longer modal. A dialog with the mark is that same element,
 * to show as a modal again; Turbo's copy of a page holds clones, which copy attributes, never properties.
 */
const SHOWN_AS_MODAL = Symbol.for('uxor.modal.shownAsModal');

/** The attribute that positions the dialog for its entrance fade/scale before removal on the same tick. */
const ENTER = 'data-modal-enter';

export default class extends Controller {
    static targets = ['trigger', 'modal'];

    static values = {
        open: Boolean,
    };

    #wasOpen = null;

    /** The close waiting for the panel and backdrop fade, or null. */
    #closing = null;

    connect() {
        if (this.modalTarget.hasAttribute(DIALOG_CLOSING_ATTR)) {
            this.#closeNow();
        }
        const demoted = this.modalTarget.open && !this.modalTarget.matches(':modal');
        const moved = demoted && true === this.modalTarget[SHOWN_AS_MODAL];
        if (null === this.#wasOpen && demoted) {
            this.#closeNow();
        }
        if (this.#wasOpen ?? (this.openValue || moved)) {
            this.#show(false);
        } else if (this.modalTarget.matches(':modal')) {
            this.#markOpen();
        }
        document.addEventListener('turbo:before-cache', this.#closeBeforeCache);
    }

    disconnect() {
        document.removeEventListener('turbo:before-cache', this.#closeBeforeCache);
        this.#wasOpen = this.hasModalTarget && this.modalTarget.open && null === this.#closing;
        this.#closing = null;
        if (this.hasModalTarget && this.modalTarget.open) {
            this.#closeNow();
        }
    }

    open() {
        this.#show(true);
    }

    #show(animate) {
        this.#cancelFade();
        openDialogWithTransition(this.modalTarget, ENTER, { animate });
        this.modalTarget[SHOWN_AS_MODAL] = true;
        this.#markOpen();
    }

    closeOnClickOutside({ target }) {
        if (target === this.modalTarget) {
            this.close();
        }
    }

    close() {
        if (null !== this.#closing) {
            return;
        }
        this.#closing = closeDialogWithTransition(
            this.modalTarget,
            ['opacity', 'scale'],
            () => this.#closeNow(),
            (token) => this.#closing === token,
        );
    }

    #cancelFade() {
        this.#closing = null;
        clearDialogTransition(this.modalTarget, ENTER);
    }

    #closeBeforeCache = () => {
        if (this.modalTarget.open && !isKeptOnCache(this.element)) {
            this.#closeNow();
        }
    };

    #markOpen() {
        if (this.hasTriggerTarget) {
            this.triggerTarget.setAttribute('aria-expanded', 'true');
        }
    }

    #closeNow() {
        this.modalTarget.close();
        this.#cancelFade();
        delete this.modalTarget[SHOWN_AS_MODAL];
        if (this.hasTriggerTarget) {
            this.triggerTarget.setAttribute('aria-expanded', 'false');
        }
    }
}
