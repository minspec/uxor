import type { Locator, Page } from '@playwright/test';
import { test, expect, collectAutocompleteAssetRequests, controllersConnected, markDocument, turboVisitDone } from './fixtures';
import { turboOperation } from './transitions';

test('the lab defers autocomplete until a Turbo visit adds a field', async ({ page }) => {
    const vendorRequests = collectAutocompleteAssetRequests(page);
    await page.goto('/lab');
    await controllersConnected(page);
    expect(vendorRequests, 'unused vendor assets requested before opening a scenario').toEqual([]);

    const sameDocument = await markDocument(page);
    await turboOperation(page, { url: '/lab/live-autocomplete' }, () => page.getByRole('link', { name: 'live-autocomplete', exact: true }).click());
    await sameDocument.expectKept();
    await controllersConnected(page);

    const country = page.locator('#autocomplete_fixture_country + .ts-wrapper');
    await country.locator('.ts-control').click();
    await expect(country.getByRole('combobox', { name: 'Country' })).toHaveAttribute('aria-expanded', 'true');
    await country.getByRole('combobox', { name: 'Country' }).press('Escape');
    await page.getByRole('button', { name: 'Re-render' }).click();
    await expect(page.getByTestId('renders')).toHaveText('1');
});

// Tom Select puts one .ts-wrapper after each <select> it enhances: a second one means it was set up twice
// the Tom Select fields of /lab/autocomplete: country, languages, customer and fruit; pet, colors and size (the pets form)
const fields = 7;
const wrappers = (page: Page) => page.locator('.ts-wrapper');
// Tom Select's input (the hidden <select> has the same name)
const control = (page: Page, name: string) => page.locator('.ts-wrapper').getByRole('combobox', { name });
// the options of Tom Select's listbox (the hidden <select>'s own options are in the accessibility tree too)
const listbox = async (page: Page, control: Locator) => page.locator(`#${await control.getAttribute('aria-controls')}`);
const pick = async (page: Page, control: Locator, typed: string, option: string) => {
    const list = await listbox(page, control);
    // UX Autocomplete rebuilds Tom Select when the <select> changes (remote results arriving, a Live re-render), which
    // drops what was typed: type again until the list shows the search applied
    await expect(async () => {
        // click the field's box, as people do: with a chosen value, a single field moves its search input off-screen
        await control.locator('xpath=ancestor::div[contains(@class, "ts-control")]').click();
        await control.fill('');
        await page.keyboard.type(typed);
        await expect(control).toHaveValue(typed, { timeout: 1000 });
        // Tom Select applies the search `refreshThrottle` ms (300) after the last keystroke, and clicking the box opens
        // the list with an option already highlighted: a highlight alone does not show the search applied, and an option
        // clicked before it is chosen from the list as it was. Wait until Tom Select has applied this search (its
        // `lastQuery`, an instance property) and the highlighted option matches it; a remote field lists every option it
        // has loaded, filtered by the server, so the options themselves are not all a match
        const select = control.locator('xpath=ancestor::div[contains(@class, "ts-wrapper")]/preceding-sibling::select[1]');
        await expect
            .poll(
                async () =>
                    (await select.evaluate((element) => (element as any).tomselect?.lastQuery ?? null)) === typed &&
                    ((await list.locator('.option.active, .highlight').first().textContent()) ?? '').toLowerCase().includes(typed.toLowerCase()),
                { timeout: 1000 },
            )
            .toBe(true);
    }).toPass();
    await list.getByRole('option', { name: option, exact: true }).click();
    // leave the field, so its list does not cover the next one: a multiple field keeps it open, and search results
    // arriving late open it again while the field has the focus
    await control.press('Escape');
    await control.blur();
    await expect(control).toHaveAttribute('aria-expanded', 'false');
};

test('form fields: one choice, several choices and a remote search are submitted', async ({ page }) => {
    await page.goto('/lab/autocomplete');
    await expect(wrappers(page)).toHaveCount(fields);

    await pick(page, control(page, 'Country'), 'hai', 'Haiti');
    await pick(page, control(page, 'Languages'), 'fre', 'French');
    await pick(page, control(page, 'Languages'), 'hai', 'Haitian Creole');
    await expect(page.locator('#autocomplete_fixture_languages')).toHaveValues(['fr', 'ht']);
    // the remote field asks the server for its options
    await pick(page, control(page, 'Customer'), 'bon', 'Bonnie Green');

    await page.getByRole('button', { name: 'Send' }).click();
    await expect(page.getByTestId('submitted')).toHaveText('Submitted: HT; fr,ht; Bonnie Green');
    await expect(wrappers(page)).toHaveCount(fields);
});

