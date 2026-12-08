import { describeRecipe, expect, test } from '../../tests/e2e/examples/fixtures';

describeRecipe('uxor/accordion', () => {
    test('expands one item at a time in single mode and navigates triggers with arrow keys', async ({ page, gotoExample }) => {
        await gotoExample('uxor/accordion/default');

        const first = page.getByRole('button', { name: /How does UXor install/ });
        const second = page.getByRole('button', { name: /Does it require Node\.js/ });
        const third = page.getByRole('button', { name: /How is reduced motion/ });

        await expect(first).toHaveAttribute('aria-expanded', 'true');
        await expect(second).toHaveAttribute('aria-expanded', 'false');

        await second.click();
        await expect(second).toHaveAttribute('aria-expanded', 'true');
        await expect(first).toHaveAttribute('aria-expanded', 'false');

        await second.press('ArrowDown');
        await expect(third).toBeFocused();
        await third.press('Home');
        await expect(first).toBeFocused();
        await first.press('End');
        await expect(third).toBeFocused();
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
});
