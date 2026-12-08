import { Controller } from '@hotwired/stimulus';
import { isCachedCopy, isKeptOnCache, isPermanent } from '../lib/uxor-turbo.js';

/**
 * Marks a one-time element (such as a newly created API token reveal or ephemeral banner) so it never reappears
 * from a Turbo cached snapshot — including snapshots taken before `turbo:before-cache` during a promoted
 * Turbo Frame visit (`data-turbo-action="advance"`), where `data-turbo-temporary` destroys the live element
 * while caching the earlier copy intact.
 *
 * - On normal Turbo Drive visits (`!isKeptOnCache(element)`), removes the element on `turbo:before-cache`
 *   before Turbo clones the document.
 * - On promoted Turbo Frame visits (`isKeptOnCache(element)`), leaves the live element intact so the user
 *   does not lose it while interacting with a sibling frame, and removes the cached clone when Back restores it.
 */
export default class extends Controller {
    connect() {
        if (isCachedCopy(this, 'data-uxor-ephemeral-shown') && !isPermanent(this.element)) {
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
        if (!isKeptOnCache(this.element)) {
            this.element.remove();
        }
    };
}
