import type { Page } from '@playwright/test';
import { test, expect, expectA11y, recordCspViolations } from './fixtures';
import { previewUrl } from './inventory';

/*
 * The MarkdownEditor component: a native textarea, a toolbar writing Markdown, Write and Preview tabs (the preview is
 * rendered by the server, raw HTML, images and unsafe links never reach it), the counter, read-only.
 */
const open = (page: Page, id: string) => page.goto(previewUrl('markdown-editor', id));
const tab = (page: Page, name: string) => page.getByRole('tab', { name });
const preview = (page: Page) => page.getByRole('tabpanel', { name: 'Preview' });

test('the preview tab renders the Markdown on the server, and Write comes back to the textarea', async ({ page }) => {
    await open(page, 'default');
    const source = page.getByRole('textbox', { name: 'Release notes' });
    await expect(source).toHaveValue(/^## Spring release/);
    await expect(tab(page, 'Write')).toHaveAttribute('aria-selected', 'true');
    await expect(preview(page)).toBeHidden();

    await tab(page, 'Preview').click();
    await expect(tab(page, 'Preview')).toHaveAttribute('aria-selected', 'true');
    await expect(preview(page).getByRole('heading', { level: 2, name: 'Spring release' })).toBeVisible();
    await expect(preview(page).locator('strong')).toHaveText('spring collection');
    const sizes = preview(page).getByRole('link', { name: 'size guide' });
    await expect(sizes).toHaveAttribute('rel', 'noopener noreferrer nofollow');
    await expect(source).toBeHidden();
    // the toolbar is for writing only
    await expect(page.getByRole('toolbar')).toHaveCount(0);

    await sizes.click();
    await expect(page.locator(':target')).toBeVisible();
    await expect(page.locator(':target')).toContainText(/size/i);

    await tab(page, 'Write').click();
    await expect(source).toBeVisible();
    await expect(page.getByRole('toolbar', { name: 'Formatting' })).toBeVisible();
});

test('a slow first Preview reveals a local status beside the tabs without dimming or stealing focus from the draft', async ({ page }) => {
    await open(page, 'default');
    const source = page.getByRole('textbox', { name: 'Release notes' });
    const pending = page.locator('[data-uxor-pending-status]');
    await expect(pending).toBeHidden();

    // Typing sends no request and shows no loader.
    let requestCount = 0;
    let release: (() => void) | null = null;
    let holdNext = false;
    await page.route('**/_components/**', async (route) => {
        requestCount++;
        if (holdNext) {
            holdNext = false;
            await new Promise<void>((resolve) => {
                release = resolve;
            });
        }
        await route.continue();
    });

    await source.focus();
    await source.evaluate((el: HTMLTextAreaElement) => el.setSelectionRange(el.value.length, el.value.length));
    await page.keyboard.type('\n\nExtra draft line.');
    await page.waitForTimeout(250);
    expect(requestCount).toBe(0);
    await expect(pending).toBeHidden();

    // Hold the first Write -> Preview request across the 200 ms delay while moving focus back to the draft.
    holdNext = true;
    await tab(page, 'Preview').click();
    await source.focus();
    await expect(pending).toHaveAttribute('data-uxor-pending', '');
    await expect(pending).toHaveCSS('transition-delay', '0.2s, 0.2s');
    await expect(source).toBeVisible();
    await expect.poll(() => source.evaluate((el) => getComputedStyle(el).opacity)).toBe('1');

    await expect(pending).toBeVisible();
    await expect(pending).toHaveText('Preparing preview…');
    await expect(source).toBeVisible();
    await expect(source).toBeFocused();

    // The wait message is also announced politely outside any aria-busy subtree.
    const announcer = page.locator('[data-uxor-pending-announcer]');
    await expect(announcer).toHaveAttribute('role', 'status');
    await expect(announcer).toHaveAttribute('aria-live', 'polite');
    await expect(announcer).toHaveText('Preparing preview…');
    expect(await announcer.evaluate((el) => el.closest('[aria-busy="true"]') === null)).toBe(true);

    release?.();
    await expect(preview(page).getByRole('heading', { level: 2, name: 'Spring release' })).toBeVisible();
    await expect(preview(page)).toContainText('Extra draft line.');
    await expect(pending).toBeHidden();
    await expect(announcer).toHaveText('');

    // Under reduced motion, the delayed status still reveals and announces politely once the delay passes.
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await tab(page, 'Write').click();
    await expect(source).toBeVisible();
    holdNext = true;
    await tab(page, 'Preview').click();
    await expect(pending).toBeVisible();
    await expect(announcer).toHaveText('Preparing preview…');
    release?.();
    await expect(pending).toBeHidden();
    await expect(announcer).toHaveText('');
});

test('aborted and HTTP 500 Preview requests clear the pending label and preserve the draft', async ({ page, context, allowHttpError }) => {
    // 1. HTTP 500 on the guarded page.
    allowHttpError(/\/_components\//, 500);
    await open(page, 'default');
    const source = page.getByRole('textbox', { name: 'Release notes' });
    const pending = page.locator('[data-uxor-pending-status]');
    await source.fill('## Unsaved draft\n\nKeep this safe.');

    let finish500!: () => void;
    const gate500 = new Promise<void>((resolve) => {
        finish500 = resolve;
    });
    await page.route('**/_components/**', async (route) => {
        await gate500;
        await route.fulfill({ status: 500, contentType: 'text/plain', body: 'Server error' });
    });

    await tab(page, 'Preview').click();
    await expect(pending).toBeVisible();
    await expect(page.locator('[data-uxor-pending-announcer]')).toHaveText('Preparing preview…');

    finish500();
    await expect(pending).toBeHidden();
    await expect(page.locator('[data-uxor-pending-announcer]')).toHaveText('');
    await expect(source).toBeVisible();
    await expect(source).toHaveValue('## Unsaved draft\n\nKeep this safe.');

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

        await open(abortPage, 'default');
        const abortSource = abortPage.getByRole('textbox', { name: 'Release notes' });
        const abortPending = abortPage.locator('[data-uxor-pending-status]');
        await abortSource.fill('## Unsaved draft\n\nKeep this safe.');

        let finishAbort!: () => void;
        const gateAbort = new Promise<void>((resolve) => {
            finishAbort = resolve;
        });
        await abortPage.route('**/_components/**', async (route) => {
            await gateAbort;
            await route.abort('failed');
        });

        await tab(abortPage, 'Preview').click();
        await expect(abortPending).toBeVisible();
        await expect(abortPage.locator('[data-uxor-pending-announcer]')).toHaveText('Preparing preview…');

        finishAbort();
        await expect(abortPending).toBeHidden();
        await expect(abortPage.locator('[data-uxor-pending-announcer]')).toHaveText('');
        await expect(abortSource).toBeVisible();
        await expect(abortSource).toHaveValue('## Unsaved draft\n\nKeep this safe.');
        expect(csp).toEqual([]);
        expect(unexpected).toEqual([]);
    } finally {
        await abortPage.close();
    }
});

test('the preview shows what was just typed, without raw HTML, images or unsafe links', async ({ page }) => {
    await open(page, 'placeholder-and-help');
    const source = page.getByRole('textbox', { name: 'Your message' });
    await source.fill(
        'Hello **world** ~~old~~\n\n<script>window.__xss=1</script><img src=x onerror="window.__xss=1">\n\n' +
            '![pic](https://example.com/a.png) [bad](javascript:alert(1)) [ok](/pricing) <b>raw</b>\n\n```\ncode <i>x</i>\n```',
    );
    await tab(page, 'Preview').click();
    const panel = preview(page);
    await expect(panel.locator('strong')).toHaveText('world');
    await expect(panel.locator('del')).toHaveText('old');
    await expect(panel.locator('pre code')).toHaveText('code <i>x</i>');
    await expect(panel.getByRole('link', { name: 'ok' })).toHaveAttribute('href', '/pricing');
    const html = await panel.innerHTML();
    expect(html).not.toMatch(/<script|<img|onerror|javascript:|<b>/i);
    expect(await page.evaluate(() => (window as any).__xss)).toBeUndefined();
});

test('the toolbar writes Markdown around the selection or before the lines, with one tab stop', async ({ page }) => {
    await open(page, 'placeholder-and-help');
    const source = page.getByRole('textbox', { name: 'Your message' });
    const toolbar = page.getByRole('toolbar', { name: 'Formatting' });
    await source.fill('Hello world');
    await source.press('End');
    await source.press('Shift+ArrowLeft');
    await source.press('Shift+ArrowLeft');
    await source.press('Shift+ArrowLeft');
    await source.press('Shift+ArrowLeft');
    await source.press('Shift+ArrowLeft');
    await toolbar.getByRole('button', { name: 'Bold' }).click();
    await expect(source).toHaveValue('Hello **world**');
    await expect(source).toBeFocused();
    // the selection is still the word: typing replaces it
    await page.keyboard.type('there');
    await expect(source).toHaveValue('Hello **there**');

    await toolbar.getByRole('button', { name: 'Heading' }).click();
    await expect(source).toHaveValue('## Hello **there**');
    await toolbar.getByRole('button', { name: 'Heading' }).click();
    await expect(source).toHaveValue('Hello **there**');

    await source.fill('one\ntwo');
    await source.press('ControlOrMeta+a');
    await toolbar.getByRole('button', { name: 'Numbered list' }).click();
    await expect(source).toHaveValue('1. one\n2. two');
    await toolbar.getByRole('button', { name: 'Bulleted list' }).click();
    await expect(source).toHaveValue('- one\n- two');

    await source.fill('See pricing');
    await source.press('End');
    for (let i = 0; i < 7; i++) {
        await source.press('Shift+ArrowLeft');
    }
    await toolbar.getByRole('button', { name: 'Link' }).click();
    await page.keyboard.type('/pricing');
    await expect(source).toHaveValue('See [pricing](/pricing)');

    // one tab stop, arrow keys between the buttons
    await source.focus();
    await page.keyboard.press('Shift+Tab');
    await expect(toolbar.getByRole('button', { name: 'Heading' })).toBeFocused();
    await page.keyboard.press('ArrowLeft');
    await expect(toolbar.getByRole('button', { name: 'Numbered list' })).toBeFocused();
    expect(await toolbar.locator('button[tabindex="0"]').count()).toBe(1);
});

test('the tabs switch with the arrow keys', async ({ page }) => {
    await open(page, 'default');
    await tab(page, 'Write').focus();
    await page.keyboard.press('ArrowRight');
    await expect(tab(page, 'Preview')).toBeFocused();
    await expect(tab(page, 'Preview')).toHaveAttribute('aria-selected', 'true');
    await expect(preview(page).getByRole('heading', { name: 'Spring release' })).toBeVisible();
    await page.keyboard.press('ArrowLeft');
    await expect(tab(page, 'Write')).toHaveAttribute('aria-selected', 'true');
    await expect(page.getByRole('textbox', { name: 'Release notes' })).toBeVisible();
});

test('the counter turns red past maxChars', async ({ page }) => {
    await open(page, 'placeholder-and-help');
    const counter = page.locator('[data-uxor-markdown-editor-target="counter"]');
    await expect(counter).toHaveText('0 / 500 characters');
    await page.getByRole('textbox', { name: 'Your message' }).fill('x'.repeat(501));
    await expect(counter).toHaveText('501 / 500 characters');
    await expect(counter).toHaveAttribute('data-over', '');
});

test('a read-only editor has no toolbar, and its preview works', async ({ page }) => {
    await open(page, 'read-only');
    const source = page.getByRole('textbox', { name: 'Terms' });
    await expect(source).toHaveAttribute('readonly', '');
    await expect(page.getByRole('toolbar')).toHaveCount(0);
    await tab(page, 'Preview').click();
    await preview(page).getByRole('link', { name: 'terms of sale' }).click();
    await expect(page.locator(':target')).toBeVisible();
    await expect(page.locator(':target')).toContainText(/terms of sale/i);
});

test('the markdown editor has no serious accessibility issue, invalid or not, in either tab', async ({ page }) => {
    // four axe scans of the page and two loads: 2-5 s each scan in Firefox, more on a loaded runner, past the 30 s budget
    test.slow(true, 'four axe scans in one test');
    for (const id of ['default', 'invalid']) {
        await open(page, id);
        for (const name of ['Write', 'Preview']) {
            await tab(page, name).click();
            await expect(tab(page, name)).toHaveAttribute('aria-selected', 'true');
            await expectA11y(page, { impact: 'serious' }, `${id} ${name}`);
        }
    }
    await tab(page, 'Write').click();
    await expect(page.getByRole('textbox', { name: 'Summary' })).toHaveAccessibleDescription('This value should not be blank.');
});
