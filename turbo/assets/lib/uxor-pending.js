import { isPermanent, isPromotedFrameCache } from './uxor-turbo.js';

const ANNOUNCER_ATTR = 'data-uxor-pending-announcer';
const PENDING_ATTR = 'data-uxor-pending';

const active = new Map();
let beforeCacheBound = false;

/**
 * Ensures one polite status region exists directly on `document.body`, outside every `aria-busy="true"` subtree,
 * so screen readers announce delayed wait messages reliably once CSS reveals them past `--uxor-loading-delay`.
 */
function ensureAnnouncer() {
    let announcer = document.querySelector(`[${ANNOUNCER_ATTR}]`);
    if (announcer) {
        return announcer;
    }
    announcer = document.createElement('div');
    announcer.setAttribute(ANNOUNCER_ATTR, '');
    announcer.setAttribute('role', 'status');
    announcer.setAttribute('aria-live', 'polite');
    announcer.setAttribute('aria-atomic', 'true');
    announcer.className = 'sr-only';
    document.body.append(announcer);
    return announcer;
}

function bindBeforeCache() {
    if (beforeCacheBound) {
        return;
    }
    beforeCacheBound = true;
    document.addEventListener('turbo:before-cache', () => {
        if (isPromotedFrameCache()) {
            return;
        }
        for (const element of [...active.keys()]) {
            if (!isPermanent(element)) {
                setPendingStatus(element, false);
            }
        }
        if (0 === active.size) {
            document.querySelector(`[${ANNOUNCER_ATTR}]`)?.remove();
        }
    });
}

function syncAnnouncer() {
    let message = '';
    for (const [element, entry] of [...active.entries()]) {
        if (!element.isConnected || !element.hasAttribute(PENDING_ATTR)) {
            element.removeEventListener('transitionstart', entry.listener);
            element.removeEventListener('transitionend', entry.listener);
            active.delete(element);
            continue;
        }
        if (entry.revealed) {
            const text = element.textContent?.trim() ?? '';
            if ('' !== text) {
                message = text;
            }
        }
    }
    const announcer = document.querySelector(`[${ANNOUNCER_ATTR}]`);
    if (announcer && announcer.textContent !== message) {
        announcer.textContent = message;
    }
}

/**
 * Toggles `data-uxor-pending` directly on one component's owned `.uxor-pending-status` element (never on an ancestor,
 * so a busy parent frame or table never reveals an idle nested component's label) and mirrors its label into the shared
 * polite live region once theme CSS reveals it past `--uxor-loading-delay`.
 */
export function setPendingStatus(statusElement, pending) {
    if (!statusElement) {
        return;
    }
    if (!pending) {
        statusElement.removeAttribute(PENDING_ATTR);
        const entry = active.get(statusElement);
        if (entry) {
            statusElement.removeEventListener('transitionstart', entry.listener);
            statusElement.removeEventListener('transitionend', entry.listener);
            active.delete(statusElement);
        }
        syncAnnouncer();
        return;
    }

    bindBeforeCache();
    ensureAnnouncer();

    if (active.has(statusElement)) {
        statusElement.setAttribute(PENDING_ATTR, '');
        if ('visible' === getComputedStyle(statusElement).visibility) {
            active.get(statusElement).revealed = true;
            syncAnnouncer();
        }
        return;
    }

    const entry = {
        revealed: false,
        listener: (event) => {
            if (event.target !== statusElement || ('visibility' !== event.propertyName && 'opacity' !== event.propertyName)) {
                return;
            }
            if (statusElement.hasAttribute(PENDING_ATTR) && 'visible' === getComputedStyle(statusElement).visibility) {
                entry.revealed = true;
                syncAnnouncer();
            }
        },
    };

    active.set(statusElement, entry);
    statusElement.addEventListener('transitionstart', entry.listener);
    statusElement.addEventListener('transitionend', entry.listener);
    statusElement.setAttribute(PENDING_ATTR, '');

    // Resolve styles synchronously so CSS starts its delay transition and 0ms / unstyled overrides announce at once.
    if ('visible' === getComputedStyle(statusElement).visibility) {
        entry.revealed = true;
        syncAnnouncer();
    }
}

/**
 * Clears the pending status owned by a Stimulus controller that declares a `pending` target.
 */
export function clearPendingTarget(controller) {
    if (controller.hasPendingTarget) {
        setPendingStatus(controller.pendingTarget, false);
    }
}

/**
 * Connects a Live Component's request lifecycle to one controller's owned `pending` target, clearing both the visual
 * label and polite announcement on settlement, on rejected fetches (aborted connections where LiveComponent 3.8.x does
 * not fire `loading.state:finished`), and on `response:error` (HTTP 5xx where LiveComponent 3.5.0 skips
 * `loading.state:finished`). Returns an unbind callback for `disconnect()`.
 */
export function bindLivePending(component, controller, shouldActivate) {
    let activeElement = null;
    let requestId = 0;

    const currentTarget = () => (controller.hasPendingTarget ? controller.pendingTarget : null);

    const clear = () => {
        setPendingStatus(activeElement ?? currentTarget(), false);
        activeElement = null;
    };

    const onRequestStarted = (config = {}) => {
        requestId++;
        if (shouldActivate(config)) {
            const next = currentTarget();
            if (activeElement && activeElement !== next) {
                setPendingStatus(activeElement, false);
            }
            activeElement = next;
            setPendingStatus(activeElement, true);
        } else {
            clear();
        }
    };

    const onLoadingStarted = (_element, backendRequest) => {
        const id = requestId;
        backendRequest?.promise?.catch(() => {
            if (id === requestId) {
                clear();
            }
        });
    };

    component.on('request:started', onRequestStarted);
    component.on('loading.state:started', onLoadingStarted);
    component.on('loading.state:finished', clear);
    component.on('response:error', clear);

    return () => {
        requestId++;
        clear();
        component.off('request:started', onRequestStarted);
        component.off('loading.state:started', onLoadingStarted);
        component.off('loading.state:finished', clear);
        component.off('response:error', clear);
    };
}
