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

    test('clears a revealed password when Back restores a promoted Turbo Frame snapshot', async ({ page, gotoExample }) => {
        await gotoExample('uxor/password-input/default');

        // Serve a promoted frame response so Turbo 8 snapshots the current document before turbo:before-cache.
        await page.route('**/preview/password-input/default?step=2', async (route) => {
            await route.fulfill({
                status: 200,
                contentType: 'text/html; charset=utf-8',
                body: '<!doctype html><html><body><turbo-frame id="promoted-frame"><span>Frame step 2</span></turbo-frame></body></html>',
            });
        });
        await page.evaluate(() => {
            const events: { type: string; target: string; url: string }[] = ((window as any).__pwTurboEvents = []);
            for (const type of ['turbo:frame-load', 'turbo:load']) {
                document.addEventListener(type, (event) => {
                    const target = event.target as Element | null;
                    events.push({ type, target: target?.id ?? '', url: location.href });
                });
            }
            const frame = document.createElement('turbo-frame');
            frame.id = 'promoted-frame';
            frame.setAttribute('data-turbo-action', 'advance');
            const link = document.createElement('a');
            link.href = '/preview/password-input/default?step=2';
            link.textContent = 'Next frame';
            frame.append(link);
            document.body.append(frame);
        });

        const input = page.locator('#preview-new-password');
        const toggle = page.locator('[data-controller="uxor-password-input"]').nth(1).locator('[data-uxor-password-input-target="toggle"]');
        const strength = page.locator('[data-uxor-password-input-target="strength"]');

        await input.fill('PriorUserSecret99!');
        await toggle.click();
        await expect(input).toHaveAttribute('type', 'text');

        await page.getByRole('link', { name: 'Next frame' }).click();
        // A promoted frame visit finishes only after turbo:frame-load AND the follow-up turbo:load that caches the snapshot.
        await expect
            .poll(() =>
                page.evaluate(() => {
                    const events = (window as any).__pwTurboEvents as { type: string; target: string; url: string }[];
                    const frameIdx = events.findIndex((e) => 'turbo:frame-load' === e.type && 'promoted-frame' === e.target);
                    return frameIdx >= 0 && events.slice(frameIdx + 1).some((e) => 'turbo:load' === e.type && e.url.includes('step=2'));
                }),
            )
            .toBe(true);
        await expect(page.getByText('Frame step 2')).toBeVisible();
        // The live page stays undisturbed during a promoted frame cache.
        await expect(input).toHaveAttribute('type', 'text');
        await expect(input).toHaveValue('PriorUserSecret99!');

        const backRequests: string[] = [];
        page.on('request', (req) => {
            if (req.url().includes('/preview/password-input/default')) {
                backRequests.push(req.url());
            }
        });

        const beforeBack = await page.evaluate(() => ((window as any).__pwTurboEvents as unknown[]).length);
        await page.goBack();
        await expect
            .poll(() =>
                page.evaluate((since) => {
                    const events = ((window as any).__pwTurboEvents as { type: string; url: string }[]).slice(since);
                    return events.some((e) => 'turbo:load' === e.type && e.url.includes('theme=light'));
                }, beforeBack),
            )
            .toBe(true);
        expect(backRequests, 'Back restored the cached snapshot without refetching').toEqual([]);
        await expect(page.getByRole('link', { name: 'Next frame' })).toBeVisible();
        await expect(input).toHaveAttribute('type', 'password');
        await expect(input).toHaveValue('');
        await expect(strength).toHaveAttribute('data-level', '0');

        await toggle.click();
        await expect(input).toHaveValue('');
    });
});
