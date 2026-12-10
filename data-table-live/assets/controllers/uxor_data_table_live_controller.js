import { Controller } from '@hotwired/stimulus';
import { getComponent } from '@symfony/ux-live-component';
import { bindLivePending, clearPendingTarget, setPendingStatus } from '../lib/uxor-pending.js';
import { isKeptOnCache } from '../lib/uxor-turbo.js';

/**
 * Coordinates Turbo cache cleanup and query-only loading state for `DataTableLive`:
 *
 * - Row selection belongs to the visit, not to the URL: leaving the page drops it. Before Turbo copies the page, the
 *   table is marked, and a marked table clears its selection on the server (`clearSelection`) as it connects. A table
 *   inside a `data-turbo-permanent` element or beside a promoted frame visit keeps its selection.
 * - Query changes (`search`, `filterValues.*`, `pageSize`, or actions listed in `queryActions`) toggle `data-uxor-pending`
 *   directly on this table's own `pending` target so theme CSS (`.uxor-pending-status`) reveals and announces the label
 *   after `--uxor-loading-delay` without affecting nested components. Selection-only requests stay quiet, comparing
 *   against normalized server props so select string/int or empty filter coercions never trigger the query state.
 *
 * @target pending      The table's own `.uxor-pending-status` label.
 * @value  queryActions Live action names treated as query updates (default: `['sortBy', 'goTo']`).
 * @action cache        On `turbo:before-cache`: marks the table for Turbo's cached copy and clears pending state.
 */
export default class extends Controller {
    static targets = ['pending'];
    static values = {
        queryActions: { type: Array, default: ['sortBy', 'goTo'] },
    };

    #unbindPending = null;
    #connection = 0;

    connect() {
        const connection = ++this.#connection;
        const clearCachedSelection = this.element.hasAttribute('data-data-table-live-copy');
        if (clearCachedSelection) {
            this.element.removeAttribute('data-data-table-live-copy');
        }
        clearPendingTarget(this);

        getComponent(this.element).then(
            (component) => {
                if (connection !== this.#connection || !this.element.isConnected) {
                    return;
                }
                this.#unbindPending = bindLivePending(component, this, (config) => this.#isQueryChange(config));
                if (clearCachedSelection && component.getData('selectedIds')?.length > 0) {
                    component.action('clearSelection');
                }
            },
            () => {},
        );
    }

    disconnect() {
        this.#connection++;
        this.#unbindPending?.();
        this.#unbindPending = null;
        clearPendingTarget(this);
    }

    pendingTargetDisconnected(element) {
        setPendingStatus(element, false);
    }

    cache() {
        if (isKeptOnCache(this.element)) {
            return;
        }
        clearPendingTarget(this);
        // Turbo copies the page once this event's listeners have run, also after the table disconnected: the mark stays
        this.element.setAttribute('data-data-table-live-copy', '');
    }

    #isQueryChange({ props = {}, actions = [], updated = {} }) {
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
