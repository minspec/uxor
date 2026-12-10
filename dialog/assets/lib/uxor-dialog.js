import { Controller } from '@hotwired/stimulus';
import { isKeptOnCache } from './uxor-turbo.js';

/**
 * Shared native `<dialog>` lifecycle and transition helpers for UXor overlay controllers (`modal`, `drawer`,
 * `command-palette`, `confirm-dialog`). Uses the Web Animations API so `prefers-reduced-motion: reduce` and
 * dialogs with no active exit transition close immediately without timers, and unifies backdrop hit-testing,
 * native `cancel`/`close` synchronization, Live-morph demotion recovery, and `data-turbo-permanent` state.
 */

export const DIALOG_CLOSING_ATTR = 'data-closing';

/**
 * Symbol left on a `<dialog>` shown as a modal, removed when closed: state of the element itself, not of the module.
 * A morph moving an open dialog into a new container keeps the symbol (even if WebKit demotes it out of the top layer);
 * Turbo cached clones copy attributes, never symbols, so Back never reopens a cached copy.
 */
const SHOWN_AS_MODAL = Symbol.for('uxor.dialog.shownAsModal');

/**
 * Opens a `<dialog>` (as modal or non-modal) and resolves its entrance attribute before removing it so
 * CSS transitions run reliably across Chromium, Firefox, and WebKit. Closes first if the dialog is already
 * open in the opposite modality (e.g., demoted out of the top layer).
 */
export function openDialogWithTransition(dialog, enterAttr, { animate = true, modal = true, styleProp = 'opacity' } = {}) {
    if (dialog.open) {
        if (dialog.matches(':modal') === modal) {
            return;
        }
        dialog.close();
    }
    dialog.toggleAttribute(enterAttr, animate);
    modal ? dialog.showModal() : dialog.show();
    if (animate) {
        getComputedStyle(dialog)[styleProp];
        dialog.removeAttribute(enterAttr);
    }
}

/** Clears entrance and closing attributes on a `<dialog>`. */
export function clearDialogTransition(dialog, enterAttr) {
    dialog.removeAttribute(DIALOG_CLOSING_ATTR);
    dialog.removeAttribute(enterAttr);
}

/**
 * Marks `dialog` as closing (`data-closing`) and returns the panel and `::backdrop` Web Animations to await.
 * Returns an empty list when the dialog is closed or `prefers-reduced-motion: reduce` disables transitions.
 */
export function startDialogExit(dialog, properties = ['opacity', 'scale']) {
    if (!dialog.open) {
        return [];
    }
    dialog.setAttribute(DIALOG_CLOSING_ATTR, '');
    return dialog.getAnimations({ subtree: true }).filter((animation) => {
        const pseudo = animation.effect?.pseudoElement;
        if ('::backdrop' === pseudo) {
            return 'background-color' === animation.transitionProperty;
        }
        return animation.effect?.target === dialog && !pseudo && properties.includes(animation.transitionProperty);
    });
}

/**
 * Closes `dialog` after its exit animations settle, or synchronously when none run.
 * Returns a Promise token (or null when closed synchronously) that callers can compare against a stored
 * handle via `isCurrent(token)` so a newer open cancels an in-flight close cleanly.
 */
export function closeDialogWithTransition(dialog, properties, onFinish, isCurrent) {
    const fades = startDialogExit(dialog, properties);
    if (0 === fades.length) {
        onFinish();
        return null;
    }
    const token = Promise.allSettled(fades.map((fade) => fade.finished)).then(() => {
        if (isCurrent(token)) {
            onFinish();
        }
    });
    return token;
}

/** Whether a pointer/mouse event targets `dialog` itself strictly outside its border box (the `::backdrop`). */
export function isOutsideDialog(dialog, event) {
    if (event.target !== dialog || !dialog.matches(':modal')) {
        return false;
    }
    const { left, right, top, bottom } = dialog.getBoundingClientRect();
    return event.clientX < left || event.clientX > right || event.clientY < top || event.clientY > bottom;
}

/**
 * Base Stimulus controller for native `<dialog>` overlays (`modal`, `drawer`, `command-palette`, `confirm-dialog`).
 * Subclasses override `dialogConfig()` and optional hooks (`beforeDialogOpen`, `afterDialogOpen`, `afterDialogClose`,
 * `onDialogDismiss`, `beforeDialogCacheClose`).
 */
export class DialogController extends Controller {
    #wasOpen = null;
    #closing = null;
    #pointerDownOutside = false;
    #boundDialog = null;

    dialogConfig() {
        return {
            dialog: () => (this.hasDialogTarget ? this.dialogTarget : null),
            triggers: () => this.triggerTargets ?? [],
            initialOpen: () => Boolean(this.openValue),
            modal: () => true,
            enterAttr: 'data-dialog-enter',
            styleProp: 'opacity',
            exitProperties: ['opacity', 'scale'],
        };
    }

    get isDialogClosing() {
        return null !== this.#closing;
    }

    get isDialogOpen() {
        const dialog = this.#dialog();
        return Boolean(dialog?.open) && null === this.#closing;
    }

    connect() {
        const dialog = this.#dialog();
        if (!dialog) {
            return;
        }
        if (dialog.hasAttribute(DIALOG_CLOSING_ATTR)) {
            this.closeDialogNow();
        }
        const config = this.dialogConfig();
        const modal = this.#isModal();
        const demoted = dialog.open && modal && !dialog.matches(':modal');
        const moved = Boolean(config.reopenIfMoved) && demoted && true === dialog[SHOWN_AS_MODAL];
        if (null === this.#wasOpen && (demoted || (!modal && dialog.open) || (!config.reopenIfMoved && dialog.open))) {
            this.closeDialogNow();
        }
        if (this.#wasOpen ?? (config.initialOpen?.() || moved)) {
            this.openDialog(false);
        } else if (dialog.open) {
            this.#syncTriggers(true);
            this.afterDialogOpen?.(false);
        }
        this.#bindDialog(dialog);
    }

