import { describeRecipe, expect, test } from '../../tests/e2e/examples/fixtures';

describeRecipe('uxor/accordion', () => {
    test('expands one item at a time in single mode, dispatches toggle events, and navigates triggers with arrow keys', async ({ page, gotoExample }) => {
        await gotoExample('uxor/accordion/default');

        const first = page.getByRole('button', { name: /How does UXor install/ });
        const second = page.getByRole('button', { name: /Does it require Node\.js/ });
        const third = page.getByRole('button', { name: /How is reduced motion/ });

        await expect(first).toHaveAttribute('aria-expanded', 'true');
        await expect(second).toHaveAttribute('aria-expanded', 'false');

        const toggled = page.evaluate(
            () =>
                new Promise<{ value: string; open: boolean }>((resolve) => {
                    document.addEventListener('uxor-accordion:toggle', (event) => resolve((event as CustomEvent).detail), { once: true });
                }),
        );

        await second.click();
        expect(await toggled).toEqual({ value: 'runtime', open: true });
        await expect(second).toHaveAttribute('aria-expanded', 'true');
        await expect(first).toHaveAttribute('aria-expanded', 'false');

        // Modifier-chord navigation must not hijack browser shortcuts.
        await second.focus();
        await second.press('Alt+ArrowDown');
        await expect(second).toBeFocused();

        await second.press('ArrowDown');
        await expect(third).toBeFocused();
        await third.press('Home');
        await expect(first).toBeFocused();
        await first.press('End');
        await expect(third).toBeFocused();
    });

    test('enforces at most one open item on connect in single mode', async ({ page, gotoExample }) => {
        await gotoExample('uxor/accordion/default');

        // Simulate two items rendered open in single mode and reconnect the controller.
        await page.evaluate(() => {
            const root = document.querySelector('[data-controller="uxor-accordion"]')!;
            const triggers = root.querySelectorAll<HTMLButtonElement>('[data-uxor-accordion-target="trigger"]');
            const panels = root.querySelectorAll<HTMLElement>('[data-uxor-accordion-target="panel"]');
            triggers[0].setAttribute('aria-expanded', 'true');
            triggers[1].setAttribute('aria-expanded', 'true');
            panels[0].hidden = false;
            panels[1].hidden = false;
            root.removeAttribute('data-controller');
        });
        await page.evaluate(() => {
            document.querySelector('[data-uxor-accordion-multiple-value]')!.setAttribute('data-controller', 'uxor-accordion');
        });

        await expect(page.locator('[data-controller="uxor-accordion"] [aria-expanded="true"]')).toHaveCount(1);
        await expect(page.locator('[data-controller="uxor-accordion"] [data-uxor-accordion-target="panel"]:not([hidden])')).toHaveCount(1);
    });

    test('allows multiple items to stay open in multiple mode', async ({ page, gotoExample }) => {
        await gotoExample('uxor/accordion/flush-multiple');

        const first = page.getByRole('button', { name: 'Billing cycle' });
        const second = page.getByRole('button', { name: 'Cancellation' });

        await expect(first).toHaveAttribute('aria-expanded', 'true');
        await expect(second).toHaveAttribute('aria-expanded', 'true');

        await first.click();
        await expect(first).toHaveAttribute('aria-expanded', 'false');
        await expect(second).toHaveAttribute('aria-expanded', 'true');
    });

    test('only inspects already-expanded items when opening an item in single mode', async ({ page, gotoExample }) => {
        await gotoExample('uxor/accordion/default');

        // Collapse the initially open item first, then instrument panel id reads while opening item 2.
        await page.getByRole('button', { name: /How does UXor install/ }).click();
        await expect(page.locator('[data-controller="uxor-accordion"] [aria-expanded="true"]')).toHaveCount(0);

        await page.evaluate(() => {
            const triggers = [...document.querySelectorAll('[data-uxor-accordion-target="trigger"]')];
            (window as any).__controlsReads = 0;
            for (const btn of triggers) {
                const orig = btn.getAttribute.bind(btn);
                btn.getAttribute = (name: string) => {
                    if ('aria-controls' === name) {
                        (window as any).__controlsReads++;
                    }
                    return orig(name);
                };
            }
        });

        await page.getByRole('button', { name: /Does it require Node\.js/ }).click();
        // Only the clicked trigger should look up its panel (1 read, not 3).
        expect(await page.evaluate(() => (window as any).__controlsReads)).toBe(1);
    });
});
