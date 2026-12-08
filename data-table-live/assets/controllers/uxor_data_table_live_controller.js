import { Controller } from '@hotwired/stimulus';
import { getComponent } from '@symfony/ux-live-component';
import { isKeptOnCache } from '../lib/uxor-turbo.js';

const QUERY_ACTIONS = new Set(['sortBy', 'goTo']);

/**
 * Coordinates Turbo cache cleanup and query-only loading feedback for `DataTableLive`:
 *
 * - Row selection belongs to the visit, not to the URL: leaving the page drops it. Before Turbo copies the page, the
 *   table is marked, and a marked table clears its selection on the server (`clearSelection`) as it connects. A table
 *   inside a `data-turbo-permanent` element or beside a promoted frame visit keeps its selection.
 * - Query changes (`search`, `filterValues.*`, `pageSize`, `sortBy`, `goTo`) reveal the reserved local pending status
 *   after `--uxor-loading-delay` (200 ms) while keeping the current rows at full contrast, including when clearing a
 *   filter from zero rows. Selection-only requests stay quiet (comparing against normalized server props so select
 *   string/int or empty filter coercions never masquerade as query changes).
 *
 * @action cache On `turbo:before-cache`: marks the table for Turbo's cached copy and hides any pending status.
 */
export default class extends Controller {
    #component = null;
    #connection = 0;
    #delayTimer = null;

    connect() {
        const connection = ++this.#connection;
        const clearCachedSelection = this.element.hasAttribute('data-data-table-live-copy');
        if (clearCachedSelection) {
            this.element.removeAttribute('data-data-table-live-copy');
        }
        this.#hidePending();

        getComponent(this.element).then(
            (component) => {
                if (connection !== this.#connection || !this.element.isConnected) {
                    return;
                }
                this.#component = component;
                component.on('request:started', this.#onRequestStarted);
                component.on('loading.state:started', this.#onLoadingStarted);
                component.on('loading.state:finished', this.#onLoadingFinished);
                if (clearCachedSelection && component.getData('selectedIds')?.length > 0) {
                    component.action('clearSelection');
                }
            },
            () => {},
        );
    }

    disconnect() {
        this.#connection++;
        this.#hidePending();
        if (this.#component) {
            this.#component.off('request:started', this.#onRequestStarted);
            this.#component.off('loading.state:started', this.#onLoadingStarted);
            this.#component.off('loading.state:finished', this.#onLoadingFinished);
            this.#component = null;
        }
    }

    cache() {
        if (isKeptOnCache(this.element)) {
            return;
        }
        this.#hidePending();
        // Turbo copies the page once this event's listeners have run, also after the table disconnected: the mark stays
        this.element.setAttribute('data-data-table-live-copy', '');
    }

    #onRequestStarted = ({ props = {}, actions = [], updated = {} }) => {
        if (!this.#isQueryChange(props, actions, updated)) {
            this.#hidePending();
            return;
        }
        this.#hidePending();
        const raw = getComputedStyle(this.element).getPropertyValue('--uxor-loading-delay').trim();
        const parsed = Number.parseFloat(raw);
        const delayMs = Number.isFinite(parsed) && parsed >= 0 ? (raw.endsWith('s') && !raw.endsWith('ms') ? parsed * 1000 : parsed) : 200;
        this.#delayTimer = setTimeout(() => {
            this.#delayTimer = null;
            this.element.querySelector('[data-uxor-pending-status]')?.classList.remove('invisible');
        }, delayMs);
    };

    #onLoadingStarted = (_element, backendRequest) => {
        backendRequest?.promise?.catch(() => {
            this.#hidePending();
        });
    };

    #onLoadingFinished = () => {
        this.#hidePending();
    };

    #hidePending() {
        clearTimeout(this.#delayTimer);
        this.#delayTimer = null;
        this.element.querySelector('[data-uxor-pending-status]')?.classList.add('invisible');
    }

    #isQueryChange(props, actions, updated) {
        if (actions.some((action) => QUERY_ACTIONS.has(action.name))) {
            return true;
        }
        if (Object.hasOwn(updated, 'search') && String(updated.search ?? '') !== String(props.search ?? '')) {
            return true;
        }
        if (Object.hasOwn(updated, 'pageSize') && String(updated.pageSize ?? '') !== String(props.pageSize ?? '')) {
            return true;
        }
        return Object.entries(updated).some(([key, value]) => {
            if (!key.startsWith('filterValues.')) {
                return false;
            }
            const filterKey = key.slice('filterValues.'.length);
            const current = props.filterValues && !Array.isArray(props.filterValues) ? props.filterValues[filterKey] : '';
            return String(value ?? '') !== String(current ?? '');
        });
    }
}
