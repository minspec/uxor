import { Controller } from '@hotwired/stimulus';
import { isCachedCopy, isKeptOnCache } from '../lib/uxor-turbo.js';

/**
 * Adds a show/hide visibility toggle and an optional 4-level strength indicator to a `PasswordInput`.
 * Resets the field back to `type="password"` before Turbo caches the page or on disconnect, and clears
 * any revealed password restored from a cached snapshot (for example, after a promoted Turbo Frame visit).
 *
 * @target input         The native password `<input>`.
 * @target toggle        The button switching visibility (`aria-pressed`, `aria-label`).
 * @target iconShow      The eye icon shown while the password is hidden.
 * @target iconHide      The eye-off icon shown while the password is visible.
 * @target strength      Optional wrapper whose `data-level` (`0`–`4`) drives the four strength bars.
 * @target strengthLabel Optional status text naming the current password strength.
 * @value  showLabel     Accessible label when the password is hidden.
 * @value  hideLabel     Accessible label when the password is visible.
 * @action toggle        Switches the input between `password` and `text`.
 * @action hide          Forces the input back to `password` (called on `turbo:before-cache`).
 * @action evaluate      Updates the optional strength meter as the user types.
 */
export default class extends Controller {
    static targets = ['input', 'toggle', 'iconShow', 'iconHide', 'strength', 'strengthLabel'];
    static values = {
        showLabel: { type: String, default: 'Show password' },
        hideLabel: { type: String, default: 'Hide password' },
    };

    connect() {
        if (isCachedCopy(this, 'data-uxor-password-revealed') && this.hasInputTarget) {
            this.inputTarget.value = '';
        }
        this.#setVisible(false);
        this.evaluate();
    }

    disconnect() {
        this.#setVisible(false);
    }

    toggle() {
        if (!this.hasInputTarget || this.inputTarget.disabled) {
            return;
        }
        const reveal = 'password' === this.inputTarget.type;
        this.#setVisible(reveal);
        this.inputTarget.focus({ preventScroll: true });
    }

    hide(event) {
        if ('turbo:before-cache' === event?.type && isKeptOnCache(this.element)) {
            return;
        }
        this.#setVisible(false);
    }

    evaluate() {
        if (!this.hasStrengthTarget || !this.hasInputTarget) {
            return;
        }
        const value = this.inputTarget.value;
        const level = this.#score(value);
        this.strengthTarget.dataset.level = String(level);
        if (this.hasStrengthLabelTarget) {
            this.strengthLabelTarget.textContent = ['', 'Weak', 'Fair', 'Good', 'Strong'][level];
        }
    }

    #setVisible(visible) {
        this.element.toggleAttribute('data-uxor-password-revealed', visible);
        if (this.hasInputTarget) {
            this.inputTarget.type = visible ? 'text' : 'password';
        }
        if (this.hasToggleTarget) {
            this.toggleTarget.setAttribute('aria-pressed', String(visible));
            this.toggleTarget.setAttribute('aria-label', visible ? this.hideLabelValue : this.showLabelValue);
        }
        if (this.hasIconShowTarget) {
            this.iconShowTarget.hidden = visible;
        }
        if (this.hasIconHideTarget) {
            this.iconHideTarget.hidden = !visible;
        }
    }

    #score(value) {
        if (!value) {
            return 0;
        }
        let points = 0;
        if (value.length >= 8) {
            points++;
        }
        if (value.length >= 12) {
            points++;
        }
        if (/[a-z]/.test(value) && /[A-Z]/.test(value)) {
            points++;
        }
        if (/\d/.test(value)) {
            points++;
        }
        if (/[^a-zA-Z0-9]/.test(value)) {
            points++;
        }
        if (value.length < 8) {
            return 1;
        }
        return Math.min(4, Math.max(1, points - 1));
    }
}
