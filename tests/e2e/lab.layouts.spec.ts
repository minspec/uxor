import type { Page } from '@playwright/test';
import { test, expect, expectA11y, collectAutocompleteAssetRequests, controllersConnected, turboVisitDone, markDocument } from './fixtures';
import { observeTurbo, turboOperation } from './transitions';
import { layoutPages, layoutRoutePaths, previewUrl } from './inventory';

/*
 * The kit's five page layouts (layouts/templates/layouts/) as full pages, and the blocks they are made for, on the
 * layout fixture (/lab/layouts, inventory.ts `layoutPages`): the server flows of the login, signup, forgot-password and
 * settings-profile blocks through a real firewall, the app layout's permanent sidebar, navbar menu, drawer and toast
 * region across Turbo visits, its page entrance, and the importmap Turbo tracks.
 */

/**
 * Opens a fixture page and checks that the fixture served it, so a missing route fails here on its status, not later
 * on a missing element. The error page answers 404 on purpose, as the test host does for a path with no route, so it
 * is also told apart by its block's heading.
 */
async function open(page: Page, path: string): Promise<void> {
    const response = await page.goto(path);
    if (path === layoutPages.error) {
        expect(response?.status(), path).toBe(404);
        await expect(page.getByRole('heading', { level: 1, name: 'Page not found' })).toBeVisible();
    } else {
        expect(response?.status(), path).toBe(200);
    }
}

test('the fixture\'s page names cover exactly the routes lab-pages.json lists under /lab/layouts', () => {
    expect(Object.values(layoutPages).sort()).toEqual([...layoutRoutePaths].sort());
});

test('the login block signs in through form_login and shows the authentication error', async ({ page }) => {
    await open(page, layoutPages.login);
    await page.getByRole('textbox', { name: 'Email' }).fill('user@example.com');
    await page.getByLabel('Password').fill('wrong');
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page.getByText('Invalid credentials.')).toBeVisible();
    await expect(page.getByRole('textbox', { name: 'Email' })).toHaveValue('user@example.com');

    await page.getByLabel('Password').fill('fixture-pass');
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible();
});

test('the signup block shows server-side errors, then a flash toast after the redirect', async ({ page, allowHttpError }) => {
    allowHttpError(/\/lab\/layouts\/auth\/signup$/, 422);
    await open(page, layoutPages.signup);
    // skip the browser's own validation to reach the server's
    await page.locator('form[name="registration"]').evaluate((form: HTMLFormElement) => (form.noValidate = true));
    await page.getByRole('button', { name: 'Create account' }).click();
    await expect(page.getByRole('textbox', { name: 'Name' })).toHaveAttribute('aria-invalid', 'true');

    await page.getByRole('textbox', { name: 'Name' }).fill('Ada Lovelace');
    await page.getByRole('textbox', { name: 'Email' }).fill('ada@example.com');
    await page.getByLabel('Password').fill('correct horse battery');
    await page.getByRole('checkbox', { name: 'I accept the terms' }).check();
    await page.getByRole('button', { name: 'Create account' }).click();
    await expect(page.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible();
    await expect(page.getByRole('region', { name: 'Notifications' }).getByText('Welcome aboard!')).toBeVisible();
});

test('the forgot-password block confirms without telling whether the account exists', async ({ page }) => {
    await open(page, layoutPages['forgot-password']);
    await page.getByRole('textbox', { name: 'Email' }).fill('nobody@example.com');
    await page.getByRole('button', { name: 'Send the reset link' }).click();
    await expect(page.getByText('If an account exists for that email address')).toBeVisible();
});

test('the settings layout marks the current section and the profile block saves', async ({ page }) => {
    await open(page, layoutPages['settings-profile']);
    await expect(page.getByRole('navigation', { name: 'Settings' }).getByRole('link', { name: 'Profile' })).toHaveAttribute('aria-current', 'page');
    await expect(page.getByRole('navigation', { name: 'Main' }).getByRole('treeitem', { name: 'Profile' })).toHaveAttribute('aria-current', 'page');
    await expect(page.getByRole('navigation', { name: 'Main' }).getByRole('treeitem', { name: 'Settings' })).toHaveAttribute('aria-expanded', 'true');
    await page.getByRole('button', { name: 'Save changes' }).click();
    await expect(page.getByRole('region', { name: 'Notifications' }).getByText('Profile saved.')).toBeVisible();
});

test('the dashboard does not load unused autocomplete assets', async ({ page }) => {
    const vendorRequests = collectAutocompleteAssetRequests(page);
    await open(page, layoutPages.app);
    await controllersConnected(page);
    expect(vendorRequests, 'autocomplete assets requested on the dashboard').toEqual([]);
    await expect(page.locator('link[rel=stylesheet][href*="/ux-live-component/"]')).toHaveCount(0);
});

test('on a desktop the app layout hides the menu button, and its pages use no id twice', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    for (const path of [layoutPages.app, layoutPages['settings-profile']]) {
        await open(page, path);
        await expect(page.locator('#sidebar')).toBeVisible();
        await expect(page.getByRole('button', { name: 'Open menu' })).toBeHidden();
        const duplicates = await page.evaluate(() => {
            const ids = [...document.querySelectorAll('[id]')].map((element) => element.id);
            return ids.filter((id, index) => ids.indexOf(id) !== index);
        });
        expect(duplicates, path).toEqual([]);
    }
});

