import type { Page } from '@playwright/test';
import { test, expect, turboVisitDone, markDocument, recordCspViolations } from './fixtures';
import { tableParams, tableStatus } from './data-table';
import { turboOperation } from './transitions';

const firstOrder = (page: Page) => page.getByTestId('order-number').first();

type TableState = { params: Record<string, string>; status: string; current?: number };
const tableUrl = (state: TableState) => `/lab/data-table-frame${Object.keys(state.params).length ? `?${new URLSearchParams(state.params)}` : ''}`;

/** The URL, the rows and every control of the table show `state`: the search, filter and page size fields, the sort. */
async function expectTable(page: Page, { params: expected, status: text, current }: TableState) {
    expect(tableParams(page)).toEqual(expected);
    await expect(tableStatus(page)).toHaveText(text);
    // Turbo's copy of the page keeps the text typed before the search was submitted; the data-table controller
    // resets restored fields, so Back to the page before the search shows no search
    await expect(page.getByLabel('Search', { exact: true }), 'the search field shows the URL\'s search').toHaveValue(expected.q ?? '');
    await expect(page.getByLabel('Status')).toHaveValue(expected['f[status]'] ?? '');
    await expect(page.getByLabel('Rows per page'), 'rows per page shows the URL\'s page size').toHaveValue(expected.size ?? '10');
    // sorted by customer, or by default by order number, descending
    const [sorted, other] = 'customer' === expected.sort ? ['Customer', 'Order'] : ['Order', 'Customer'];
    await expect(page.getByRole('columnheader', { name: sorted })).toHaveAttribute('aria-sort', 'asc' === expected.dir ? 'ascending' : 'descending');
    await expect(page.getByRole('columnheader', { name: other })).not.toHaveAttribute('aria-sort');
    if (undefined !== current) {
        await expect(page.getByRole('link', { name: `Page ${current}` })).toHaveAttribute('aria-current', 'page');
    }
}

test('search, filter, sort, page and page size each add a history entry that Back and Forward walk through', async ({ page }) => {
    const initial: TableState = { params: {}, status: 'Showing 1–10 of 57', current: 1 };
    const sorted: TableState = { params: { sort: 'customer', dir: 'asc' }, status: 'Showing 1–10 of 57', current: 1 };
    const paged: TableState = { params: { sort: 'customer', dir: 'asc', page: '2' }, status: 'Showing 11–20 of 57', current: 2 };
    // the search form submits its filters and page size, and goes back to the first page, keeping the sort
    const searched: TableState = { params: { q: 'bonnie', sort: 'customer', dir: 'asc', 'f[status]': '', size: '10' }, status: 'Showing 1–7 of 7' };
    const filtered: TableState = { params: { ...searched.params, 'f[status]': 'paid' }, status: 'Showing 1–2 of 2' };
    const resized: TableState = { params: { ...filtered.params, size: '25' }, status: 'Showing 1–2 of 2' };

    await page.goto('/lab/data-table-frame');
    const sameDocument = await markDocument(page);
    await expectTable(page, initial);
    await expect(firstOrder(page)).toHaveText('#1057');

    // each change is a frame visit promoted to history: wait for the frame to load, then for the page visit Turbo
    // starts after it (the URL changes before the frame renders), then check the state
    const promoted = async (state: TableState, action: () => Promise<unknown>) => {
        await turboOperation(page, { frame: 'orders', url: tableUrl(state) }, action);
        await expectTable(page, state);
    };
    await promoted(sorted, () => page.getByRole('link', { name: 'Customer' }).click());
    await promoted(paged, () => page.getByRole('link', { name: 'Page 2' }).click());
    await promoted(searched, async () => {
        await page.getByLabel('Search', { exact: true }).fill('bonnie');
        await page.getByLabel('Search', { exact: true }).press('Enter');
    });
    await promoted(filtered, async () => {
        await page.getByLabel('Status').selectOption('paid');
        await page.getByRole('button', { name: 'Apply' }).click();
    });
    await promoted(resized, async () => {
        await page.getByLabel('Rows per page').selectOption('25');
        await page.getByRole('button', { name: 'Apply' }).click();
    });

    // Back walks every state, in the same document, and Forward again: each a restoration visit to wait for before
    // the next one (going Back again before it is over cancels its work); every control then shows the URL's state,
    // not the value the user had edited when Turbo copied the page
    const restored = async (state: TableState, action: () => Promise<unknown>) => {
        await turboOperation(page, { url: tableUrl(state) }, action);
        await turboVisitDone(page);
        await expectTable(page, state);
    };
    await restored(filtered, () => page.goBack());
    await restored(searched, () => page.goBack());
    await restored(paged, () => page.goBack());
    await restored(sorted, () => page.goBack());
    await restored(initial, () => page.goBack());
    await expect(firstOrder(page)).toHaveText('#1057');
    await restored(sorted, () => page.goForward());
    await restored(paged, () => page.goForward());

    await sameDocument.expectKept();
});

// what the server renders for a URL the table does not accept, a page number too large for an offset and a search
// matching nothing: DataTableRequestsTest (PHPUnit); lab.data-table-live keeps the journey using such a page

