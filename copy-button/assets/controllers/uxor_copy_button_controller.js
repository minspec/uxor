import { Controller } from '@hotwired/stimulus';

/**
 * Copies a literal `value` or the text/value of a `target` selector to the clipboard, swaps the copy icon
 * for a check icon, announces the result in an `aria-live="polite"` region, and resets cleanly on timeout
 * or before Turbo caches the page.
 *
 * @target iconCopy   The default copy icon, hidden while copied feedback is shown.
 * @target iconCopied The confirmation check icon, shown briefly after copying.
 * @target label      The optional visible button label.
 * @target status     The visually hidden live region announcing the copy result to screen readers.
 * @value  value      Literal text to copy when no target selector is used.
 * @value  target     CSS selector of an element whose `.value` or `.textContent` is copied.
 * @value  label      Default button label text.
 * @value  copiedLabel Feedback label and screen-reader announcement shown after copying.
 * @value  resetDelay Milliseconds before the button returns to its default state.
 * @action copy       Copies the text to the clipboard and shows feedback.
 * @action reset      Returns the button to its resting state (called on `turbo:before-cache`).
 */
export default class extends Controller {
    static targets = ['iconCopy', 'iconCopied', 'label', 'status'];
    static values = {
        value: String,
        target: String,
        label: { type: String, default: 'Copy' },
        copiedLabel: { type: String, default: 'Copied' },
        resetDelay: { type: Number, default: 2000 },
    };

    #timer = null;

    disconnect() {
        this.reset();
    }

    async copy() {
        const text = this.#resolveText();
        if ('' === text) {
            return;
        }
        try {
            if (navigator.clipboard?.writeText) {
                await navigator.clipboard.writeText(text);
            } else {
                const probe = document.createElement('textarea');
                probe.value = text;
                probe.setAttribute('readonly', '');
                probe.className = 'sr-only';
                document.body.append(probe);
                probe.select();
                document.execCommand?.('copy');
                probe.remove();
            }
            this.#showCopied();
        } catch {
            // Clipboard access denied by browser permissions: leave state unchanged.
        }
    }

    reset() {
        clearTimeout(this.#timer);
        this.#timer = null;
        this.element.removeAttribute('data-copied');
        if (this.hasIconCopyTarget) {
            this.iconCopyTarget.hidden = false;
        }
        if (this.hasIconCopiedTarget) {
            this.iconCopiedTarget.hidden = true;
        }
        if (this.hasLabelTarget) {
            this.labelTarget.textContent = this.labelValue;
        }
        if (this.hasStatusTarget) {
            this.statusTarget.textContent = '';
        }
    }

    #resolveText() {
        if (this.hasValueValue && '' !== this.valueValue) {
            return this.valueValue;
        }
        if (this.hasTargetValue && '' !== this.targetValue) {
            const source = document.querySelector(this.targetValue);
            if (!source) {
                return '';
            }
            if (source instanceof HTMLInputElement || source instanceof HTMLTextAreaElement || source instanceof HTMLSelectElement) {
                return source.value;
            }
            return (source.textContent ?? '').trim();
        }
        return '';
    }

    #showCopied() {
        clearTimeout(this.#timer);
        this.element.setAttribute('data-copied', '');
        if (this.hasIconCopyTarget) {
            this.iconCopyTarget.hidden = true;
        }
        if (this.hasIconCopiedTarget) {
            this.iconCopiedTarget.hidden = false;
        }
        if (this.hasLabelTarget) {
            this.labelTarget.textContent = this.copiedLabelValue;
        }
        if (this.hasStatusTarget) {
            this.statusTarget.textContent = this.copiedLabelValue;
        }
        this.#timer = setTimeout(() => this.reset(), Math.max(200, this.resetDelayValue));
    }
}
