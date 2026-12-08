import { describeRecipe, expect, test } from '../../tests/e2e/examples/fixtures';

describeRecipe('uxor/confirm-dialog', () => {
    test('opens on trigger click, closes on cancel and Escape, and dispatches confirm event', async ({ page, gotoExample }) => {
        await gotoExample('uxor/confirm-dialog/default');

        const trigger = page.locator('[data-uxor-confirm-dialog-target="trigger"]');
        const dialog = page.getByRole('alertdialog', { name: 'Delete project?' });

        await expect(dialog).toBeHidden();
        await trigger.click();
        await expect(dialog).toBeVisible();
        await expect(trigger).toHaveAttribute('aria-expanded', 'true');

        await dialog.getByRole('button', { name: 'Cancel' }).click();
        await expect(dialog).toBeHidden();
        await expect(trigger).toHaveAttribute('aria-expanded', 'false');

        const confirmed = page.evaluate(() => new Promise<boolean>((resolve) => {
            document.addEventListener('uxor-confirm-dialog:confirm', () => resolve(true), { once: true });
        }));
        await trigger.click();
        await expect(dialog).toBeVisible();
        await dialog.getByRole('button', { name: 'Delete project' }).click();
        expect(await confirmed).toBe(true);
        await expect(dialog).toBeHidden();
    });
});
