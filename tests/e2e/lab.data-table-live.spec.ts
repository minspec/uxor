import type { Page } from '@playwright/test';
import { test, expect, turboVisitDone, recordCspViolations } from './fixtures';
import { selectionStatus, tableParams, tableStatus } from './data-table';

test('repeated Turbo visits away and back keep one working table', async ({ page }) => {
    await page.goto('/lab/data-table-live');
    for (let visit = 0; visit < 3; visit++) {
        await page.getByRole('link', { name: 'Leave the table' }).click();
        await expect(page).toHaveURL(/\/lab\/turbo-nav\/two$/);
        await turboVisitDone(page);
        await page.goBack();
        await expect(page).toHaveURL(/\/lab\/data-table-live/);
        await turboVisitDone(page);
    }
    await expect(page.locator('[data-controller~="live"]')).toHaveCount(1);
    await expect(page.getByRole('table')).toHaveCount(1);
    await page.getByRole('link', { name: 'Page 2' }).click();
    await expect(tableStatus(page)).toHaveText('Showing 11–20 of 57');
});

test('search, filter and page size update the rows and go back to the first page', async ({ page }) => {
    await page.goto('/lab/data-table-live?page=2');
    await expect(tableStatus(page)).toHaveText('Showing 11–20 of 57');

    await page.getByLabel('Search', { exact: true }).fill('bonnie');
    await expect(tableStatus(page)).toHaveText('Showing 1–7 of 7');
    await expect.poll(() => tableParams(page)).toMatchObject({ q: 'bonnie', page: '1' });

    await page.getByLabel('Status').selectOption('paid');
    await expect(tableStatus(page)).toHaveText('Showing 1–2 of 2');

    await page.getByLabel('Status').selectOption('');
    await page.getByLabel('Search', { exact: true }).fill('');
    await expect(tableStatus(page)).toHaveText('Showing 1–10 of 57');
    await page.getByLabel('Rows per page').selectOption('25');
    await expect(tableStatus(page)).toHaveText('Showing 1–25 of 57');
    await expect.poll(() => tableParams(page)).toMatchObject({ size: '25' });
});

test('rows stay selected across pages; "Select this page" adds the page’s rows only', async ({ page }) => {
    await page.goto('/lab/data-table-live');
    await expect(selectionStatus(page)).toHaveText('0 selected');

    await page.getByRole('checkbox', { name: 'Select row 57' }).check();
    await expect(selectionStatus(page)).toHaveText('1 selected');
    await page.getByRole('link', { name: 'Page 2' }).click();
    await expect(tableStatus(page)).toHaveText('Showing 11–20 of 57');
    await page.getByRole('checkbox', { name: 'Select row 45' }).check();
    await expect(selectionStatus(page)).toHaveText('2 selected');

    await page.getByRole('link', { name: 'Page 1' }).click();
    await expect(tableStatus(page)).toHaveText('Showing 1–10 of 57');
    await expect(page.getByRole('checkbox', { name: 'Select row 57' })).toBeChecked();
    await expect(page.getByRole('checkbox', { name: 'Select row 56' })).not.toBeChecked();

    await page.getByRole('button', { name: 'Select this page' }).click();
    await expect(selectionStatus(page)).toHaveText('11 selected');
    await expect(page.getByTestId('selected-ids')).toContainText('45');
    await expect(page.getByRole('checkbox', { name: 'Select row 48' })).toBeChecked();
    expect(tableParams(page)).not.toHaveProperty('selectedIds');

    await page.getByRole('button', { name: 'Clear selection' }).click();
    await expect(selectionStatus(page)).toHaveText('0 selected');
    await expect(page.getByRole('checkbox', { name: 'Select row 57' })).not.toBeChecked();
});

// what the server renders for each value (the last page, the default sort, size and filter) is
// DataTableRequestsTest's; here, the page it rendered stays live: its props, read from that URL, make the next request
test('a URL with values the table does not accept renders a table that stays live', async ({ page }) => {
    await page.goto('/lab/data-table-live?sort=bogus&dir=up&page=999&size=7&f%5Bstatus%5D=nope');
    await expect(tableStatus(page)).toHaveText('Showing 51–57 of 57');
    await page.getByRole('link', { name: 'Page 5' }).click();
    await expect(tableStatus(page)).toHaveText('Showing 41–50 of 57');
    await expect.poll(() => tableParams(page)).toMatchObject({ sort: 'number', dir: 'desc', page: '5', size: '10' });
});

