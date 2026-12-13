import type { Locator, Page } from '@playwright/test';
import { createWarmTurboTest, test as coldTest, expect, type WarmVisitOptions } from './fixtures';

const test = createWarmTurboTest({ timers: 'real', resetPointer: true });

/*
 * Motion: every transition in a recipe names the properties it animates (never `all`, never a layout property it does
 * not need) and stops under `prefers-reduced-motion: reduce`; loaders (spinner, skeleton) are static there too. A
 * control that waits for its fade before hiding or removing an element still finishes under reduced motion, at once,
 * without a fade left to wait for.
 */

type Motion = 'reduce' | 'no-preference';

const preview = (id: string) => `/preview/${id}?theme=light`;

type WarmVisit = (url: string, options?: WarmVisitOptions) => Promise<unknown>;

async function open(page: Page, id: string, motion: Motion, warmVisit?: WarmVisit) {
    if (warmVisit) {
        await warmVisit(preview(id), { reducedMotion: motion });
        return;
    }
    await page.emulateMedia({ reducedMotion: motion });
    await page.goto(preview(id));
}

/** The computed transition of an element or of one of its pseudo-elements. */
const transitionOf = (locator: Locator, pseudo?: string) =>
    locator.evaluate((element, pseudo) => {
        const style = getComputedStyle(element, pseudo);
        return { property: style.transitionProperty, duration: style.transitionDuration };
    }, pseudo ?? null);

const animationDurationOf = (locator: Locator) => locator.evaluate((element) => getComputedStyle(element).animationDuration);

const LAYOUT = ['all', 'width', 'height', 'padding', 'margin', 'inset', 'top', 'left', 'right', 'bottom', 'inline-size', 'block-size', 'gap', 'flex', 'grid'];

/** The properties of a transition-property value. */
const properties = (value: string) => value.split(',').map((property) => property.trim());

/** Each transitioning element of a recipe's preview: what it animates without a preference, and how to find it. */
const transitions: { name: string; id: string; target: (page: Page) => Locator; pseudo?: string; animates: string[] }[] = [
    { name: 'tabs trigger', id: 'tabs/default', target: (page) => page.getByRole('tab', { name: 'Profile' }), animates: ['color', 'background-color', 'border-color'] },
    { name: 'tabs trigger (underline)', id: 'tabs/tabs-with-underline', target: (page) => page.getByRole('tab', { name: 'Profile' }), animates: ['color', 'background-color', 'border-color'] },
    { name: 'tabs trigger (pills)', id: 'tabs/pills-tabs', target: (page) => page.getByRole('tab', { name: 'Profile' }), animates: ['color', 'background-color', 'border-color'] },
    { name: 'tabs panel', id: 'tabs/default', target: (page) => page.getByRole('tabpanel', { name: 'Profile' }), animates: ['opacity'] },
    { name: 'drawer panel', id: 'drawer/default', target: (page) => page.getByRole('dialog', { name: 'Filters' }), animates: ['translate', 'opacity'] },
    { name: 'drawer backdrop', id: 'drawer/default', target: (page) => page.getByRole('dialog', { name: 'Filters' }), pseudo: '::backdrop', animates: ['background-color'] },
    { name: 'toggle track', id: 'toggle/default', target: (page) => page.locator('input.peer + div').first(), animates: ['color', 'background-color', 'border-color'] },
    { name: 'toggle knob', id: 'toggle/default', target: (page) => page.locator('input.peer + div').first(), pseudo: '::after', animates: ['translate', 'border-color'] },
    { name: 'button', id: 'button/default', target: (page) => page.getByRole('button').first(), animates: ['color', 'background-color', 'border-color', 'scale'] },
    { name: 'progress bar', id: 'progress/default', target: (page) => page.locator('[role="progressbar"] svg').first(), animates: ['width'] },
    { name: 'dropdown panel', id: 'dropdown/default', target: (page) => page.locator('[data-uxor-dropdown-target="content"]').first(), animates: ['opacity', 'translate'] },
    { name: 'popover panel', id: 'popover/default', target: (page) => page.locator('[data-uxor-popover-target="content"]').first(), animates: ['opacity', 'translate'] },
    { name: 'tooltip', id: 'tooltip/default', target: (page) => page.locator('[data-uxor-tooltip-target="tooltip"]').first(), animates: ['opacity', 'translate'] },
    { name: 'sidebar width', id: 'sidebar/default', target: (page) => page.locator('#sidebar-preview'), animates: ['width'] },
    { name: 'sidebar collapse chevron', id: 'sidebar/default', target: (page) => page.locator('#sidebar-preview [data-uxor-sidebar-target="toggle"] svg').first(), animates: ['transform', 'translate', 'scale', 'rotate'] },
    { name: 'nav menu chevron', id: 'nav-menu/default', target: (page) => page.locator('[data-uxor-nav-menu-target="button"] svg.transition-transform').first(), animates: ['transform', 'translate', 'scale', 'rotate'] },
    { name: 'side nav chevron', id: 'side-nav/default', target: (page) => page.locator('[data-side-nav-toggle] svg.transition-transform').first(), animates: ['transform', 'translate', 'scale', 'rotate'] },
    { name: 'table row hover', id: 'table/default', target: (page) => page.locator('tbody tr').first(), animates: ['color', 'background-color', 'border-color'] },
    { name: 'toast fade', id: 'toast/default', target: (page) => page.locator('[data-controller="uxor-toast"]').first(), animates: ['opacity', 'translate'] },
    { name: 'modal panel', id: 'modal/default', target: (page) => page.locator('dialog').first(), animates: ['opacity', 'scale'] },
    { name: 'modal backdrop', id: 'modal/default', target: (page) => page.locator('dialog').first(), pseudo: '::backdrop', animates: ['color', 'background-color'] },
    { name: 'markdown editor panel', id: 'markdown-editor/default', target: (page) => page.locator('#markdown-default_write'), animates: ['opacity'] },
];

