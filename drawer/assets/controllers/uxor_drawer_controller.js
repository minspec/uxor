import { DialogController } from '../lib/uxor-dialog.js';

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
 * @action handleEscape        Closes the drawer on unmodified, non-composing Escape.
 * @action closeOnClickOutside Closes the drawer when its backdrop is clicked.
 */
export default class extends DialogController {
    static targets = ['trigger', 'dialog'];
    static values = { open: Boolean, modal: { type: Boolean, default: true } };

    dialogConfig() {
        return {
            dialog: () => (this.hasDialogTarget ? this.dialogTarget : null),
            triggers: () => this.triggerTargets,
            initialOpen: () => this.openValue,
            modal: () => this.modalValue,
            enterAttr: 'data-drawer-enter',
            styleProp: 'translate',
            exitProperties: ['translate', 'opacity'],
        };
    }
}