/*
 * Tom Select refreshes its list `refreshThrottle` ms (300 by default) after the last keystroke that changed the search,
 * and that refresh opens the list, with the focus. A choice made within that time, then Tab, must not be reopened: the
 * list stays closed and the focus stays where Tab left it. Country uses the recipe's settings; Fruit gives Tom Select
 * its own (`{create: true}`, as a consumer's `tom_select_options` would), which must not bring the reopening back.
 *
 * These tests hold Tom Select's timers on Playwright's clock (TESTING.md, *Timers on Playwright's clock*): installed before
 * the page loads, then paused once it is ready (freeze), so no timer fires until the test moves time on with
 * `runFor()`. The window they are about (a refresh pending as Enter, Tab or Escape comes) then cannot close by itself on a
 * slow machine, and Tom Select keeps its default 300 ms throttle.
 */
/** Pauses Playwright's clock, installed before the page loaded: from now on only `runFor()` fires the page's timers. */
const freeze = async (page: Page) => page.clock.pauseAt(await page.evaluate(() => Date.now() + 1000));
/** Clicks the field's box, as people do, and runs the timer Tom Select focuses its search input from. */
async function openField(page: Page, field: Locator) {
    await field.locator('xpath=ancestor::div[contains(@class, "ts-control")]').click();
    await page.clock.runFor(1);
}
/** Whether a refresh is pending: Tom Select's `refreshTimeout`, an instance property. */
const refreshPending = (page: Page, select: string) => page.locator(select).evaluate((element) => (element as any).tomselect.refreshTimeout != null);

/** Types `typed` and lets Tom Select filter its list (its 300 ms throttle run), adds `more`, then Enter and Tab with a
 * refresh pending, and expects, once the throttle has passed, the choice `value` made, the list closed and the focus
 * where Tab left it. The clock is frozen (freeze) when it is called. */
async function chooseQuicklyAndLeave(page: Page, label: string, select: string, typed: string, more: string, value: string) {
    const field = control(page, label);
    await openField(page, field);
    await page.keyboard.type(typed);
    await page.clock.runFor(300);
    // the list filtered: every option listed matches what was typed, the one to choose highlighted
    const list = await listbox(page, field);
    await expect
        .poll(async () => {
            const shown = (await list.locator('[data-selectable]').allTextContents()).map((text) => text.toLowerCase());
            return shown.length > 0 && shown.every((text) => text.includes(typed));
        })
        .toBe(true);
    // one more letter that keeps the same choice: its refresh is pending, and stays so while time is frozen
    await page.keyboard.type(more);
    expect(await refreshPending(page, select), 'a refresh is pending before Enter').toBe(true);
    await page.keyboard.press('Enter');
    await expect(page.locator(select)).toHaveValue(value);
    await page.keyboard.press('Tab');
    await expect(field).toHaveAttribute('aria-expanded', 'false');
    await expect(field).not.toBeFocused();
    const left = await page.evaluate(() => document.activeElement?.outerHTML.slice(0, 120) ?? '');

    // past Tom Select's 300 ms throttle: a refresh still pending runs now
    await page.clock.runFor(400);
    await expect(field, 'the list opened again after the choice').toHaveAttribute('aria-expanded', 'false');
    await expect(field, 'the field took the focus back').not.toBeFocused();
    expect(await page.evaluate(() => document.activeElement?.outerHTML.slice(0, 120) ?? '')).toBe(left);
    expect(await refreshPending(page, select), 'no refresh still pending').toBe(false);
    await expect(page.locator(select)).toHaveValue(value);
}

for (const { label, select, typed, more, value } of [
    { label: 'Country', select: '#autocomplete_fixture_country', typed: 'ita', more: 'l', value: 'IT' },
    { label: 'Fruit', select: '#fruit', typed: 'ban', more: 'a', value: 'banana' },
]) {
    test(`a choice made with Enter right after typing stays closed after Tab, its focus not taken back (${label})`, async ({ page }) => {
        await page.clock.install();
        await page.goto('/lab/autocomplete');
        await expect(wrappers(page)).toHaveCount(fields);
        await freeze(page);
        await chooseQuicklyAndLeave(page, label, select, typed, more, value);
    });
}

// the fix holds on every Tom Select the field gets: a new one UX Autocomplete builds when the options change, and the
// ones a Turbo visit and Back set up again
test('a quick choice stays closed after Tab on the Tom Select UX Autocomplete builds when the options change', async ({ page }) => {
    await page.clock.install();
    await page.goto('/lab/autocomplete');
    await page.evaluate(() => {
        const select = document.getElementById('autocomplete_fixture_country') as any;
        (window as any).__oldTomSelect = select.tomselect;
        select.append(new Option('Iceland', 'IS'));
    });
    await expect.poll(() => page.evaluate(() => (document.getElementById('autocomplete_fixture_country') as any).tomselect !== (window as any).__oldTomSelect)).toBe(true);
    await freeze(page);
    await chooseQuicklyAndLeave(page, 'Country', '#autocomplete_fixture_country', 'ita', 'l', 'IT');
});

test('a quick choice stays closed after Tab after a Turbo visit and Back', async ({ page }) => {
    // the clock runs with time until the visits are over (Turbo renders on animation frames), then it is frozen
    await page.clock.install();
    await page.goto('/lab/autocomplete');
    await page.getByRole('link', { name: 'Leave the page' }).click();
    await expect(page).toHaveURL(/\/lab\/turbo-nav\/two$/);
    await turboVisitDone(page);
    await page.goBack();
    await expect(page).toHaveURL(/\/lab\/autocomplete/);
    await turboVisitDone(page);
    await expect(wrappers(page)).toHaveCount(fields);
    await freeze(page);
    await chooseQuicklyAndLeave(page, 'Country', '#autocomplete_fixture_country', 'ita', 'l', 'IT');
});

