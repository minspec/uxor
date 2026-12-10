import { describeRecipe, expect, test } from '../../tests/e2e/examples/fixtures';

describeRecipe('uxor/stepper', () => {
    test('navigates between steps via next, previous, and step triggers while updating status, sr-only labels, and panels', async ({ page, gotoExample }) => {
        await gotoExample('uxor/stepper/default');

        const step1 = page.getByRole('button', { name: /Account/ });
        const step2 = page.getByRole('button', { name: /Workspace/ });
        await expect(step1).toContainText('(Completed)');
        await expect(step2).toHaveAttribute('aria-current', 'step');
        await expect(page.getByText('Step 2: Workspace setup')).toBeVisible();
        await expect(page.getByText('Step 3: Review and launch')).toBeHidden();

        await page.getByRole('button', { name: 'Next step' }).click();
        await expect(page.getByRole('button', { name: /Review/ })).toHaveAttribute('aria-current', 'step');
        await expect(step2).toContainText('(Completed)');
        await expect(page.getByText('Step 3: Review and launch')).toBeVisible();
        await expect(page.getByText('Step 2: Workspace setup')).toBeHidden();

        await step1.click();
        await expect(step1).toHaveAttribute('aria-current', 'step');
        await expect(page.getByText('Step 1: Account details')).toBeVisible();
    });

    test('disables upcoming step buttons in linear mode and shows error icon with sr-only status text', async ({ page, gotoExample }) => {
        await gotoExample('uxor/stepper/vertical-with-error-state');

        const step2Li = page.locator('[data-controller="uxor-stepper"] li[data-step="2"]');
        await expect(step2Li).toHaveAttribute('data-status', 'error');
        await expect(step2Li.locator('[data-stepper-error]')).toBeVisible();
        await expect(step2Li.locator('[data-stepper-number]')).toBeHidden();
        await expect(step2Li.locator('[data-stepper-control]')).toHaveAttribute('aria-current', 'step');
        await expect(step2Li.locator('[data-stepper-sr-status]')).toHaveText(' (Error)');

        // Toggling linear mode disables upcoming buttons and unlocks them as current advances.
        await page.evaluate(() => {
            document.querySelector('[data-controller="uxor-stepper"]')!.setAttribute('data-uxor-stepper-linear-value', 'true');
        });
        await expect(page.locator('li[data-step="3"] button')).toBeDisabled();
        await expect(page.locator('li[data-step="1"] button')).toBeEnabled();
    });

    test('preserves an explicit error status on an earlier step across connect and navigation', async ({ page, gotoExample }) => {
        await gotoExample('uxor/stepper/default');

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
        await expect(step1.locator('[data-stepper-error]')).toBeVisible();
        await expect(step1.locator('[data-stepper-number]')).toBeHidden();

        await page.getByRole('button', { name: 'Next step' }).click();
        await expect(step1).toHaveAttribute('data-status', 'error');
    });

    test('clears aria-current on a noninteractive step inner element when navigating away', async ({ page, gotoExample }) => {
        await gotoExample('uxor/stepper/default');

        await page.evaluate(() => {
            const root = document.querySelector('[data-controller="uxor-stepper"]')!;
            for (const step of ['2', '3']) {
                const li = root.querySelector(`li[data-step="${step}"]`)!;
                const btn = li.querySelector('button')!;
                const div = document.createElement('div');
                div.className = 'flex items-start gap-3 rounded-base p-2';
                div.setAttribute('data-stepper-control', '');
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
        const step2Div = root.locator('li[data-step="2"] [data-stepper-control]');
        const step3Div = root.locator('li[data-step="3"] [data-stepper-control]');
        await expect(step2Div).toHaveAttribute('aria-current', 'step');
        await expect(root.locator('[aria-current="step"]')).toHaveCount(1);

        await page.getByRole('button', { name: 'Next step' }).click();
        await expect(step2Div).not.toHaveAttribute('aria-current', 'step');
        await expect(step3Div).toHaveAttribute('aria-current', 'step');
        await expect(root.locator('[aria-current="step"]')).toHaveCount(1);
    });
});
