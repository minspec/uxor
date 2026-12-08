import { Controller } from '@hotwired/stimulus';
import { getComponent } from '@symfony/ux-live-component';
import { isKeptOnCache } from '../lib/uxor-turbo.js';

/**
 * Coordinates Turbo cache cleanup and query-only loading state for `DataTableLive`:
 *
 * - Row selection belongs to the visit, not to the URL: leaving the page drops it. Before Turbo copies the page, the
 *   table is marked, and a marked table clears its selection on the server (`clearSelection`) as it connects. A table
 *   inside a `data-turbo-permanent` element or beside a promoted frame visit keeps its selection.
 * - Query changes (`search`, `filterValues.*`, `pageSize`, or actions listed in `queryActions`) set `data-uxor-pending`
 *   on the table root so theme CSS (`.uxor-pending-status`) reveals the local pending label after `--uxor-loading-delay`.
 *   Selection-only requests stay quiet, comparing against normalized server props so select string/int or empty filter
 *   coercions never trigger the query state.
 *
 * @value  queryActions Live action names treated as query updates (default: `['sortBy', 'goTo']`).
 * @action cache        On `turbo:before-cache`: marks the table for Turbo's cached copy and clears pending state.
 */
export default class extends Controller {
    static values = {
        queryActions: { type: Array, default: ['sortBy', 'goTo'] },
    };

    #component = null;
    #connection = 0;

    connect() {
        const connection = ++this.#connection;
        const clearCachedSelection = this.element.hasAttribute('data-data-table-live-copy');
        if (clearCachedSelection) {
            this.element.removeAttribute('data-data-table-live-copy');
        }
        this.#clearPending();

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
        this.#clearPending();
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
        this.#clearPending();
        // Turbo copies the page once this event's listeners have run, also after the table disconnected: the mark stays
        this.element.setAttribute('data-data-table-live-copy', '');
    }

    #onRequestStarted = ({ props = {}, actions = [], updated = {} }) => {
        if (this.#isQueryChange(props, actions, updated)) {
            this.element.setAttribute('data-uxor-pending', '');
        } else {
            this.#clearPending();
        }
    };

    #onLoadingStarted = (_element, backendRequest) => {
        backendRequest?.promise?.catch(() => {
            this.#clearPending();
        });
    };

    #onLoadingFinished = () => {
        this.#clearPending();
    };

    #clearPending() {
        this.element.removeAttribute('data-uxor-pending');
    }

    #isQueryChange(props, actions, updated) {
        const queryActions = new Set(this.queryActionsValue);
        if (actions.some((action) => queryActions.has(action.name))) {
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
