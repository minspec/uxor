import { Controller } from '@hotwired/stimulus';
import { isCachedCopy, isPromotedFrameCache } from '../lib/uxor-turbo.js';

/**
 * Marks a one-time element (such as a newly created API token reveal or ephemeral banner) so it never reappears
 * from a Turbo cached snapshot or native browser back/forward cache (bfcache) — including snapshots taken before
 * `turbo:before-cache` during a promoted Turbo Frame visit (`data-turbo-action="advance"`), elements placed inside
 * `data-turbo-permanent` ancestors whose `id` is missing or absent from the destination page, and full-document
 * navigations on browsers that bfcache `Cache-Control: no-store` responses.
 *
 * - On normal Turbo Drive visits (`!isPromotedFrameCache()`), removes the element on `turbo:before-cache`
 *   before Turbo clones the document.
 * - On promoted Turbo Frame visits (`isPromotedFrameCache()`), leaves the live element intact so the user
 *   does not lose it while interacting with a sibling frame, and removes the cached clone unconditionally
 *   whenever `isCachedCopy()` reports a snapshot clone on `connect()`.
 * - On native full-document navigations, removes the element on `pagehide` before bfcache freezes the page and
 *   on persisted `pageshow` (`event.persisted === true`) as defense in depth.
 */
export default class extends Controller {
    connect() {
        if (isCachedCopy(this, 'data-uxor-ephemeral-shown')) {
            this.element.remove();
            return;
        }
        this.element.setAttribute('data-uxor-ephemeral-shown', '');
        document.addEventListener('turbo:before-cache', this.#beforeCache);
        window.addEventListener('pagehide', this.#remove);
        window.addEventListener('pageshow', this.#onPageShow);
    }

    disconnect() {
        document.removeEventListener('turbo:before-cache', this.#beforeCache);
        window.removeEventListener('pagehide', this.#remove);
        window.removeEventListener('pageshow', this.#onPageShow);
    }

    #beforeCache = () => {
        if (!isPromotedFrameCache()) {
            this.element.remove();
        }
    };

    #remove = () => {
        this.element.remove();
    };

    #onPageShow = (event) => {
        if (event.persisted) {
            this.element.remove();
        }
    };
}