test('on a desktop the navbar menu marks the current page, opens its submenus and visits their links', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await open(page, layoutPages['settings-profile']);
    const menu = page.getByRole('navigation', { name: 'Site' });
    const account = menu.getByRole('button', { name: 'Account' });
    await expect(account).toHaveAttribute('aria-expanded', 'false');
    await expect(account).toHaveCSS('font-weight', '600'); // it holds the current page
    await account.click();
    await expect(account).toHaveAttribute('aria-expanded', 'true');
    await expect(menu.getByRole('link', { name: 'Profile' })).toHaveAttribute('aria-current', 'page');
    await menu.getByRole('button', { name: 'Sign-in pages' }).click();
    await menu.getByRole('link', { name: 'Sign up' }).click();
    await expect(page.getByRole('heading', { name: 'Create an account' })).toBeVisible();

    await open(page, layoutPages.app);
    await menu.getByRole('button', { name: 'Showcase' }).click();
    await menu.getByRole('button', { name: 'Lab' }).click();
    await menu.getByRole('link', { name: 'Navbar menus' }).click();
    await expect(page).toHaveURL(/\/lab\/nav-menu$/);
});

// the drawer's own behavior (Escape, the backdrop, the focus given back, a link closing it, Back): lab.mobile-nav
test('on a phone the drawer holds the sidebar navigation, then the navbar menu', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await open(page, layoutPages['settings-profile']);
    await expect(page.locator('#sidebar')).toBeHidden();
    await expect(page.getByRole('navigation', { name: 'Site' })).toHaveCount(0);
    await page.getByRole('button', { name: 'Open menu' }).click();
    const drawer = page.getByRole('dialog', { name: 'Main' });
    // the sidebar's navigation, the same tree and brand, focused on the current page
    await expect(drawer.getByRole('link', { name: 'Layouts' })).toBeVisible();
    const nav = drawer.getByRole('navigation', { name: 'Main' }).getByRole('tree', { name: 'Layouts' });
    await expect(nav.getByRole('treeitem', { name: 'Profile' })).toBeFocused();
    await expect(nav.getByRole('treeitem', { name: 'Settings' })).toHaveAttribute('aria-expanded', 'true');
    const account = drawer.getByRole('button', { name: 'Account' });
    await account.click();
    await expect(account).toHaveAttribute('aria-expanded', 'true');
    await expect(drawer.getByRole('link', { name: 'Profile' })).toHaveAttribute('aria-current', 'page');
    await drawer.getByRole('button', { name: 'Showcase' }).click();
    await expect(account).toHaveAttribute('aria-expanded', 'false');
    await drawer.getByRole('link', { name: 'Forms' }).click();
    await expect(page).toHaveURL(/\/forms$/);
});

test('the not-found block answers 404 and passes axe', async ({ page, allowHttpError }) => {
    allowHttpError(/\/lab\/layouts\/error$/, 404);
    const response = await page.goto(layoutPages.error);
    expect(response?.status()).toBe(404);
    await expect(page.getByRole('heading', { level: 1, name: 'Page not found' })).toBeVisible();
    await expectA11y(page, { impact: 'serious' });
});

