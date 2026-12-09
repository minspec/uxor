import { Controller } from '@hotwired/stimulus';
import { isCachedCopy, isPromotedFrameCache } from '../lib/uxor-turbo.js';

/**
 * Marks a one-time element (such as a newly created API token reveal or ephemeral banner) so it never reappears
 * from a Turbo cached snapshot — including snapshots taken before `turbo:before-cache` during a promoted
 * Turbo Frame visit (`data-turbo-action="advance"`), where `data-turbo-temporary` destroys the live element
 * while caching the earlier copy intact, and including elements placed inside `data-turbo-permanent` ancestors
 * whose `id` is missing or absent from the destination page.
 *
 * - On normal Turbo Drive visits (`!isPromotedFrameCache()`), removes the element on `turbo:before-cache`
 *   before Turbo clones the document.
 * - On promoted Turbo Frame visits (`isPromotedFrameCache()`), leaves the live element intact so the user
 *   does not lose it while interacting with a sibling frame, and removes the cached clone unconditionally
 *   whenever `isCachedCopy()` reports a snapshot clone on `connect()`.
 */
export default class extends Controller {
    connect() {
        if (isCachedCopy(this, 'data-uxor-ephemeral-shown')) {
            this.element.remove();
            return;
        }
        this.element.setAttribute('data-uxor-ephemeral-shown', '');
        document.addEventListener('turbo:before-cache', this.#beforeCache);
    }

    disconnect() {
        document.removeEventListener('turbo:before-cache', this.#beforeCache);
    }

    #beforeCache = () => {
        if (!isPromotedFrameCache()) {
            this.element.remove();
        }
    };
}