for (const { name, id, target, pseudo, animates } of transitions) {
    test(`${name}: animates only what it names, and nothing under reduced motion`, async ({ page, warmVisit }) => {
        await open(page, id, 'no-preference', warmVisit);
        const free = await transitionOf(target(page), pseudo);
        expect(properties(free.property), `${name}: transition-property without a preference`).toEqual(expect.arrayContaining(animates));
        // a layout property only when it is the point: the sidebar's width
        for (const property of properties(free.property).filter((property) => !animates.includes(property))) {
            expect(LAYOUT, `${name}: transitions ${property}`).not.toContain(property);
        }

        await open(page, id, 'reduce', warmVisit);
        const reduced = await transitionOf(target(page), pseudo);
        expect(reduced.property, `${name}: transition-property under reduced motion`).toBe('none');
    });
}

test('a tabs trigger animates its colors only, no layout property, without a preference', async ({ page, warmVisit }) => {
    await open(page, 'tabs/default', 'no-preference', warmVisit);
    const { property, duration } = await transitionOf(page.getByRole('tab', { name: 'Profile' }));
    expect(property).not.toBe('all');
    for (const animated of properties(property)) {
        expect(LAYOUT, `transitions ${animated}`).not.toContain(animated);
    }
    expect(duration).not.toBe('0s');
});

