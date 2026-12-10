import { describeRecipe, expect, test, testState } from '../../tests/e2e/examples/fixtures';

describeRecipe('uxor/modal', () => {
    testState('opens on click', {
        example: 'default',
        state: 'open',
        act: async (page) => {
            const trigger = page.getByRole('button', { name: 'Open Modal' });

            await trigger.click();

            await expect(page.getByRole('dialog', { name: 'Edit profile' })).toBeVisible();
            await expect(trigger).toHaveAttribute('aria-expanded', 'true');
        },
    });

    testState('opens the pop-up modal on click', {
        example: 'pop-up-modal',
        state: 'open',
        act: async (page) => {
            await page.getByRole('button', { name: 'Delete' }).click();

            await expect(page.getByRole('dialog')).toBeVisible();
            await page.mouse.move(0, 0);
        },
    });

    testState('stays modal after being moved in the DOM', {
        example: 'opened-by-default',
        state: 'open-after-move',
        act: async (page) => {
            await page.locator('[data-controller="uxor-modal"]').evaluate(async (element) => {
                const parent = element.parentNode!;
                const next = element.nextSibling;
                element.remove();
                await new Promise((resolve) => setTimeout(resolve, 50));
                parent.insertBefore(element, next);
            });
            const dialog = page.getByRole('dialog', { name: 'Edit profile' });

            await expect(dialog).toBeVisible();
            expect(await dialog.evaluate((element) => element.matches(':modal'))).toBe(true);
        },
    });

    testState('stays closed after being moved in the DOM once closed', {
        example: 'opened-by-default',
        state: 'closed-after-move',
        act: async (page) => {
            await page.keyboard.press('Escape');
            await expect(page.getByRole('dialog')).toBeHidden();

            await page.locator('[data-controller="uxor-modal"]').evaluate(async (element) => {
                const parent = element.parentNode!;
                const next = element.nextSibling;
                element.remove();
                await new Promise((resolve) => setTimeout(resolve, 50));
                parent.insertBefore(element, next);
            });

            await expect(page.getByRole('dialog')).toBeHidden();
        },
    });

    test('stays closed and out of reach until opened', async ({ page, gotoExample }) => {
        await gotoExample('uxor/modal/default');

        await page.keyboard.press('Tab');
        await page.keyboard.press('Tab');

        await expect(page.getByRole('dialog')).toHaveCount(0);
        await expect(page.getByRole('button', { name: 'Decline' })).toBeHidden();
        await expect(page.getByRole('button', { name: 'Open Modal' })).not.toHaveAttribute('aria-expanded', 'true');
    });

    test('closes on Escape and gives focus back to the trigger', async ({ page, gotoExample }) => {
        await gotoExample('uxor/modal/default');
        const trigger = page.getByRole('button', { name: 'Open Modal' });
        await trigger.click();
        await expect(page.getByRole('dialog')).toBeVisible();

        await page.keyboard.press('Escape');

        await expect(page.getByRole('dialog')).toBeHidden();
        await expect(trigger).toHaveAttribute('aria-expanded', 'false');
        await expect(trigger).toBeFocused();
    });

    test('closes with the close button and the Decline button', async ({ page, gotoExample }) => {
        await gotoExample('uxor/modal/default');
        const trigger = page.getByRole('button', { name: 'Open Modal' });
        await trigger.click();

        await page.getByRole('button', { name: 'Close' }).click();

        await expect(page.getByRole('dialog')).toBeHidden();
        await expect(trigger).toHaveAttribute('aria-expanded', 'false');

        await trigger.click();
        await expect(page.getByRole('dialog')).toBeVisible();
        await expect(trigger).toHaveAttribute('aria-expanded', 'true');

        await page.getByRole('button', { name: 'Decline' }).click();

        await expect(page.getByRole('dialog')).toBeHidden();
        await expect(trigger).toHaveAttribute('aria-expanded', 'false');
    });

    test('closes on a click on the backdrop', async ({ page, gotoExample }) => {
        await gotoExample('uxor/modal/default');
        const trigger = page.getByRole('button', { name: 'Open Modal' });
        await trigger.click();
        await expect(page.getByRole('dialog')).toBeVisible();

        await page.mouse.click(5, 5);

        await expect(page.getByRole('dialog')).toBeHidden();
        await expect(trigger).toHaveAttribute('aria-expanded', 'false');
    });

    test('keeps its state in sync over several openings', async ({ page, gotoExample }) => {
        await gotoExample('uxor/modal/default');
        const trigger = page.getByRole('button', { name: 'Open Modal' });

        for (let i = 0; i < 3; i++) {
            await trigger.click();
            await expect(page.getByRole('dialog')).toBeVisible();
            await expect(trigger).toHaveAttribute('aria-expanded', 'true');

            await page.keyboard.press('Escape');
            await expect(page.getByRole('dialog')).toBeHidden();
            await expect(trigger).toHaveAttribute('aria-expanded', 'false');
        }
    });

    test('does not close on a click on its content', async ({ page, gotoExample }) => {
        await gotoExample('uxor/modal/default');
        await page.getByRole('button', { name: 'Open Modal' }).click();

        await page.getByText('With less than a month to go').click();

        await expect(page.getByRole('dialog')).toBeVisible();
    });

    test('does not close on interior padding click or drag-out selection, and syncs native dialog.close()', async ({ page, gotoExample }) => {
        await gotoExample('uxor/modal/default');
        const trigger = page.getByRole('button', { name: 'Open Modal' });
        const dialog = page.getByRole('dialog');
        await trigger.click();
        await expect(dialog).toBeVisible();

        const box = (await dialog.boundingBox())!;
        // Click inside the dialog's own padding (event.target === dialog, inside its border box).
        await page.mouse.click(box.x + 4, box.y + 4);
        await expect(dialog).toBeVisible();

        // Start a pointer gesture inside the dialog and release on the backdrop outside it.
        await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
        await page.mouse.down();
        await page.mouse.move(5, 5);
        await page.mouse.up();
        await expect(dialog).toBeVisible();

        // Native dialog.close() (e.g., <form method="dialog">) still syncs trigger aria-expanded.
        await dialog.evaluate((el: HTMLDialogElement) => el.close());
        await expect(dialog).toBeHidden();
        await expect(trigger).toHaveAttribute('aria-expanded', 'false');
    });

    test('does not close on a click on the backdrop with a static backdrop', async ({ page, gotoExample }) => {
        await gotoExample('uxor/modal/static-modal');
        await page.getByRole('button', { name: 'Open Modal' }).click();
        await expect(page.getByRole('dialog')).toBeVisible();

        await page.mouse.click(5, 5);

        await expect(page.getByRole('dialog')).toBeVisible();
    });

    test('is open on page load when asked to', async ({ page, gotoExample }) => {
        await gotoExample('uxor/modal/opened-by-default');

        await expect(page.getByRole('dialog', { name: 'Edit profile' })).toBeVisible();

        await page.keyboard.press('Escape');

        await expect(page.getByRole('dialog')).toBeHidden();
        await expect(page.getByRole('button', { name: 'Open Modal' })).toHaveAttribute('aria-expanded', 'false');
    });

    test('rebinds backdrop dismissal and native close sync when the dialog element is replaced inside a connected wrapper', async ({ page, gotoExample }) => {
        await gotoExample('uxor/modal/default');
        const trigger = page.getByRole('button', { name: 'Open Modal' });

        // Simulate a Turbo Stream replacing <dialog> while the enclosing [data-controller="uxor-modal"] stays connected.
        await page.evaluate(() => {
            const oldDialog = document.querySelector('[data-controller="uxor-modal"] dialog')!;
            const replacement = oldDialog.cloneNode(true) as HTMLDialogElement;
            replacement.setAttribute('data-replaced', 'true');
            oldDialog.replaceWith(replacement);
        });

        await trigger.click();
        const dialog = page.locator('dialog[data-replaced="true"]');
        await expect(dialog).toBeVisible();
        await expect(trigger).toHaveAttribute('aria-expanded', 'true');

        // Backdrop click must still dismiss the replacement dialog and reset aria-expanded.
        await page.mouse.click(5, 5);
        await expect(dialog).toBeHidden();
        await expect(trigger).toHaveAttribute('aria-expanded', 'false');

        // Reopen and verify native dialog.close() still syncs trigger aria-expanded.
        await trigger.click();
        await expect(dialog).toBeVisible();
        await dialog.evaluate((el: HTMLDialogElement) => el.close());
        await expect(dialog).toBeHidden();
        await expect(trigger).toHaveAttribute('aria-expanded', 'false');
    });
});
