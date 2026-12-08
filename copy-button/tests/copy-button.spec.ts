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

    test('preserves leading and trailing whitespace when copying an input or textarea value', async ({ page, gotoExample }) => {
        await gotoExample('uxor/copy-button/default');

        await page.evaluate(() => {
            Object.defineProperty(navigator, 'clipboard', {
                configurable: true,
                value: {
                    writeText: async (text: string) => {
                        (window as unknown as { __copied?: string }).__copied = text;
                    },
                },
            });

            const input = document.createElement('input');
            input.id = 'whitespace-secret-input';
            input.value = '  secret  ';
            document.body.append(input);

            const wrapper = document.querySelector('[data-controller="uxor-copy-button"]')!;
            wrapper.setAttribute('data-uxor-copy-button-target-value', '#whitespace-secret-input');
            wrapper.removeAttribute('data-uxor-copy-button-value-value');
        });

        await page.locator('[data-controller="uxor-copy-button"]').first().getByRole('button', { name: 'Copy' }).click();
        await expect.poll(() => page.evaluate(() => (window as unknown as { __copied?: string }).__copied)).toBe('  secret  ');
    });
});