for (const motion of ['reduce', 'no-preference'] as const) {
    test(`a tab panel enters on selection with ${motion} motion and keeps its selection for Turbo`, async ({ page, warmVisit }) => {
        await open(page, 'tabs/default', motion, warmVisit);
        const profile = page.getByRole('tabpanel', { name: 'Profile' });
        await expect(profile).toBeVisible();
        await expect(profile).not.toHaveAttribute('data-tabs-enter');

        const settings = page.getByRole('tab', { name: 'Settings' });
        const state = await settings.evaluate(async (trigger: HTMLButtonElement) => {
            trigger.click();
            // Stimulus reflects its activeTab value in a MutationObserver microtask.
            await Promise.resolve();
            const panel = document.getElementById(trigger.getAttribute('aria-controls')!)!;
            return {
                selected: trigger.ariaSelected,
                visible: panel.getClientRects().length > 0,
                fading: panel.getAnimations().some((animation) => (animation as CSSTransition).transitionProperty === 'opacity'),
                snapshotHasEntrance: (panel.cloneNode() as Element).hasAttribute('data-tabs-enter'),
            };
        });
        expect(state).toEqual({ selected: 'true', visible: true, fading: motion === 'no-preference', snapshotHasEntrance: false });
        await expect(profile).toBeHidden();
        const panel = page.getByRole('tabpanel', { name: 'Settings' });
        await page.evaluate(() => document.dispatchEvent(new Event('turbo:before-cache')));
        await expect(panel).not.toHaveAttribute('data-tabs-enter');
        await expect(panel).toBeVisible();
    });

    test(`a drawer opening with ${motion} motion takes focus immediately and closes cleanly`, async ({ page, warmVisit }) => {
        await open(page, 'drawer/default', motion, warmVisit);
        const dialog = page.locator('dialog').first();
        await expect(dialog).toBeVisible();
        await expect(dialog).not.toHaveAttribute('data-drawer-enter');
        await dialog.getByRole('button', { name: 'Apply' }).click();
        await expect(dialog).toBeHidden();
        const trigger = page.getByRole('button', { name: 'Filters' });
        await expect(trigger).toHaveAttribute('aria-expanded', 'false');
        // Opening and closing in the same task never leaves the drawer stuck open.
        const sameTask = await trigger.evaluate((button: HTMLButtonElement) => {
            button.focus();
            button.click();
            const drawer = document.getElementById(button.getAttribute('aria-controls')!) as HTMLDialogElement;
            const focusedInside = drawer.contains(document.activeElement);
            const sliding = drawer.getAnimations().some((animation) => (animation as CSSTransition).transitionProperty === 'translate');
            drawer.querySelector<HTMLButtonElement>('[data-action*="uxor-drawer#close"]')!.click();
            return { focusedInside, sliding, closed: !drawer.open, focusReturned: document.activeElement === button };
        });
        expect(sameTask).toEqual({ focusedInside: true, sliding: motion === 'no-preference', closed: true, focusReturned: true });

        // Opening, letting the drawer settle, then closing slides out under no-preference and closes immediately under reduced motion.
        await trigger.click();
        await expect(dialog).toBeVisible();
        await page.waitForTimeout(200);
        const closingState = await dialog.evaluate((drawer: HTMLDialogElement) => {
            drawer.querySelector<HTMLButtonElement>('[data-action*="uxor-drawer#close"]')!.click();
            return { open: drawer.open, closing: drawer.hasAttribute('data-closing') };
        });
        expect(closingState).toEqual({ open: motion === 'no-preference', closing: motion === 'no-preference' });
        await expect(dialog).toBeHidden();
        await expect(dialog).not.toHaveAttribute('data-closing');
        await expect(trigger).toHaveAttribute('aria-expanded', 'false');
    });

    test(`a dropdown enters cleanly with ${motion} motion without leaving transient attributes`, async ({ page, warmVisit }) => {
        await open(page, 'dropdown/default', motion, warmVisit);
        const trigger = page.locator('[data-uxor-dropdown-target="trigger"]').first();
        const content = page.locator('[data-uxor-dropdown-target="content"]').first();
        // The default preview starts open; close it first to exercise an interactive open.
        if ('true' === (await trigger.getAttribute('aria-expanded'))) {
            await trigger.click();
            await expect(content).toBeHidden();
        }
        const state = await trigger.evaluate((button: HTMLButtonElement) => {
            button.click();
            const menu = document.getElementById(button.getAttribute('aria-controls')!)!;
            return {
                fading: menu.getAnimations().some((animation) => (animation as CSSTransition).transitionProperty === 'opacity'),
                hasEnterAttr: menu.hasAttribute('data-dropdown-enter'),
            };
        });
        expect(state).toEqual({ fading: motion === 'no-preference', hasEnterAttr: false });
        await expect(content).toBeVisible();
    });

    if (motion === 'no-preference') {
        test('a body-positioned dropdown deep down a scrolled page does not jump during its entrance', async ({ page, warmVisit }) => {
            await open(page, 'dropdown/default', 'no-preference', warmVisit);
            const trigger = page.locator('[data-uxor-dropdown-target="trigger"]').first();
            const content = page.locator('[data-uxor-dropdown-target="content"]').first();
            if ('true' === (await trigger.getAttribute('aria-expanded'))) {
                await trigger.click();
                await expect(content).toBeHidden();
            }

            // Push the dropdown ~4,000 px down the page so any multiplicative scale on the translated menu would displace it by ~120 px.
            await page.evaluate(() => {
                const spacer = document.createElement('div');
                spacer.style.height = '4000px';
                document.body.prepend(spacer);
                document.body.style.display = 'block';
            });
            await trigger.scrollIntoViewIfNeeded();

            const sample = await trigger.evaluate(async (button: HTMLButtonElement) => {
                button.click();
                const menu = document.getElementById(button.getAttribute('aria-controls')!)!;
                const startTop = menu.getBoundingClientRect().top;
                await Promise.allSettled(menu.getAnimations().map((a) => a.finished));
                const endTop = menu.getBoundingClientRect().top;
                return { delta: Math.abs(endTop - startTop) };
            });
            expect(sample.delta, 'entrance offset stays within the 0.25rem slide (never scaled by scroll offset)').toBeLessThanOrEqual(8);
        });
    }

    test(`a popover enters cleanly with ${motion} motion without leaving transient attributes`, async ({ page, warmVisit }) => {
        await open(page, 'popover/default', motion, warmVisit);
        const trigger = page.locator('[data-uxor-popover-target="trigger"]').first();
        const content = page.locator('[data-uxor-popover-target="content"]').first();
        // The default preview starts open; close it first to exercise an interactive open.
        if ('true' === (await trigger.getAttribute('aria-expanded'))) {
            await trigger.click();
            await expect(content).toBeHidden();
        }
        const state = await trigger.evaluate(async (button: HTMLButtonElement) => {
            button.click();
            await Promise.resolve();
            const panel = document.getElementById(button.getAttribute('aria-controls')!)!;
            return {
                fading: panel.getAnimations().some((animation) => (animation as CSSTransition).transitionProperty === 'opacity'),
                hasEnterAttr: panel.hasAttribute('data-popover-enter'),
            };
        });
        expect(state).toEqual({ fading: motion === 'no-preference', hasEnterAttr: false });
        await expect(content).toBeVisible();
    });

    test(`a markdown editor panel enters using the theme subtle motion token with ${motion} motion while keeping the header bar still`, async ({ page, warmVisit }) => {
        await open(page, 'markdown-editor/default', motion, warmVisit);
        const editor = page.locator('[data-controller="uxor-markdown-editor"]').first();
        const header = editor.locator('> div').first();
        const previewPanel = page.locator('#markdown-default_preview');
        const beforeHeight = await header.evaluate((el) => Math.round(el.getBoundingClientRect().height));

        const timing = await previewPanel.evaluate((el) => {
            const rootToken = getComputedStyle(document.documentElement).getPropertyValue('--uxor-motion-duration-subtle').trim();
            const tokenMs = rootToken.endsWith('ms') ? Number.parseFloat(rootToken) : Number.parseFloat(rootToken) * 1000;
            const computed = getComputedStyle(el).transitionDuration;
            const computedMs = computed.endsWith('ms') ? Number.parseFloat(computed) : Number.parseFloat(computed) * 1000;
            return { tokenMs, computedMs };
        });
        if (motion === 'no-preference') {
            expect(timing.tokenMs).toBeGreaterThan(0);
            expect(timing.computedMs).toBeCloseTo(timing.tokenMs, 1);
        }

        await previewPanel.evaluate((el) => {
            const seen: string[] = [];
            (window as unknown as { mdTransitions: string[] }).mdTransitions = seen;
            el.addEventListener('transitionrun', (event) => {
                if (event.target === el) {
                    seen.push((event as TransitionEvent).propertyName);
                }
            });
        });

        await page.getByRole('tab', { name: 'Preview' }).click();
        await expect(previewPanel.getByRole('heading', { level: 2, name: 'Spring release' })).toBeVisible();
        await expect(previewPanel).not.toHaveAttribute('data-uxor-panel-enter');

        const afterHeight = await header.evaluate((el) => Math.round(el.getBoundingClientRect().height));
        expect(afterHeight, 'header bar height stays still when toolbar hides').toBe(beforeHeight);

        const ran = await page.evaluate(() => (window as unknown as { mdTransitions: string[] }).mdTransitions);
        if (motion === 'no-preference') {
            expect(ran).toContain('opacity');
        } else {
            expect(ran).toEqual([]);
        }
    });
}