// A multiple field whose list stays open after a choice and whose search then empties (closeAfterSelect off,
// clearAfterSelect on, `?clear=1`): a choice made while a refresh is pending must leave the list showing every option
// left for the empty search, not the options of the search that was typed. Tom Select 2.7.0 refreshes the list for the
// empty search inside addItem(), before item_add; a cancel of the pending refresh must not leave it filtered.
test('a quick choice in a multiple field that stays open and clears its search lists every option left', async ({ page }) => {
    await page.clock.install();
    await page.goto('/lab/autocomplete?clear=1');
    await expect(wrappers(page)).toHaveCount(fields + 2);
    const field = control(page, 'Herbs');
    const list = await listbox(page, field);
    await freeze(page);
    await openField(page, field);
    await page.keyboard.type('th');
    await page.clock.runFor(300);
    await expect.poll(async () => (await list.locator('[data-selectable]').allTextContents())).toEqual(['Thyme']);
    await page.keyboard.type('y');
    // the refresh "thy" asked for is pending as the choice is made
    expect(await refreshPending(page, '#herbs'), 'a refresh is pending before Enter').toBe(true);
    await page.keyboard.press('Enter');
    await expect(page.locator('#herbs')).toHaveValues(['thyme']);
    await expect(field).toHaveValue('');
    const left = ['Basil', 'Chives', 'Dill', 'Mint', 'Parsley', 'Sage'];
    await expect(field).toHaveAttribute('aria-expanded', 'true');
    await expect(list.locator('[data-selectable]')).toHaveText(left);
    // and still, once the refresh has run (or was cancelled)
    await page.clock.runFor(400);
    await expect(field).toHaveAttribute('aria-expanded', 'true');
    await expect(list.locator('[data-selectable]')).toHaveText(left);
});

// A remote multiple field whose list stays open after a choice (Clients, `?clear=1`). UX Autocomplete empties the search
// on every choice (its onItemAdd), without refreshing the list; the refresh still pending from the last keystroke is what
// brings the empty search's options back: it restores them at once (Tom Select's virtual_scroll keeps the first empty
// search's options), and its load asks the server for them again once the load throttle has run. Cancelled on the
// choice, the list would stay on the earlier search's results under an empty input. Each step waits for the answer it
// needs, the field's options on focus (an empty search) before typing, then the answer for "bert" (below).
test('a quick choice in a remote field that stays open lists the options for the search left, not the earlier results', async ({ page }) => {
    const answer = (query: string) =>
        page.waitForResponse((response) => response.url().includes('/autocomplete/customer_autocomplete_field') && new URL(response.url()).searchParams.get('query') === query);
    await page.clock.install();
    await page.goto('/lab/autocomplete?clear=1');
    await expect(wrappers(page)).toHaveCount(fields + 2);
    const field = control(page, 'Clients');
    const list = await listbox(page, field);
    await freeze(page);
    // focused, the field loads its options (an empty search) once its load throttle has run. Wait for that answer before
    // typing: neither UX Autocomplete nor Tom Select's virtual_scroll checks which search an answer belongs to, and each
    // answer replaces the options, so an answer to the empty search arriving after the typed search's leaves the list
    // on all ten customers (CI once saw "0 options, then all 10" under "bert" this way, on a slow run). That is upstream
    // behavior on a slow server, not the kit's; this wait keeps the test from reading it as the fix failing.
    const options = answer('');
    await openField(page, field);
    await page.clock.runFor(300);
    await options;
    await expect(list.locator('[data-selectable]')).toHaveCount(customers);
    // "bert": the refresh, then the load, each after its 300 ms throttle; Roberta Casas and Robert Brown listed
    const bert = answer('bert');
    await page.keyboard.type('bert');
    await page.clock.runFor(300);
    await page.clock.runFor(300);
    await bert;
    await expect(list.locator('[data-selectable]')).toHaveText(['Roberta Casas', 'Robert Brown']);
    await page.keyboard.type('a');
    expect(await refreshPending(page, '#clients'), 'a refresh (and its load) is pending before Enter').toBe(true);
    await page.keyboard.press('Enter');
    await expect(page.locator('#clients')).toHaveValues(['Roberta Casas']);
    await expect(field).toHaveValue('');
    await expect(field).toHaveAttribute('aria-expanded', 'true');
    // the pending refresh restores the empty search's options at once: every customer but the one chosen, not "bert"'s
    // Robert Brown alone (no request yet)
    await page.clock.runFor(300);
    await expect(list.locator('[data-selectable]')).toHaveCount(customers - 1);
    // and its load of the empty search goes out once the load throttle has run; its answer changes nothing listed
    const reloaded = answer('');
    await page.clock.runFor(300);
    await reloaded;
    await expect(list.locator('[data-selectable]')).toHaveCount(customers - 1);
    await expect(list.locator('[data-selectable]').first()).toHaveText('Bonnie Green');
});

