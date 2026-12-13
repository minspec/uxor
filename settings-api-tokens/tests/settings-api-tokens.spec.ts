import { describeRecipe, expect, installMockClipboard, test } from '../../tests/e2e/examples/fixtures';

describeRecipe('uxor/settings-api-tokens', () => {
    test('copies via target without duplicating the secret and removes the reveal on normal Turbo Drive Back', async ({ page, gotoExample }) => {
        await gotoExample('uxor/settings-api-tokens/default');
        const readCopied = await installMockClipboard(page);

        const secret = 'ux_live_example_9f8a7b6c5d4e3f2a1b0c';
        await expect(page.getByText(secret)).toBeVisible();
        // CopyButton reads the <code> element via target instead of duplicating the secret in a data attribute.
        await expect(page.locator(`[data-uxor-copy-button-value-value="${secret}"]`)).toHaveCount(0);
        // Plaintext secret must sit in a labelled non-live region so AT announces only the generic title, never the token.
        const liveAncestorCount = await page.locator('code[id$="-created-token"]').evaluate((el) =>
            el.closest('[role="status"], [role="alert"], [aria-live]') ? 1 : 0,
        );
        expect(liveAncestorCount, 'plaintext token must not be inside an ARIA live region').toBe(0);
        await expect(page.locator('[data-controller="uxor-ephemeral"] [role="status"]').first()).not.toContainText(secret);

        await page.evaluate(() => {
            const events: { type: string; url: string }[] = ((window as any).__apiTokenTurboEvents = []);
            document.addEventListener('turbo:load', () => events.push({ type: 'turbo:load', url: location.href }));
            const link = document.createElement('a');
            link.href = '/preview/settings-api-tokens/empty-token-list?theme=light';
            link.textContent = 'Leave tokens';
            document.body.append(link);
        });

        await page.getByRole('button', { name: 'Copy token' }).click();
        await expect.poll(readCopied).toBe(secret);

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

    test('removes the one-time token on native full-document navigation (pagehide and persisted pageshow bfcache)', async ({ page, gotoExample }) => {
        const secret = 'ux_live_example_9f8a7b6c5d4e3f2a1b0c';

        // 1. Non-persisted pageshow keeps the live reveal; persisted pageshow (bfcache restore) removes it immediately.
        await gotoExample('uxor/settings-api-tokens/default');
        await expect(page.getByText(secret)).toBeVisible();

        await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: false })));
        await expect(page.getByText(secret)).toBeVisible();

        await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true })));
        await expect(page.getByText(secret)).toHaveCount(0);

        // 2. Real native full-document navigation (data-turbo="false") from a single-use Cache-Control: no-store page -> Back.
        // Pre-build the single-use reloaded HTML (without the ephemeral reveal element) through a real DOMParser
        // before navigating, avoiding regex HTML rewriting inside the route handler.
        const seedResponse = await page.request.get('/preview/settings-api-tokens/default?theme=light', {
            headers: { 'accept-encoding': 'identity' },
        });
        expect(seedResponse.status()).toBe(200);
        const reloadedBody = await page.evaluate((html) => {
            const doc = new DOMParser().parseFromString(html, 'text/html');
            const ephemerals = doc.querySelectorAll('[data-controller~="uxor-ephemeral"]');
            if (ephemerals.length === 0) return null;
            for (const el of ephemerals) {
                el.remove();
            }
            return `<!doctype html>\n${doc.documentElement.outerHTML}`;
        }, await seedResponse.text());
        expect(reloadedBody, 'preview contains an uxor-ephemeral element to remove on reload').not.toBeNull();
        const reloadedHeaders = { ...seedResponse.headers(), 'cache-control': 'no-store' };
        delete reloadedHeaders['content-encoding'];
        delete reloadedHeaders['content-length'];
        delete reloadedHeaders['transfer-encoding'];

        let loads = 0;
        await page.route('**/preview/settings-api-tokens/default*', async (route) => {
            loads++;
            if (loads > 1) {
                // Pair the DOM-stripped HTML with seedResponse's own headers so the CSP script/style nonces
                // in Content-Security-Policy match the nonced <script>/<style> elements inside reloadedBody.
                await route.fulfill({
                    status: seedResponse.status(),
                    headers: reloadedHeaders,
                    body: reloadedBody!,
                });
                return;
            }
            // Request uncompressed HTML: Firefox sends Accept-Encoding: zstd, which Caddy honors and Playwright's
            // response.text() does not decompress (compare tests/e2e/lab.layouts.spec.ts).
            const response = await route.fetch({
                headers: {
                    ...route.request().headers(),
                    'accept-encoding': 'identity',
                },
            });
            const body = await response.text();
            const headers = { ...response.headers(), 'cache-control': 'no-store' };
            delete headers['content-encoding'];
            delete headers['content-length'];
            delete headers['transfer-encoding'];
            await route.fulfill({
                status: response.status(),
                headers,
                body,
            });
        });

        await gotoExample('uxor/settings-api-tokens/default');
        await expect(page.getByText(secret)).toBeVisible();

        await page.evaluate((tok) => {
            sessionStorage.removeItem('uxor-api-token-pagehide');
            window.addEventListener('pagehide', () => {
                sessionStorage.setItem(
                    'uxor-api-token-pagehide',
                    JSON.stringify({
                        hasSecretText: (document.body.textContent ?? '').includes(tok),
                        ephemeralCount: document.querySelectorAll('[data-controller~="uxor-ephemeral"]').length,
                    }),
                );
            });
            const link = document.createElement('a');
            link.href = '/preview/settings-api-tokens/empty-token-list?theme=light';
            link.setAttribute('data-turbo', 'false');
            link.textContent = 'Native leave tokens';
            document.body.append(link);
        }, secret);

        await Promise.all([
            page.waitForURL('**/preview/settings-api-tokens/empty-token-list*'),
            page.getByRole('link', { name: 'Native leave tokens' }).click(),
        ]);
        await expect(page.getByText('No active API tokens')).toBeVisible();

        const onPageHide = await page.evaluate(() => JSON.parse(sessionStorage.getItem('uxor-api-token-pagehide') ?? 'null'));
        expect(onPageHide, 'pagehide removes the ephemeral token before native bfcache freezes the document').toEqual({
            hasSecretText: false,
            ephemeralCount: 0,
        });

        await page.goBack();
        await page.waitForURL('**/preview/settings-api-tokens/default*');
        await expect(page.getByText('CI deploy runner', { exact: true })).toBeVisible();
        await expect(page.getByText(secret)).toHaveCount(0);
    });
});