coldTest('a markdown editor header bar keeps its height on Write -> Preview at phone width', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 667 });
    await open(page, 'markdown-editor/default', 'no-preference');
    const header = page.locator('[data-controller="uxor-markdown-editor"] > div').first();
    const beforeHeight = await header.evaluate((el) => Math.round(el.getBoundingClientRect().height));

    await page.getByRole('tab', { name: 'Preview' }).click();
    await expect(page.locator('#markdown-default_preview').getByRole('heading', { level: 2, name: 'Spring release' })).toBeVisible();

    const afterHeight = await header.evaluate((el) => Math.round(el.getBoundingClientRect().height));
    expect(afterHeight, 'narrow-screen header bar must not collapse a wrapped toolbar row').toBe(beforeHeight);
});

const animationNameOf = (locator: Locator) => locator.evaluate((element) => getComputedStyle(element).animationName);

test('the spinner and skeleton animate normally and stay static under reduced motion', async ({ page, warmVisit }) => {
    await open(page, 'spinner/default', 'no-preference', warmVisit);
    await expect.poll(() => animationDurationOf(page.locator('svg.animate-spin').first())).toBe('1s');
    await open(page, 'spinner/default', 'reduce', warmVisit);
    await expect.poll(() => animationNameOf(page.locator('svg.animate-spin').first())).toBe('none');

    await open(page, 'skeleton/default', 'no-preference', warmVisit);
    await expect.poll(() => animationDurationOf(page.locator('.animate-pulse').first())).toBe('2s');
    await open(page, 'skeleton/default', 'reduce', warmVisit);
    await expect.poll(() => animationNameOf(page.locator('.animate-pulse').first())).toBe('none');
});

// every animated element of the skeleton and spinner previews stays static under reduced motion, and the skeleton
// card placeholder exposes a single status region without nested pulses
for (const id of ['skeleton/default', 'skeleton/card-placeholder', 'skeleton/cold-load-versus-warm-refresh', 'spinner/default', 'spinner/spinner-with-card', 'spinner/buttons']) {
    test(`every loader in ${id} is static under reduced motion`, async ({ page, warmVisit }) => {
        await open(page, id, 'reduce', warmVisit);
        const loaders = page.locator('.animate-pulse, .animate-spin');
        const count = await loaders.count();
        expect(count, `${id}: expected loader elements`).toBeGreaterThan(0);
        const names = await loaders.evaluateAll((elements) => elements.map((element) => getComputedStyle(element).animationName));
        for (const name of names) {
            expect(name, `${id}: expected static loader under reduced motion`).toBe('none');
        }
    });
}

test('the skeleton card placeholder uses one status region without nested pulses', async ({ page, warmVisit }) => {
    await open(page, 'skeleton/card-placeholder', 'no-preference', warmVisit);
    await expect(page.getByRole('status')).toHaveCount(1);
    const nestedPulses = await page.locator('.animate-pulse .animate-pulse').count();
    expect(nestedPulses).toBe(0);
});

test('the skeleton cold-versus-warm example places its status regions outside aria-busy subtrees', async ({ page, warmVisit }) => {
    await open(page, 'skeleton/cold-load-versus-warm-refresh', 'no-preference', warmVisit);
    const statuses = page.getByRole('status');
    await expect(statuses).toHaveCount(2);
    const insideBusy = await statuses.evaluateAll((elements) => elements.some((el) => el.closest('[aria-busy="true"]') !== null));
    expect(insideBusy, 'status regions must not be inside or on aria-busy="true"').toBe(false);
});

/*
 * Dismissing: the alert hides and the toast leaves the DOM after their fade. Under reduced motion there is no fade:
 * both finish at once, within the click (checked in the same task, before any timer could run).
 */
for (const motion of ['reduce', 'no-preference'] as const) {
    test(`an alert dismissed with ${motion} motion is hidden`, async ({ page, warmVisit }) => {
        await open(page, 'alert/dismissing', motion, warmVisit);
        const alert = page.getByRole('alert').filter({ hasText: 'A simple info alert' });
        await alert.getByRole('button', { name: 'Close' }).click();
        await expect(alert).toBeHidden();
    });

    test(`a toast closed with ${motion} motion leaves the DOM`, async ({ page, warmVisit }) => {
        await open(page, 'toast/default', motion, warmVisit);
        const toasts = page.locator('[data-controller="uxor-toast"]');
        await expect(toasts).toHaveCount(2);
        await toasts.first().getByRole('button', { name: 'Close' }).click();
        await expect(toasts).toHaveCount(1);
    });

    test(`a modal opened and closed with ${motion} motion updates its trigger and hides`, async ({ page, warmVisit }) => {
        await open(page, 'modal/default', motion, warmVisit);
        const trigger = page.getByRole('button', { name: 'Open Modal' });
        const dialog = page.locator('dialog').first();
        await trigger.click();
        await expect(dialog).toBeVisible();
        await expect(trigger).toHaveAttribute('aria-expanded', 'true');
        await expect(dialog).not.toHaveAttribute('aria-hidden');

        await dialog.getByRole('button', { name: 'Decline' }).click();
        await expect(dialog).toBeHidden();
        await expect(trigger).toHaveAttribute('aria-expanded', 'false');
        await expect(dialog).not.toHaveAttribute('aria-hidden');
    });
}

