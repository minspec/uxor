import AxeBuilder from '@axe-core/playwright';
import { test as base, expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const read = (path: string) => JSON.parse(readFileSync(new URL(path, import.meta.url), 'utf8'));
const guides: Record<string, { title: string }> = read('../../resources/guides.json');
const guideSlugs = Object.keys(guides);
const kit = read('../../../manifest.json');
const examples: Record<string, string[]> = JSON.parse(execFileSync(process.env.PHP_BINARY ?? 'php', [
    fileURLToPath(new URL('./catalog.php', import.meta.url)),
], { encoding: 'utf8' }));
const recipes = Object.keys(examples).sort();
const pages = ['', ...guideSlugs.map((slug) => slug + '/'), ...recipes.map((name) => `r/${name}/`)];
const previewPaths = new Set(recipes.flatMap((recipe) => examples[recipe].flatMap((example) =>
    ['light', 'dark'].map((theme) => `/uxor/preview/${recipe}/${example}/${theme}/`))));

const test = base.extend({
    page: async ({ page, baseURL }, use) => {
        const errors: string[] = [];
        page.on('pageerror', (error) => errors.push(error.message));
        page.on('response', (response) => {
            if (response.status() >= 400) errors.push(`${response.status()} ${response.url()}`);
        });
        await page.route('**/*', async (route) => {
            const request = route.request();
            const url = new URL(request.url());
            if (url.origin !== new URL(baseURL!).origin) {
                errors.push(`External request: ${url}`);
                return route.abort();
            }
            // Preview documents belong to the separately built runtime. Only a known example's
            // iframe gets a stand-in. The assembled release checks the actual preview files.
            if (request.isNavigationRequest() && request.frame().parentFrame() && previewPaths.has(url.pathname)) {
                return route.fulfill({ contentType: 'text/html', body: '<!doctype html><title>Preview</title>' });
            }
            return route.continue();
        });
        await use(page);
        expect(errors, 'website browser errors').toEqual([]);
    },
});

for (const path of pages) {
    test(`${path || '/'} is accessible and fits a 320px screen`, async ({ page }) => {
        await page.setViewportSize({ width: 320, height: 640 });
        const response = await page.goto(path || './');
        expect(response?.status()).toBe(200);
        const heading = page.getByRole('heading', { level: 1 });
        await expect(heading).toHaveCount(1);
        await expect(heading).toBeVisible();
        const violations = (await new AxeBuilder({ page }).setLegacyMode().exclude('iframe').analyze()).violations;
        expect(violations.filter((v) => ['serious', 'critical'].includes(v.impact ?? ''))
            .map((v) => [v.id, v.nodes.map((node) => node.target)])).toEqual([]);
        await expect(page.locator('head link[rel~="icon"]')).toHaveCount(1);

        const text = await page.locator('main').evaluate((main) => {
            const copy = main.cloneNode(true) as HTMLElement;
            copy.querySelectorAll('pre, code, script, style').forEach((node) => node.remove());
            return copy.textContent ?? '';
        });
        expect(text).not.toMatch(/\]\(https?:|`[^`\n]+`/);
        if (path.startsWith('r/')) {
            const recipe = path.split('/')[1];
            const frames = await page.locator('iframe').evaluateAll((frames) => frames.map((f) => new URL(f.src).pathname));
            const expected = [...previewPaths].filter((src) => src.startsWith(`/uxor/preview/${recipe}/`));
            expect(frames.sort(), 'each README example has both named previews').toEqual(expected.sort());
            await heading.evaluate((element) => { element.textContent = 'ForgotPasswordForm'.repeat(3); });
        }
        const geometry = await heading.evaluate((element) => ({
            right: element.getBoundingClientRect().right,
            width: element.scrollWidth,
            available: element.clientWidth,
            page: document.documentElement.scrollWidth,
            viewport: document.documentElement.clientWidth,
        }));
        expect(geometry.right).toBeLessThanOrEqual(geometry.viewport);
        expect(geometry.width).toBeLessThanOrEqual(geometry.available);
        expect(geometry.page).toBeLessThanOrEqual(geometry.viewport);
    });
}

test('the index offers Install first, the recipe catalog, and a link to the demo app\'s own site', async ({ page }) => {
    await page.goto('./');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(kit.name);
    const catalog = page.getByTestId('recipe-list');
    expect((await catalog.getByRole('link').allTextContents()).map((s) => s.trim()).sort()).toEqual(recipes);
    const hero = page.getByRole('heading', { level: 1 }).locator('xpath=ancestor::section[1]');
    const primary = hero.getByRole('link').first();
    await expect(primary).toHaveAccessibleName('Get started');
    await expect(primary).toHaveAttribute('href', '/uxor/install/');
    const browse = hero.getByRole('link', { name: 'Browse the recipes' });
    const demo = hero.getByRole('link', { name: 'Open the demo app' });
    await expect(browse).toHaveAttribute('href', /#recipes$/);
    const demoSite = await demo.getAttribute('href');
    await expect(page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Demo app', exact: true })).toHaveAttribute('href', demoSite ?? '');
    expect(demoSite, 'the demo app link is an absolute https address').toMatch(/^https:\/\/[^/]/);
    expect(new URL(demoSite!).pathname, 'the demo app link must not point into the kit\'s own site').not.toMatch(/^\/uxor(\/|$)/);
    const secondary = await browse.getAttribute('class');
    expect(secondary).toBeTruthy();
    expect(await demo.getAttribute('class')).toBe(secondary);
    expect(await primary.getAttribute('class')).not.toBe(secondary);
    await expect(hero).toContainText('Symfony UX Toolkit');
    await page.locator('#install').getByRole('link', { name: 'configured for Symfony UX Toolkit' }).click();
    await expect(page).toHaveURL(/\/uxor\/install\/$/);
    await expect(page.locator('main')).toContainText('php bin/console ux:install');
});

test('a new project can follow the Docker guide to the install commands and return to planning', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto('./');
    const start = page.locator('#quickstart-agent');
    const optOut = 'composer config --json extra.symple.auto-setup false';
    expect((await start.innerText()).split('composer require ', 1)[0]).toContain(optOut);
    const commands = (await start.locator('pre code').innerText()).split('\n').map(line => line.trimStart());
    expect(commands[0]).toBe("composer require 'symfony/twig-bundle:^8.2' 'symfony/ux-twig-component:^3.9' symfony/monolog-bundle");
    await start.getByRole('link', { name: 'Symfony Docker quick start' }).click();
    await expect(page.locator(':target')).toContainText('Symfony Docker quick start');
    const install = page.getByRole('link', { name: 'Option 1 commands' });
    await install.click();
    await expect(page.locator(':target')).toContainText('Quick start');
    const guide = page.locator('main pre code').filter({ hasText: 'require --dev minspec/uxor-companion' });
    await expect(guide).toBeVisible();
    expect((await page.locator('main').innerText()).split('composer require ', 1)[0]).toContain(optOut);
    expect((await guide.innerText()).trimEnd().split('\n').map(line => line.trimStart())).toEqual(commands);
    await page.goBack();
    await expect(page.locator(':target')).toContainText('Symfony Docker quick start');
    await expect(page.locator('main pre code').filter({ hasText: 'uxor plan theme tabs' })).toBeVisible();
});

for (const colorScheme of ['light', 'dark'] as const) {
    test.describe(`a phone with the ${colorScheme} theme`, () => {
        test.use({ colorScheme });
        test('the main navigation and content fit at narrow widths', async ({ page }) => {
            await page.goto('./');
            const nav = page.getByRole('navigation', { name: 'Main' });
            for (const width of [320, 390]) {
                await page.setViewportSize({ width, height: 844 });
                for (const name of ['Install', 'Docs', 'Changelog']) {
                    const link = nav.getByRole('link', { name, exact: true });
                    await expect(link).toBeVisible();
                    const bounds = (await link.boundingBox())!;
                    expect(bounds.x).toBeGreaterThanOrEqual(0);
                    expect(bounds.x + bounds.width).toBeLessThanOrEqual(width);
                }
                const menuToggle = nav.locator('.nav-toggle');
                await expect(menuToggle).toBeVisible();
                await menuToggle.click();
                await expect(menuToggle).toHaveAttribute('aria-expanded', 'true');
                for (const name of ['Guides', 'Recipes', 'Demo app', 'GitHub']) {
                    const link = nav.getByRole('link', { name, exact: true });
                    await expect(link).toBeVisible();
                    const bounds = (await link.boundingBox())!;
                    expect(bounds.x).toBeGreaterThanOrEqual(0);
                    expect(bounds.x + bounds.width).toBeLessThanOrEqual(width);
                }
                await menuToggle.click();
                await expect(menuToggle).toHaveAttribute('aria-expanded', 'false');
            }
            for (const path of ['', 'r/button/', 'r/data-table/']) {
                await page.goto(path || './');
                expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
            }
        });
    });
}

test('the public guide directory connects every registered guide to its portable edition and indexes', async ({ page, request }) => {
    const publicSite = 'https://minspec.github.io/uxor';
    const sitemap = await (await request.get('sitemap.xml')).text();
    const llms = await (await request.get('llms.txt')).text();
    await page.goto('./');
    const directory = page.locator('#guides');
    expect(guideSlugs).toEqual(expect.arrayContaining([
        'install', 'docs', 'changelog', 'application-testing',
        'contributing', 'ci', 'testing', 'agent-assurance',
    ]));
    for (const [slug, { title }] of Object.entries(guides)) {
        await expect(directory.getByRole('link', { name: title, exact: true })).toHaveAttribute('href', `/uxor/${slug}/`);
        const markdown = await request.get(`${slug}.md`);
        expect(markdown.status()).toBe(200);
        const heading = (await markdown.text()).split('\n')[0];
        expect(heading).toMatch(/^# .+/);
        const guide = await request.get(`${slug}/`);
        expect(guide.status()).toBe(200);
        expect(await guide.text()).toContain(`href="/uxor/${slug}.md"`);
        expect(sitemap).toContain(`<loc>${publicSite}/${slug}/</loc>`);
        expect(llms.split(`(${publicSite}/${slug}.md)`)).toHaveLength(2);
    }
});

test.describe('without JavaScript', () => {
    test.use({ javaScriptEnabled: false });

    test('a visitor can skip to the content and navigate the guide directory on a phone', async ({ page }) => {
        await page.setViewportSize({ width: 320, height: 640 });
        await page.goto('./');
        await page.keyboard.press('Tab');
        await expect(page.getByRole('link', { name: 'Skip to content' })).toBeFocused();
        await page.keyboard.press('Enter');
        await expect(page.locator('main')).toBeFocused();
        const nav = page.getByRole('navigation', { name: 'Main' });
        for (const [name, path] of [
            ['Install', '/uxor/install/'], ['Docs', '/uxor/docs/'], ['Changelog', '/uxor/changelog/'], ['Guides', '/uxor/#guides'],
        ]) {
            const link = nav.getByRole('link', { name, exact: true });
            await expect(link).toHaveAttribute('href', path);
            await link.click();
            await expect(page).toHaveURL((url) => url.pathname + url.hash === path);
        }
        const directory = page.locator('#guides');
        await directory.getByRole('link', { name: guides['application-testing'].title, exact: true }).click();
        await expect(page).toHaveURL(/\/application-testing\/$/);
        await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
        await expect(page.getByRole('link', { name: 'This guide as Markdown' })).toHaveAttribute('href', '/uxor/application-testing.md');
    });

    for (const width of [320, 1280]) {
        test(`a reader can use the chapter contents with the keyboard at ${width}px`, async ({ page }) => {
            await page.setViewportSize({ width, height: 800 });
            await page.goto('docs/');
            const toc = page.getByRole('navigation', { name: 'On this page' });
            await expect(toc).toBeVisible();
            if (width === 320) {
                const summary = toc.locator('summary');
                await expect(toc.getByRole('link')).toHaveCount(0);
                await summary.focus();
                await page.keyboard.press('Enter');
            }
            const headings = page.getByTestId('guide').locator('h2[id]');
            const links = toc.getByRole('link');
            await expect(links).toHaveCount(await headings.count());
            const target = headings.nth(1);
            const id = await target.getAttribute('id');
            const link = links.nth(1);
            await expect(link).toHaveText((await target.textContent())!);
            await expect(link).toHaveAttribute('href', '#' + id);
            await link.focus();
            await page.keyboard.press('Enter');
            await expect(page).toHaveURL((url) => url.hash === '#' + id);
            await expect(target).toBeInViewport();
        });
    }
});

test('the reader can change theme with the keyboard and retain it on another page', async ({ page }) => {
    await page.emulateMedia({ colorScheme: 'light' });
    await page.goto('./');
    const toggle = page.getByRole('button', { name: /theme|dark mode/i });
    await expect(toggle).toHaveAttribute('aria-pressed', 'false');
    await toggle.focus();
    await page.keyboard.press('Enter');
    await expect(toggle).toHaveAttribute('aria-pressed', 'true');
    await page.goto('install/');
    await expect(toggle).toHaveAttribute('aria-pressed', 'true');
    await toggle.focus();
    await page.keyboard.press('Space');
    await expect(toggle).toHaveAttribute('aria-pressed', 'false');
});

test('keyboard navigation switches from a recipe preview to the documented source', async ({ page }) => {
    await page.goto('r/button/');
    const tabs = page.getByRole('tablist', { name: 'Preview or Code' }).first();
    const preview = tabs.getByRole('tab', { name: 'Preview' });
    const code = tabs.getByRole('tab', { name: 'Code' });
    await expect(preview).toHaveAttribute('aria-selected', 'true');
    await preview.focus();
    await page.keyboard.press('ArrowRight');
    await expect(code).toBeFocused();
    await expect(code).toHaveAttribute('aria-selected', 'true');
    await expect(page.getByRole('tabpanel', { name: 'Code' }).first().locator('code').first()).toBeVisible();
    await page.keyboard.press('Home');
    await expect(preview).toBeFocused();
    await expect(preview).toHaveAttribute('aria-selected', 'true');
});

test('an unknown recipe URL returns 404', async ({ request }) => {
    expect((await request.get('r/does-not-exist/')).status()).toBe(404);
});

test('recipe README links open a published recipe and leave unknown recipes in the catalog', async ({ page }) => {
    await page.goto('./?recipe=button#recipes');
    await expect(page).toHaveURL(/\/uxor\/r\/button\/$/);
    await page.goto('./?recipe=not-yet-published#recipes');
    await expect(page.getByRole('heading', { name: /^Recipes/ })).toBeVisible();
    await expect(page.locator('#recipes a.recipe-link').first()).toBeVisible();
    await expect(page).toHaveURL(/\?recipe=not-yet-published#recipes$/);
});

test.describe('recipe README links without JavaScript', () => {
    test.use({ javaScriptEnabled: false });
    test('the published catalog offers normal links', async ({ page }) => {
        await page.goto('./?recipe=button#recipes');
        await page.locator('#recipes').getByRole('link', { name: 'button', exact: true }).click();
        await expect(page).toHaveURL(/\/uxor\/r\/button\/$/);
    });
});

test('the site publishes SEO and AEO discovery files with streamlined assets', async ({ page, request }) => {
    await page.goto('./');
    await expect(page.locator('head link[rel="stylesheet"]')).toHaveCount(1);
    await expect(page.locator('head script[type="module"][src]')).toHaveCount(1);
    await expect(page.locator('head link[rel="preload"][as="image"][type="image/webp"]')).toHaveCount(1);
    await expect(page.locator('img[alt=""]')).toHaveCount(0);

    // Progressive recipe catalog search and code copy buttons work cleanly for human visitors
    await page.fill('#recipe-filter-input', 'forgot-password');
    await expect(page.locator('#recipes .card:not([hidden])')).toHaveCount(1);
    await expect(page.locator('#recipes .card:not([hidden]) .recipe-link')).toHaveText('forgot-password');
    await page.fill('#recipe-filter-input', '');
    await expect(page.locator('#recipes .card:not([hidden])')).toHaveCount(recipes.length);
    await expect(page.locator('#install .copy-btn')).toHaveText('Copy');

    const jsonLd = await page.locator('head script[type="application/ld+json"]').textContent();
    const parsed = JSON.parse(jsonLd ?? '{}');
    expect(parsed['@context']).toBe('https://schema.org');
    expect(parsed['@graph'].map((item: { '@type': string }) => item['@type'])).toEqual(['WebSite', 'SoftwareSourceCode', 'ItemList']);

    const robots = await request.get('robots.txt');
    expect(robots.status()).toBe(200);
    expect(await robots.text()).toContain('Sitemap: https://minspec.github.io/uxor/sitemap.xml');

    const full = await request.get('llms-full.txt');
    expect(full.status()).toBe(200);
    const fullText = await full.text();
    expect(fullText).toContain('# UXor — Full Documentation');
    expect(fullText).toContain('Recipe: button |');
    expect(fullText).not.toContain('<!-- Guide: Contributing to UXor');
    expect(fullText).not.toContain('<!-- Guide: CI and workflows');

    const catalogResponse = await request.get('recipes.json');
    expect(catalogResponse.status()).toBe(200);
    const catalog = await catalogResponse.json();
    expect(catalog.entryPoints).toEqual({
        home: 'https://minspec.github.io/uxor/',
        install: 'https://minspec.github.io/uxor/install/',
        docs: 'https://minspec.github.io/uxor/docs/',
        changelog: 'https://minspec.github.io/uxor/changelog/',
        llms: 'https://minspec.github.io/uxor/llms.txt',
    });
    expect(catalog.recipes.map((r: { name: string }) => r.name).sort()).toEqual(recipes);
    expect(catalog.companions.map((c: { package: string }) => c.package)).toEqual(['minspec/uxor-companion', 'minspec/symple']);
    await page.goto('./');
    const companions = page.locator('#companions');
    await expect(companions).toBeVisible();
    await expect(companions.getByRole('link', { name: 'UXor Companion', exact: true })).toHaveAttribute('href', 'https://minspec.github.io/uxor-companion/');
    await expect(companions.getByRole('link', { name: 'Symple', exact: true })).toHaveAttribute('href', 'https://minspec.github.io/symple/');
    await expect(companions.getByRole('link', { name: 'Optional companion packages', exact: true })).toHaveAttribute('href', '/uxor/install/#optional-companion-packages');
});

base('mobile navigation remains visible and clickable if the site module fails to load', async ({ page, baseURL }) => {
    const errors: string[] = [];
    page.on('pageerror', (error) => errors.push(error.message));
    await page.route('**/*', async (route) => {
        const url = new URL(route.request().url());
        if (url.origin !== new URL(baseURL!).origin) {
            errors.push(`External request: ${url}`);
            return route.abort();
        }
        if (/\/website-assets\/site\.[0-9a-f]{8}\.js$/.test(url.pathname)) {
            return route.abort('failed');
        }
        return route.continue();
    });
    await page.setViewportSize({ width: 320, height: 640 });
    await page.goto('./');
    const nav = page.getByRole('navigation', { name: 'Main' });
    await expect(nav.locator('.nav-toggle')).toBeHidden();
    for (const name of ['Install', 'Docs', 'Changelog', 'Guides', 'Recipes', 'Demo app', 'GitHub']) {
        const link = nav.getByRole('link', { name, exact: true });
        await expect(link).toBeVisible();
    }
    await nav.getByRole('link', { name: 'Guides', exact: true }).click();
    await expect(page).toHaveURL(/#guides$/);
    expect(errors).toEqual([]);
});

test('fallback prefetch debounces rapid hovers and caps outstanding hints', async ({ page }) => {
    await page.addInitScript(() => {
        if (typeof HTMLScriptElement !== 'undefined') {
            HTMLScriptElement.supports = () => false;
        }
    });
    await page.goto('./');
    const countHints = () => page.locator('head link[rel="prefetch"]').count();

    // Sweeping quickly across dozens of recipe links must not emit prefetch hints.
    await page.evaluate(() => {
        const links = [...document.querySelectorAll('#recipes a.recipe-link')].slice(0, 30);
        for (const link of links) {
            link.dispatchEvent(new PointerEvent('pointerenter', { bubbles: false }));
            link.dispatchEvent(new PointerEvent('pointerleave', { bubbles: false }));
        }
    });
    await page.waitForTimeout(150);
    expect(await countHints()).toBe(0);

    // Dwelling on a single link emits one prefetch hint after the hover delay.
    await page.evaluate(() => {
        const first = document.querySelector('#recipes a.recipe-link');
        first?.dispatchEvent(new PointerEvent('pointerenter', { bubbles: false }));
    });
    await expect.poll(countHints).toBe(1);

    // Keyboard focus across many links remains bounded by the fallback cap (12).
    await page.evaluate(() => {
        const links = [...document.querySelectorAll('#recipes a.recipe-link')].slice(0, 25);
        for (const link of links) {
            link.dispatchEvent(new FocusEvent('focusin', { bubbles: true }));
        }
    });
    expect(await countHints()).toBe(12);
});

test('hovering catalog buttons, recipe cards, block cards, category pills, and sidebar links causes zero box or text movement', async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto('./');

    const assertNoHoverShift = async (boxLocator: ReturnType<typeof page.locator>, hoverTarget: ReturnType<typeof page.locator>, label: string) => {
        await boxLocator.scrollIntoViewIfNeeded();
        await page.mouse.move(0, 0);
        await page.waitForTimeout(180);
        const before = await boxLocator.boundingBox();
        expect(before, `${label} boundingBox before hover`).not.toBeNull();
        await hoverTarget.hover();
        await page.waitForTimeout(180);
        const after = await boxLocator.boundingBox();
        const transform = await boxLocator.evaluate((el) => getComputedStyle(el).transform);
        expect(transform, `${label} must not transform on hover`).toBe('none');
        expect(after!.x, `${label} x must not move on hover`).toBe(before!.x);
        expect(after!.y, `${label} y must not move on hover`).toBe(before!.y);
    };

    const getStartedButton = page.locator('.xor-hero a.action', { hasText: 'Get started' });
    await assertNoHoverShift(getStartedButton, getStartedButton, 'Get started button');

    const browseButton = page.locator('.xor-hero a.action', { hasText: 'Browse the recipes' });
    await assertNoHoverShift(browseButton, browseButton, 'Browse the recipes button');

    const categoryPill = page.locator('.category-links a').first();
    await assertNoHoverShift(categoryPill, categoryPill, 'category pill');

    const recipeCard = page.locator('#recipes .card').first();
    await assertNoHoverShift(recipeCard, recipeCard.locator('a.recipe-link'), 'recipe card');

    const blockCard = page.locator('section[aria-labelledby="category-blocks"] .card').first();
    await assertNoHoverShift(blockCard, blockCard.locator('a.recipe-link'), 'block card');

    await page.goto('./r/button/');
    const navLink = page.locator('.recipe-nav a:not([aria-current])').first();
    await assertNoHoverShift(navLink, navLink, 'sidebar recipe link');
});
