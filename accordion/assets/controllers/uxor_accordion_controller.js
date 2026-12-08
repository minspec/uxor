import { Controller } from '@hotwired/stimulus';

/**
 * Expands and collapses `Accordion` sections with WAI-ARIA keyboard support (`Up`, `Down`, `Home`, `End`)
 * and reduced-motion-safe opacity entrance. In single mode (`multiple=false`), opening one item collapses
 * the others; in multiple mode, each item toggles independently.
 *
 * @target trigger The heading button toggling a section (`aria-expanded`, `aria-controls`).
 * @target panel   The collapsible region controlled by a trigger.
 * @value  multiple Whether more than one section can stay open at the same time.
 * @action toggle   Expands or collapses the clicked trigger's section.
 * @action keydown  Moves focus across triggers with ArrowUp, ArrowDown, Home, and End.
 */
export default class extends Controller {
    static targets = ['trigger', 'panel'];
    static values = {
        multiple: Boolean,
    };

    toggle({ currentTarget }) {
        const open = 'true' !== currentTarget.getAttribute('aria-expanded');
        if (open && !this.multipleValue) {
            for (const other of this.triggerTargets) {
                if (other !== currentTarget) {
                    this.#setExpanded(other, false, false);
                }
            }
        }
        this.#setExpanded(currentTarget, open, open);
    }

    keydown(event) {
        const triggers = this.triggerTargets.filter((button) => !button.disabled);
        const index = triggers.indexOf(event.currentTarget);
        const next = {
            ArrowDown: index + 1,
            ArrowUp: index - 1,
            Home: 0,
            End: triggers.length - 1,
        }[event.key];
        if (-1 === index || undefined === next) {
            return;
        }
        event.preventDefault();
        triggers[(next + triggers.length) % triggers.length].focus();
    }

    #setExpanded(trigger, open, animate) {
        trigger.setAttribute('aria-expanded', String(open));
        const id = trigger.getAttribute('aria-controls');
        const panel = id ? this.panelTargets.find((candidate) => candidate.id === id) : null;
        if (!panel) {
            return;
        }
        if (open) {
            panel.toggleAttribute('data-accordion-enter', animate);
            panel.hidden = false;
            if (animate) {
                getComputedStyle(panel).opacity;
                panel.removeAttribute('data-accordion-enter');
            }
        } else {
            panel.removeAttribute('data-accordion-enter');
            panel.hidden = true;
        }
    }
}
