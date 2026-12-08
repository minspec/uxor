import { Controller } from '@hotwired/stimulus';
import {
    DIALOG_CLOSING_ATTR,
    clearDialogTransition,
    closeDialogWithTransition,
    openDialogWithTransition,
} from '../lib/uxor-dialog.js';
import { isKeptOnCache } from '../lib/uxor-turbo.js';

const ENTER = 'data-palette-enter';

/**
 * A keyboard-first `Cmd+K` / `Ctrl+K` command dialog built on native `<dialog>`: instant client-side filtering
 * across grouped items (`data-keywords` + text), ArrowUp/ArrowDown/Home/End/Enter navigation, empty-state toggle,
 * smooth enter/exit transitions, and Turbo cache cleanup.
 *
 * @target dialog  The native `<dialog>` element.
 * @target trigger Optional trigger button kept in sync via `aria-expanded`.
 * @target input   The search `<input>` filtering visible commands.
 * @target group   Each command group hidden automatically when all of its items are filtered out.
 * @target item    Each selectable command (`a` or `button`).
 * @target empty   The empty-state message shown when no items match the query.
 * @value  open    Whether the palette opens on connect.
 * @value  shortcut Whether `Cmd+K` / `Ctrl+K` toggles the palette globally.
 * @action open    Opens the dialog, resets the search input, and focuses it.
 * @action close   Closes the dialog with a smooth transition.
 * @action filter  Filters items and groups against the search input value.
 * @action keydown Handles ArrowUp, ArrowDown, Home, End, and Enter inside the palette.
 * @action handleShortcut Handles `Cmd+K` / `Ctrl+K` on `document`.
 * @action closeOnClickOutside Closes when clicking the backdrop outside the dialog panel.
 */
export default class extends Controller {
    static targets = ['dialog', 'trigger', 'input', 'group', 'item', 'empty'];
    static values = {
        open: Boolean,
        shortcut: { type: Boolean, default: true },
    };

    #closing = null;
    #activeIndex = 0;

    connect() {
        document.addEventListener('turbo:before-cache', this.#beforeCache);
        this.#ensureItemIds();
        if (this.dialogTarget.open || this.dialogTarget.hasAttribute(DIALOG_CLOSING_ATTR)) {
            this.#closeNow();
        }
        if (this.openValue) {
            this.#show(false);
        }
    }

    disconnect() {
        document.removeEventListener('turbo:before-cache', this.#beforeCache);
        if (this.hasDialogTarget && this.dialogTarget.open) {
            this.#closeNow();
        }
    }

    handleShortcut(event) {
        if (!this.shortcutValue || (!event.metaKey && !event.ctrlKey) || event.altKey || event.shiftKey) {
            return;
        }
        if ('k' !== event.key.toLowerCase()) {
            return;
        }
        event.preventDefault();
        this.dialogTarget.open ? this.close() : this.open();
    }

    open() {
        this.#show(true);
    }

    close() {
        if (this.#closing) {
            return;
        }
        const finish = () => this.#closeNow();
        this.#closing = closeDialogWithTransition(this.dialogTarget, ['opacity', 'scale'], finish, (t) => this.#closing === t);
    }

    closeOnClickOutside(event) {
        if (event.target === this.dialogTarget) {
            this.close();
        }
    }

    filter() {
        const query = (this.hasInputTarget ? this.inputTarget.value : '').trim().toLowerCase();
        const terms = query ? query.split(/\s+/) : [];
        let visibleCount = 0;

        for (const item of this.itemTargets) {
            const haystack = `${item.textContent ?? ''} ${item.dataset.keywords ?? ''}`.toLowerCase();
            const match = terms.every((term) => haystack.includes(term));
            item.hidden = !match;
            if (match) {
                visibleCount++;
            }
        }

        for (const group of this.groupTargets) {
            const hasVisible = [...group.querySelectorAll('[data-uxor-command-palette-target="item"]')].some((item) => !item.hidden);
            group.hidden = !hasVisible;
        }

        if (this.hasEmptyTarget) {
            this.emptyTarget.hidden = visibleCount > 0;
        }

        this.#setActive(0);
    }

    keydown(event) {
        const visible = this.#visibleItems();
        if (0 === visible.length) {
            return;
        }
        switch (event.key) {
            case 'ArrowDown':
                event.preventDefault();
                this.#setActive(this.#activeIndex + 1);
                break;
            case 'ArrowUp':
                event.preventDefault();
                this.#setActive(this.#activeIndex - 1);
                break;
            case 'Home':
                event.preventDefault();
                this.#setActive(0);
                break;
            case 'End':
                event.preventDefault();
                this.#setActive(visible.length - 1);
                break;
            case 'Enter': {
                const current = visible[this.#activeIndex];
                if (current && document.activeElement === this.inputTarget) {
                    event.preventDefault();
                    this.#closeNow();
                    current.click();
                }
                break;
            }
        }
    }

    #show(animate) {
        this.#cancelClose();
        this.#ensureItemIds();
        if (this.hasInputTarget) {
            this.inputTarget.value = '';
            this.inputTarget.setAttribute('aria-expanded', 'true');
        }
        this.filter();
        openDialogWithTransition(this.dialogTarget, ENTER, { animate });
        if (this.hasTriggerTarget) {
            this.triggerTarget.setAttribute('aria-expanded', 'true');
        }
        if (this.hasInputTarget) {
            this.inputTarget.focus();
        }
    }

    #ensureItemIds() {
        const prefix = this.dialogTarget.id || 'command-palette';
        this.itemTargets.forEach((item, index) => {
            if (!item.id) {
                item.id = `${prefix}-option-${index + 1}`;
            }
        });
    }

    #visibleItems() {
        return this.itemTargets.filter((item) => !item.hidden);
    }

    #setActive(index) {
        const visible = this.#visibleItems();
        for (const item of this.itemTargets) {
            item.removeAttribute('data-active');
            item.setAttribute('aria-selected', 'false');
        }
        if (0 === visible.length) {
            this.#activeIndex = 0;
            if (this.hasInputTarget) {
                this.inputTarget.removeAttribute('aria-activedescendant');
            }
            return;
        }
        this.#ensureItemIds();
        this.#activeIndex = ((index % visible.length) + visible.length) % visible.length;
        const active = visible[this.#activeIndex];
        active.setAttribute('data-active', '');
        active.setAttribute('aria-selected', 'true');
        if (this.hasInputTarget) {
            this.inputTarget.setAttribute('aria-activedescendant', active.id);
        }
        active.scrollIntoView?.({ block: 'nearest' });
    }

    #cancelClose() {
        this.#closing = null;
        clearDialogTransition(this.dialogTarget, ENTER);
    }

    #closeNow() {
        this.dialogTarget.close();
        this.#cancelClose();
        if (this.hasInputTarget) {
            this.inputTarget.value = '';
            this.filter();
            this.inputTarget.setAttribute('aria-expanded', 'false');
            this.inputTarget.removeAttribute('aria-activedescendant');
        }
        if (this.hasTriggerTarget) {
            this.triggerTarget.setAttribute('aria-expanded', 'false');
        }
    }

    #beforeCache = () => {
        if (this.dialogTarget.open && !isKeptOnCache(this.element)) {
            this.#closeNow();
        }
    };
}
