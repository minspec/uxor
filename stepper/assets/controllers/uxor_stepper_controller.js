import { Controller } from '@hotwired/stimulus';

/**
 * Coordinates interactive `Stepper` progress and optional client-side step panels. Supports `goTo`, `next`,
 * and `previous` actions, syncs `aria-current="step"` and `data-status` (`completed`/`current`/`upcoming`),
 * fades newly shown panels in with `data-stepper-enter`, and dispatches `uxor-stepper:change` (`detail: { step }`).
 *
 * @target step   Each step list item (`data-step`).
 * @target panel  Optional panel element (`data-step`) toggled when the current step changes.
 * @value  current The active 1-based step number.
 * @value  linear  When true, clicking steps only jumps to already completed steps (`step < current`).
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

    connect() {
        this.#render(false);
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
        this.#render(true);
        this.dispatch('change', { detail: { step } });
    }

    #render(animate) {
        const current = this.currentValue;
        for (const item of this.stepTargets) {
            const index = Number(item.dataset.step);
            const explicit = item.dataset.explicitStatus;
            const status = ['completed', 'current', 'upcoming', 'error'].includes(explicit)
                ? explicit
                : index < current
                  ? 'completed'
                  : index === current
                    ? 'current'
                    : 'upcoming';
            item.dataset.status = status;
            const control = item.querySelector('a, button') ?? item.firstElementChild ?? item;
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
            const checkIcon = item.querySelector('[data-stepper-check]');
            const numberBadge = item.querySelector('[data-stepper-number]');
            if (checkIcon && numberBadge) {
                const done = 'completed' === status;
                checkIcon.hidden = !done;
                numberBadge.hidden = done;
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