// Escape while a refresh is pending: Tom Select closes the list and empties the search, the field keeping the focus. No
// choice is made, so the list closing (dropdown_close) is the only cancel: the refresh must not open the list again.
test('Escape right after typing closes the list for good, the field keeping the focus', async ({ page }) => {
    await page.clock.install();
    await page.goto('/lab/autocomplete');
    await expect(wrappers(page)).toHaveCount(fields);
    const field = control(page, 'Country');
    const list = await listbox(page, field);
    await freeze(page);
    await openField(page, field);
    await page.keyboard.type('ita');
    await page.clock.runFor(300);
    await expect(list.locator('[data-selectable]')).toHaveText(['Italy']);
    await page.keyboard.type('l');
    expect(await refreshPending(page, '#autocomplete_fixture_country'), 'a refresh is pending before Escape').toBe(true);
    await page.keyboard.press('Escape');
    await expect(field).toHaveAttribute('aria-expanded', 'false');
    await expect(field).toBeFocused();
    await expect(field).toHaveValue('');
    // past Tom Select's 300 ms throttle: the refresh did not run, the list is still closed, the field still focused
    await page.clock.runFor(400);
    await expect(field, 'the list opened again after Escape').toHaveAttribute('aria-expanded', 'false');
    await expect(field).toBeFocused();
    await expect(page.locator('#autocomplete_fixture_country')).toHaveValue('');
});

// a rebuild while a refresh is pending: the Tom Select it replaces is destroyed with its timer still set. The clock is
// frozen before typing, as in the tests above: on real time, a slow run lets the 300 ms throttle pass between the last
// keystroke and the check (CI once took 536 ms to type "ger" and 280 ms to run the check), and the refresh has run
test('options changing while a refresh is pending: no page error, and no list opens afterwards', async ({ page }) => {
    await page.clock.install();
    await page.goto('/lab/live-autocomplete');
    await expect(wrappers(page)).toHaveCount(2);
    const field = control(page, 'Country');
    await freeze(page);
    await openField(page, field);
    await page.keyboard.type('ger');
    // within the throttle: the options change, UX Autocomplete destroys this Tom Select and builds a new one
    await page.evaluate(() => {
        const select = document.getElementById('autocomplete_fixture_country') as any;
        (window as any).__pending = select.tomselect.refreshTimeout != null;
        (window as any).__oldTomSelect = select.tomselect;
        select.append(new Option('Iceland', 'IS'));
    });
    expect(await page.evaluate(() => (window as any).__pending), 'a refresh was pending when the options changed').toBe(true);
    await expect.poll(() => page.evaluate(() => (document.getElementById('autocomplete_fixture_country') as any).tomselect !== (window as any).__oldTomSelect)).toBe(true);
    // past the throttle: the old Tom Select's refresh would have run (the fixtures fail the test on any page error)
    await page.clock.runFor(400);
    await expect(page.locator('.ts-dropdown:visible')).toHaveCount(0);
    await expect(control(page, 'Country')).toHaveAttribute('aria-expanded', 'false');
    await expect(wrappers(page)).toHaveCount(2);
    // and the field still works, with time running again (pick waits for Tom Select's throttle)
    await page.clock.resume();
    await pick(page, control(page, 'Country'), 'ita', 'Italy');
    await expect(page.locator('#autocomplete_fixture_country')).toHaveValue('IT');
});

/*
 * A remote field left in the middle of a search: Tom Select clears the search text when the field loses the focus, so
 * returning lists the field's options, never options filtered by an abandoned search. That is Tom Select's doing, not the
 * kit's: this guards what the user sees. Left at once, the abandoned search sends no request (the refresh that would ask
 * for it is cancelled with the blur); left once the refresh ran, Tom Select's own request for it has gone out, and its
 * results, arriving after the field is left (the test holds them until then), must neither open the list nor take the
 * focus.
 */