/*
 * The modal's backdrop fades: in as the dialog opens, and out before it closes, the dialog still open (and modal) while
 * it fades. The fade in is seen by its transitionrun on the dialog's ::backdrop, while the dialog is open. The fade out
 * is seen as the transition itself (getAnimations): it must have finished when the dialog closes, and no frame may show
 * it running on a closed dialog. Its events are not the check: a fade out shorter than a frame has its transitionrun
 * and transitionend dispatched together after the close, whatever the order in which it ran.
 * Engines differ in what they run on a ::backdrop: Chromium and Firefox run both fades; WebKit the fade in (its events
 * name no pseudo-element, and the controller waits only for a transition it knows is the backdrop's, so it closes at
 * once). Firefox 159 (Playwright 1.65.1's) fades its ::backdrop as Chromium does; the Firefox of Playwright 1.58.2
 * ran neither.
 */
const BACKDROP_FADES: Record<string, { in: boolean; out: boolean }> = {
    chromium: { in: true, out: true },
    webkit: { in: true, out: false },
    firefox: { in: true, out: true },
};

const recordBackdropTransitions = (dialog: Locator) =>
    dialog.evaluate((element: HTMLDialogElement) => {
        const seen: string[] = [];
        (window as unknown as { backdropTransitions: string[] }).backdropTransitions = seen;
        for (const type of ['transitionrun', 'transitionend', 'transitioncancel']) {
            element.addEventListener(type, (event) => {
                const { pseudoElement, propertyName, target } = event as TransitionEvent;
                // the dialog itself transitions nothing: a background-color transition targeting it is its backdrop's
                if (target === element && 'background-color' === propertyName && ['::backdrop', ''].includes(pseudoElement)) {
                    seen.push(`${type} ${element.open ? 'open' : 'closed'}`);
                }
            });
        }
        element.addEventListener('close', () => seen.push('close'));
    });
const backdropTransitions = (page: Page) => page.evaluate(() => [...(window as unknown as { backdropTransitions: string[] }).backdropTransitions]);
const forgetBackdropTransitions = (page: Page) => page.evaluate(() => void ((window as unknown as { backdropTransitions: string[] }).backdropTransitions.length = 0));

/** Clicks the dialog's Decline button and says, within the click, whether the dialog is still open and fading out. */
const declineWithinTheClick = (dialog: Locator) =>
    dialog.evaluate((element: HTMLDialogElement) => {
        [...element.querySelectorAll('button')].find((button) => 'Decline' === button.textContent?.trim())!.click();
        return { open: element.open, closing: element.hasAttribute('data-closing') };
    });

type FadeOutWatch = { ended: string | null; alphaAtEnd: number | null; endedBeforeClose: boolean | null; runningWhileClosed: number; framesAfterClose: number };

/**
 * Clicks the dialog's Decline button once its backdrop's fade in has passed half its run (or ended), and says, within
 * the click, whether the dialog is still open and fading out, and for how long it fades. The wait is in the page, frame
 * by frame, so the close always starts during a fade in that is visibly under way: a click in its first frames would
 * reverse it into a fade out of a few milliseconds, or none at all, which tells nothing. The fade out is the backdrop
 * transition found after the click, and it must be a new one: a reversed transition is a new object, while a close that
 * no longer fades the backdrop would leave the fade in running, and the controller would wait for that. From the click
 * on, it watches the fade out: how it ended (its `finished` promise resolves when it runs to its end, and rejects when it
 * is cancelled), whether the dialog was still open then, and the backdrop's alpha at that moment; whether it had ended
 * when the dialog's open attribute went (seen before the next frame); and, each frame, whether it is running on a dialog
 * already closed. Its play state at the close is no evidence: closing the dialog removes its ::backdrop, and with it the
 * transition.
 */