test('its state is in the URL: a Turbo visit away and Back show the same rows, and the table is still live', async ({ page }) => {
    await page.goto('/lab/data-table-live');
    await expect(tableStatus(page)).toHaveText('Showing 1–10 of 57');

    await page.getByRole('button', { name: 'Customer' }).click();
    await expect(page.getByRole('columnheader', { name: 'Customer' })).toHaveAttribute('aria-sort', 'ascending');
    await page.getByRole('link', { name: 'Page 3' }).click();
    await expect(tableStatus(page)).toHaveText('Showing 21–30 of 57');
    await expect.poll(() => tableParams(page)).toMatchObject({ sort: 'customer', dir: 'asc', page: '3' });
    const firstRow = await page.locator('tbody tr').first().getAttribute('id');

    await page.getByRole('link', { name: 'Leave the table' }).click();
    await expect(page).toHaveURL(/\/lab\/turbo-nav\/two$/);
    await turboVisitDone(page);
    await page.goBack();
    await turboVisitDone(page);

    await expect.poll(() => tableParams(page)).toMatchObject({ sort: 'customer', dir: 'asc', page: '3' });
    await expect(tableStatus(page)).toHaveText('Showing 21–30 of 57');
    await expect(page.locator('tbody tr').first()).toHaveAttribute('id', firstRow!);
    await expect(page.getByRole('columnheader', { name: 'Customer' })).toHaveAttribute('aria-sort', 'ascending');

    await page.getByRole('link', { name: 'Page 4' }).click();
    await expect(tableStatus(page)).toHaveText('Showing 31–40 of 57');
});

test('selection stays quiet while a slow query shows a local status without dimming rows, including from zero rows', async ({ page }) => {
    await page.goto('/lab/data-table-live');
    await expect(tableStatus(page)).toHaveText('Showing 1–10 of 57');

    const root = page.locator('[data-controller~="uxor-data-table-live"]');
    const pending = root.locator('[data-uxor-pending-status]');
    await expect(pending).toBeHidden();

    // Hold Live Component requests on demand.
    let release: (() => void) | null = null;
    let holdNext = false;
    await page.route('**/_components/**', async (route) => {
        if (holdNext) {
            holdNext = false;
            await new Promise<void>((resolve) => {
                release = resolve;
            });
        }
        await route.continue();
    });

    // 1. A selection-only request must never dim the rows or trigger the query cue.
    holdNext = true;
    await page.getByRole('checkbox', { name: 'Select row 57' }).check();
    await page.waitForTimeout(280);
    await expect.poll(() => root.locator('table').evaluate((el) => getComputedStyle(el.parentElement!).opacity)).toBe('1');
    await expect(pending).toBeHidden();
    release?.();
    await expect(selectionStatus(page)).toHaveText('1 selected');

    // 2. A slow query request keeps rows at full opacity and reveals the local cue after ~200 ms.
    holdNext = true;
    await page.getByLabel('Status').selectOption('paid');
    await expect(pending).toHaveAttribute('data-uxor-pending', '');
    await expect(pending).toHaveCSS('transition-delay', '0.2s, 0.2s');
    await expect.poll(() => root.locator('table').evaluate((el) => getComputedStyle(el.parentElement!).opacity)).toBe('1');
    await expect(pending).toBeVisible();
    await expect(pending).toHaveText('Updating results…');
    await expect.poll(() => root.locator('table').evaluate((el) => getComputedStyle(el.parentElement!).opacity)).toBe('1');
    const announcer = page.locator('[data-uxor-pending-announcer]');
    await expect(announcer).toHaveText('Updating results…');
    expect(await announcer.evaluate((el) => el.closest('[aria-busy="true"]') === null)).toBe(true);
    release?.();
    await expect(tableStatus(page)).toHaveText('Showing 1–10 of 19');
    await expect(pending).toBeHidden();
    await expect(announcer).toHaveText('');

    // 3. Clearing a filter from zero rows (when the table wrapper is absent) still shows the delayed cue.
    await page.getByLabel('Search', { exact: true }).fill('no-such-order-match');
    await expect(tableStatus(page)).toHaveText('No rows');
    await expect(pending).toBeHidden();

    holdNext = true;
    await page.getByLabel('Search', { exact: true }).fill('');
    await expect(pending).toBeVisible({ timeout: 2000 });
    await expect(pending).toHaveText('Updating results…');
    release?.();
    await expect(tableStatus(page)).toHaveText('Showing 1–10 of 19');
    await expect(pending).toBeHidden();
});

