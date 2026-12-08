import { describeRecipe, expect, test } from '../../tests/e2e/examples/fixtures';

describeRecipe('uxor/copy-button', () => {
    test('copies text from target element, updates visible and screen-reader feedback, and resets on turbo:before-cache', async ({ page, gotoExample }) => {
        await gotoExample('uxor/copy-button/default');

        await page.evaluate(() => {
            let copied = '';
            Object.defineProperty(navigator, 'clipboard', {
                configurable: true,
                value: {
                    writeText: async (text: string) => {
                        copied = text;
                        (window as unknown as { __copied?: string }).__copied = text;
                    },
                    readText: async () => copied,
                },
            });
        });

        const wrapper = page.locator('[data-controller="uxor-copy-button"]').first();
        const button = wrapper.getByRole('button', { name: 'Copy' });
        await button.click();

        await expect.poll(() => page.evaluate(() => (window as unknown as { __copied?: string }).__copied)).toBe('php bin/console ux:install copy-button');
        await expect(wrapper).toHaveAttribute('data-copied', '');
        await expect(wrapper.getByRole('status')).toHaveText('Copied');

        await page.evaluate(() => document.dispatchEvent(new Event('turbo:before-cache')));
        await expect(wrapper).not.toHaveAttribute('data-copied');
        await expect(wrapper.getByRole('status')).toHaveText('');
    });
});
