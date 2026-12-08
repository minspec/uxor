import { describeRecipe, expect, test } from '../../tests/e2e/examples/fixtures';

describeRecipe('uxor/segmented-control', () => {
    test('switches selection via click and keyboard arrows while dispatching change events', async ({ page, gotoExample }) => {
        await gotoExample('uxor/segmented-control/default');

        const group = page.getByRole('radiogroup', { name: 'Time period' });
        const d7 = group.getByRole('radio', { name: '7 days' });
        const d30 = group.getByRole('radio', { name: '30 days' });
        const d90 = group.getByRole('radio', { name: '90 days' });

        await expect(d30).toHaveAttribute('aria-checked', 'true');
        await expect(d30).toHaveAttribute('tabindex', '0');

        const changed = page.evaluate(() => new Promise<string>((resolve) => {
            document.addEventListener('uxor-segmented-control:change', (event) => resolve((event as CustomEvent).detail.value), { once: true });
        }));

        await d30.focus();
        await d30.press('ArrowRight');
        await expect(d90).toBeFocused();
        await expect(d90).toHaveAttribute('aria-checked', 'true');
        await expect(d30).toHaveAttribute('aria-checked', 'false');
        expect(await changed).toBe('90d');

        await d7.click();
        await expect(d7).toHaveAttribute('aria-checked', 'true');
        await expect(d90).toHaveAttribute('aria-checked', 'false');
    });
});
