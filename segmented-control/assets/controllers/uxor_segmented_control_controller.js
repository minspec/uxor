import { Controller } from '@hotwired/stimulus';

/**
 * An exclusive pill switcher following the WAI-ARIA radiogroup pattern: roving `tabindex`, arrow-key
 * navigation (RTL-aware), optional hidden `<input>` synchronization for form submission and reset,
 * disabled-item recovery, and a `uxor-segmented-control:change` event (`detail: { value }`).
 *
 * The server-rendered default stays in the `value` Stimulus attribute so Live re-renders and `form.reset()`
 * (including `uxor-form-reset` after Turbo Back) always know the initial value, while the live selection
 * lives in `#value` and on the items' `data-state` attributes (preserved by Turbo snapshots).
 *
 * @target item  Each option button (`role="radio"`, `data-value`).
 * @target input Optional hidden `<input>` holding the selected value when `name` is set.
 * @value  value The server-rendered default option value.
 * @action select Selects the clicked item.
 * @action keydown Moves selection across enabled items with Arrow keys, Home, and End.
 */
export default class extends Controller {
    static targets = ['item', 'input'];
    static values = { value: String };

    #connected = false;
    #value = '';
    #form = null;
    #disabledObserver = null;
    #resetTimeouts = new Set();

    connect() {
        this.#connected = true;
        this.#form = this.#owningForm();
        this.#disabledObserver = new MutationObserver(() => this.#recoverSelection());
        this.#disabledObserver.observe(this.element, { attributes: true, attributeFilter: ['disabled'], subtree: true });
        window.addEventListener('reset', this.#formReset);
        this.#apply(this.#initialValue(), false);
    }

    disconnect() {
        this.#connected = false;
        this.#disabledObserver?.disconnect();
        this.#disabledObserver = null;
        window.removeEventListener('reset', this.#formReset);
        this.#form = null;
        this.#resetTimeouts.forEach(clearTimeout);
        this.#resetTimeouts.clear();
    }

    valueValueChanged() {
        if (this.#connected) {
            this.#apply(this.#defaultValue(), false);
        }
    }

    itemTargetConnected() {
        if (this.#connected) {
            this.#recoverSelection();
        }
    }

    itemTargetDisconnected() {
        if (this.#connected) {
            this.#recoverSelection();
        }
    }

    select({ currentTarget }) {
        if (currentTarget.disabled) {
            return;
        }
        this.#apply(currentTarget.dataset.value ?? '', true);
    }

    keydown(event) {
        if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) {
            return;
        }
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

    #owningForm() {
        return this.hasInputTarget ? (this.inputTarget.form ?? this.element.closest('form')) : this.element.closest('form');
    }

    #enabledItems() {
        return this.itemTargets.filter((item) => !item.disabled);
    }

    #initialValue() {
        const items = this.#enabledItems();
        if (0 === items.length) {
            return '';
        }
        const active =
            items.find((item) => 'active' === item.dataset.state) ??
            (this.hasValueValue ? items.find((item) => item.dataset.value === this.valueValue) : undefined) ??
            items[0];
        return active.dataset.value ?? '';
    }

    #defaultValue() {
        const items = this.#enabledItems();
        if (0 === items.length) {
            return '';
        }
        const fallback = this.hasValueValue ? items.find((item) => item.dataset.value === this.valueValue) : undefined;
        return (fallback ?? items[0]).dataset.value ?? '';
    }

    #recoverSelection() {
        const items = this.#enabledItems();
        if (0 === items.length) {
            for (const item of this.itemTargets) {
                item.setAttribute('tabindex', '-1');
            }
            return;
        }
        if (!items.some((item) => item.dataset.value === this.#value)) {
            this.#apply(items[0].dataset.value ?? '', false);
            return;
        }
        this.#syncItems();
    }

    #formReset = (event) => {
        if (event.target !== this.#form || event.defaultPrevented) {
            return;
        }
        const previous = this.#value;
        const next = this.#defaultValue();
        this.#apply(next, false);
        if (next !== previous) {
            this.dispatch('change', { detail: { value: next, source: 'reset' } });
        }
        const timeout = setTimeout(() => {
            this.#resetTimeouts.delete(timeout);
            if (event.defaultPrevented && this.#connected) {
                this.#apply(previous, false);
            }
        });
        this.#resetTimeouts.add(timeout);
    };

    #apply(value, notify) {
        const changed = value !== this.#value;
        this.#value = value;
        this.#syncItems();
        if (this.hasInputTarget) {
            this.inputTarget.value = value;
            if (notify && changed) {
                this.inputTarget.dispatchEvent(new Event('input', { bubbles: true }));
                this.inputTarget.dispatchEvent(new Event('change', { bubbles: true }));
            }
        }
        if (notify && changed) {
            this.dispatch('change', { detail: { value } });
        }
    }

    #syncItems() {
        const enabled = this.#enabledItems();
        const stop = enabled.find((item) => item.dataset.value === this.#value) ?? enabled[0];
        for (const item of this.itemTargets) {
            const active = !item.disabled && item.dataset.value === this.#value;
            item.setAttribute('aria-checked', String(active));
            item.dataset.state = active ? 'active' : 'inactive';
            item.setAttribute('tabindex', item === stop ? '0' : '-1');
        }
    }
}