// the remote field's options, as many as CustomerAutocompleteField::CUSTOMERS
const customers = 10;
for (const { leave, request } of [
    { leave: 'at once', request: false },
    { leave: 'once the search was applied', request: true },
]) {
    test(`a remote field left ${leave} mid-search clears the search, and returning lists its options`, async ({ page }) => {
        const queries: string[] = [];
        page.on('request', (sent) => {
            if (sent.url().includes('/autocomplete/customer_autocomplete_field')) {
                queries.push(new URL(sent.url()).searchParams.get('query') ?? '');
            }
        });
        // on Playwright's clock, frozen before typing: Tab comes with the refresh still pending (left at once), or after
        // the refresh and its load have run (once applied), however slow the run. On real time, 300 ms passing before Tab
        // let the refresh run at once, and its load asked for "bon" after the blur; and Tab coming within the load
        // throttle once the search was applied kept "bon" from being asked for
        const answer = (query: string) =>
            page.waitForResponse((response) => response.url().includes('/autocomplete/customer_autocomplete_field') && new URL(response.url()).searchParams.get('query') === query);
        await page.clock.install();
        await page.goto('/lab/autocomplete');
        const field = control(page, 'Customer');
        const list = await listbox(page, field);
        await expect(wrappers(page)).toHaveCount(fields);
        await freeze(page);
        // focused, the field loads its options (an empty search) once its load throttle has run
        const options = answer('');
        await openField(page, field);
        await page.clock.runFor(300);
        await options;
        await expect(list.getByRole('option')).toHaveCount(customers);
        await page.keyboard.type('bon');
        expect(await refreshPending(page, '#autocomplete_fixture_customer'), 'a refresh is pending').toBe(true);
        // the answer to "bon", once its load has asked for it (left once applied): held until the field is left, so it
        // always arrives in a field the user left
        let release: () => void = () => {};
        const held = new Promise<void>((resolve) => (release = resolve));
        if (request) {
            await page.route(
                (url) => url.pathname.includes('/autocomplete/customer_autocomplete_field') && url.searchParams.get('query') === 'bon',
                async (route) => {
                    await held;
                    await route.fallback().catch(() => undefined); // the page may be gone if the test failed first
                },
            );
        }
        const bon = request ? answer('bon') : null;
        if (request) {
            // the refresh applies the search (Tom Select's lastQuery, an instance property), then its load asks for it
            await page.clock.runFor(300);
            expect(await page.locator('#autocomplete_fixture_customer').evaluate((element) => (element as any).tomselect.lastQuery)).toBe('bon');
            await page.clock.runFor(300);
            await expect.poll(() => queries.includes('bon')).toBe(true);
        }
        await page.keyboard.press('Tab');
        await expect(field).toHaveValue('');
        await expect(field).toHaveAttribute('aria-expanded', 'false');

        if (request) {
            // its results arrive in the field the user left, and whatever they set off runs: the list stays closed and the
            // focus stays where Tab put it
            release();
            await bon;
            await page.clock.runFor(400);
        } else {
            // past both throttles, the refresh's and its load's: nothing asked for the abandoned search (Tom Select marks a
            // search in loadedSearches when its load timer runs)
            await page.clock.runFor(700);
            expect(await page.locator('#autocomplete_fixture_customer').evaluate((element) => (element as any).tomselect.loadedSearches['bon'] ?? false), 'a load ran for the abandoned search').toBe(false);
            expect(queries).not.toContain('bon');
        }
        await page.clock.resume();
        await expect(field).toHaveAttribute('aria-expanded', 'false');
        await expect(field).not.toBeFocused();

        await field.locator('xpath=ancestor::div[contains(@class, "ts-control")]').click();
        await expect(field).toHaveValue('');
        await expect(list.getByRole('option')).toHaveCount(customers);
        if (!request) {
            expect(queries).not.toContain('bon');
        }
    });
}

test('an invalid submit shows the error on the field, still enhanced once', async ({ page, allowHttpError }) => {
    allowHttpError(/\/lab\/autocomplete$/, 422);
    await page.goto('/lab/autocomplete');
    await page.getByRole('button', { name: 'Send' }).click();
    await expect(page.getByText('This value should not be blank.')).toBeVisible();
    await expect(wrappers(page)).toHaveCount(fields);
    await expect(page.locator('#autocomplete_fixture_country')).toHaveAttribute('aria-invalid', 'true');
    await pick(page, control(page, 'Country'), 'ja', 'Japan');
    await expect(page.locator('#autocomplete_fixture_country')).toHaveValue('JP');
});

test('the component outside a form creates a value from what is typed', async ({ page }) => {
    await page.goto('/lab/autocomplete');
    const fruit = control(page, 'Fruit (outside a form)');
    await fruit.click();
    await page.keyboard.type('kiwi');
    // Tom Select's "Add …" entry has no option role
    const create = (await listbox(page, fruit)).locator('.create');
    await expect(create).toHaveText('Add kiwi...');
    await create.click();
    await expect(page.locator('#fruit')).toHaveValue('kiwi');
});

test('Turbo visits away and Back leave one working Tom Select per field', async ({ page }) => {
    await page.goto('/lab/autocomplete');
    for (let visit = 0; visit < 3; visit++) {
        await page.getByRole('link', { name: 'Leave the page' }).click();
        await expect(page).toHaveURL(/\/lab\/turbo-nav\/two$/);
        await turboVisitDone(page);
        await page.goBack();
        await expect(page).toHaveURL(/\/lab\/autocomplete/);
        await turboVisitDone(page);
        await expect(wrappers(page)).toHaveCount(fields);
    }
    await pick(page, control(page, 'Country'), 'spa', 'Spain');
    await expect(page.locator('#autocomplete_fixture_country')).toHaveValue('ES');
});

