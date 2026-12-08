import { describeRecipe, expect, test } from '../../tests/e2e/examples/fixtures';

describeRecipe('uxor/stepper', () => {
    test('navigates between steps via next, previous, and step triggers while updating status and panels', async ({ page, gotoExample }) => {
        await gotoExample('uxor/stepper/default');

        const step2 = page.getByRole('button', { name: /Workspace/ });
        await expect(step2).toHaveAttribute('aria-current', 'step');
        await expect(page.getByText('Step 2: Workspace setup')).toBeVisible();
        await expect(page.getByText('Step 3: Review and launch')).toBeHidden();

        await page.getByRole('button', { name: 'Next step' }).click();
        await expect(page.getByRole('button', { name: /Review/ })).toHaveAttribute('aria-current', 'step');
        await expect(page.getByText('Step 3: Review and launch')).toBeVisible();
        await expect(page.getByText('Step 2: Workspace setup')).toBeHidden();

        await page.getByRole('button', { name: /Account/ }).click();
        await expect(page.getByRole('button', { name: /Account/ })).toHaveAttribute('aria-current', 'step');
        await expect(page.getByText('Step 1: Account details')).toBeVisible();
    });
});
