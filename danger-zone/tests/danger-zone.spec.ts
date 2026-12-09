import { describeRecipe, expect, test } from '../../tests/e2e/examples/fixtures';

describeRecipe('uxor/danger-zone', () => {
    test('opens ConfirmDialog with the CSRF-protected POST form and closes cleanly on Escape', async ({ page, gotoExample }) => {
        await gotoExample('uxor/danger-zone/default');

        const trigger = page.getByRole('button', { name: 'Delete project' });
        const dialog = page.getByRole('alertdialog', { name: 'Delete Atlas API?' });

        await expect(dialog).toBeHidden();
        await trigger.click();
        await expect(dialog).toBeVisible();

        const form = dialog.locator('form[method="post"]');
        await expect(form).toHaveCount(1);
        await expect(form.locator('input[type="hidden"][name="_token"]')).toHaveAttribute('value', 'preview-only');
        await expect(form.getByRole('button', { name: 'Delete project' })).toHaveAttribute('type', 'submit');

        await page.keyboard.press('Escape');
        await expect(dialog).toBeHidden();
        await expect(trigger).toBeFocused();
    });

    test('disabled state links its explanation via aria-describedby and renders no form or token', async ({ page, gotoExample }) => {
        await gotoExample('uxor/danger-zone/unavailable-action');

        const button = page.getByRole('button', { name: 'Delete organization' });
        await expect(button).toBeDisabled();
        const reasonId = await button.getAttribute('aria-describedby');
        expect(reasonId).toBeTruthy();
        await expect(page.locator(`#${reasonId}`)).toContainText('Transfer organization ownership');
        await expect(page.locator('form, input[type="hidden"]')).toHaveCount(0);
    });
});
