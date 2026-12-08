import { Controller } from '@hotwired/stimulus';

const VALID_STATUSES = new Set(['completed', 'current', 'upcoming', 'error']);

/**
 * Coordinates interactive `Stepper` progress and optional client-side step panels. Supports `goTo`, `next`,
 * and `previous` actions, syncs `aria-current="step"`, `data-status` (`completed`/`current`/`upcoming`/`error`),
 * disabled upcoming buttons in `linear` mode, accessible status text, fades newly shown panels in with
 * `data-stepper-enter`, and dispatches `uxor-stepper:change` (`detail: { step }`).
 *
 * @target step   Each step list item (`data-step`).
 * @target panel  Optional panel element (`data-step`) toggled when the current step changes.
 * @value  current The active 1-based step number.
 * @value  linear  When true, upcoming steps are disabled and clicking steps only jumps to completed or current steps.
 * @action goTo    Moves to the step named by `data-uxor-stepper-step-param` (respecting `linear`).
 * @action next    Advances to the next step.
 * @action previous Returns to the previous step.
 */
export default class extends Controller {
    static targets = ['step', 'panel'];
    static values = {
        current: { type: Number, default: 1 },
        linear: Boolean,
    };

    #connected = false;

    connect() {
        this.#connected = true;
        this.#render(false, true);
    }

    disconnect() {
        this.#connected = false;
    }

    currentValueChanged() {
        if (this.#connected) {
            this.#render(false, false);
        }
    }

    linearValueChanged() {
        if (this.#connected) {
            this.#render(false, true);
        }
    }

    goTo({ params: { step } }) {
        const target = Number(step);
        if (!Number.isInteger(target) || target < 1 || target > this.stepTargets.length) {
            return;
        }
        if (this.linearValue && target > this.currentValue) {
            return;
        }
        this.#moveTo(target);
    }

    next() {
        if (this.currentValue < this.stepTargets.length) {
            this.#moveTo(this.currentValue + 1);
        }
    }

    previous() {
        if (this.currentValue > 1) {
            this.#moveTo(this.currentValue - 1);
        }
    }

    #moveTo(step) {
        if (step === this.currentValue) {
            return;
        }
        this.currentValue = step;
        this.#render(true, false);
        this.dispatch('change', { detail: { step } });
    }

    #render(animate, preserveInitialStatus) {
        const current = this.currentValue;
        for (const item of this.stepTargets) {
            const index = Number(item.dataset.step);
            const explicitError = 'error' === item.dataset.explicitStatus;
            const status = explicitError
                ? 'error'
                : preserveInitialStatus && VALID_STATUSES.has(item.dataset.status)
                  ? item.dataset.status
                  : index < current
                    ? 'completed'
                    : index === current
                      ? 'current'
                      : 'upcoming';
            item.dataset.status = status;

            const control = item.querySelector('[data-stepper-control]') ?? item.firstElementChild ?? item;
            for (const stale of item.querySelectorAll('[aria-current]')) {
                if (stale !== control) {
                    stale.removeAttribute('aria-current');
                }
            }
            if (index === current) {
                control.setAttribute('aria-current', 'step');
            } else {
                control.removeAttribute('aria-current');
            }
            if ('BUTTON' === control.tagName) {
                control.disabled = this.linearValue && index > current;
            }

            const checkIcon = item.querySelector('[data-stepper-check]');
            const errorIcon = item.querySelector('[data-stepper-error]');
            const numberBadge = item.querySelector('[data-stepper-number]');
            if (checkIcon) {
                checkIcon.hidden = 'completed' !== status;
            }
            if (errorIcon) {
                errorIcon.hidden = 'error' !== status;
            }
            if (numberBadge) {
                numberBadge.hidden = 'completed' === status || 'error' === status;
            }
            const srStatus = item.querySelector('[data-stepper-sr-status]');
            if (srStatus) {
                srStatus.textContent = 'completed' === status ? ' (Completed)' : 'error' === status ? ' (Error)' : '';
            }
        }
        for (const panel of this.panelTargets) {
            const active = Number(panel.dataset.step) === current;
            if (active && panel.hidden) {
                panel.toggleAttribute('data-stepper-enter', animate);
                panel.hidden = false;
                if (animate) {
                    getComputedStyle(panel).opacity;
                    panel.removeAttribute('data-stepper-enter');
                }
            } else if (!active) {
                panel.removeAttribute('data-stepper-enter');
                panel.hidden = true;
            }
        }
    }
}
