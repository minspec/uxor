import { describeRecipe, expect, expectA11y, test } from '../../tests/e2e/examples/fixtures';

describeRecipe('uxor/command-palette', () => {
    test('opens via trigger or shortcut, filters items and groups live, preserves input editing keys, and passes open-dialog axe', async ({ page, gotoExample }) => {
        await gotoExample('uxor/command-palette/default');

        const trigger = page.getByRole('button', { name: /Search/ });
        const dialog = page.getByRole('dialog', { name: 'Command palette' });

        await expect(dialog).toBeHidden();
        await trigger.click();
        await expect(dialog).toBeVisible();

        // Open-dialog ARIA conformance: valid listbox (no non-option children) and live empty status outside it.
        await expectA11y(page, { impact: 'serious' });

        const search = dialog.getByRole('combobox', { name: 'Command palette' });
        await expect(search).toBeFocused();
        const listbox = dialog.getByRole('listbox', { name: 'Command palette' });
        const listboxId = await listbox.getAttribute('id');
        expect(listboxId).toBeTruthy();
        await expect(search).toHaveAttribute('aria-controls', listboxId!);
        await expect(search).toHaveAttribute('aria-expanded', 'true');

        // Items stay out of Tab order so keyboard navigation flows through aria-activedescendant.
        await expect(dialog.getByRole('option').first()).toHaveAttribute('tabindex', '-1');

        const firstActiveId = await search.getAttribute('aria-activedescendant');
        expect(firstActiveId).toBeTruthy();
        await expect(dialog.locator(`#${firstActiveId}`)).toHaveAttribute('aria-selected', 'true');

        await search.press('ArrowDown');
        const secondActiveId = await search.getAttribute('aria-activedescendant');
        expect(secondActiveId).toBeTruthy();
        expect(secondActiveId).not.toBe(firstActiveId);
        await expect(dialog.locator(`#${secondActiveId}`)).toHaveAttribute('aria-selected', 'true');

        // Home and End remain native text-cursor editing keys inside the search input.
        await search.fill('billing');
        await search.press('Home');
        expect(await search.evaluate((el: HTMLInputElement) => el.selectionStart)).toBe(0);

        await expect(dialog.getByRole('option', { name: /Orders/ })).toBeVisible();
        await expect(dialog.getByRole('option', { name: /Dashboard/ })).toBeHidden();
        await expect(dialog.getByRole('status')).toBeHidden();
        const filteredActiveId = await search.getAttribute('aria-activedescendant');
        expect(filteredActiveId).toBeTruthy();
        await expect(dialog.locator(`#${filteredActiveId}`)).toContainText('Orders');

        await search.fill('zzzz-no-match');
        await expect(dialog.getByRole('status')).toHaveText('No matching commands.');
        await expect(search).not.toHaveAttribute('aria-activedescendant');

        await search.press('Escape');
        await expect(dialog).toBeHidden();
        const closedInput = page.locator('[data-uxor-command-palette-target="input"]');
        await expect(closedInput).toHaveAttribute('aria-expanded', 'false');
        await expect(closedInput).not.toHaveAttribute('aria-activedescendant');
        await expect(trigger).toHaveAttribute('aria-expanded', 'false');
    });

    test('closes on mouse click of an item, respects prevented Ctrl+K handlers, and refuses to open over another modal', async ({ page, gotoExample }) => {
        await gotoExample('uxor/command-palette/default');

        const trigger = page.getByRole('button', { name: /Search/ });
        const dialog = page.getByRole('dialog', { name: 'Command palette' });

        // Another handler calling preventDefault() on Ctrl+K (such as MarkdownEditor Mod+K) wins.
        await page.evaluate(() => {
            const input = document.createElement('input');
            input.id = 'editor-host';
            input.addEventListener('keydown', (event) => {
                if ((event.metaKey || event.ctrlKey) && 'k' === event.key.toLowerCase()) {
                    event.preventDefault();
                }
            });
            document.body.append(input);
        });
        await page.locator('#editor-host').focus();
        await page.keyboard.press('Control+k');
        await expect(dialog).toBeHidden();

        // Plain Ctrl+K outside a prevented handler toggles the palette open and closed.
        await trigger.focus();
        await page.keyboard.press('Control+k');
        await expect(dialog).toBeVisible();

        // Clicking an item executes and closes the palette.
        await page.evaluate(() => {
            document.addEventListener(
                'click',
                (event) => {
                    if ((event.target as Element | null)?.closest('a[href="#"]')) {
                        event.preventDefault();
                    }
                },
                { once: true },
            );
        });
        await dialog.getByRole('option', { name: /Dashboard/ }).click();
        await expect(dialog).toBeHidden();

        // Another open modal dialog blocks the Cmd+K / Ctrl+K shortcut from stacking on top.
        await page.evaluate(() => {
            const other = document.createElement('dialog');
            other.id = 'other-modal';
            other.textContent = 'Other modal';
            document.body.append(other);
            other.showModal();
        });
        await page.keyboard.press('Control+k');
        await expect(dialog).toBeHidden();
        await page.evaluate(() => (document.getElementById('other-modal') as HTMLDialogElement).close());
    });

    test('blocks pointer clicks and subsequent Stimulus actions on aria-disabled items', async ({ page, gotoExample }) => {
        await gotoExample('uxor/command-palette/default');

        const trigger = page.getByRole('button', { name: /Search/ });
        const dialog = page.getByRole('dialog', { name: 'Command palette' });
        await trigger.click();
        await expect(dialog).toBeVisible();

        await page.evaluate(() => {
            (window as any).__disabledClicks = 0;
            const item = document.querySelector('[data-uxor-command-palette-target="item"]')!;
            item.setAttribute('aria-disabled', 'true');
            // Register a subsequent Stimulus-style click listener on the same element AND a composed data-action.
            item.setAttribute('data-action', `${item.getAttribute('data-action')} click->uxor-command-palette#close`);
            item.addEventListener('click', () => {
                (window as any).__disabledClicks++;
            });
        });

        // A real pointer click lands on an aria-disabled element (browsers do not block clicks on aria-disabled).
        const item = dialog.locator('[data-uxor-command-palette-target="item"]').first();
        const box = (await item.boundingBox())!;
        await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
        await expect(dialog).toBeVisible();
        expect(await page.evaluate(() => (window as any).__disabledClicks)).toBe(0);
    });
});
