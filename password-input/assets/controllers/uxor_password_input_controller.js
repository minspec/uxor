import { Controller } from '@hotwired/stimulus';
import { isCachedCopy, isPromotedFrameCache } from '../lib/uxor-turbo.js';

/**
 * Adds a show/hide visibility toggle and an optional 4-level strength indicator to a `PasswordInput`.
 * Re-masks on form `submit` (preventing plaintext autofill history), resets on `form.reset()`, re-masks
 * before Turbo caches the page, and clears any revealed password restored from a cached snapshot (such
 * as a promoted Turbo Frame visit).
 *
 * @target input         The native password `<input>`.
 * @target toggle        The button switching visibility via `aria-label`.
 * @target iconShow      The eye icon shown while the password is hidden.
 * @target iconHide      The eye-off icon shown while the password is visible.
 * @target strength      Optional wrapper whose `data-level` (`0`–`4`) drives the four strength bars.
 * @target strengthLabel Optional status text naming the current password strength (`aria-describedby`).
 * @value  showLabel      Accessible label when the password is hidden.
 * @value  hideLabel      Accessible label when the password is visible.
 * @value  strengthLabels Five localized labels for levels 0–4.
 * @action toggle        Switches the input between `password` and `text` without stealing focus.
 * @action hide          Forces the input back to `password` (called on `turbo:before-cache`).
 * @action evaluate      Updates the optional strength meter as the user types.
 */
export default class extends Controller {
    static targets = ['input', 'toggle', 'iconShow', 'iconHide', 'strength', 'strengthLabel'];
    static values = {
        showLabel: { type: String, default: 'Show password' },
        hideLabel: { type: String, default: 'Hide password' },
        strengthLabels: { type: Array, default: ['', 'Weak', 'Fair', 'Good', 'Strong'] },
    };

    connect() {
        const cached = isCachedCopy(this, 'data-uxor-password-revealed');
        if (cached && this.hasInputTarget) {
            this.inputTarget.value = '';
        }
        this.#setVisible(false);
        this.evaluate();
        window.addEventListener('submit', this.#onFormSubmit, true);
        window.addEventListener('reset', this.#onFormReset);
        window.addEventListener('pagehide', this.#onPageHide);
        window.addEventListener('pageshow', this.#onPageShow);
    }

    disconnect() {
        window.removeEventListener('submit', this.#onFormSubmit, true);
        window.removeEventListener('reset', this.#onFormReset);
        window.removeEventListener('pagehide', this.#onPageHide);
        window.removeEventListener('pageshow', this.#onPageShow);
        this.#setVisible(false);
    }

    toggle() {
        if (!this.hasInputTarget || this.inputTarget.disabled) {
            return;
        }
        this.#setVisible('password' === this.inputTarget.type);
    }

    hide(event) {
        if ('turbo:before-cache' === event?.type && isPromotedFrameCache()) {
            return;
        }
        this.#setVisible(false);
    }

    evaluate() {
        if (!this.hasStrengthTarget || !this.hasInputTarget) {
            return;
        }
        const level = this.#score(this.inputTarget.value);
        this.strengthTarget.dataset.level = String(level);
        if (this.hasStrengthLabelTarget) {
            const labels = this.strengthLabelsValue;
            this.strengthLabelTarget.textContent = String(labels[level] ?? '');
        }
    }

    #onFormSubmit = (event) => {
        if (this.hasInputTarget && this.inputTarget.form && event.target === this.inputTarget.form) {
            this.#setVisible(false);
        }
    };

    #onFormReset = (event) => {
        if (!this.hasInputTarget || !this.inputTarget.form || event.target !== this.inputTarget.form) {
            return;
        }
        queueMicrotask(() => {
            if (!event.defaultPrevented && this.element.isConnected) {
                this.#setVisible(false);
                this.evaluate();
            }
        });
    };

    #onPageHide = () => {
        this.#clearRevealedSecret();
    };

    #onPageShow = (event) => {
        if (event.persisted) {
            this.#clearRevealedSecret();
        }
    };

    #clearRevealedSecret() {
        if (this.element.hasAttribute('data-uxor-password-revealed') && this.hasInputTarget) {
            this.inputTarget.value = '';
        }
        this.#setVisible(false);
        this.evaluate();
    }

    #setVisible(visible) {
        this.element.toggleAttribute('data-uxor-password-revealed', visible);
        if (this.hasInputTarget) {
            this.inputTarget.type = visible ? 'text' : 'password';
        }
        if (this.hasToggleTarget) {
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
