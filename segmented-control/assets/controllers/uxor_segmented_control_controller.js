import { Controller } from '@hotwired/stimulus';

/**
 * An exclusive pill switcher following the WAI-ARIA radiogroup pattern: roving `tabindex`, arrow-key
 * navigation (RTL-aware), optional hidden `<input>` synchronization for form submission, and a
 * `uxor-segmented-control:change` event (`detail: { value }`).
 *
 * @target item  Each option button (`role="radio"`, `data-value`).
 * @target input Optional hidden `<input>` holding the selected value when `name` is set.
 * @value  value The currently selected item value.
 * @action select Selects the clicked item.
 * @action keydown Moves selection across enabled items with Arrow keys, Home, and End.
 */
export default class extends Controller {
    static targets = ['item', 'input'];
    static values = { value: String };

    connect() {
        const items = this.#enabledItems();
        if (0 === items.length) {
            return;
        }
        const active = items.find((item) => item.dataset.value === this.valueValue) ?? items[0];
        this.#apply(active.dataset.value ?? '', false);
    }

    select({ currentTarget }) {
        if (currentTarget.disabled) {
            return;
        }
        this.#apply(currentTarget.dataset.value ?? '', true);
    }

    keydown(event) {
        const items = this.#enabledItems();
        const index = items.indexOf(event.currentTarget);
        if (-1 === index) {
            return;
        }
        const rtl = 'rtl' === getComputedStyle(this.element).direction;
        const forward = rtl ? 'ArrowLeft' : 'ArrowRight';
        const backward = rtl ? 'ArrowRight' : 'ArrowLeft';
        let next;
        if (event.key === forward || 'ArrowDown' === event.key) {
            next = index + 1;
        } else if (event.key === backward || 'ArrowUp' === event.key) {
            next = index - 1;
        } else if ('Home' === event.key) {
            next = 0;
        } else if ('End' === event.key) {
            next = items.length - 1;
        } else {
            return;
        }
        event.preventDefault();
        const target = items[(next + items.length) % items.length];
        this.#apply(target.dataset.value ?? '', true);
        target.focus();
    }

    #enabledItems() {
        return this.itemTargets.filter((item) => !item.disabled);
    }

    #apply(value, notify) {
        const changed = value !== this.valueValue;
        this.valueValue = value;
        for (const item of this.itemTargets) {
            const active = item.dataset.value === value;
            item.setAttribute('aria-checked', String(active));
            item.dataset.state = active ? 'active' : 'inactive';
            item.setAttribute('tabindex', active ? '0' : '-1');
        }
        if (this.hasInputTarget) {
            this.inputTarget.value = value;
            if (notify && changed) {
                this.inputTarget.dispatchEvent(new Event('change', { bubbles: true }));
            }
        }
        if (notify && changed) {
            this.dispatch('change', { detail: { value } });
        }
    }
}
