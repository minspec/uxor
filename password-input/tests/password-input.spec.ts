import { describeRecipe, expect, test } from '../../tests/e2e/examples/fixtures';

describeRecipe('uxor/password-input', () => {
    test('toggles password visibility, updates strength meter, and re-masks on turbo:before-cache', async ({ page, gotoExample }) => {
        await gotoExample('uxor/password-input/default');

        const input = page.locator('#preview-new-password');
        const toggle = page.locator('[data-controller="uxor-password-input"]').nth(1).locator('[data-uxor-password-input-target="toggle"]');
        const strength = page.locator('[data-uxor-password-input-target="strength"]');

        await expect(input).toHaveAttribute('type', 'password');
        await input.fill('weak');
        await expect(strength).toHaveAttribute('data-level', '1');

        await input.fill('CorrectHorse99!');
        await expect(strength).toHaveAttribute('data-level', '4');

        await toggle.click();
        await expect(input).toHaveAttribute('type', 'text');
        await expect(toggle).toHaveAttribute('aria-pressed', 'true');
        await expect(toggle).toHaveAttribute('aria-label', 'Hide password');

        await page.evaluate(() => document.dispatchEvent(new Event('turbo:before-cache')));
        await expect(input).toHaveAttribute('type', 'password');
        await expect(toggle).toHaveAttribute('aria-pressed', 'false');
    });
});
