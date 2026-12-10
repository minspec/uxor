import { DialogController } from '../lib/uxor-dialog.js';

/**
 * A keyboard-first `Cmd+K` / `Ctrl+K` command dialog extending `DialogController` with WAI-ARIA Editable
 * Combobox (`role="combobox"`, `aria-activedescendant`, `role="listbox"`), instant client-side filtering
 * across grouped items (`data-keywords` + text), click-to-close activation, and modal-safe shortcuts.
 *
 * @target dialog  The native `<dialog>` element.
 * @target trigger Optional trigger buttons kept in sync via `aria-expanded`.
 * @target input   The combobox search `<input>` filtering visible commands.
 * @target listbox The `role="listbox"` wrapper holding option groups.
 * @target group   Each command group hidden automatically when all of its items are filtered out.
 * @target item    Each selectable command (`a` or `button`, `tabindex="-1"`).
 * @target empty   The polite status message shown outside the listbox when no items match.
 * @value  open    Whether the palette opens on connect.
 * @value  shortcut Whether `Cmd+K` / `Ctrl+K` toggles the palette globally.
 * @action open    Opens the dialog, resets the filter, and focuses the search input.
 * @action close   Closes the dialog with a smooth transition.
 * @action filter  Filters items and groups against the search input value.
 * @action keydown Handles unmodified ArrowUp, ArrowDown, and Enter without hijacking input editing.
 * @action selectItem Closes the palette when an enabled item is activated by pointer.
 * @action handleShortcut Handles `Cmd+K` / `Ctrl+K` on `document` when no other modal or handler claimed it.
 * @action handleEscape Closes on unmodified, non-composing Escape.
 * @action closeOnClickOutside Closes when clicking strictly outside the dialog border box.
 */
export default class extends DialogController {
    static targets = ['dialog', 'trigger', 'input', 'listbox', 'group', 'item', 'empty'];
    static values = {
        open: Boolean,
        shortcut: { type: Boolean, default: true },
    };

    #activeIndex = 0;
    #nextOptionSeq = 0;

    dialogConfig() {
        return { ...super.dialogConfig(), enterAttr: 'data-palette-enter' };
    }

    connect() {
        this.#ensureItemIds();
        super.connect();
    }

    handleShortcut(event) {
        if (
            !this.shortcutValue ||
            event.defaultPrevented ||
            event.isComposing ||
            (!event.metaKey && !event.ctrlKey) ||
            event.altKey ||
            event.shiftKey ||
            'k' !== event.key.toLowerCase()
        ) {
            return;
        }
        const activeModal = document.querySelector('dialog:modal');
        if (activeModal && activeModal !== this.dialogTarget) {
            return;
        }
        event.preventDefault();
        this.isDialogOpen ? this.close() : this.open();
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

        if (this.hasListboxTarget) {
            this.listboxTarget.hidden = 0 === visibleCount;
        }
        if (this.hasEmptyTarget) {
            this.emptyTarget.hidden = visibleCount > 0;
        }

        this.#setActive(0);
    }

    selectItem(event) {
        const item = event.currentTarget;
        if (item.disabled || 'true' === item.getAttribute('aria-disabled')) {
            event.preventDefault();
            event.stopImmediatePropagation();
            return;
        }
        this.closeDialogNow();
    }

    keydown(event) {
        if (event.isComposing || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) {
            return;
        }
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
            case 'Enter': {
                const current = visible[this.#activeIndex];
                if (current && document.activeElement === this.inputTarget) {
                    event.preventDefault();
                    this.closeDialogNow();
                    current.click();
                }
                break;
            }
        }
    }

    beforeDialogOpen() {
        this.#ensureItemIds();
        if (this.hasInputTarget) {
            this.inputTarget.value = '';
            this.inputTarget.setAttribute('aria-expanded', 'true');
        }
        this.filter();
    }

    afterDialogOpen() {
        if (this.hasInputTarget) {
            this.inputTarget.focus({ preventScroll: true });
        }
    }

    afterDialogClose() {
        this.#resetFilter();
        if (this.hasInputTarget) {
            this.inputTarget.setAttribute('aria-expanded', 'false');
            this.inputTarget.removeAttribute('aria-activedescendant');
        }
    }

    #resetFilter() {
        if (this.hasInputTarget) {
            this.inputTarget.value = '';
        }
        for (const item of this.itemTargets) {
            item.hidden = false;
            item.removeAttribute('data-active');
            item.setAttribute('aria-selected', 'false');
        }
        for (const group of this.groupTargets) {
            group.hidden = false;
        }
        if (this.hasListboxTarget) {
            this.listboxTarget.hidden = false;
        }
        if (this.hasEmptyTarget) {
            this.emptyTarget.hidden = true;
        }
        this.#activeIndex = 0;
    }

    #ensureItemIds() {
        const prefix = this.dialogTarget?.id || 'command-palette';
        for (const item of this.itemTargets) {
            if (item.id) {
                continue;
            }
            let candidate;
            do {
                candidate = `${prefix}-option-${++this.#nextOptionSeq}`;
            } while (document.getElementById(candidate));
            item.id = candidate;
        }
    }

    #visibleItems() {
        return this.itemTargets.filter((item) => !item.hidden && !item.disabled && 'true' !== item.getAttribute('aria-disabled'));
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
}
