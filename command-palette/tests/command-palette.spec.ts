import { describeRecipe, expect, test } from '../../tests/e2e/examples/fixtures';

describeRecipe('uxor/command-palette', () => {
    test('opens via trigger or shortcut, filters items and groups live, and closes on Escape', async ({ page, gotoExample }) => {
        await gotoExample('uxor/command-palette/default');

        const trigger = page.getByRole('button', { name: /Search/ });
        const dialog = page.getByRole('dialog', { name: 'Command palette' });

        await expect(dialog).toBeHidden();
        await trigger.click();
        await expect(dialog).toBeVisible();

        const search = dialog.getByRole('combobox', { name: 'Command palette' });
        await expect(search).toBeFocused();
        const listboxId = await dialog.getByRole('listbox', { name: 'Command palette' }).getAttribute('id');
        expect(listboxId).toBeTruthy();
        await expect(search).toHaveAttribute('aria-controls', listboxId!);
        await expect(search).toHaveAttribute('aria-expanded', 'true');

        const firstActiveId = await search.getAttribute('aria-activedescendant');
        expect(firstActiveId).toBeTruthy();
        await expect(dialog.locator(`#${firstActiveId}`)).toHaveAttribute('aria-selected', 'true');

        await search.press('ArrowDown');
        const secondActiveId = await search.getAttribute('aria-activedescendant');
        expect(secondActiveId).toBeTruthy();
        expect(secondActiveId).not.toBe(firstActiveId);
        await expect(dialog.locator(`#${secondActiveId}`)).toHaveAttribute('aria-selected', 'true');

        await search.fill('billing');
        await expect(dialog.getByRole('option', { name: /Orders/ })).toBeVisible();
        await expect(dialog.getByRole('option', { name: /Dashboard/ })).toBeHidden();
        await expect(dialog.getByText('No matching commands.')).toBeHidden();
        const filteredActiveId = await search.getAttribute('aria-activedescendant');
        expect(filteredActiveId).toBeTruthy();
        await expect(dialog.locator(`#${filteredActiveId}`)).toContainText('Orders');

        await search.fill('zzzz-no-match');
        await expect(dialog.getByText('No matching commands.')).toBeVisible();
        await expect(search).not.toHaveAttribute('aria-activedescendant');

        await search.press('Escape');
        await expect(dialog).toBeHidden();
        const closedInput = page.locator('[data-uxor-command-palette-target="input"]');
        await expect(closedInput).toHaveAttribute('aria-expanded', 'false');
        await expect(closedInput).not.toHaveAttribute('aria-activedescendant');
        await expect(trigger).toHaveAttribute('aria-expanded', 'false');
    });
});
