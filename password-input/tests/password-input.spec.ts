import { describeRecipe, expect, test } from '../../tests/e2e/examples/fixtures';

describeRecipe('uxor/password-input', () => {
    test('toggles password visibility without stealing focus, updates strength meter, re-masks on form submit/reset, and re-masks on turbo:before-cache', async ({ page, gotoExample }) => {
        await gotoExample('uxor/password-input/default');

        const input = page.locator('#preview-new-password');
        const toggle = page.locator('[data-controller="uxor-password-input"]').nth(1).locator('[data-uxor-password-input-target="toggle"]');
        const strength = page.locator('[data-uxor-password-input-target="strength"]');

        await expect(input).toHaveAttribute('type', 'password');
        await expect(input).toHaveAttribute('aria-describedby', 'preview-new-password-strength');
        await expect(toggle).not.toHaveAttribute('aria-pressed');
        await expect(toggle).toHaveAttribute('aria-label', 'Show password');

        await input.fill('weak');
        await expect(strength).toHaveAttribute('data-level', '1');
        await expect(page.locator('#preview-new-password-strength')).toHaveText('Weak');

        await input.fill('CorrectHorse99!');
        await expect(strength).toHaveAttribute('data-level', '4');
        await expect(page.locator('#preview-new-password-strength')).toHaveText('Strong');

        await toggle.focus();
        await toggle.click();
        await expect(input).toHaveAttribute('type', 'text');
        await expect(toggle).toHaveAttribute('aria-label', 'Hide password');
        await expect(toggle).toBeFocused();

        await page.evaluate(() => document.dispatchEvent(new Event('turbo:before-cache')));
        await expect(input).toHaveAttribute('type', 'password');
        await expect(toggle).toHaveAttribute('aria-label', 'Show password');

        // Wrap in a form to verify submit re-masking (autofill safety) and form.reset() recovery.
        await page.evaluate(() => {
            const form = document.createElement('form');
            form.id = 'pw-test-form';
            form.addEventListener('submit', (event) => event.preventDefault());
            const host = document.querySelectorAll('[data-controller="uxor-password-input"]')[1]!;
            host.parentNode!.insertBefore(form, host);
            form.append(host);
        });

        await toggle.click();
        await expect(input).toHaveAttribute('type', 'text');
        await page.evaluate(() => {
            const form = document.getElementById('pw-test-form') as HTMLFormElement;
            form.dispatchEvent(new SubmitEvent('submit', { bubbles: true, cancelable: true }));
        });
        await expect(input).toHaveAttribute('type', 'password');

        await toggle.click();
        await expect(input).toHaveAttribute('type', 'text');
        await page.evaluate(() => (document.getElementById('pw-test-form') as HTMLFormElement).reset());
        await expect(input).toHaveAttribute('type', 'password');
        await expect(input).toHaveValue('');
        await expect(strength).toHaveAttribute('data-level', '0');
    });
});
