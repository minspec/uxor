import { Controller } from '@hotwired/stimulus';
import { isCachedCopy, isKeptOnCache, isPermanent } from '../lib/uxor-turbo.js';

/**
 * Copies a literal `value` or the text/value of a `target` selector to the clipboard, swaps icons and labels
 * without clobbering custom button markup, announces the result in an `aria-live="polite"` region, and resets
 * cleanly on timeout, disconnect, or Turbo cache restoration (including promoted Turbo Frame snapshots).
 *
 * @target iconCopy     The default copy icon, hidden while copied feedback is shown.
 * @target iconCopied   The confirmation check icon, shown briefly after copying.
 * @target labelDefault The default button label (preserves custom `{% block content %}` markup).
 * @target labelCopied  The feedback label shown briefly after copying.
 * @target status       The visually hidden live region announcing the copy result to screen readers.
 * @value  value        Literal text to copy when no target selector is used.
 * @value  target       CSS selector matching exactly one element whose `.value` or `.textContent` is copied (fails closed if ambiguous).
 * @value  label        Default button label text.
 * @value  copiedLabel  Feedback label and screen-reader announcement shown after copying.
 * @value  resetDelay   Milliseconds before the button returns to its default state.
 * @action copy         Copies the text to the clipboard and shows feedback.
 * @action reset        Returns the button to its resting state (called on `turbo:before-cache`).
 */
export default class extends Controller {
    static targets = ['iconCopy', 'iconCopied', 'labelDefault', 'labelCopied', 'status'];
    static values = {
        value: String,
        target: String,
        label: { type: String, default: 'Copy' },
        copiedLabel: { type: String, default: 'Copied' },
        resetDelay: { type: Number, default: 2000 },
    };

    #timer = null;
    #run = 0;

    connect() {
        if (isCachedCopy(this, 'data-copied') && !isPermanent(this.element)) {
            this.#resetNow();
        }
    }

    disconnect() {
        this.#run++;
        if (!isPermanent(this.element)) {
            this.#resetNow();
        }
    }

    async copy() {
        const run = ++this.#run;
        let text = '';
        try {
            text = this.#resolveText();
        } catch {
            return;
        }
        if ('' === text) {
            return;
        }
        let copied = false;
        try {
            if (navigator.clipboard?.writeText) {
                await navigator.clipboard.writeText(text);
                copied = true;
            }
        } catch {
            copied = false;
        }
        if (run !== this.#run || !this.element.isConnected) {
            return;
        }
        if (!copied) {
            copied = this.#fallbackCopy(text);
        }
        if (copied && run === this.#run && this.element.isConnected) {
            this.#showCopied(run);
        }
    }

    reset(event) {
        if ('turbo:before-cache' === event?.type && isKeptOnCache(this.element)) {
            return;
        }
        this.#run++;
        this.#resetNow();
    }

    #resetNow() {
        clearTimeout(this.#timer);
        this.#timer = null;
        this.element.removeAttribute('data-copied');
        if (this.hasIconCopyTarget) {
            this.iconCopyTarget.hidden = false;
        }
        if (this.hasIconCopiedTarget) {
            this.iconCopiedTarget.hidden = true;
        }
        if (this.hasLabelDefaultTarget) {
            this.labelDefaultTarget.hidden = false;
        }
        if (this.hasLabelCopiedTarget) {
            this.labelCopiedTarget.hidden = true;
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
            const root = this.element.getRootNode();
            if (!(root instanceof Document || root instanceof ShadowRoot)) {
                return '';
            }
            const matches = root.querySelectorAll(this.targetValue);
            if (1 !== matches.length) {
                return '';
            }
            const source = matches[0];
            if (source instanceof HTMLInputElement || source instanceof HTMLTextAreaElement || source instanceof HTMLSelectElement) {
                return source.value;
            }
            return (source.textContent ?? '').trim();
        }
        return '';
    }

    #fallbackCopy(text) {
        const host = this.element.closest('dialog') ?? document.body;
        const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
        const probe = document.createElement('textarea');
        probe.value = text;
        probe.setAttribute('readonly', '');
        probe.className = 'sr-only';
        try {
            host.append(probe);
            probe.select();
            return true === document.execCommand?.('copy');
        } catch {
            return false;
        } finally {
            probe.remove();
            previousFocus?.focus?.({ preventScroll: true });
        }
    }

    #showCopied(run) {
        clearTimeout(this.#timer);
        this.element.setAttribute('data-copied', '');
        if (this.hasIconCopyTarget) {
            this.iconCopyTarget.hidden = true;
        }
        if (this.hasIconCopiedTarget) {
            this.iconCopiedTarget.hidden = false;
        }
        if (this.hasLabelDefaultTarget) {
            this.labelDefaultTarget.hidden = true;
        }
        if (this.hasLabelCopiedTarget) {
            this.labelCopiedTarget.hidden = false;
        }
        if (this.hasStatusTarget) {
            const repeated = this.statusTarget.textContent === this.copiedLabelValue;
            if (repeated) {
                this.statusTarget.textContent = '';
                requestAnimationFrame(() => {
                    if (run === this.#run && this.element.isConnected && this.hasStatusTarget) {
                        this.statusTarget.textContent = this.copiedLabelValue;
                    }
                });
            } else {
                this.statusTarget.textContent = this.copiedLabelValue;
            }
        }
        this.#timer = setTimeout(() => {
            if (run === this.#run) {
                this.#resetNow();
            }
        }, Math.max(200, this.resetDelayValue));
    }
}
