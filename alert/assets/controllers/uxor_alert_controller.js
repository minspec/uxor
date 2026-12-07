import { Controller } from '@hotwired/stimulus';

/**
 * Dismisses an `Alert`: fades it out, then hides it.
 *
 * @target alert The element to hide, the alert itself.
 * @action close Fades the alert out using `--uxor-motion-duration-normal`, then hides it; under `prefers-reduced-motion`, hides it at once.
 */
export default class extends Controller {
    static targets = ['alert'];

    disconnect() {
        clearTimeout(this.hideTimeout);
    }

    close() {
        clearTimeout(this.hideTimeout);
        if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
            this.alertTarget.classList.add('hidden');
            return;
        }
        this.alertTarget.classList.add(
            'transition-opacity',
            'duration-[var(--uxor-motion-duration-normal,150ms)]',
            'ease-[var(--uxor-motion-ease-out,ease-out)]',
            'opacity-0',
        );
        const duration = (Number.parseFloat(getComputedStyle(this.alertTarget).transitionDuration) || 0.15) * 1000;
        this.hideTimeout = setTimeout(() => this.alertTarget.classList.add('hidden'), duration);
    }
}