test('in a Live form, a re-render keeps the chosen values and one Tom Select per field', async ({ page }) => {
    await page.goto('/lab/live-autocomplete');
    await pick(page, control(page, 'Country'), 'ita', 'Italy');
    await pick(page, control(page, 'Languages'), 'spa', 'Spanish');
    await page.getByRole('button', { name: 'Re-render' }).click();
    await expect(page.getByTestId('renders')).toHaveText('1');
    await expect(wrappers(page)).toHaveCount(2);
    await expect(page.locator('#autocomplete_fixture_country')).toHaveValue('IT');
    await expect(page.locator('#autocomplete_fixture_languages')).toHaveValues(['es']);
    await pick(page, control(page, 'Country'), 'ger', 'Germany');
    await expect(page.locator('#autocomplete_fixture_country')).toHaveValue('DE');
});

/*
 * A reset of the field's form (a reset button, form.reset()): the <select> takes back its selected options, and Tom
 * Select shows them, through the recipe's autocomplete-sync controller, with or without the layouts' form-reset
 * controller on <body> (?bare=1), silently (no input or change event).
 */

// Tom Select's items for the <select> of that id (a multiple field's items end with their Remove button's ×)
const items = (page: Page, id: string) => page.locator(`#${id} + .ts-wrapper .ts-control .item`);
const escape = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

type ResetField = { id: string; label: string; form: string; name: string; rendered: Record<string, string>; picks: [string, string][]; changed: Record<string, string> };
const symfonyForm = 'form[name="autocomplete_fixture"]';
const resetFields: ResetField[] = [
    { id: 'autocomplete_fixture_country', label: 'Country', form: symfonyForm, name: 'autocomplete_fixture[country]', rendered: { FR: 'France' }, picks: [['jap', 'Japan']], changed: { JP: 'Japan' } },
    { id: 'autocomplete_fixture_languages', label: 'Languages', form: symfonyForm, name: 'autocomplete_fixture[languages][]', rendered: { en: 'English', fr: 'French' }, picks: [['spa', 'Spanish']], changed: { en: 'English', fr: 'French', es: 'Spanish' } },
    { id: 'pet', label: 'Pet', form: '#pets-form', name: 'pet', rendered: { dog: 'Dog' }, picks: [['fis', 'Fish']], changed: { fish: 'Fish' } },
    { id: 'colors', label: 'Colors', form: '#pets-form', name: 'colors[]', rendered: { red: 'Red', blue: 'Blue' }, picks: [['gre', 'Green']], changed: { red: 'Red', blue: 'Blue', green: 'Green' } },
    // outside the pets form, tied to it by its form attribute
    { id: 'size', label: 'Size (outside the form)', form: '#pets-form', name: 'size', rendered: { medium: 'Medium' }, picks: [['lar', 'Large']], changed: { large: 'Large' } },
];

/** Expects the native <select>, what its form sends, and Tom Select's items, to hold `values` (value => label). */
const expectField = async (page: Page, field: ResetField, values: Record<string, string>) => {
    const select = page.locator(`#${field.id}`);
    const multiple = await select.evaluate((element) => (element as HTMLSelectElement).multiple);
    if (multiple) {
        await expect(select).toHaveValues(Object.keys(values));
    } else {
        await expect(select).toHaveValue(Object.keys(values)[0]);
    }
    await expect(items(page, field.id)).toHaveText(Object.values(values).map((label) => new RegExp(`^${escape(label)}`)));
    expect(await items(page, field.id).evaluateAll((elements) => elements.map((element) => element.getAttribute('data-value')))).toEqual(Object.keys(values));
    expect(await page.evaluate(([form, name]) => new FormData(document.querySelector(form) as HTMLFormElement).getAll(name), [field.form, field.name])).toEqual(Object.keys(values));
};

// counts the input and change events on the page's <select> elements, from now on
const countSelectEvents = (page: Page) =>
    page.evaluate(() => {
        const counts = { input: 0, change: 0 };
        for (const type of ['input', 'change'] as const) {
            document.addEventListener(type, (event) => (event.target as Element).matches('select') && counts[type]++, true);
        }
        (window as any).__selectEvents = counts;
    });
const selectEvents = (page: Page) => page.evaluate(() => (window as any).__selectEvents as { input: number; change: number });
// lets the events of a reset run, and the tasks after them
const settle = (page: Page, ms = 100) => page.evaluate((ms) => new Promise((resolve) => setTimeout(resolve, ms)), ms);

const change = async (page: Page) => {
    for (const field of resetFields) {
        for (const [typed, option] of field.picks) {
            await pick(page, control(page, field.label), typed, option);
        }
        await expectField(page, field, field.changed);
    }
};