test('the app layout scrolls the document, so the keyboard scrolls it and Turbo restores it on Back', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 500 });
    await open(page, layoutPages.app);
    await page.keyboard.press('PageDown');
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(100);
    await expect(page.locator('#sidebar')).toBeInViewport();

    // Chromium animates the keyboard scroll: let it stop, so it does not move the position set next
    await page.evaluate(() => new Promise<void>((resolve) => {
        let last = -1;
        const check = () => (window.scrollY === last ? resolve() : ((last = window.scrollY), setTimeout(check, 100)));
        check();
    }));
    await page.evaluate(() => window.scrollTo({ top: 300, behavior: 'instant' }));
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(300);
    const main = page.getByRole('navigation', { name: 'Main' });
    await main.getByRole('treeitem', { name: 'Settings' }).locator(':scope > [data-side-nav-toggle]').click();
    await main.getByRole('treeitem', { name: 'Profile' }).click();
    await expect(page.getByRole('heading', { level: 1, name: 'Settings' })).toBeVisible();
    // the visit's scroll to the top is delivered with the next frame: WebKit can dispatch its scroll event after a Back
    // sent at once, and Turbo then records it as the restored page's position (0)
    await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    await page.goBack();
    await turboVisitDone(page);
    await expect(page.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible();
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(300);
});

test('the dashboard passes axe at phone width, its channel bars are meters', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await open(page, layoutPages.app);
    await expect(page.getByRole('meter', { name: 'Online store' })).toHaveAttribute('aria-valuenow', '64');
    await expect(page.getByRole('region', { name: 'Recent orders' })).toHaveAttribute('tabindex', '0');
    await expectA11y(page, { impact: 'serious' });
});

