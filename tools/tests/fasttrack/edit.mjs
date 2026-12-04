import { expect } from '@playwright/test';
import { randomUUID } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';

async function editHeading(page, app, path, template) {
    const url = new URL(path, app.url).href;
    expect((await page.goto(url)).status()).toBe(200);
    const heading = page.getByRole('main').getByRole('heading', { level: 1 });
    await expect(heading).toBeVisible();
    const original = (await heading.innerText()).trim();
    const filename = join(app.directory, 'templates/site', template);
    const source = await readFile(filename, 'utf8');
    expect(source, `The host template contains the visitor's heading at ${path}`).toContain(original);
    const changed = `Owner edit ${randomUUID()}`;
    await writeFile(filename, source.replaceAll(original, changed));
    expect((await page.reload()).status()).toBe(200);
    await expect(heading).toHaveText(changed);
    return changed;
}

async function visibleBrandPaint(page, rgb) {
    return page.getByRole('main').evaluate((main, rgb) => {
        return [main, ...main.querySelectorAll('*')].some(element => {
            if (!element.checkVisibility({ opacityProperty: true, visibilityProperty: true })) return false;
            const { width, height } = element.getBoundingClientRect();
            if (!width || !height) return false;
            const style = getComputedStyle(element);
            return style.backgroundColor === rgb
                || (style.color === rgb && [...element.childNodes].some(n => n.nodeType === Node.TEXT_NODE && n.textContent.trim()))
                || (style.borderTopColor === rgb && parseFloat(style.borderTopWidth) > 0);
        });
    }, rgb);
}

export async function editWebsite(page, app) {
    expect(app.edit, 'Handoff directs the owner to the home template').toContain('templates/site/home.html.twig');
    const home = await editHeading(page, app, '/', 'home.html.twig');
    const interior = await editHeading(page, app, '/about', 'about.html.twig');
    const css = join(app.directory, 'assets/styles/site.css');
    const source = await readFile(css, 'utf8');
    const role = /(--color-brand\s*:\s*)[^;}]+/g;
    expect(source, 'Host stylesheet defines the brand role').toMatch(role);
    const paint = 'rgb(17, 129, 83)';
    await page.goto(app.url);
    expect(await visibleBrandPaint(page, paint), 'Paint is distinct before the edit').toBe(false);
    await writeFile(css, source.replace(role, `$1${paint}`));
    await app.compose('exec', '-T', 'php', 'php', 'bin/console', 'tailwind:build');
    await page.reload();
    await expect.poll(() => visibleBrandPaint(page, paint), {
        message: 'The edited brand role paints visible page content',
    }).toBe(true);

    await app.compose('stop');
    let connected = true;
    try {
        await page.request.get(app.url, { timeout: 5000 });
    } catch (error) {
        if (!/ECONNREFUSED|ECONNRESET|socket hang up|connection (?:refused|reset)/i.test(error.message)) throw error;
        connected = false;
    }
    expect(connected, 'Stop takes the generated site offline').toBe(false);
    await app.compose('start');
    await expect(async () => {
        expect((await page.goto(app.url, { timeout: 5000 })).status()).toBe(200);
        await expect(page.getByRole('heading', { name: home, exact: true })).toBeVisible();
    }).toPass({ timeout: 90_000 });
    expect(await visibleBrandPaint(page, paint), 'Restart preserves the visible brand edit').toBe(true);
    expect((await page.goto(new URL('/about', app.url).href)).status()).toBe(200);
    await expect(page.getByRole('heading', { name: interior, exact: true })).toBeVisible();
}