for (const bare of [false, true]) {
    const url = `/lab/autocomplete?defaults=1${bare ? '&bare=1' : ''}`;
    const composition = bare ? 'without the layouts\' form-reset controller' : 'with the layouts\' form-reset controller';

    test(`${composition}, a reset button puts back the values rendered, in the field and in Tom Select, silently`, async ({ page }) => {
        await page.goto(url);
        if (bare) {
            await expect(page.locator('body')).not.toHaveAttribute('data-controller');
        } else {
            await expect(page.locator('body')).toHaveAttribute('data-controller', 'uxor-form-reset');
        }
        await expect(wrappers(page)).toHaveCount(fields);
        for (const field of resetFields) {
            await expectField(page, field, field.rendered);
        }
        await change(page);

        await countSelectEvents(page);
        // the Symfony form's reset reaches its own fields only
        await page.getByRole('button', { name: 'Reset', exact: true }).click();
        for (const field of resetFields) {
            await expectField(page, field, symfonyForm === field.form ? field.rendered : field.changed);
        }
        await page.getByRole('button', { name: 'Reset the pets' }).click();
        for (const field of resetFields) {
            await expectField(page, field, field.rendered);
        }
        await settle(page);
        expect(await selectEvents(page)).toEqual({ input: 0, change: 0 });
        await expect(wrappers(page)).toHaveCount(fields);
    });

    test(`${composition}, a reset cancelled in a capture listener changes nothing; the next one, from form.reset(), puts back the values`, async ({ page }) => {
        await page.goto(url);
        await change(page);
        await page.evaluate(() => {
            (window as any).__cancelReset = true;
            window.addEventListener('reset', (event) => (window as any).__cancelReset && event.preventDefault(), true);
        });
        await page.getByRole('button', { name: 'Reset', exact: true }).click();
        await page.getByRole('button', { name: 'Reset the pets' }).click();
        await page.evaluate(() => {
            (document.querySelector('form[name="autocomplete_fixture"]') as HTMLFormElement).reset();
            (document.getElementById('pets-form') as HTMLFormElement).reset();
        });
        await settle(page);
        for (const field of resetFields) {
            await expectField(page, field, field.changed);
        }

        await countSelectEvents(page);
        await page.evaluate(() => {
            (window as any).__cancelReset = false;
            (document.querySelector('form[name="autocomplete_fixture"]') as HTMLFormElement).reset();
            (document.getElementById('pets-form') as HTMLFormElement).reset();
        });
        for (const field of resetFields) {
            await expectField(page, field, field.rendered);
        }
        await settle(page);
        expect(await selectEvents(page)).toEqual({ input: 0, change: 0 });
    });
}

test('the first native selection survives a delayed autocomplete download', async ({ page }) => {
    let release!: () => void;
    const gate = new Promise<void>((resolve) => { release = resolve; });
    await page.route('**/vendor/tom-select/*.js', async (route) => {
        await gate;
        await route.continue();
    });
    try {
        await page.goto('/lab/autocomplete', { waitUntil: 'domcontentloaded' });
        await expect(page.locator('#fruit + .ts-wrapper')).toHaveCount(0);
        await page.locator('#fruit').selectOption('banana');
    } finally {
        release();
    }

    await expect(page.locator('#fruit + .ts-wrapper .item[data-value="banana"]')).toHaveText('Banana');
    await expect(page.locator('#fruit')).toHaveValue('banana');
});

test('a reset syncs the current Tom Select once, after the controller reconnects and after UX Autocomplete rebuilds Tom Select', async ({ page }) => {
    await page.goto('/lab/autocomplete?defaults=1');
    const pet = resetFields.find((field) => 'pet' === field.id)!;
    await expect(page.locator('#pet + .ts-wrapper')).toBeVisible();
    // counts the calls of sync() on the Tom Select the field has now
    const spySync = () =>
        page.evaluate(() => {
            const select = document.getElementById('pet') as any;
            (window as any).__syncs = 0;
            // wrapped once per Tom Select
            const sync = (select.tomselect.__unspiedSync ??= select.tomselect.sync);
            select.tomselect.sync = function (...args: unknown[]) {
                (window as any).__syncs++;
                return sync.apply(this, args);
            };
        });
    const syncs = () => page.evaluate(() => (window as any).__syncs as number);
    const resetPets = () => page.evaluate(() => (document.getElementById('pets-form') as HTMLFormElement).reset());
    const setControllers = (controllers: string) => page.evaluate((controllers) => document.getElementById('pet')!.setAttribute('data-controller', controllers), controllers);

    // the controller disconnected: a reset waiting for its event to end is dropped, and no later reset reaches it
    await spySync();
    await page.evaluate(() => {
        (document.getElementById('pets-form') as HTMLFormElement).reset();
        document.getElementById('pet')!.setAttribute('data-controller', 'symfony--ux-autocomplete--autocomplete');
    });
    await resetPets();
    await settle(page);
    expect(await syncs()).toBe(0);

    // connected again, twice: one listener
    await setControllers('symfony--ux-autocomplete--autocomplete uxor-autocomplete-sync');
    await setControllers('symfony--ux-autocomplete--autocomplete');
    await setControllers('symfony--ux-autocomplete--autocomplete uxor-autocomplete-sync');
    await pick(page, control(page, 'Pet'), 'fis', 'Fish');
    await spySync();
    await resetPets();
    await expectField(page, pet, pet.rendered);
    await settle(page);
    expect(await syncs()).toBe(1);

    // an option added to the <select>: UX Autocomplete builds a new Tom Select, which the next reset syncs
    await page.evaluate(() => {
        const select = document.getElementById('pet') as any;
        (window as any).__oldTomSelect = select.tomselect;
        select.append(new Option('Bird', 'bird'));
    });
    await expect.poll(() => page.evaluate(() => (document.getElementById('pet') as any).tomselect !== (window as any).__oldTomSelect)).toBe(true);
    await pick(page, control(page, 'Pet'), 'bir', 'Bird');
    await spySync();
    await resetPets();
    await expectField(page, pet, pet.rendered);
    await settle(page);
    expect(await syncs()).toBe(1);
    await expect(wrappers(page)).toHaveCount(fields);
});