test('rows have stable ids and render the page cell blocks', async ({ page }) => {
    await page.goto('/lab/data-table-frame?sort=total&dir=asc');
    const row = page.locator('#orders-row-13');
    await expect(row.getByTestId('order-number')).toHaveText('#1013');
    await page.getByRole('link', { name: 'Total' }).click();
    await expect(page).toHaveURL(/sort=total&dir=desc/);
    await expect(page.locator('tbody tr').first()).not.toHaveId('orders-row-13');
});

test('Turbo visits away and back keep a single working table', async ({ page }) => {
    await page.goto('/lab/data-table-frame');
    for (let visit = 0; visit < 3; visit++) {
        await page.getByRole('link', { name: 'Leave the table' }).click();
        await expect(page).toHaveURL(/\/lab\/turbo-nav\/two$/);
        await turboVisitDone(page);
        await page.goBack();
        await expect(page).toHaveURL(/\/lab\/data-table-frame/);
        await turboVisitDone(page);
    }
    await expect(page.locator('turbo-frame#orders')).toHaveCount(1);
    await expect(page.getByRole('table')).toHaveCount(1);
    await page.getByRole('link', { name: 'Page 3' }).click();
    await expect(tableStatus(page)).toHaveText('Showing 21–30 of 57');
});

test('a slow query keeps rows opaque and reveals a delayed local status; a fast one shows none', async ({ page }) => {
    await page.goto('/lab/data-table-frame');
    await expect(tableStatus(page)).toHaveText('Showing 1–10 of 57');

    const frame = page.locator('turbo-frame#orders');
    const pending = frame.locator('[data-uxor-pending-status]');
    await expect(pending).toBeHidden();

    // Fast request: settles before the reveal delay, so the pending label never flashes.
    await page.getByLabel('Status').selectOption('refunded');
    await page.getByRole('button', { name: 'Apply' }).click();
    await expect(tableStatus(page)).toHaveText('Showing 1–10 of 19');
    await expect(pending).toBeHidden();

    // Slow request: hold the frame response across the 200 ms reveal threshold.
    let release!: () => void;
    const gate = new Promise<void>((resolve) => {
        release = resolve;
    });
    let held = false;
    await page.route('**/lab/data-table-frame?*', async (route) => {
        if (!held) {
            held = true;
            await gate;
        }
        await route.continue();
    });

    await page.getByLabel('Status').selectOption('paid');
    await page.getByRole('button', { name: 'Apply' }).click();
    await expect(frame).toHaveAttribute('busy', '');

    // Rows and controls remain at full opacity while busy, and the label applies the theme reveal delay.
    await expect(pending).toHaveAttribute('data-uxor-pending', '');
    await expect(pending).toHaveCSS('transition-delay', '0.2s, 0.2s');
    await expect.poll(() => frame.evaluate((el) => getComputedStyle(el).opacity)).toBe('1');
    await expect.poll(() => frame.locator('tbody').evaluate((el) => getComputedStyle(el).opacity)).toBe('1');
    await expect(tableStatus(page)).toHaveText('Showing 1–10 of 19');

    // Past the 200 ms reveal delay, the local pending cue becomes visible while rows stay readable.
    await expect(pending).toBeVisible();
    await expect(pending).toHaveText('Updating results…');
    await expect.poll(() => frame.evaluate((el) => getComputedStyle(el).opacity)).toBe('1');
    const announcer = page.locator('[data-uxor-pending-announcer]');
    await expect(announcer).toHaveText('Updating results…');
    expect(await announcer.evaluate((el) => el.closest('[aria-busy="true"]') === null)).toBe(true);

    release();
    await expect(tableStatus(page)).toHaveText('Showing 1–10 of 19');
    await expect(frame).not.toHaveAttribute('busy');
    await expect(pending).toBeHidden();
    await expect(announcer).toHaveText('');
});

test('an aborted Turbo Frame query clears the pending status and keeps the last committed rows', async ({ context }) => {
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
            if (!request.url().includes('/lab/data-table-frame?')) {
                unexpected.push(`requestfailed: ${request.method()} ${request.url()}`);
            }
        });

        await abortPage.goto('/lab/data-table-frame');
        await expect(tableStatus(abortPage)).toHaveText('Showing 1–10 of 57');

        const frame = abortPage.locator('turbo-frame#orders');
        const pending = frame.locator('[data-uxor-pending-status]');
        let finish!: () => void;
        const gate = new Promise<void>((resolve) => {
            finish = resolve;
        });
        await abortPage.route('**/lab/data-table-frame?*', async (route) => {
            await gate;
            await route.abort('failed');
        });

        await abortPage.getByLabel('Status').selectOption('paid');
        await abortPage.getByRole('button', { name: 'Apply' }).click();
        await expect(pending).toBeVisible();
        await expect(abortPage.locator('[data-uxor-pending-announcer]')).toHaveText('Updating results…');

        finish();
        await expect(pending).toBeHidden();
        await expect(abortPage.locator('[data-uxor-pending-announcer]')).toHaveText('');
        await expect(tableStatus(abortPage)).toHaveText('Showing 1–10 of 57');
        await expect(frame.locator('tbody tr')).toHaveCount(10);
        expect(csp).toEqual([]);
        expect(unexpected).toEqual([]);
    } finally {
        await abortPage.close();
    }
});
