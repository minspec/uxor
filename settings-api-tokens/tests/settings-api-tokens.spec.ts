import { describeRecipe, expect, test } from '../../tests/e2e/examples/fixtures';

describeRecipe('uxor/settings-api-tokens', () => {
    test('removes the one-time token reveal from Turbo cached snapshots on Back', async ({ page, gotoExample }) => {
        await gotoExample('uxor/settings-api-tokens/default');

        const secret = 'ux_live_example_9f8a7b6c5d4e3f2a1b0c';
        await expect(page.getByText(secret)).toBeVisible();
        await expect(page.locator(`[data-uxor-copy-button-value-value="${secret}"]`)).toHaveCount(1);

        // Add a same-origin link so Turbo Drive caches the current page before navigating away.
        await page.evaluate(() => {
            const events: { type: string; url: string }[] = ((window as any).__apiTokenTurboEvents = []);
            document.addEventListener('turbo:load', () => events.push({ type: 'turbo:load', url: location.href }));
            const link = document.createElement('a');
            link.href = '/preview/settings-api-tokens/empty-token-list?theme=light';
            link.textContent = 'Leave tokens';
            document.body.append(link);
        });

        await page.getByRole('link', { name: 'Leave tokens' }).click();
        await expect
            .poll(() =>
                page.evaluate(() =>
                    ((window as any).__apiTokenTurboEvents as { type: string; url: string }[]).some(
                        (e) => 'turbo:load' === e.type && e.url.includes('empty-token-list'),
                    ),
                ),
            )
            .toBe(true);
        await expect(page.getByText('No active API tokens')).toBeVisible();

        const backRequests: string[] = [];
        page.on('request', (req) => {
            if (req.url().includes('/preview/settings-api-tokens/default')) {
                backRequests.push(req.url());
            }
        });

        const beforeBack = await page.evaluate(() => ((window as any).__apiTokenTurboEvents as unknown[]).length);
        await page.goBack();
        await expect
            .poll(() =>
                page.evaluate((since) => {
                    const events = ((window as any).__apiTokenTurboEvents as { type: string; url: string }[]).slice(since);
                    return events.some((e) => 'turbo:load' === e.type && e.url.includes('/settings-api-tokens/default'));
                }, beforeBack),
            )
            .toBe(true);

        expect(backRequests, 'Back restored the cached snapshot without refetching').toEqual([]);
        await expect(page.getByText('CI deploy runner', { exact: true })).toBeVisible();
        await expect(page.getByText(secret)).toHaveCount(0);
        await expect(page.locator(`[data-uxor-copy-button-value-value="${secret}"]`)).toHaveCount(0);
    });
});