test('in a Live form, a reset shows the values rendered in Tom Select and sends no Live request', async ({ page }) => {
    await page.goto('/lab/live-autocomplete');
    await expect(wrappers(page)).toHaveCount(2);
    // Germany chosen silently (a pick would re-render the component, which renders it as the default)
    await page.evaluate(() => (document.getElementById('autocomplete_fixture_country') as any).tomselect.setValue('DE', true));
    await expect(page.locator('#autocomplete_fixture_country')).toHaveValue('DE');
    await expect(items(page, 'autocomplete_fixture_country')).toHaveText(['Germany']);

    await countSelectEvents(page);
    const requests: string[] = [];
    page.on('request', (request) => request.url().includes('/_components/') && requests.push(request.url()));
    await page.evaluate(() => (document.getElementById('autocomplete_fixture_country') as HTMLSelectElement).form!.reset());
    await expect(page.locator('#autocomplete_fixture_country')).toHaveValue('');
    await expect(items(page, 'autocomplete_fixture_country')).toHaveCount(0);
    // longer than Live's debounce of a model update
    await settle(page, 500);
    expect(await selectEvents(page)).toEqual({ input: 0, change: 0 });
    expect(requests).toEqual([]);
});

test('a remote autocomplete search shows a Searching label and static spinner under reduced motion', async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.goto('/lab/autocomplete');
    await expect(wrappers(page)).toHaveCount(fields);

    let release: (() => void) | null = null;
    let holdNext = false;
    await page.route('**/autocomplete/customer_autocomplete_field*', async (route) => {
        if (holdNext) {
            holdNext = false;
            await new Promise<void>((resolve) => {
                release = resolve;
            });
        }
        await route.continue();
    });

    const customer = control(page, 'Customer');
    const list = await listbox(page, customer);
    holdNext = true;
    await customer.locator('xpath=ancestor::div[contains(@class, "ts-control")]').click();
    await page.keyboard.type('bon');

    const status = list.getByRole('status');
    await expect(status).toBeVisible();
    await expect(status).toHaveText('Searching…');
    await expect.poll(() => list.locator('.spinner').evaluate((el) => getComputedStyle(el).animationName)).toBe('none');

    release?.();
    await expect(list.getByRole('option', { name: 'Bonnie Green', exact: true })).toBeVisible();
});

test('a custom autocomplete loading renderer is never called before a search or replaced', async ({ page }) => {
    await page.goto('/lab/autocomplete');
    await expect(wrappers(page)).toHaveCount(fields);

    // Mount a remote select whose consumer listener supplies a custom loading renderer returning stock spinner markup.
    await page.evaluate(() => {
        const select = document.createElement('select');
        select.id = 'custom-remote-autocomplete';
        select.setAttribute('data-controller', 'uxor-autocomplete-sync symfony--ux-autocomplete--autocomplete');
        select.setAttribute('data-symfony--ux-autocomplete--autocomplete-url-value', '/autocomplete/customer_autocomplete_field');
        (window as unknown as { customLoadingCalls: number }).customLoadingCalls = 0;
        select.addEventListener('autocomplete:pre-connect', (event: Event) => {
            const options = (event as CustomEvent).detail.options;
            options.render = options.render ?? {};
            options.render.loading = () => {
                (window as unknown as { customLoadingCalls: number }).customLoadingCalls++;
                return '<div class="spinner"></div>';
            };
        });
        document.body.append(select);
    });

    await expect.poll(() => page.evaluate(() => Boolean((document.getElementById('custom-remote-autocomplete') as any)?.tomselect))).toBe(true);
    expect(await page.evaluate(() => (window as unknown as { customLoadingCalls: number }).customLoadingCalls), 'custom renderer must not run on connect').toBe(0);

    let release: (() => void) | null = null;
    await page.route('**/autocomplete/customer_autocomplete_field*', async (route) => {
        await new Promise<void>((resolve) => {
            release = resolve;
        });
        await route.continue();
    });

    const wrapper = page.locator('#custom-remote-autocomplete + .ts-wrapper');
    await wrapper.locator('.ts-control').click();
    await page.keyboard.type('bon');

    await expect.poll(() => page.evaluate(() => (window as unknown as { customLoadingCalls: number }).customLoadingCalls)).toBeGreaterThanOrEqual(1);
    const dropdown = page.locator('#custom-remote-autocomplete-ts-dropdown');
    await expect(dropdown.locator('.spinner')).toBeVisible();
    await expect(dropdown).not.toContainText('Searching…');

    release?.();
});
