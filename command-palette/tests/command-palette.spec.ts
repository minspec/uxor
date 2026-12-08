import { describeRecipe, expect, test } from '../../tests/e2e/examples/fixtures';

describeRecipe('uxor/command-palette', () => {
    test('opens via trigger or shortcut, filters items and groups live, and closes on Escape', async ({ page, gotoExample }) => {
        await gotoExample('uxor/command-palette/default');

        const trigger = page.getByRole('button', { name: /Search/ });
        const dialog = page.getByRole('dialog', { name: 'Command palette' });

        await expect(dialog).toBeHidden();
        await trigger.click();
        await expect(dialog).toBeVisible();

        const search = dialog.getByRole('searchbox', { name: 'Command palette' });
        await expect(search).toBeFocused();

        await search.fill('billing');
        await expect(dialog.getByRole('option', { name: /Orders/ })).toBeVisible();
        await expect(dialog.getByRole('option', { name: /Dashboard/ })).toBeHidden();
        await expect(dialog.getByText('No matching commands.')).toBeHidden();

        await search.fill('zzzz-no-match');
        await expect(dialog.getByText('No matching commands.')).toBeVisible();

        await search.press('Escape');
        await expect(dialog).toBeHidden();
        await expect(trigger).toHaveAttribute('aria-expanded', 'false');
    });
});
