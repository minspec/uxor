import { describeRecipe, expect, test } from '../../tests/e2e/examples/fixtures';

describeRecipe('uxor/settings-api-tokens', () => {
    test('copies via target without duplicating the secret and removes the reveal on normal Turbo Drive Back', async ({ page, gotoExample }) => {
        await gotoExample('uxor/settings-api-tokens/default');

        const secret = 'ux_live_example_9f8a7b6c5d4e3f2a1b0c';
        await expect(page.getByText(secret)).toBeVisible();
        // CopyButton reads the <code> element via target instead of duplicating the secret in a data attribute.
        await expect(page.locator(`[data-uxor-copy-button-value-value="${secret}"]`)).toHaveCount(0);

        await page.evaluate(() => {
            Object.defineProperty(navigator, 'clipboard', {
                configurable: true,
                value: {
                    writeText: async (text: string) => {
                        (window as any).__copiedToken = text;
                    },
                },
            });
            const events: { type: string; url: string }[] = ((window as any).__apiTokenTurboEvents = []);
            document.addEventListener('turbo:load', () => events.push({ type: 'turbo:load', url: location.href }));
            const link = document.createElement('a');
            link.href = '/preview/settings-api-tokens/empty-token-list?theme=light';
            link.textContent = 'Leave tokens';
            document.body.append(link);
        });

        await page.getByRole('button', { name: 'Copy token' }).click();
        await expect.poll(() => page.evaluate(() => (window as any).__copiedToken)).toBe(secret);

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
    });

    test('keeps the one-time token visible during a promoted Turbo Frame visit and removes it when Back restores the snapshot', async ({ page, gotoExample }) => {
        await gotoExample('uxor/settings-api-tokens/default');

        const secret = 'ux_live_example_9f8a7b6c5d4e3f2a1b0c';
        await expect(page.getByText(secret)).toBeVisible();

        await page.route('**/preview/settings-api-tokens/default?page=2', async (route) => {
            await route.fulfill({
                status: 200,
                contentType: 'text/html; charset=utf-8',
                body: '<!doctype html><html><body><turbo-frame id="tokens-pager"><span>Page 2</span></turbo-frame></body></html>',
            });
        });
        await page.evaluate(() => {
            const events: { type: string; target: string; url: string }[] = ((window as any).__frameEvents = []);
            for (const type of ['turbo:frame-load', 'turbo:load']) {
                document.addEventListener(type, (event) => {
                    const target = event.target as Element | null;
                    events.push({ type, target: target?.id ?? '', url: location.href });
                });
            }
            const frame = document.createElement('turbo-frame');
            frame.id = 'tokens-pager';
            frame.setAttribute('data-turbo-action', 'advance');
            const link = document.createElement('a');
            link.href = '/preview/settings-api-tokens/default?page=2';
            link.textContent = 'Next page';
            frame.append(link);
            document.body.append(frame);
        });

        await page.getByRole('link', { name: 'Next page' }).click();
        await expect
            .poll(() =>
                page.evaluate(() => {
                    const events = (window as any).__frameEvents as { type: string; target: string; url: string }[];
                    const frameIdx = events.findIndex((e) => 'turbo:frame-load' === e.type && 'tokens-pager' === e.target);
                    return frameIdx >= 0 && events.slice(frameIdx + 1).some((e) => 'turbo:load' === e.type && e.url.includes('page=2'));
                }),
            )
            .toBe(true);
        // Unlike data-turbo-temporary, uxor-ephemeral leaves the live secret visible while the user stays on screen.
        await expect(page.getByText('Page 2')).toBeVisible();
        await expect(page.getByText(secret)).toBeVisible();

        const beforeBack = await page.evaluate(() => ((window as any).__frameEvents as unknown[]).length);
        await page.goBack();
        await expect
            .poll(() =>
                page.evaluate((since) => {
                    const events = ((window as any).__frameEvents as { type: string; url: string }[]).slice(since);
                    return events.some((e) => 'turbo:load' === e.type && !e.url.includes('page=2'));
                }, beforeBack),
            )
            .toBe(true);
        // Back from the promoted frame removes the ephemeral reveal from the restored cached snapshot.
        await expect(page.getByText('CI deploy runner', { exact: true })).toBeVisible();
        await expect(page.getByText(secret)).toHaveCount(0);
    });
});
