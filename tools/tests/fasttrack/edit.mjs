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
    await expect.poll(async () => {
        const response = await page.reload();
        return response.status() === 200 && await heading.count() === 1
            ? (await heading.innerText()).trim() : `HTTP ${response.status()}, no unique heading`;
    }, { message: `Reloading ${path} shows the owner's exact edit`, timeout: 30_000 }).toBe(changed);
    return changed;
}

function activeLink(page, name) {
    return page.getByRole('navigation').getByRole('link', { name, exact: true }).and(page.locator('[aria-current="page"]'));
}

export async function editWebsite(page, app, capture = async () => {}) {
    expect(app.edit, 'Handoff directs the owner to the home template').toContain('templates/site/home.html.twig');
    const home = await editHeading(page, app, '/', 'home.html.twig');
    const interior = await editHeading(page, app, '/about', 'about.html.twig');
    const css = join(app.directory, 'assets/styles/site.css');
    const source = await readFile(css, 'utf8');
    const role = /(--color-brand\s*:\s*)[^;}]+/g;
    expect(source, 'Host stylesheet defines the brand role').toMatch(role);
    const paint = 'rgb(17, 129, 83)';
    await page.goto(app.url);
    await expect(activeLink(page, 'Home')).toBeVisible();
    await expect(activeLink(page, 'Home')).not.toHaveCSS('background-color', paint);
    await writeFile(css, source.replace(role, `$1${paint}`));
    const edited = [['Home', '/', home], ['About', '/about', interior]];
    async function checkEditedPages(phase) {
        for (const [name, path, title] of edited) {
            await expect(async () => {
                expect((await page.goto(new URL(path, app.url).href, { timeout: 5000 })).status()).toBe(200);
                await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible({ timeout: 1000 });
                const link = activeLink(page, name);
                await expect(link).toBeVisible({ timeout: 1000 });
                await expect(link).toHaveCSS('background-color', paint, { timeout: 1000 });
            }).toPass({ timeout: phase === 'after-restart' ? 90_000 : 30_000 });
            if (phase === 'after-restart') await capture(name.toLowerCase());
        }
    }
    await checkEditedPages('after-edit');

    await app.compose('stop');
    expect((await app.compose('ps', '-q', '--status', 'running')).trim(), 'Stop halts the project services').toBe('');
    // A direct client and a proxied Chromium connection report transport failures differently.
    // Any HTTP response, including a proxy error page, would resolve this request and fail the check.
    await expect(page.request.get(app.url, { timeout: 5000 })).rejects.toThrow();
    await app.compose('start');
    await checkEditedPages('after-restart');
}
