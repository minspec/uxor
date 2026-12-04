import { expect } from '@playwright/test';
import { randomUUID } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { paintedTheme, themeControl } from './website.mjs';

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
    await expect.poll(async () => {
        const response = await page.reload();
        return response.status() === 200 && await heading.count() === 1
            ? (await heading.innerText()).trim() : `HTTP ${response.status()}, no unique heading`;
    }, { message: `Reloading ${path} shows the owner's exact edit`, timeout: 30_000 }).toBe(changed);
    return changed;
}

export function editContactLabel(source, label) {
    expect(source, 'The shared menu template contains the Contact navigation label').toMatch(/\bContact\b/);
    return source.replace(/\bContact\b/g, label);
}

export async function editWebsite(page, app, capture = async () => {}) {
    expect(app.edit, 'Handoff directs the owner to the home template').toContain('templates/site/home.html.twig');
    const home = await editHeading(page, app, '/', 'home.html.twig');
    const interior = await editHeading(page, app, '/about', 'about.html.twig');
    const menu = join(app.directory, 'templates/site/_menu.html.twig');
    const source = await readFile(menu, 'utf8');
    const contact = `Owner contact ${randomUUID()}`;
    await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'reduce' });
    await page.goto(app.url);
    await expect.poll(() => paintedTheme(page)).toBe('light');
    await themeControl(page).click();
    await expect.poll(() => paintedTheme(page)).toBe('dark');
    const edited = [['Home', '/', home], ['About', '/about', interior]];
    async function checkEditedPages(phase) {
        for (const [name, path, title] of edited) {
            await expect(async () => {
                expect((await page.goto(new URL(path, app.url).href, { timeout: 5000 })).status()).toBe(200);
                await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible({ timeout: 1000 });
                const link = page.getByRole('navigation').getByRole('link', { name: contact, exact: true });
                await expect(link).toBeVisible({ timeout: 1000 });
                expect(await link.evaluate(anchor => new URL(anchor.href).pathname)).toBe('/contact');
                expect(await paintedTheme(page)).toBe('dark');
            }).toPass({ timeout: phase === 'after-restart' ? 90_000 : 30_000 });
            if (phase === 'after-restart') await capture(name.toLowerCase());
        }
    }
    try {
        await writeFile(menu, editContactLabel(source, contact));
        await checkEditedPages('after-edit');
        await app.compose('stop');
        expect((await app.compose('ps', '-q', '--status', 'running')).trim(), 'Stop halts the project services').toBe('');
        await expect(page.request.get(app.url, { timeout: 5000 })).rejects.toThrow();
        await app.compose('start');
        await checkEditedPages('after-restart');
    } finally {
        await writeFile(menu, source);
    }
}