const declineMidFadeIn = (dialog: Locator) =>
    dialog.evaluate(async (element: HTMLDialogElement) => {
        const backdropFade = () =>
            element.getAnimations({ subtree: true }).find((animation) => '::backdrop' === animation.effect?.pseudoElement
                && 'background-color' === (animation as CSSTransition).transitionProperty);
        const panelFade = () =>
            element.getAnimations().find((animation) => element === animation.effect?.target
                && !animation.effect?.pseudoElement
                && 'opacity' === (animation as CSSTransition).transitionProperty);
        // the backdrop's alpha: oklab(… / a) or rgba(…, a), and 1 when the color has none
        const backdropAlpha = () => {
            const color = getComputedStyle(element, '::backdrop').backgroundColor;
            const alpha = color.includes('/') ? color.split('/')[1] : /^rgba\(/.test(color) ? color.split(',')[3] : '1';
            return parseFloat(alpha);
        };
        let fadeIn = backdropFade();
        let waitFade = fadeIn ?? panelFade();
        while (waitFade && 'running' === waitFade.playState && (waitFade.effect?.getComputedTiming().progress ?? 1) < 0.5) {
            await new Promise((resolve) => requestAnimationFrame(resolve));
            fadeIn = backdropFade() ?? fadeIn;
            waitFade = fadeIn ?? panelFade() ?? waitFade;
        }
        const alphaAtClick = backdropAlpha();
        [...element.querySelectorAll('button')].find((button) => 'Decline' === button.textContent?.trim())!.click();
        const fadeOut = backdropFade();
        const watch: FadeOutWatch = { ended: fadeOut ? null : 'none', alphaAtEnd: null, endedBeforeClose: null, runningWhileClosed: 0, framesAfterClose: 0 };
        (window as unknown as { fadeOutWatch: FadeOutWatch }).fadeOutWatch = watch;
        fadeOut?.finished.then(
            () => {
                watch.ended = element.open ? 'finished while open' : 'finished after the close';
                watch.alphaAtEnd = element.open ? backdropAlpha() : null;
            },
            () => void (watch.ended = element.open ? 'cancelled while open' : 'cancelled by the close'),
        );
        if (element.open) {
            new MutationObserver((records, observer) => {
                if (!element.open) {
                    watch.endedBeforeClose = null !== watch.ended;
                    observer.disconnect();
                }
            }).observe(element, { attributes: true, attributeFilter: ['open'] });
        } else {
            watch.endedBeforeClose = false;
        }
        const frame = () => {
            if (!element.open) {
                watch.framesAfterClose++;
                if ('running' === fadeOut?.playState) {
                    watch.runningWhileClosed++;
                }
            }
            if (watch.framesAfterClose < 3) {
                requestAnimationFrame(frame);
            }
        };
        requestAnimationFrame(frame);
        return {
            open: element.open,
            closing: element.hasAttribute('data-closing'),
            fadeOutMs: Number(fadeOut?.effect?.getComputedTiming().duration ?? 0),
            newFadeOut: undefined !== fadeOut && fadeOut !== fadeIn,
            alphaAtClick,
        };
    });
const fadeOutWatch = (page: Page) => page.evaluate(() => ({ ...(window as unknown as { fadeOutWatch: FadeOutWatch }).fadeOutWatch }));

test('the modal backdrop fades in as the dialog opens and out before it closes', async ({ page, browserName, warmVisit }) => {
    const fades = BACKDROP_FADES[browserName];
    await open(page, 'modal/default', 'no-preference', warmVisit);
    const trigger = page.getByRole('button', { name: 'Open Modal' });
    const dialog = page.locator('dialog').first();
    await recordBackdropTransitions(dialog);

    for (const time of ['first', 'again after a fade out']) {
        await forgetBackdropTransitions(page);
        await trigger.click();
        await expect(dialog).toBeVisible();
        if (fades.in) {
            await expect.poll(() => backdropTransitions(page), `the backdrop fades in (${time})`).toContain('transitionrun open');
        }

        const { open: stillOpen, closing, fadeOutMs, newFadeOut, alphaAtClick } = await declineMidFadeIn(dialog);
        expect({ open: stillOpen, closing }, 'within the click: still open while the dialog panel and backdrop fade out').toEqual({ open: true, closing: true });
        if (fades.out) {
            // a fade in still running when the close starts is cancelled, and the fade out runs from its color: a fade
            // out of its own, which the dialog waits for
            expect(newFadeOut, `the click starts a fade out of its own, not the fade in still running (${time})`).toBe(true);
            expect(fadeOutMs, `the click starts the backdrop's fade out (${time})`).toBeGreaterThan(0);
            // the fade out runs while the dialog is open, then the dialog closes
            await expect.poll(async () => (await fadeOutWatch(page)).framesAfterClose, `the dialog closes after its fade out (${time})`).toBeGreaterThanOrEqual(3);
            const watch = await fadeOutWatch(page);
            expect(watch.ended, `the fade out ran to its end while the dialog was open (${time})`).toBe('finished while open');
            expect(watch.endedBeforeClose, `the fade out had ended when the dialog closed (${time})`).toBe(true);
            // it fades to transparent, from the color it had at the click
            expect(watch.alphaAtEnd, `the backdrop is transparent when its fade out ends (${time})`).toBeCloseTo(0, 2);
            expect(watch.alphaAtEnd!, `the backdrop faded from the alpha it had at the click (${time})`).toBeLessThan(alphaAtClick);
            expect(watch.runningWhileClosed, `no frame shows the fade out running on a closed dialog (${time})`).toBe(0);
        }
        await expect(dialog).toBeHidden();
        await expect(trigger).toHaveAttribute('aria-expanded', 'false');
        await expect(dialog).not.toHaveAttribute('aria-hidden');
        await expect(trigger).toBeFocused();
        expect(await dialog.evaluate((element) => element.hasAttribute('data-closing')), 'no closing state left behind').toBe(false);
    }
});

test('under reduced motion the modal backdrop does not fade, and the dialog closes at once', async ({ page, warmVisit }) => {
    await open(page, 'modal/default', 'reduce', warmVisit);
    const trigger = page.getByRole('button', { name: 'Open Modal' });
    const dialog = page.locator('dialog').first();
    await recordBackdropTransitions(dialog);

    await trigger.click();
    await expect(dialog).toBeVisible();
    expect(await declineWithinTheClick(dialog), 'closed within the click').toEqual({ open: false, closing: false });
    await expect(trigger).toHaveAttribute('aria-expanded', 'false');
    await expect.poll(() => backdropTransitions(page), 'closed, with no backdrop transition').toEqual(['close']);
});

test('a modal whose backdrop runs an endless animation of its own still closes', async ({ page, warmVisit }) => {
    await open(page, 'modal/default', 'no-preference', warmVisit);
    const trigger = page.getByRole('button', { name: 'Open Modal' });
    const dialog = page.locator('dialog').first();

    await trigger.click();
    await expect(dialog).toBeVisible();
    // an app's own backdrop animation (as `backdrop:animate-pulse` would give) never finishes: the close waits for the
    // backdrop's fade only. An engine that animates no ::backdrop throws here, and closes as it always does; Firefox
    // 159 (Playwright 1.65.1's) no longer throws, and closes after its fade.
    await dialog.evaluate((element) => {
        try {
            element.animate({ opacity: [1, 0.5] }, { duration: 1000, iterations: Infinity, pseudoElement: '::backdrop' });
        } catch {
            // no ::backdrop animation in this engine
        }
    });
    await dialog.getByRole('button', { name: 'Decline' }).click();
    await expect(dialog).toBeHidden();
    await expect(trigger).toHaveAttribute('aria-expanded', 'false');
});

test('a modal with an endlessly spinning child closes on Escape and reopens immediately', async ({ page, warmVisit }) => {
    await open(page, 'modal/default', 'no-preference', warmVisit);
    const trigger = page.getByRole('button', { name: 'Open Modal' });
    const dialog = page.locator('dialog').first();

    await trigger.click();
    await expect(dialog).toBeVisible();
    await dialog.evaluate((element) => {
        const spinner = document.createElement('span');
        spinner.setAttribute('data-testid', 'child-loader');
        element.append(spinner);
        spinner.animate({ transform: ['rotate(0deg)', 'rotate(360deg)'] }, { duration: 1000, iterations: Infinity });
    });

    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();
    await expect(trigger).toHaveAttribute('aria-expanded', 'false');

    await trigger.click();
    await expect(dialog).toBeVisible();
    await expect.poll(() => dialog.evaluate((element: HTMLDialogElement) => element.matches(':modal'))).toBe(true);
});

coldTest('the opt-in change cue highlights a newer visible revision once and stays quiet on unchanged, older, offscreen, cached and reduced-motion updates', async ({ page }) => {
    await open(page, 'dashboard-home/default', 'no-preference');
    const row = page.locator('#dashboard-home-order-1041');
    await row.scrollIntoViewIfNeeded();
    await expect(row).toBeVisible();
    const badge = row.locator('td').nth(1).locator('div').first();
    await expect(badge).toHaveText('Pending');

    // 1. Initial mount records revision 1 without highlighting.
    await badge.evaluate((el) => {
        el.setAttribute('data-controller', 'uxor-change-cue');
        el.setAttribute('data-uxor-change-cue-key-value', 'dashboard-home-order-1041');
        el.setAttribute('data-uxor-change-cue-revision-value', '1');
    });
    await page.waitForTimeout(50);
    await expect(badge).not.toHaveAttribute('data-uxor-change-cue');

    // 2. Meaningful change (revision 2: Pending -> Paid) highlights once and clears cleanly while staying readable.
    await badge.evaluate((el) => {
        el.textContent = 'Paid';
        el.setAttribute('data-uxor-change-cue-revision-value', '2');
    });
    await expect(badge).toHaveAttribute('data-uxor-change-cue', 'active');
    await expect.poll(() => badge.evaluate((el) => getComputedStyle(el).opacity)).toBe('1');
    await expect(badge).not.toHaveAttribute('data-uxor-change-cue', { timeout: 2000 });

    // 3. Real Turbo Stream replacement after reordering targets the stable row id, highlights once, and suppresses duplicates.
    await page.evaluate(() => {
        const rowEl = document.querySelector('#dashboard-home-order-1041')!;
        const tbody = rowEl.parentElement!;
        // Reorder rows so #1041 moves to the end and keep it in view before the stream arrives.
        tbody.append(rowEl);
        rowEl.scrollIntoView({ block: 'center' });
        const stream = document.createElement('turbo-stream');
        stream.setAttribute('action', 'replace');
        stream.setAttribute('target', 'dashboard-home-order-1041');
        stream.innerHTML = `<template><tr id="dashboard-home-order-1041"><th scope="row">#1041</th><td>Jese Leos</td><td><div data-controller="uxor-change-cue" data-uxor-change-cue-key-value="dashboard-home-order-1041" data-uxor-change-cue-revision-value="3" data-uxor-change-cue-highlight-value="true">Paid</div></td><td>$84.50</td></tr></template>`;
        document.body.append(stream);
    });
    const streamedBadge = page.locator('#dashboard-home-order-1041 td').nth(1).locator('div').first();
    await expect(streamedBadge).toHaveAttribute('data-uxor-change-cue', 'active');
    await expect(streamedBadge).not.toHaveAttribute('data-uxor-change-cue', { timeout: 2000 });

    // Delivering the exact same stream again (revision 3) must NOT replay the cue.
    await page.evaluate(() => {
        const stream = document.createElement('turbo-stream');
        stream.setAttribute('action', 'replace');
        stream.setAttribute('target', 'dashboard-home-order-1041');
        stream.innerHTML = `<template><tr id="dashboard-home-order-1041"><th scope="row">#1041</th><td>Jese Leos</td><td><div data-controller="uxor-change-cue" data-uxor-change-cue-key-value="dashboard-home-order-1041" data-uxor-change-cue-revision-value="3" data-uxor-change-cue-highlight-value="true">Paid</div></td><td>$84.50</td></tr></template>`;
        document.body.append(stream);
    });
    await page.waitForTimeout(50);
    await expect(page.locator('#dashboard-home-order-1041 td').nth(1).locator('div').first()).not.toHaveAttribute('data-uxor-change-cue');

    // 4. Duplicate, delayed older, missing-revision (highlight-only), cached copy, and offscreen deliveries stay quiet.
    const results = await page.evaluate(async () => {
        const probe = async (attrs: Record<string, string>, offscreen = false) => {
            const el = document.createElement('span');
            el.textContent = 'Paid';
            if (offscreen) {
                el.style.position = 'fixed';
                el.style.top = '5000px';
            }
            for (const [name, value] of Object.entries(attrs)) {
                el.setAttribute(name, value);
            }
            document.body.append(el);
            await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
            const state = el.getAttribute('data-uxor-change-cue');
            el.remove();
            return state;
        };
        return {
            duplicate: await probe({
                'data-controller': 'uxor-change-cue',
                'data-uxor-change-cue-key-value': 'dashboard-home-order-1041',
                'data-uxor-change-cue-revision-value': '3',
                'data-uxor-change-cue-highlight-value': 'true',
            }),
            older: await probe({
                'data-controller': 'uxor-change-cue',
                'data-uxor-change-cue-key-value': 'dashboard-home-order-1041',
                'data-uxor-change-cue-revision-value': '1',
                'data-uxor-change-cue-highlight-value': 'true',
            }),
            missingRevision: await probe({
                'data-controller': 'uxor-change-cue',
                'data-uxor-change-cue-key-value': 'dashboard-home-order-1041',
                'data-uxor-change-cue-highlight-value': 'true',
            }),
            cachedCopy: await probe({
                'data-controller': 'uxor-change-cue',
                'data-uxor-change-cue-key-value': 'dashboard-home-order-1041',
                'data-uxor-change-cue-revision-value': '4',
                'data-uxor-change-cue-highlight-value': 'true',
                'data-uxor-change-cue-shown': '',
            }),
            offscreen: await probe(
                {
                    'data-controller': 'uxor-change-cue',
                    'data-uxor-change-cue-key-value': 'dashboard-home-order-1041',
                    'data-uxor-change-cue-revision-value': '5',
                    'data-uxor-change-cue-highlight-value': 'true',
                },
                true,
            ),
        };
    });
    expect(results).toEqual({ duplicate: null, older: null, missingRevision: null, cachedCopy: null, offscreen: null });

    // 5. Reduced motion stays completely quiet while showing the updated status text.
    await open(page, 'dashboard-home/default', 'reduce');
    const reducedBadge = page.locator('#dashboard-home-order-1041 td').nth(1).locator('div').first();
    await reducedBadge.evaluate((el) => {
        el.textContent = 'Paid';
        el.setAttribute('data-controller', 'uxor-change-cue');
        el.setAttribute('data-uxor-change-cue-key-value', 'dashboard-home-order-1041-reduced');
        el.setAttribute('data-uxor-change-cue-revision-value', '2');
        el.setAttribute('data-uxor-change-cue-highlight-value', 'true');
    });
    await page.waitForTimeout(50);
    await expect(reducedBadge).not.toHaveAttribute('data-uxor-change-cue');
});

test('a demoted modal reconnecting with motion enabled closes synchronously and reopens in the top layer', async ({ page, warmVisit }) => {
    await open(page, 'modal/default', 'no-preference', warmVisit);
    const trigger = page.getByRole('button', { name: 'Open Modal' });
    const dialog = page.locator('dialog').first();

    await trigger.click();
    await expect(dialog).toBeVisible();
    await expect.poll(() => dialog.evaluate((element: HTMLDialogElement) => element.matches(':modal'))).toBe(true);
    // Let the entrance transition settle so an animated close starts a real panel exit transition.
    await expect.poll(() => dialog.evaluate((element: HTMLDialogElement) => element.getAnimations().length)).toBe(0);

    // Reparent the open dialog into a fresh modal wrapper without moveBefore (as a Live morph does in WebKit),
    // and let layout settle before the new controller connects so `data-closing` triggers real panel transitions.
    await dialog.evaluate(async (element: HTMLDialogElement) => {
        const wrapper = element.closest('[data-controller="uxor-modal"]')!;
        const replacement = wrapper.cloneNode(false) as HTMLElement;
        replacement.removeAttribute('data-controller');
        const triggerClone = wrapper.querySelector('[data-uxor-modal-target="trigger"]')!.cloneNode(true) as HTMLElement;
        triggerClone.setAttribute('aria-expanded', 'false');
        replacement.append(triggerClone, element);
        wrapper.replaceWith(replacement);
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        replacement.setAttribute('data-controller', 'uxor-modal');
    });

    await expect.poll(() =>
        dialog.evaluate((element: HTMLDialogElement) => ({
            open: element.open,
            modal: element.matches(':modal'),
            closing: element.hasAttribute('data-closing'),
            expanded: element.closest('[data-controller="uxor-modal"]')?.querySelector('[data-uxor-modal-target="trigger"]')?.getAttribute('aria-expanded'),
        })),
    ).toEqual({ open: true, modal: true, closing: false, expanded: 'true' });
});

test('under reduced motion an alert hides at once, without waiting for a fade', async ({ page, warmVisit }) => {
    await open(page, 'alert/dismissing', 'reduce', warmVisit);
    const hidden = await page.getByRole('alert').filter({ hasText: 'A simple info alert' }).evaluate((alert) => {
        (alert.querySelector('button') as HTMLButtonElement).click();
        return !alert.checkVisibility();
    });
    expect(hidden, 'hidden within the click').toBe(true);
});

test('under reduced motion a closed toast leaves the DOM at once, without waiting for a fade', async ({ page, warmVisit }) => {
    await open(page, 'toast/default', 'reduce', warmVisit);
    const connected = await page.locator('[data-controller="uxor-toast"]').first().evaluate((toast) => {
        (toast.querySelector('button') as HTMLButtonElement).click();
        return toast.isConnected;
    });
    expect(connected, 'still in the DOM after the click').toBe(false);
});
