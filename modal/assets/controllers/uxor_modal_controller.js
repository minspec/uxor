import { DialogController } from '../lib/uxor-dialog.js';

/**
 * Opens a `Modal`, a native `<dialog>` overlay coordinated through `DialogController` (`dialog/assets/lib/uxor-dialog.js`).
 */
export default class extends DialogController {
    static targets = ['trigger', 'modal'];
    static values = { open: Boolean };

    dialogConfig() {
        return {
            dialog: () => (this.hasModalTarget ? this.modalTarget : null),
            triggers: () => this.triggerTargets,
            initialOpen: () => this.openValue,
            enterAttr: 'data-modal-enter',
            exitProperties: ['opacity', 'scale'],
            reopenIfMoved: true,
        };
    }
}
