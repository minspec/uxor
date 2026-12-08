import { Controller } from '@hotwired/stimulus';
import { isCachedCopy, isKeptOnCache } from '../lib/uxor-turbo.js';

const seenRevisions = new Map();
const INTEGER = /^-?\d+$/;

/**
 * Briefly emphasizes one opted-in element when a meaningful newer revision arrives (for example an order status
 * changing from Pending to Paid), while keeping routine refreshes of unchanged data, delayed older events, offscreen
 * elements, Turbo cached copies and reduced-motion views completely quiet.
 *
 * Initial page renders can mount with `key` and `revision` (leaving `highlight` false) so the current revision is
 * recorded silently and a later Live Component morph to a newer revision triggers the cue once. Turbo Stream
 * deliveries set `highlight="true"` alongside `key` and `revision` so the arriving revision highlights once and
 * duplicate deliveries or Back/Forward restores never replay it.
 *
 * @value key       Stable record identifier (for example `order-1041`) used to deduplicate revisions.
 * @value revision  Current revision of the record; integer values are compared numerically so older updates stay quiet.
 * @value highlight Whether a newly connected element carrying a newer revision should show the cue immediately.
 */
export default class extends Controller {
    static values = {
        key: String,
        revision: String,
        highlight: { type: Boolean, default: false },
    };

    #connected = false;
    #holdTimer = null;
    #fadeTimer = null;

    connect() {
        this.#clearVisual();
        document.addEventListener('turbo:before-cache', this.#beforeCache);

        const cached = isCachedCopy(this, 'data-uxor-change-cue-shown');
        const hasIdentity = this.hasKeyValue && this.hasRevisionValue;
        let newer = true;

        if (hasIdentity) {
            const previous = seenRevisions.get(this.keyValue);
            newer = this.#isNewer(previous, this.revisionValue);
            if (newer) {
                seenRevisions.set(this.keyValue, this.revisionValue);
            }
        }

        if (!cached && this.highlightValue && newer) {
            this.#cue();
        }
        this.#connected = true;
    }

    disconnect() {
        this.#connected = false;
        document.removeEventListener('turbo:before-cache', this.#beforeCache);
        this.#clearVisual();
    }

    revisionValueChanged(current, previous) {
        if (!this.#connected || '' === current) {
            return;
        }
        if (this.hasKeyValue) {
            const last = seenRevisions.get(this.keyValue);
            if (!this.#isNewer(last, current)) {
                return;
            }
            seenRevisions.set(this.keyValue, current);
        } else if (current === previous) {
            return;
        }
        this.#cue();
    }

    #beforeCache = () => {
        if (!isKeptOnCache(this.element)) {
            this.#clearVisual();
        }
    };

    #cue() {
        this.element.setAttribute('data-uxor-change-cue-shown', '');
        if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
            return;
        }
        const rect = this.element.getBoundingClientRect();
        if (0 === rect.width && 0 === rect.height) {
            return;
        }
        if (rect.bottom <= 0 || rect.top >= window.innerHeight || rect.right <= 0 || rect.left >= window.innerWidth) {
            return;
        }

        this.#clearVisual();
        this.element.setAttribute('data-uxor-change-cue', 'active');

        const styles = getComputedStyle(this.element);
        const holdMs = this.#parseMs(styles.getPropertyValue('--uxor-change-cue-hold'), 400);
        const fadeMs = this.#parseMs(styles.getPropertyValue('--uxor-motion-duration-normal'), 150);

        this.#holdTimer = setTimeout(() => {
            this.#holdTimer = null;
            if (!this.element.isConnected) {
                return;
            }
            this.element.setAttribute('data-uxor-change-cue', 'fading');
            this.#fadeTimer = setTimeout(() => {
                this.#fadeTimer = null;
                this.element.removeAttribute('data-uxor-change-cue');
            }, fadeMs);
        }, holdMs);
    }

    #clearVisual() {
        clearTimeout(this.#holdTimer);
        clearTimeout(this.#fadeTimer);
        this.#holdTimer = null;
        this.#fadeTimer = null;
        this.element.removeAttribute('data-uxor-change-cue');
    }

    #isNewer(previous, next) {
        if (undefined === previous) {
            return true;
        }
        if (previous === next) {
            return false;
        }
        if (INTEGER.test(previous) && INTEGER.test(next)) {
            return BigInt(next) > BigInt(previous);
        }
        return true;
    }

    #parseMs(raw, fallback) {
        const value = raw.trim();
        if ('' === value) {
            return fallback;
        }
        const parsed = Number.parseFloat(value);
        if (!Number.isFinite(parsed) || parsed < 0) {
            return fallback;
        }
        return value.endsWith('ms') ? parsed : value.endsWith('s') ? parsed * 1000 : parsed;
    }
}
