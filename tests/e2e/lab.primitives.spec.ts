import type { Page } from '@playwright/test';
import { test, expect, controllersConnected, installMockClipboard, listenerChanges, markDocument, stimulusControllers, trackGlobalListeners } from './fixtures';
import { back, forward, holdUntilCopied, reloadFrames, shown, stepFromCode, turboOperation, visit } from './transitions';

const PRIMITIVE_CONTROLLERS = [
    'uxor-accordion',
    'uxor-command-palette',
    'uxor-confirm-dialog',
    'uxor-copy-button',
    'uxor-password-input',
    'uxor-segmented-control',
    'uxor-stepper',
    'uxor-ephemeral',
];

async function expectSingleControllerPerElement(page: Page) {
    for (const identifier of PRIMITIVE_CONTROLLERS) {
        const expected = await page.locator(`[data-controller~="${identifier}"]`).count();
        expect(await stimulusControllers(page, identifier), `${identifier} controller count`).toEqual({
            controllers: expected,
            distinctElements: expected,
            elements: expected,
        });
    }
}

test.describe('lab primitives', () => {
    test('Turbo slow Back and Forward: dialogs close, secrets and copy state clear, GET form resets, and ephemeral notice is removed', async ({ page }) => {
        await installMockClipboard(page);
        const held = await holdUntilCopied(page, '**/lab/slow.css');
        await page.goto('/lab/primitives');
        await controllersConnected(page);
        const sameDocument = await markDocument(page);

        const main = page.getByTestId('main-set');
        const pwInput = main.locator('#main-password');
        const pwToggle = main.locator('[data-uxor-password-input-target="toggle"]');
        const seg90 = main.getByRole('radio', { name: '90 days' });
        const seg30 = main.getByRole('radio', { name: '30 days' });
        const copyRoot = main.getByTestId('main-copy');
        const paletteDialog = main.getByRole('dialog', { name: 'Command palette' });
        const confirmDialog = main.getByRole('alertdialog', { name: 'Confirm main action?' });

        // Mutate every primitive before leaving page one.
        await pwInput.fill('SecretValue99!');
        await pwToggle.click();
        await expect(pwInput).toHaveAttribute('type', 'text');
        await seg90.click();
        await expect(seg90).toHaveAttribute('aria-checked', 'true');
        await copyRoot.getByRole('button').click();
        await expect(copyRoot).toHaveAttribute('data-copied', '');
        await main.getByRole('button', { name: 'main second section' }).click();
        await expect(main.getByRole('button', { name: 'main second section' })).toHaveAttribute('aria-expanded', 'true');
        await main.getByRole('button', { name: /Launch/ }).click();
        await expect(main.getByRole('button', { name: /Launch/ })).toHaveAttribute('aria-current', 'step');
        await main.getByRole('button', { name: 'Confirm main' }).click();
        await expect(confirmDialog).toBeVisible();
        await expect(page.getByTestId('ephemeral-notice')).toBeVisible();

        // Visit page two from code while the confirm dialog is open; slow.css forces Turbo to copy before disconnect.
        await turboOperation(page, {}, () => page.evaluate(() => (window as any).Turbo.visit('/lab/primitives/two')));
        await shown(page, 'Page two');
        expect(held(), 'slow.css forced snapshot before disconnect').toBeGreaterThan(0);
        await sameDocument.expectKept();

        // Back restores page one from the cached snapshot.
        await back(page, 'Page one');
        await sameDocument.expectKept();
        await controllersConnected(page);

        // Dialogs are closed and top layer is empty.
        await expect(confirmDialog).toBeHidden();
        await expect(paletteDialog).toBeHidden();
        expect(await page.evaluate(() => document.querySelectorAll(':modal').length)).toBe(0);

        // GET form reset (uxor-form-reset) restores SegmentedControl to server default and masks PasswordInput.
        await expect(pwInput).toHaveAttribute('type', 'password');
        await expect(pwInput).toHaveValue('');
        await expect(seg30).toHaveAttribute('aria-checked', 'true');

        // CopyButton feedback and uxor-ephemeral notice are cleared on Back.
        await expect(copyRoot).not.toHaveAttribute('data-copied');
        await expect(page.getByTestId('ephemeral-notice')).toHaveCount(0);

        // Accordion and Stepper keep their state from the snapshot and remain interactive.
        await expect(main.getByRole('button', { name: 'main second section' })).toHaveAttribute('aria-expanded', 'true');
        await expect(main.getByRole('button', { name: /Launch/ })).toHaveAttribute('aria-current', 'step');
        await main.getByRole('button', { name: 'Confirm main' }).click();
        await expect(confirmDialog).toBeVisible();
        await page.keyboard.press('Escape');
        await expect(confirmDialog).toBeHidden();

        // Forward goes back to page two cleanly.
        await forward(page, 'Page two');
        await sameDocument.expectKept();
        await expectSingleControllerPerElement(page);
    });

    test('promoted Turbo Frame advance keeps live UI undisturbed, while Back clears revealed password, copy feedback, dynamic dialog copy, and ephemeral notice', async ({ page }) => {
        await installMockClipboard(page);
        await page.goto('/lab/primitives');
        await controllersConnected(page);
        const sameDocument = await markDocument(page);

        const main = page.getByTestId('main-set');
        const pwInput = main.locator('#main-password');
        const pwToggle = main.locator('[data-uxor-password-input-target="toggle"]');
        const pwStrength = main.locator('[data-uxor-password-input-target="strength"]');
        const copyRoot = main.getByTestId('main-copy');
        const confirmDialog = main.getByRole('alertdialog', { name: 'Confirm main action?' });
        const confirmDesc = main.locator('[data-uxor-confirm-dialog-target="description"]');

        await pwInput.fill('PromotedFrameSecret99!');
        await pwToggle.click();
        await expect(pwInput).toHaveAttribute('type', 'text');
        await expect(pwStrength).toHaveAttribute('data-level', '4');

        await copyRoot.getByRole('button').click();
        await expect(copyRoot).toHaveAttribute('data-copied', '');

        // Open ConfirmDialog with a dynamic prompt via ask().
        await page.evaluate(() => {
            const root = document.querySelector('[data-testid="main-confirm"]')!;
            const ctrl = (window as any).Stimulus.getControllerForElementAndIdentifier(root, 'uxor-confirm-dialog');
            (window as any).__askPromise = ctrl.ask('Dynamic frame prompt?');
        });
        await expect(confirmDialog).toBeVisible();
        await expect(confirmDesc).toHaveText('Dynamic frame prompt?');
        await expect(page.getByTestId('ephemeral-notice')).toBeVisible();

        // Promote history-steps frame to step 1 from code: live page must stay untouched!
        await stepFromCode(page, 1);
        await sameDocument.expectKept();
        await expect(pwInput).toHaveAttribute('type', 'text');
        await expect(pwInput).toHaveValue('PromotedFrameSecret99!');
        await expect(copyRoot).toHaveAttribute('data-copied', '');
        await expect(confirmDialog).toBeVisible();
        await expect(page.getByTestId('ephemeral-notice')).toBeVisible();

        // Back restores the snapshot captured before the promoted frame advance.
        await back(page, { step: 0 });
        await sameDocument.expectKept();
        await controllersConnected(page);

        // Revealed secret, copied badge, ephemeral notice, and open dialog are all cleared on Back.
        await expect(pwInput).toHaveAttribute('type', 'password');
        await expect(pwInput).toHaveValue('');
        await expect(pwStrength).toHaveAttribute('data-level', '0');
        await expect(copyRoot).not.toHaveAttribute('data-copied');
        await expect(page.getByTestId('ephemeral-notice')).toHaveCount(0);
        await expect(confirmDialog).toBeHidden();
        expect(await page.evaluate(() => document.querySelectorAll(':modal').length)).toBe(0);

        // Reopening ConfirmDialog shows the immutable configured description, never the latched dynamic prompt.
        await main.getByRole('button', { name: 'Confirm main' }).click();
        await expect(confirmDialog).toBeVisible();
        await expect(confirmDesc).toHaveText('Configured description for main.');
        await page.keyboard.press('Escape');
        await expect(confirmDialog).toBeHidden();
    });

    test('CommandPalette opened in the top layer closes and resets filter on slow Turbo Back and promoted Turbo Frame Back while staying open across frame advance', async ({ page }) => {
        const held = await holdUntilCopied(page, '**/lab/slow.css');
        await page.goto('/lab/primitives');
        await controllersConnected(page);
        const sameDocument = await markDocument(page);

        const main = page.getByTestId('main-set');
        const paletteTrigger = main.getByRole('button', { name: 'Open main palette' });
        const paletteDialog = main.getByRole('dialog', { name: 'Command palette' });
        const paletteInput = paletteDialog.getByRole('combobox', { name: 'Command palette' });

        // 1. Open CommandPalette, filter its items, then leave on a slow Turbo Drive visit while open in the top layer.
        await paletteTrigger.click();
        await expect(paletteDialog).toBeVisible();
        await expect(paletteTrigger).toHaveAttribute('aria-expanded', 'true');
        expect(await paletteDialog.evaluate((el) => el.matches(':modal'))).toBe(true);
        await paletteInput.fill('secret');
        await expect(paletteDialog.getByRole('option', { name: 'Password field' })).toBeVisible();
        await expect(paletteDialog.getByRole('option', { name: 'Copy target' })).toBeHidden();

        await turboOperation(page, {}, () => page.evaluate(() => (window as any).Turbo.visit('/lab/primitives/two')));
        await shown(page, 'Page two');
        expect(held(), 'slow.css forced snapshot before disconnect').toBeGreaterThan(0);
        await sameDocument.expectKept();

        await back(page, 'Page one');
        await sameDocument.expectKept();
        await controllersConnected(page);

        await expect(paletteDialog).toBeHidden();
        await expect(paletteTrigger).toHaveAttribute('aria-expanded', 'false');
        expect(await page.evaluate(() => document.querySelectorAll(':modal').length)).toBe(0);

        // Reopening restores an empty filter and all commands, then closes cleanly on Escape.
        await paletteTrigger.click();
        await expect(paletteDialog).toBeVisible();
        expect(await paletteDialog.evaluate((el) => el.matches(':modal'))).toBe(true);
        await expect(paletteInput).toHaveValue('');
        await expect(paletteDialog.getByRole('option', { name: 'Copy target' })).toBeVisible();
        await page.keyboard.press('Escape');
        await expect(paletteDialog).toBeHidden();
        await expect(paletteTrigger).toHaveAttribute('aria-expanded', 'false');

        await forward(page, 'Page two');
        await sameDocument.expectKept();

        // 2. Promoted Turbo Frame advance leaves an open CommandPalette undisturbed, while Back closes and resets it.
        await page.goto('/lab/primitives');
        await controllersConnected(page);
        const sameDocFrame = await markDocument(page);

        await paletteTrigger.click();
        await expect(paletteDialog).toBeVisible();
        expect(await paletteDialog.evaluate((el) => el.matches(':modal'))).toBe(true);
        await paletteInput.fill('secret');
        await expect(paletteDialog.getByRole('option', { name: 'Copy target' })).toBeHidden();

        await stepFromCode(page, 1);
        await sameDocFrame.expectKept();
        await expect(paletteDialog).toBeVisible();
        expect(await paletteDialog.evaluate((el) => el.matches(':modal'))).toBe(true);
        await expect(paletteInput).toHaveValue('secret');

        await back(page, { step: 0 });
        await sameDocFrame.expectKept();
        await controllersConnected(page);

        await expect(paletteDialog).toBeHidden();
        await expect(paletteTrigger).toHaveAttribute('aria-expanded', 'false');
        expect(await page.evaluate(() => document.querySelectorAll(':modal').length)).toBe(0);

        await paletteTrigger.click();
        await expect(paletteDialog).toBeVisible();
        await expect(paletteInput).toHaveValue('');
        await expect(paletteDialog.getByRole('option', { name: 'Copy target' })).toBeVisible();
        await page.keyboard.press('Escape');
        await expect(paletteDialog).toBeHidden();
    });

    test('data-turbo-permanent keeps non-secret permanent primitive state intact while re-masking PasswordInput across Drive navigation', async ({ page }) => {
        await installMockClipboard(page);
        await page.goto('/lab/primitives');
        await controllersConnected(page);
        const sameDocument = await markDocument(page);

        const permanent = page.getByTestId('permanent-set');
        const pwInput = permanent.locator('#permanent-password');
        const pwToggle = permanent.locator('[data-uxor-password-input-target="toggle"]');
        const copyRoot = permanent.getByTestId('permanent-copy');
        const seg90 = permanent.getByRole('radio', { name: '90 days' });
        const acc2 = permanent.getByRole('button', { name: 'permanent second section' });
        const step3 = permanent.getByRole('button', { name: /Launch/ });

        await pwInput.fill('PermanentKeep99!');
        await pwToggle.click();
        await expect(pwInput).toHaveAttribute('type', 'text');
        await seg90.click();
        await copyRoot.getByRole('button').click();
        await acc2.click();
        await step3.click();

        await visit(page, 'Go to page two', 'Page two');
        await sameDocument.expectKept();

        // Matched-id permanent non-secret widgets survive intact across the visit.
        await expect(seg90).toHaveAttribute('aria-checked', 'true');
        await expect(copyRoot).toHaveAttribute('data-copied', '');
        await expect(acc2).toHaveAttribute('aria-expanded', 'true');
        await expect(step3).toHaveAttribute('aria-current', 'step');

        // PasswordInput never stays revealed as plaintext across Drive navigation, while the preserved node keeps working.
        await expect(pwInput).toHaveAttribute('type', 'password');
        await expect(pwInput).toHaveValue('PermanentKeep99!');
        await pwToggle.click();
        await expect(pwInput).toHaveAttribute('type', 'text');
    });

    test('data-turbo-permanent without an id or absent from the destination still clears revealed passwords and ephemeral secrets on Back', async ({ page }) => {
        // 1. Full Drive navigation with slow.css -> Back: both id-less and destination-missing regions must clean up.
        const held = await holdUntilCopied(page, '**/lab/slow.css');
        await page.goto('/lab/primitives');
        await controllersConnected(page);
        const sameDocument = await markDocument(page);

        const noId = page.getByTestId('permanent-no-id');
        const noIdPw = noId.locator('#permanent-no-id-password');
        const noIdToggle = noId.locator('[data-uxor-password-input-target="toggle"]');
        const unmatched = page.getByTestId('permanent-unmatched');
        const unmatchedPw = unmatched.locator('#permanent-unmatched-password');
        const unmatchedToggle = unmatched.locator('[data-uxor-password-input-target="toggle"]');

        await noIdPw.fill('NoIdDriveSecret99!');
        await noIdToggle.click();
        await expect(noIdPw).toHaveAttribute('type', 'text');
        await expect(page.getByTestId('ephemeral-no-id')).toBeVisible();

        await unmatchedPw.fill('UnmatchedDriveSecret99!');
        await unmatchedToggle.click();
        await expect(unmatchedPw).toHaveAttribute('type', 'text');
        await expect(page.getByTestId('ephemeral-unmatched')).toBeVisible();

        await visit(page, 'Go to page two', 'Page two');
        expect(held(), 'slow.css forced snapshot before disconnect').toBeGreaterThan(0);
        await sameDocument.expectKept();

        await back(page, 'Page one');
        await sameDocument.expectKept();
        await controllersConnected(page);

        await expect(noIdPw).toHaveAttribute('type', 'password');
        await expect(noIdPw).toHaveValue('');
        await expect(page.getByTestId('ephemeral-no-id')).toHaveCount(0);

        await expect(unmatchedPw).toHaveAttribute('type', 'password');
        await expect(unmatchedPw).toHaveValue('');
        await expect(page.getByTestId('ephemeral-unmatched')).toHaveCount(0);

        // 2. Promoted Turbo Frame advance -> Back (same page): id-less marker is never preserved by Turbo,
        //    so its revealed password and ephemeral notice clear unconditionally on Back.
        await page.goto('/lab/primitives');
        await controllersConnected(page);
        const sameDocFrame = await markDocument(page);

        await noIdPw.fill('NoIdFrameSecret99!');
        await noIdToggle.click();
        await expect(noIdPw).toHaveAttribute('type', 'text');
        await expect(page.getByTestId('ephemeral-no-id')).toBeVisible();

        await unmatchedPw.fill('UnmatchedFrameSecret99!');
        await unmatchedToggle.click();
        await expect(unmatchedPw).toHaveAttribute('type', 'text');
        await expect(page.getByTestId('ephemeral-unmatched')).toBeVisible();

        await stepFromCode(page, 1);
        await sameDocFrame.expectKept();
        await expect(noIdPw).toHaveAttribute('type', 'text');
        await expect(unmatchedPw).toHaveAttribute('type', 'text');
        await expect(page.getByTestId('ephemeral-no-id')).toBeVisible();
        await expect(page.getByTestId('ephemeral-unmatched')).toBeVisible();

        await back(page, { step: 0 });
        await sameDocFrame.expectKept();
        await controllersConnected(page);

        await expect(noIdPw).toHaveAttribute('type', 'password');
        await expect(noIdPw).toHaveValue('');
        await expect(page.getByTestId('ephemeral-no-id')).toHaveCount(0);

        // 3. Promoted Turbo Frame advance -> Drive to page two (missing permanent id) -> Back -> Back:
        //    even the earlier promoted-frame snapshot of the permanent-id region clears revealed password and ephemeral notice.
        await page.goto('/lab/primitives');
        await controllersConnected(page);
        const sameDocLeave = await markDocument(page);

        await unmatchedPw.fill('UnmatchedPromotedSecret99!');
        await unmatchedToggle.click();
        await expect(unmatchedPw).toHaveAttribute('type', 'text');
        await expect(page.getByTestId('ephemeral-unmatched')).toBeVisible();

        await stepFromCode(page, 1);
        await sameDocLeave.expectKept();
        await expect(unmatchedPw).toHaveAttribute('type', 'text');
        await expect(page.getByTestId('ephemeral-unmatched')).toBeVisible();

        await visit(page, 'Go to page two', 'Page two');
        await sameDocLeave.expectKept();

        await back(page, { step: 1 });
        await sameDocLeave.expectKept();
        await controllersConnected(page);
        await expect(unmatchedPw).toHaveAttribute('type', 'password');
        await expect(unmatchedPw).toHaveValue('');
        await expect(page.getByTestId('ephemeral-unmatched')).toHaveCount(0);

        await back(page, { step: 0 });
        await sameDocLeave.expectKept();
        await controllersConnected(page);
        await expect(unmatchedPw).toHaveAttribute('type', 'password');
        await expect(unmatchedPw).toHaveValue('');
        await expect(page.getByTestId('ephemeral-unmatched')).toHaveCount(0);
    });

    test('native full-document navigation (pagehide and persisted pageshow) clears revealed passwords and ephemeral notices from bfcache', async ({ page }) => {
        // 1. Non-persisted pageshow leaves live elements alone; persisted pageshow removes ephemeral notices and clears/masks revealed passwords.
        await page.goto('/lab/primitives');
        await controllersConnected(page);

        const main = page.getByTestId('main-set');
        const pwInput = main.locator('#main-password');
        const pwToggle = main.locator('[data-uxor-password-input-target="toggle"]');
        const pwStrength = main.locator('[data-uxor-password-input-target="strength"]');

        await pwInput.fill('NativeBfcacheSecret99!');
        await pwToggle.click();
        await expect(pwInput).toHaveAttribute('type', 'text');
        await expect(pwStrength).toHaveAttribute('data-level', '4');
        await expect(page.getByTestId('ephemeral-notice')).toBeVisible();

        await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: false })));
        await expect(pwInput).toHaveAttribute('type', 'text');
        await expect(pwInput).toHaveValue('NativeBfcacheSecret99!');
        await expect(page.getByTestId('ephemeral-notice')).toBeVisible();

        await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true })));
        await expect(pwInput).toHaveAttribute('type', 'password');
        await expect(pwInput).toHaveValue('');
        await expect(pwStrength).toHaveAttribute('data-level', '0');
        await expect(page.getByTestId('ephemeral-notice')).toHaveCount(0);

        // 2. Real full-document navigation (data-turbo="false") -> Back: pagehide cleans secrets before bfcache freezes the page.
        await page.goto('/lab/primitives');
        await controllersConnected(page);

        await pwInput.fill('NativeNavSecret99!');
        await pwToggle.click();
        await expect(pwInput).toHaveAttribute('type', 'text');
        await expect(page.getByTestId('ephemeral-notice')).toBeVisible();

        await page.evaluate(() => {
            sessionStorage.removeItem('uxor-bfcache-check');
            // Registered after controllers connected, so this sees the DOM state left by pagehide cleanup.
            window.addEventListener('pagehide', () => {
                const pw = document.querySelector('#main-password') as HTMLInputElement | null;
                sessionStorage.setItem(
                    'uxor-bfcache-check',
                    JSON.stringify({
                        ephemeralCount: document.querySelectorAll('[data-testid="ephemeral-notice"]').length,
                        pwType: pw?.type ?? null,
                        pwValue: pw?.value ?? null,
                    }),
                );
            });
            const link = document.createElement('a');
            link.href = '/lab/primitives/two';
            link.setAttribute('data-turbo', 'false');
            link.textContent = 'Native leave';
            document.body.append(link);
        });

        await Promise.all([
            page.waitForURL('**/lab/primitives/two'),
            page.getByRole('link', { name: 'Native leave' }).click(),
        ]);
        await shown(page, 'Page two');

        const recorded = await page.evaluate(() => JSON.parse(sessionStorage.getItem('uxor-bfcache-check') ?? 'null'));
        expect(recorded).toEqual({
            ephemeralCount: 0,
            pwType: 'password',
            pwValue: '',
        });

        await page.goBack();
        await page.waitForURL(/\/lab\/primitives$/);
        await shown(page, 'Page one');
        await expect(pwInput).toHaveAttribute('type', 'password');
        await expect(pwInput).toHaveValue('');
    });

    test('Turbo Frame reload, Turbo Stream replace/update, and repeated N visits keep one controller per element and zero listener leaks', async ({ page }) => {
        await installMockClipboard(page);
        const listeners = await trackGlobalListeners(page);
        await page.goto('/lab/primitives');
        await controllersConnected(page);
        const sameDocument = await markDocument(page);

        // Frame reload (3 times).
        await reloadFrames(page, {
            times: 3,
            link: (p) => p.getByRole('link', { name: 'Reload primitives frame' }),
            after: async () => {
                await controllersConnected(page);
                const framed = page.getByTestId('framed-set');
                await framed.getByRole('radio', { name: '90 days' }).click();
                await expect(framed.getByRole('radio', { name: '90 days' })).toHaveAttribute('aria-checked', 'true');
                await framed.getByRole('button', { name: 'Open framed palette' }).click();
                await expect(framed.getByRole('dialog', { name: 'Command palette' })).toBeVisible();
                await page.keyboard.press('Escape');
                await expect(framed.getByRole('dialog', { name: 'Command palette' })).toBeHidden();
            },
        });

        // Turbo Stream replace and update.
        for (const action of ['replace', 'update'] as const) {
            await page.getByRole('button', { name: `Stream ${action}` }).click();
            await expect(page.getByTestId('stream-action')).toHaveText(action);
            await controllersConnected(page);
            const streamed = page.getByTestId('streamed-set');
            await streamed.getByRole('button', { name: /Launch/ }).click();
            await expect(streamed.getByRole('button', { name: /Launch/ })).toHaveAttribute('aria-current', 'step');
            await streamed.getByRole('button', { name: 'Open streamed palette' }).click();
            await expect(streamed.getByRole('dialog', { name: 'Command palette' })).toBeVisible();
            await page.keyboard.press('Escape');
            await expect(streamed.getByRole('dialog', { name: 'Command palette' })).toBeHidden();
        }

        // N visits: warm one round trip, then assert 4 more round trips leave 1 controller per element and 0 leaked listeners.
        await visit(page, 'Go to page two', 'Page two');
        await back(page, 'Page one');
        const before = await listeners();
        for (let i = 0; i < 4; i++) {
            await visit(page, 'Go to page two', 'Page two');
            await back(page, 'Page one');
        }
        await sameDocument.expectKept();
        await expectSingleControllerPerElement(page);
        expect(listenerChanges(before, await listeners())).toEqual({});
    });

    test('Live Component re-renders and server-driven prop updates sync SegmentedControl, Stepper, and all primitives cleanly', async ({ page }) => {
        await installMockClipboard(page);
        await page.goto('/lab/live-primitives');
        await controllersConnected(page);

        const live = page.getByTestId('live-set');
        await expect(live.getByRole('radio', { name: '30 days' })).toHaveAttribute('aria-checked', 'true');
        await expect(live.getByRole('button', { name: /Workspace/ })).toHaveAttribute('aria-current', 'step');

        await page.getByRole('button', { name: 'Re-render' }).click();
        await expect(page.getByTestId('renders')).toHaveText('1');

        // Server updates period -> 90d and step -> 3; controllers must react via valueChanged hooks.
        await page.getByRole('button', { name: 'Update server state' }).click();
        await expect(page.getByTestId('renders')).toHaveText('2');
        await expect(live.getByRole('radio', { name: '90 days' })).toHaveAttribute('aria-checked', 'true');
        await expect(live.getByRole('button', { name: /Launch/ })).toHaveAttribute('aria-current', 'step');
        await expect(live.getByText('Panel 3 (live)')).toBeVisible();

        // All primitives remain interactive after Live morph.
        await live.getByRole('button', { name: 'live second section' }).click();
        await expect(live.getByRole('button', { name: 'live second section' })).toHaveAttribute('aria-expanded', 'true');
        await live.getByRole('button', { name: 'Confirm live' }).click();
        await expect(live.getByRole('alertdialog', { name: 'Confirm live action?' })).toBeVisible();
        await page.keyboard.press('Escape');
        await expect(live.getByRole('alertdialog', { name: 'Confirm live action?' })).toBeHidden();
        await live.getByRole('button', { name: 'Open live palette' }).click();
        const livePalette = live.getByRole('dialog', { name: 'Command palette' });
        await expect(livePalette).toBeVisible();
        expect(await livePalette.evaluate((el) => el.matches(':modal'))).toBe(true);
        await page.keyboard.press('Escape');
        await expect(livePalette).toBeHidden();
        await live.getByTestId('live-copy').getByRole('button').click();
        await expect(live.getByTestId('live-copy')).toHaveAttribute('data-copied', '');
    });
});
