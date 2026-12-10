import { Controller } from '@hotwired/stimulus';
import { isCachedCopy, isKeptOnCache } from '../lib/uxor-turbo.js';

const seenRevisions = new Map();
const MAX_SEEN_REVISIONS = 500;
const INTEGER = /^-?\d+$/;
const CUE_ANIMATION_NAME = 'uxor-change-cue';

function rememberRevision(key, revision) {
    if (seenRevisions.has(key)) {
        seenRevisions.delete(key);
    } else if (seenRevisions.size >= MAX_SEEN_REVISIONS) {
        const oldest = seenRevisions.keys().next().value;
        if (undefined !== oldest) {
            seenRevisions.delete(oldest);
        }
    }
    seenRevisions.set(key, revision);
}

/**
 * Briefly emphasizes one opted-in element when a meaningful newer revision arrives (for example an order status
 * changing from Pending to Paid), while keeping routine refreshes of unchanged data, delayed older events, offscreen
 * elements, Turbo cached copies and reduced-motion views completely quiet.
 *
 * All visual styling, hold/fade timing (`--uxor-change-cue-hold`, `--uxor-motion-duration-normal`) and reduced-motion
 * suppression live in theme CSS (`[data-uxor-change-cue="active"]`). This controller coordinates revision state and
 * clears the attribute once the CSS animation finishes (or immediately when no animation runs).
 *
 * @value key       Stable record identifier (for example `dashboard-home-order-1041`), required to deduplicate revisions.
 * @value revision  Current revision of the record, required to trigger a cue; integer values are compared numerically so older updates stay quiet.
 * @value highlight Whether a newly connected element carrying a newer `key` + `revision` should show the cue immediately.
 */
export default class extends Controller {
    static values = {
        key: String,
        revision: String,
        highlight: { type: Boolean, default: false },
    };

    #connected = false;
    #run = 0;

    connect() {
        this.#clearVisual();
        document.addEventListener('turbo:before-cache', this.#beforeCache);

        const cached = isCachedCopy(this, 'data-uxor-change-cue-shown');
        const key = this.hasKeyValue ? this.keyValue.trim() : '';
        const revision = this.hasRevisionValue ? this.revisionValue.trim() : '';

        if ('' !== key && '' !== revision) {
            const previous = seenRevisions.get(key);
            const newer = this.#isNewer(previous, revision);
            if (newer) {
                rememberRevision(key, revision);
            }
            if (!cached && this.highlightValue && newer) {
                this.#cue();
            }
        }
        this.#connected = true;
    }

    disconnect() {
        this.#connected = false;
        document.removeEventListener('turbo:before-cache', this.#beforeCache);
        this.#clearVisual();
    }

    revisionValueChanged(current) {
        if (!this.#connected) {
            return;
        }
        const key = this.hasKeyValue ? this.keyValue.trim() : '';
        const revision = current.trim();
        if ('' === key || '' === revision) {
            return;
        }
        const last = seenRevisions.get(key);
        if (!this.#isNewer(last, revision)) {
            return;
        }
        rememberRevision(key, revision);
        this.#cue();
    }

    #beforeCache = () => {
        if (!isKeptOnCache(this.element)) {
            this.#clearVisual();
        }
    };

    #cue() {
        this.element.setAttribute('data-uxor-change-cue-shown', '');
        const rect = this.element.getBoundingClientRect();
        if (0 === rect.width && 0 === rect.height) {
            return;
        }
        if (rect.bottom <= 0 || rect.top >= window.innerHeight || rect.right <= 0 || rect.left >= window.innerWidth) {
            return;
        }

        this.#clearVisual();
        const run = ++this.#run;
        this.element.setAttribute('data-uxor-change-cue', 'active');
        // Resolve the CSS animation synchronously so reduced-motion or 0ms theme configs clean up without leaving stale state.
        getComputedStyle(this.element).animationName;
        const animation = this.element.getAnimations().find((candidate) => CUE_ANIMATION_NAME === candidate.animationName);
        if (!animation) {
            this.element.removeAttribute('data-uxor-change-cue');
            return;
        }
        animation.finished.then(
            () => {
                if (run === this.#run) {
                    this.element.removeAttribute('data-uxor-change-cue');
                }
            },
            () => {
                if (run === this.#run) {
                    this.element.removeAttribute('data-uxor-change-cue');
                }
            },
        );
    }

    #clearVisual() {
        this.#run++;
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
}