test('flash messages show on every layout: the logout notice on the auth layout, not later on the dashboard', async ({ page }) => {
    await open(page, layoutPages.login);
    await page.getByRole('textbox', { name: 'Email' }).fill('user@example.com');
    await page.getByLabel('Password').fill('fixture-pass');
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible();

    await page.getByRole('button', { name: 'Sign out' }).click();
    await expect(page).toHaveURL(/\/lab\/layouts\/auth\/login$/);
    await expect(page.getByRole('region', { name: 'Notifications' }).getByText('You are signed out.')).toBeVisible();
    // the login form's csrf-protection controller is lazy: leaving before its module arrived cancels the request (a
    // failed request, and the loader's console error in Firefox), so the next visit waits for the page to have loaded it
    await expect
        .poll(() => page.evaluate(() => performance.getEntriesByType('resource').some((entry) => entry.name.includes('/csrf_protection_controller-'))))
        .toBe(true);

    await open(page, layoutPages.app);
    await expect(page.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible();
    await expect(page.getByText('You are signed out.')).toHaveCount(0);
});

test('every layout keeps the same toast region: a toast closed on another layout does not come back on Back', async ({ page }) => {
    await open(page, layoutPages['settings-profile']);
    await page.getByRole('button', { name: 'Save changes' }).click();
    const region = page.getByRole('region', { name: 'Notifications' });
    await expect(region.getByText('Profile saved.')).toBeVisible();

    // the toast dismisses itself 5 s after it appears, and a slow visit used that up before the check below (WebKit in
    // CI): hovered, it is paused, so the keyboard opens the branch and follows the link while the pointer stays on it.
    // The visit moves the region, so the toast connects again on the blank page and counts down its time left from there
    await region.locator('[data-controller="uxor-toast"]', { hasText: 'Profile saved.' }).hover();
    const main = page.getByRole('navigation', { name: 'Main' });
    const pages = main.getByRole('treeitem', { name: 'Pages' });
    await pages.press('Enter');
    await expect(pages).toHaveAttribute('aria-expanded', 'true');
    await main.getByRole('treeitem', { name: 'Blank page' }).press('Enter');
    await expect(page.getByRole('heading', { level: 1, name: 'A blank page' })).toBeVisible();
    await expect(region.getByText('Profile saved.')).toBeVisible();
    await region.getByRole('button', { name: 'Close' }).click();
    await expect(region.getByText('Profile saved.')).toHaveCount(0);

    await page.goBack();
    await expect(page.getByRole('heading', { level: 1, name: 'Settings' })).toBeVisible();
    await expect(page.getByText('Profile saved.')).toHaveCount(0);
});

test('signing out requires POST: a direct GET to the logout URL does not sign the user out', async ({ page, allowHttpError }) => {
    allowHttpError(/\/lab\/layouts\/logout$/, 405);
    await open(page, layoutPages.login);
    await page.getByRole('textbox', { name: 'Email' }).fill('user@example.com');
    await page.getByLabel('Password').fill('fixture-pass');
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible();

    // A typed URL is always GET. The route rejects it before the firewall can consider a logout request.
    const response = await page.goto('/lab/layouts/logout');
    expect(response?.status()).toBe(405);
    await open(page, layoutPages.app);
    await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible();
});

// The logout form double-submits its CSRF token like the login form. A page loaded in full must load that form's
// controller itself, not only the document the login happened in
test('signing out works after a full reload of a signed-in page', async ({ page }) => {
    await open(page, layoutPages.login);
    await page.getByRole('textbox', { name: 'Email' }).fill('user@example.com');
    await page.getByLabel('Password').fill('fixture-pass');
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible();

    // a sign-out sent at once after the reload, before any lazy CSRF module could load: the reloaded page gets the
    // module without its behavior (the same default export, no listeners), so the sign-out must work without it
    await page.route(/\/csrf_protection_controller-[^/]*\.js$/, (route) => route.fulfill({ contentType: 'text/javascript', body: "export default 'csrf-protection-controller';" }));
    await page.reload();
    await expect(page.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible();
    const logout = page.waitForResponse((response) => response.url().endsWith('/lab/layouts/logout') && 'POST' === response.request().method());
    await page.getByRole('button', { name: 'Sign out' }).click();
    expect((await logout).status(), 'the sign-out request').toBe(302);
    await expect(page).toHaveURL(/\/lab\/layouts\/auth\/login$/);
    await expect(page.getByRole('region', { name: 'Notifications' }).getByText('You are signed out.')).toBeVisible();
});

type MainWithEntrance = HTMLElement & { observedEntrance?: string[] };

async function observePageEntrance(page: Page) {
    await page.addInitScript(() => {
        document.addEventListener('transitionrun', ({ target, propertyName }) => {
            if (!(target instanceof HTMLElement) || !['opacity', 'translate'].includes(propertyName)) return;
            if (target.matches('main')) {
                // A property on the element keeps Turbo's cached clone from inheriting an earlier event.
                ((target as MainWithEntrance).observedEntrance ??= []).push(propertyName);
            } else if (target.matches('html, body, #sidebar, header[data-controller~="uxor-navbar"]')) {
                document.documentElement.dataset.shellTransition = propertyName;
            }
        });
    });
}

async function expectPageEntrance(page: Page, properties: string[]) {
    const main = page.locator('main');
    // Give a newly inserted main a render opportunity before checking that no transition started.
    await main.evaluate(() => new Promise<void>((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));
    await expect.poll(() => main.evaluate((el: MainWithEntrance) => (el.observedEntrance ?? []).slice().sort())).toEqual(properties);
    await expect(main).toHaveCSS('pointer-events', 'auto');
    await expect(page.locator('html')).not.toHaveAttribute('data-shell-transition');
}

for (const motion of ['no-preference', 'reduce'] as const) {
    test(`dashboard and settings enter on load, a forward visit and Back with ${motion} motion`, async ({ page }) => {
        await page.emulateMedia({ reducedMotion: motion });
        await observePageEntrance(page);
        await open(page, layoutPages.app);
        const onArrival = motion === 'reduce' ? [] : ['opacity', 'translate'];
        await expectPageEntrance(page, onArrival);

        const sameDocument = await markDocument(page);
        const site = page.getByRole('navigation', { name: 'Site' });
        await site.getByRole('button', { name: 'Account' }).click();
        await turboOperation(page, { url: layoutPages['settings-profile'] }, () => site.getByRole('link', { name: 'Profile' }).click());
        await expectPageEntrance(page, onArrival);

        await turboOperation(page, { url: layoutPages.app }, () => page.goBack());
        await expectPageEntrance(page, motion === 'reduce' ? [] : ['opacity']);
        await sameDocument.expectKept();
    });
}

test('a cached settings preview stays still and the fresh response enters', async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await observePageEntrance(page);
    await open(page, layoutPages['settings-profile']);
    await expectPageEntrance(page, ['opacity', 'translate']);
    const settings = page.getByRole('navigation', { name: 'Settings' });
    await turboOperation(page, { url: layoutPages['settings-two'] }, () => settings.getByRole('link', { name: 'Second section' }).press('Enter'));

    let release!: () => void;
    const gate = new Promise<void>((resolve) => { release = resolve; });
    await page.route('**/lab/layouts/settings/profile', async (route) => {
        await gate;
        await route.continue();
    }, { times: 1 });

    const loaded = await observeTurbo(page, { url: layoutPages['settings-profile'] });
    try {
        await settings.getByRole('link', { name: 'Profile' }).press('Enter');
        await expect(page.locator('html')).toHaveAttribute('data-turbo-preview');
        await expectPageEntrance(page, []);
    } finally {
        release();
    }
    await loaded.done();
    await expectPageEntrance(page, ['opacity', 'translate']);
});

// The layouts mark the importmap `data-turbo-track="reload"` (UX Turbo's bundle sets the same default; the layout's
// value wins): Turbo loads a page in full when its tracked elements differ from the current page's, so a page from a
// new deploy never runs beside the old scripts
test('a page whose tracked importmap changed between two visits, as after a deploy, is loaded in full', async ({ page }) => {
    await open(page, layoutPages['settings-profile']);
    const settings = page.getByRole('navigation', { name: 'Settings' });
    const sameDocument = await markDocument(page);

    // the same assets: Turbo renders the next page in the same document
    await turboOperation(page, { url: layoutPages['settings-two'] }, () => settings.getByRole('link', { name: 'Second section' }).click());
    await sameDocument.expectKept();

    // the third section names another URL for the app's entrypoint (a new digest after a deploy), a URL that loads
    await page.route('**/lab/layouts/settings/three', async (route) => {
        // uncompressed: Firefox accepts zstd, which Playwright does not decode
        const response = await route.fetch({ headers: { ...route.request().headers(), 'accept-encoding': 'identity' } });
        const body = (await response.text()).replace(/("app": "[^"?]+)"/, '$1?deploy=2"');
        await route.fulfill({ response, body });
    });
    await settings.getByRole('link', { name: 'Third section' }).click();

    await expect(page).toHaveURL(/\/lab\/layouts\/settings\/three$/);
    await sameDocument.expectReplaced();
    // the new document, as it parses, carries the new importmap
    await expect.poll(() => page.evaluate(() => document.querySelector('script[type="importmap"]')?.textContent ?? '')).toContain('?deploy=2');
    await expect(settings.getByRole('link', { name: 'Third section' })).toHaveAttribute('aria-current', 'page');
    await turboVisitDone(page);
});

// Application layouts fit a phone in both color schemes.
for (const colorScheme of ['light', 'dark'] as const) {
    test.describe(`${colorScheme} theme at phone width`, () => {
        test.use({ viewport: { width: 390, height: 844 }, colorScheme });

        for (const path of [layoutPages.app, layoutPages.login, layoutPages['settings-profile']]) {
            test(`${path} does not scroll sideways`, async ({ page }) => {
                await open(page, path);
                await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible();
                const widths = await page.evaluate(() => ({ scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth }));
                expect(widths.scroll).toBeLessThanOrEqual(widths.client);
            });
        }
    });
}

// Every layout fixture route also fits the narrowest phone.
test.describe('at 320px', () => {
    test.use({ viewport: { width: 320, height: 640 } });

    for (const path of layoutRoutePaths) {
        test(`${path} does not scroll sideways and shows no Markdown source`, async ({ page, allowHttpError }) => {
            allowHttpError(/\/lab\/layouts\/error$/, 404); // the error page answers 404 on purpose
            await open(page, path);
            const heading = page.getByRole('heading', { level: 1 }).first();
            await expect(heading).toBeVisible();
            const widths = await page.evaluate(() => ({ scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth }));
            expect(widths.scroll).toBeLessThanOrEqual(widths.client);
            const box = await heading.evaluate((element) => ({ right: element.getBoundingClientRect().right, scroll: element.scrollWidth, client: element.clientWidth }));
            expect(box.right, 'the heading ends inside the page').toBeLessThanOrEqual(widths.client);
            expect(box.scroll, 'the heading wraps its text').toBeLessThanOrEqual(box.client);
            const text = await page.evaluate(() => {
                let rest = document.body.innerText;
                for (const code of document.querySelectorAll('pre, :not(pre) > code')) {
                    rest = rest.replace((code as HTMLElement).innerText, '');
                }
                return rest;
            });
            expect(text).not.toMatch(/\]\(https?:/);
            expect(text).not.toMatch(/`[^`\n]+`/);
        });
    }
});

test('every layout fixture page and a recipe preview name an icon, so a browser asks for no /favicon.ico', async ({ page }) => {
    // the markup is what matters, so each page is fetched rather than visited: a visit from page to page cancels the
    // last page's late requests (lazy controllers, their imports), which the page guard counts as failed
    for (const path of [previewUrl('button', 'default'), ...layoutRoutePaths]) {
        const response = await page.request.get(path);
        expect(response.status(), path).toBe(path === layoutPages.error ? 404 : 200); // the error page answers 404 on purpose
        const markup = await response.text();
        const iconCount = await page.evaluate((html) => {
            const doc = new DOMParser().parseFromString(html, 'text/html');
            return doc.head ? doc.head.querySelectorAll('link[rel~="icon"]').length : 0;
        }, markup);
        expect(iconCount, path).toBe(1);
    }
});
