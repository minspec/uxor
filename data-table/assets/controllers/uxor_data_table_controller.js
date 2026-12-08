import { Controller } from '@hotwired/stimulus';
import { clearPendingTarget, setPendingStatus } from '../lib/uxor-pending.js';
import { isPromotedFrameCache } from '../lib/uxor-turbo.js';

/**
 * Keeps a `DataTable`'s Turbo Frame and the URL on screen in agreement after Back and Forward, even when they are
 * pressed while a change of the table is still loading: the change is then dropped, never shown at the wrong URL.
 * Also scopes the table's delayed pending label and polite status announcement strictly to this frame's own `busy`
 * state so busy ancestors never reveal idle nested components and failed or cancelled loads clear the label at once.
 *
 * - When the search form connects, it resets its fields to the values the server rendered (`form.reset()` restores
 *   each field's `value` and `selected` attributes). A copy Turbo restores keeps the fields as the user left them, and
 *   a frame visit promoted to history takes its copy once the form is submitted, edits made. The form is left alone
 *   while the focus is inside it, so text typed before the page's scripts ran is kept.
 * - On Back or Forward, or before Turbo caches a page it leaves, a change still loading is cancelled: the form's
 *   submission (Turbo 8 lets its response push its URL over the page Back restored) and a link's load (Turbo 8 caches the
 *   frame with its pending `src`, which Forward then loads at the wrong URL). A frame visit promoted to history
 *   dispatches `turbo:before-cache` too, with the page still on screen: nothing is cancelled then.
 * - When the frame connects with no load of its own pending, it drops `busy` and `aria-busy`: a frame visit promoted
 *   to history copies the page while the form's submission marks the frame busy, and nothing clears it in the copy.
 * - When the frame leaves the document, it cancels the form's submission still waiting for its response and drops
 *   its `src`, so a render Turbo resumes on the detached frame proposes no visit (Turbo 8 would read the response
 *   that leaving the page aborted, and throw).
 *
 * The submission is tracked from `turbo:submit-start` until its response arrives or it ends.
 *
 * @target form             The search form.
 * @target pending          The table's own `.uxor-pending-status` label.
 * @action cancelLoading    On `popstate` or `turbo:before-cache`: cancels the outgoing change before restoration.
 * @action submitStarted    On `turbo:submit-start`: tracks the form's submission.
 * @action responseReceived On `turbo:before-fetch-response`: stops tracking the submission once its response is in.
 * @action submitEnded      On `turbo:submit-end`: stops tracking the submission.
 * @action requestFailed    On `turbo:fetch-request-error`: clears pending status when a frame or form request errors.
 */
export default class extends Controller {
    static targets = ['form', 'pending'];

    #submission = null;
    #busyObserver = null;

    connect() {
        if (!this.#loadPending()) {
            this.element.removeAttribute('busy');
            this.element.removeAttribute('aria-busy');
        }
        this.#busyObserver = new MutationObserver(() => this.#syncPending());
        this.#busyObserver.observe(this.element, { attributes: true, attributeFilter: ['busy'] });
        this.#syncPending();
    }

    disconnect() {
        this.#busyObserver?.disconnect();
        this.#busyObserver = null;
        clearPendingTarget(this);
        this.#stopSubmission();
        if (!this.element.isConnected) {
            this.element.removeAttribute('src');
        }
    }

    formTargetConnected(form) {
        // through the prototypes: a field named `reset` or `contains` (a kept URL parameter) shadows the form's method
        if (!Node.prototype.contains.call(form, document.activeElement)) {
            HTMLFormElement.prototype.reset.call(form);
        }
    }

    pendingTargetDisconnected(element) {
        setPendingStatus(element, false);
    }

    cancelLoading({ type }) {
        // A promoted frame caches the current page in place. A history traversal leaves it.
        if (type === 'turbo:before-cache' && isPromotedFrameCache()) {
            return;
        }
        clearPendingTarget(this);
        this.#stopSubmission();
        if (this.#loadPending()) {
            // Turbo cancels the frame's request when its `src` goes; the frame keeps the content it shows
            this.element.removeAttribute('src');
        }
    }

    submitStarted({ detail: { formSubmission } }) {
        this.#submission = formSubmission;
    }

    responseReceived({ target }) {
        if (target === this.#submission?.formElement) {
            this.#submission = null;
        }
    }

    submitEnded({ detail: { formSubmission } }) {
        if (formSubmission === this.#submission) {
            this.#submission = null;
        }
    }

    requestFailed({ target }) {
        if (target !== this.element && target !== this.#submission?.formElement) {
            return;
        }
        this.#submission = null;
        this.element.removeAttribute('busy');
        this.element.removeAttribute('aria-busy');
        clearPendingTarget(this);
    }

    #syncPending() {
        setPendingStatus(this.hasPendingTarget ? this.pendingTarget : null, this.element.hasAttribute('busy'));
    }

    /** A frame load started by a link or Turbo, not finished: a `src` without `complete`. */
    #loadPending() {
        return this.element.hasAttribute('src') && !this.element.hasAttribute('complete');
    }

    #stopSubmission() {
        const submission = this.#submission;
        this.#submission = null;
        submission?.stop();
    }
}
