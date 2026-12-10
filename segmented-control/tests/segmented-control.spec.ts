import { describeRecipe, expect, test } from '../../tests/e2e/examples/fixtures';

describeRecipe('uxor/segmented-control', () => {
    test('switches selection via click and keyboard arrows, ignores modifier shortcuts, and dispatches input/change events', async ({ page, gotoExample }) => {
        await gotoExample('uxor/segmented-control/default');

        const group = page.getByRole('radiogroup', { name: 'Time period' });
        const d7 = group.getByRole('radio', { name: '7 days' });
        const d30 = group.getByRole('radio', { name: '30 days' });
        const d90 = group.getByRole('radio', { name: '90 days' });

        await expect(d30).toHaveAttribute('aria-checked', 'true');
        await expect(d30).toHaveAttribute('tabindex', '0');

        const changed = page.evaluate(
            () =>
                new Promise<string>((resolve) => {
                    document.addEventListener('uxor-segmented-control:change', (event) => resolve((event as CustomEvent).detail.value), { once: true });
                }),
        );

        await d30.focus();
        // Modifier chord (browser Back/Forward) must not move radio selection.
        await d30.press('Alt+ArrowLeft');
        await expect(d30).toHaveAttribute('aria-checked', 'true');

        await d30.press('ArrowRight');
        await expect(d90).toBeFocused();
        await expect(d90).toHaveAttribute('aria-checked', 'true');
        await expect(d30).toHaveAttribute('aria-checked', 'false');
        expect(await changed).toBe('90d');

        await d7.click();
        await expect(d7).toHaveAttribute('aria-checked', 'true');
        await expect(d90).toHaveAttribute('aria-checked', 'false');
    });

    test('recovers roving tabindex when the active item is disabled and follows form.reset()', async ({ page, gotoExample }) => {
        await gotoExample('uxor/segmented-control/default');

        const group = page.getByRole('radiogroup', { name: 'Time period' });
        const d7 = group.getByRole('radio', { name: '7 days' });
        const d30 = group.getByRole('radio', { name: '30 days' });
        const d90 = group.getByRole('radio', { name: '90 days' });

        // Attach a hidden input and enclosing form to exercise form.reset() synchronization.
        await page.evaluate(() => {
            const root = document.querySelector('[data-controller="uxor-segmented-control"]')!;
            const form = document.createElement('form');
            form.id = 'segmented-reset-form';
            const input = document.createElement('input');
            input.type = 'hidden';
            input.name = 'period';
            input.value = '30d';
            input.setAttribute('data-uxor-segmented-control-target', 'input');
            root.prepend(input);
            root.parentNode!.insertBefore(form, root);
            form.append(root);
        });

        const events: string[] = [];
        await page.evaluate(() => {
            (window as any).__segEvents = [];
            const input = document.querySelector('input[name="period"]')!;
            input.addEventListener('input', () => (window as any).__segEvents.push('input'));
            input.addEventListener('change', () => (window as any).__segEvents.push('change'));
        });

        await d90.click();
        expect(await page.evaluate(() => (window as any).__segEvents)).toEqual(['input', 'change']);
        expect(await page.evaluate(() => new FormData(document.getElementById('segmented-reset-form') as HTMLFormElement).get('period'))).toBe('90d');

        // form.reset() restores the server-rendered default synchronously so FormData sees it immediately.
        const formDataAfterReset = await page.evaluate(() => {
            const form = document.getElementById('segmented-reset-form') as HTMLFormElement;
            form.reset();
            return new FormData(form).get('period');
        });
        expect(formDataAfterReset).toBe('30d');
        await expect(d30).toHaveAttribute('aria-checked', 'true');
        await expect(d30).toHaveAttribute('tabindex', '0');

        // Disabling the currently active item moves selection and tab stop to the first enabled item.
        await d30.evaluate((btn: HTMLButtonElement) => {
            btn.disabled = true;
        });
        await expect(d7).toHaveAttribute('aria-checked', 'true');
        await expect(d7).toHaveAttribute('tabindex', '0');
        await expect(d30).toHaveAttribute('tabindex', '-1');
        expect(events).toEqual([]);

        // Disabling the remaining enabled choices clears selection, hidden input, and aria-checked.
        await d7.evaluate((btn: HTMLButtonElement) => {
            btn.disabled = true;
        });
        await d90.evaluate((btn: HTMLButtonElement) => {
            btn.disabled = true;
        });
        await expect(d7).toHaveAttribute('aria-checked', 'false');
        await expect(d30).toHaveAttribute('aria-checked', 'false');
        await expect(d90).toHaveAttribute('aria-checked', 'false');
        await expect(d7).toHaveAttribute('tabindex', '-1');
        await expect(d90).toHaveAttribute('tabindex', '-1');
        expect(await page.evaluate(() => new FormData(document.getElementById('segmented-reset-form') as HTMLFormElement).get('period'))).toBe('');
    });
});
