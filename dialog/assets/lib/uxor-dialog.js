/**
 * Shared native `<dialog>` entrance and exit transition helpers for UXor overlay controllers (`modal`, `drawer`,
 * `command-palette`, `confirm-dialog`). Uses the Web Animations API so `prefers-reduced-motion: reduce` and
 * dialogs with no active exit transition close immediately without timers.
 */

export const DIALOG_CLOSING_ATTR = 'data-closing';

/**
 * Opens a closed `<dialog>` (as modal or non-modal) and resolves its entrance attribute before removing it so
 * CSS transitions run reliably across Chromium, Firefox, and WebKit.
 */
export function openDialogWithTransition(dialog, enterAttr, { animate = true, modal = true, styleProp = 'opacity' } = {}) {
    if (dialog.open) {
        return;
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