test('aborted and HTTP 500 Live table requests clear the pending status and keep the last committed rows', async ({ page, context, allowHttpError }) => {
    // 1. HTTP 500 on the guarded page (and also verify the LiveComponent 3.5.0 response:error-only path).
    allowHttpError(/\/_components\//, 500);
    await page.goto('/lab/data-table-live');
    await expect(tableStatus(page)).toHaveText('Showing 1–10 of 57');

    const root = page.locator('[data-controller~="uxor-data-table-live"]');
    const pending = root.locator('[data-uxor-pending-status]');
    let finish500!: () => void;
    const gate500 = new Promise<void>((resolve) => {
        finish500 = resolve;
    });
    await page.route('**/_components/**', async (route) => {
        await gate500;
        await route.fulfill({ status: 500, contentType: 'text/plain', body: 'Server error' });
    });

    await page.getByLabel('Status').selectOption('paid');
    await expect(pending).toBeVisible();
    await expect(page.locator('[data-uxor-pending-announcer]')).toHaveText('Updating results…');

    finish500();
    await expect(pending).toBeHidden();
    await expect(page.locator('[data-uxor-pending-announcer]')).toHaveText('');
    await expect(tableStatus(page)).toHaveText('Showing 1–10 of 57');
    await expect(root.locator('tbody tr')).toHaveCount(10);

    // Simulate LiveComponent 3.5.0: response:error fires without loading.state:finished.
    const clearedByResponseErrorOnly = await root.evaluate((el: any) => {
        const component = el.__component;
        const hooks = component?.hooks;
        if (!hooks) {
            return false;
        }
        hooks.triggerHook('request:started', { props: {}, actions: [{ name: 'sortBy' }], updated: {} });
        const hadPending = el.querySelector('[data-uxor-pending-status]')?.hasAttribute('data-uxor-pending') ?? false;
        hooks.triggerHook('response:error', {}, { displayError: false });
        const cleared = !(el.querySelector('[data-uxor-pending-status]')?.hasAttribute('data-uxor-pending') ?? true);
        return hadPending && cleared;
    });
    expect(clearedByResponseErrorOnly, 'response:error alone must clear pending state (LiveComponent 3.5.0 compatibility)').toBe(true);

    // 2. Aborted network connection on an isolated page with strict filtering for the one deliberate abort.
    const abortPage = await context.newPage();
    try {
        const csp = await recordCspViolations(abortPage);
        const unexpected: string[] = [];
        abortPage.on('pageerror', (error) => {
            if (!/Failed to fetch|NetworkError when attempting to fetch resource|Load failed/.test(error.message)) {
                unexpected.push(`pageerror: ${error.message}`);
            }
        });
        abortPage.on('requestfailed', (request) => {
            if (!request.url().includes('/_components/')) {
                unexpected.push(`requestfailed: ${request.method()} ${request.url()}`);
            }
        });

        await abortPage.goto('/lab/data-table-live');
        await expect(tableStatus(abortPage)).toHaveText('Showing 1–10 of 57');

        const abortRoot = abortPage.locator('[data-controller~="uxor-data-table-live"]');
        const abortPending = abortRoot.locator('[data-uxor-pending-status]');
        let finishAbort!: () => void;
        const gateAbort = new Promise<void>((resolve) => {
            finishAbort = resolve;
        });
        await abortPage.route('**/_components/**', async (route) => {
            await gateAbort;
            await route.abort('failed');
        });

        await abortPage.getByLabel('Status').selectOption('paid');
        await expect(abortPending).toBeVisible();
        await expect(abortPage.locator('[data-uxor-pending-announcer]')).toHaveText('Updating results…');

        finishAbort();
        await expect(abortPending).toBeHidden();
        await expect(abortPage.locator('[data-uxor-pending-announcer]')).toHaveText('');
        await expect(tableStatus(abortPage)).toHaveText('Showing 1–10 of 57');
        await expect(abortRoot.locator('tbody tr')).toHaveCount(10);
        expect(csp).toEqual([]);
        expect(unexpected).toEqual([]);
    } finally {
        await abortPage.close();
    }
});