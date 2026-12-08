import { describeRecipe, expect, expectA11y, test } from '../../tests/e2e/examples/fixtures';

describeRecipe('uxor/confirm-dialog', () => {
    test('opens on trigger click with safe Cancel focus, passes open-dialog axe, closes on cancel/Escape, and dispatches confirm once', async ({ page, gotoExample }) => {
        await gotoExample('uxor/confirm-dialog/default');

        const trigger = page.locator('[data-uxor-confirm-dialog-target="trigger"]');
        const dialog = page.getByRole('alertdialog', { name: 'Delete project?' });

        await expect(dialog).toBeHidden();
        await trigger.click();
        await expect(dialog).toBeVisible();
        await expect(trigger).toHaveAttribute('aria-expanded', 'true');
        await expect(dialog.getByRole('button', { name: 'Cancel' })).toBeFocused();
        await expectA11y(page, { impact: 'serious' });

        // Clicking inside the dialog box (padding) or dragging from inside to the backdrop must not close it.
        const box = await dialog.boundingBox();
        expect(box).not.toBeNull();
        await page.mouse.click(box!.x + 4, box!.y + 4);
        await expect(dialog).toBeVisible();
        await page.mouse.move(box!.x + box!.width / 2, box!.y + box!.height / 2);
        await page.mouse.down();
        await page.mouse.move(2, 2);
        await page.mouse.up();
        await expect(dialog).toBeVisible();

        // Escape dismisses cleanly and syncs aria-expanded.
        await page.keyboard.press('Escape');
        await expect(dialog).toBeHidden();
        await expect(trigger).toHaveAttribute('aria-expanded', 'false');

        // Confirm dispatches exactly once even if clicked twice rapidly.
        await page.evaluate(() => {
            (window as any).__confirmCount = 0;
            document.addEventListener('uxor-confirm-dialog:confirm', () => {
                (window as any).__confirmCount++;
            });
        });
        await trigger.click();
        await expect(dialog).toBeVisible();
        await page.evaluate(() => {
            const btn = document.querySelector<HTMLButtonElement>('[data-uxor-confirm-dialog-target="confirm"]')!;
            btn.click();
            btn.click();
        });
        await expect(dialog).toBeHidden();
        expect(await page.evaluate(() => (window as any).__confirmCount)).toBe(1);
    });

    test('restores the configured description after ask() and resolves pending promises on native dialog.close()', async ({ page, gotoExample }) => {
        await gotoExample('uxor/confirm-dialog/default');

        const trigger = page.locator('[data-uxor-confirm-dialog-target="trigger"]');
        const dialog = page.getByRole('alertdialog', { name: 'Delete project?' });
        const description = page.locator('[data-uxor-confirm-dialog-target="description"]');
        const configured = 'This permanently removes the project and its webhook history. This action cannot be undone.';

        await expect(description).toHaveText(configured);

        const outcome = page.evaluate(() => {
            const root = document.querySelector('[data-controller="uxor-confirm-dialog"]')!;
            const controller = (window as any).Stimulus.getControllerForElementAndIdentifier(root, 'uxor-confirm-dialog');
            return controller.ask('Archive old build logs?');
        });

        await expect(dialog).toBeVisible();
        await expect(description).toHaveText('Archive old build logs?');
        await expect(dialog.getByRole('button', { name: 'Cancel' })).toBeFocused();

        // Native dismissal (CloseWatcher / dialog.close()) resolves the pending ask() promise as false.
        await dialog.evaluate((el: HTMLDialogElement) => el.close());
        expect(await outcome).toBe(false);
        await expect(dialog).toBeHidden();
        await expect(trigger).toHaveAttribute('aria-expanded', 'false');

        await trigger.click();
        await expect(dialog).toBeVisible();
        await expect(description).toHaveText(configured);
    });

    test('stacks Turbo.config.forms.confirm handlers cleanly across dynamic turbo value toggles', async ({ page, gotoExample }) => {
        await gotoExample('uxor/confirm-dialog/default');

        const restored = await page.evaluate(async () => {
            const turbo = (window as any).Turbo;
            if (!turbo?.config?.forms) {
                return null;
            }
            const original = turbo.config.forms.confirm;
            const root = document.querySelector('[data-controller="uxor-confirm-dialog"]')!;
            root.setAttribute('data-uxor-confirm-dialog-turbo-value', 'true');
            await new Promise((resolve) => setTimeout(resolve, 0));
            const replaced = turbo.config.forms.confirm !== original;
            root.setAttribute('data-uxor-confirm-dialog-turbo-value', 'false');
            await new Promise((resolve) => setTimeout(resolve, 0));
            const backToOriginal = turbo.config.forms.confirm === original;
            return { replaced, backToOriginal };
        });

        expect(restored).toEqual({ replaced: true, backToOriginal: true });
    });
});