    disconnect() {
        const dialog = this.#boundDialog ?? this.#dialog();
        this.#unbindDialog();
        this.#wasOpen = Boolean(dialog?.open) && null === this.#closing;
        this.#closing = null;
        this.#pointerDownOutside = false;
        if (dialog?.open) {
            this.closeDialogNow();
        }
    }

    dialogTargetConnected(dialog) {
        if (dialog === this.#dialog()) {
            this.#bindDialog(dialog);
        }
    }

    dialogTargetDisconnected(dialog) {
        if (dialog === this.#boundDialog) {
            this.#unbindDialog();
        }
    }

    open() {
        this.openDialog(true);
    }

    close() {
        const dialog = this.#dialog();
        if (!dialog || !dialog.open || null !== this.#closing) {
            return;
        }
        const config = this.dialogConfig();
        this.#closing = closeDialogWithTransition(
            dialog,
            config.exitProperties ?? ['opacity', 'scale'],
            () => this.closeDialogNow(),
            (token) => this.#closing === token,
        );
    }

    openDialog(animate = true) {
        const dialog = this.#dialog();
        if (!dialog) {
            return;
        }
        this.#bindDialog(dialog);
        const config = this.dialogConfig();
        this.#cancelClose(dialog, config.enterAttr);
        this.beforeDialogOpen?.(animate);
        const modal = this.#isModal();
        openDialogWithTransition(dialog, config.enterAttr, {
            animate,
            modal,
            styleProp: config.styleProp ?? 'opacity',
        });
        if (modal) {
            dialog[SHOWN_AS_MODAL] = true;
        }
        this.#syncTriggers(true);
        this.afterDialogOpen?.(animate);
    }

    closeDialogNow() {
        const dialog = this.#dialog() ?? this.#boundDialog;
        if (!dialog) {
            this.#closing = null;
            return;
        }
        const wasOpen = dialog.open;
        this.#cancelClose(dialog, this.dialogConfig().enterAttr);
        if (wasOpen) {
            dialog.close();
        }
        this.#finishClose(dialog);
    }

    handleEscape(event) {
        if (event.isComposing || event.defaultPrevented) {
            return;
        }
        const dialog = this.#dialog();
        if (!dialog?.open) {
            return;
        }
        event.preventDefault();
        this.#requestDismiss();
    }

    closeOnClickOutside(event) {
        const dialog = this.#dialog();
        if (!dialog) {
            return;
        }
        const downOk = this.#pointerDownOutside || 0 === event.detail;
        this.#pointerDownOutside = false;
        if (downOk && isOutsideDialog(dialog, event)) {
            this.#requestDismiss();
        }
    }

    #requestDismiss() {
        if (this.onDialogDismiss) {
            this.onDialogDismiss();
        } else {
            this.close();
        }
    }

    #finishClose(dialog) {
        this.#cancelClose(dialog, this.dialogConfig().enterAttr);
        delete dialog[SHOWN_AS_MODAL];
        this.#syncTriggers(false);
        this.afterDialogClose?.();
    }

    #cancelClose(dialog, enterAttr) {
        this.#closing = null;
        clearDialogTransition(dialog, enterAttr);
    }

    #syncTriggers(expanded) {
        const value = String(expanded);
        for (const trigger of this.dialogConfig().triggers?.() ?? []) {
            trigger.setAttribute('aria-expanded', value);
        }
    }

    #dialog() {
        return this.dialogConfig().dialog();
    }

    #isModal() {
        const cfg = this.dialogConfig();
        return cfg.modal ? cfg.modal() : true;
    }

    #onPointerDown = (event) => {
        const dialog = this.#dialog();
        this.#pointerDownOutside = Boolean(dialog && isOutsideDialog(dialog, event));
    };

    #onCancel = (event) => {
        if (event.defaultPrevented) {
            return;
        }
        event.preventDefault();
        this.#requestDismiss();
    };

    #onClose = () => {
        const dialog = this.#dialog() ?? this.#boundDialog;
        if (dialog && !dialog.open) {
            this.#finishClose(dialog);
        }
    };

    #onBeforeCache = () => {
        const dialog = this.#dialog();
        if (dialog?.open && !isKeptOnCache(this.element)) {
            this.beforeDialogCacheClose?.();
            this.closeDialogNow();
        }
    };

    #bindDialog(dialog) {
        if (this.#boundDialog === dialog) {
            return;
        }
        this.#unbindDialog();
        this.#boundDialog = dialog;
        dialog.addEventListener('pointerdown', this.#onPointerDown);
        dialog.addEventListener('cancel', this.#onCancel);
        dialog.addEventListener('close', this.#onClose);
        document.addEventListener('turbo:before-cache', this.#onBeforeCache);
    }

    #unbindDialog() {
        if (!this.#boundDialog) {
            return;
        }
        this.#boundDialog.removeEventListener('pointerdown', this.#onPointerDown);
        this.#boundDialog.removeEventListener('cancel', this.#onCancel);
        this.#boundDialog.removeEventListener('close', this.#onClose);
        document.removeEventListener('turbo:before-cache', this.#onBeforeCache);
        this.#boundDialog = null;
    }
}
