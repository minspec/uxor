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

    test('clears aria-current on a noninteractive step inner element when navigating away', async ({ page, gotoExample }) => {
        await gotoExample('uxor/stepper/default');

        // Mirror Step.html.twig interactive=false markup: an inner <div> carrying aria-current="step".
        await page.evaluate(() => {
            const root = document.querySelector('[data-controller="uxor-stepper"]')!;
            for (const step of ['2', '3']) {
                const li = root.querySelector(`li[data-step="${step}"]`)!;
                const btn = li.querySelector('button')!;
                const div = document.createElement('div');
                div.className = 'flex items-start gap-3 rounded-base p-2';
                if (btn.hasAttribute('aria-current')) {
                    div.setAttribute('aria-current', btn.getAttribute('aria-current')!);
                }
                while (btn.firstChild) {
                    div.append(btn.firstChild);
                }
                btn.replaceWith(div);
            }
        });

        const root = page.locator('[data-controller="uxor-stepper"]');
        const step2Div = root.locator('li[data-step="2"] > div');
        const step3Div = root.locator('li[data-step="3"] > div');
        await expect(step2Div).toHaveAttribute('aria-current', 'step');
        await expect(root.locator('[aria-current="step"]')).toHaveCount(1);

        await page.getByRole('button', { name: 'Next step' }).click();
        await expect(step2Div).not.toHaveAttribute('aria-current', 'step');
        await expect(step3Div).toHaveAttribute('aria-current', 'step');
        await expect(root.locator('[aria-current="step"]')).toHaveCount(1);
    });
});
