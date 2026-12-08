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

    test('preserves an explicit error status on an earlier step across connect and navigation', async ({ page, gotoExample }) => {
        await gotoExample('uxor/stepper/default');

        // Disconnect, mark step 1 with an explicit error status while step 2 is current, then reconnect.
        await page.evaluate(() => {
            const root = document.querySelector('[data-controller="uxor-stepper"]')!;
            const step1 = root.querySelector('li[data-step="1"]')!;
            step1.setAttribute('data-status', 'error');
            step1.setAttribute('data-explicit-status', 'error');
            root.removeAttribute('data-controller');
        });
        await page.evaluate(() => {
            document.querySelector('[data-uxor-stepper-current-value]')!.setAttribute('data-controller', 'uxor-stepper');
        });

        const step1 = page.locator('[data-controller="uxor-stepper"] li[data-step="1"]');
        await expect(step1).toHaveAttribute('data-status', 'error');
        await expect(step1.locator('[data-stepper-check]')).toBeHidden();
        await expect(step1.locator('[data-stepper-number]')).toBeVisible();

        await page.getByRole('button', { name: 'Next step' }).click();
        await expect(step1).toHaveAttribute('data-status', 'error');
    });
});
