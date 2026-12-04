import { expect } from '@playwright/test';

const destinations = new Map([
    ['Home', '/'], ['About', '/about'], ['Help', '/help'], ['Contact', '/contact'],
]);

async function openPage(page, url) {
    const response = await page.goto(url);
    expect(response.status(), `GET ${url}`).toBe(200);
    await expect(page).toHaveURL(url);
}

export async function paintedTheme(page) {
    // Compare rendered heading ink with its painted background, including CSS colors expressed in OKLCH.
    return page.getByRole('main').getByRole('heading', { level: 1 }).evaluate(heading => {
        const canvas = document.createElement('canvas').getContext('2d', { willReadFrequently: true });
        function sample(color) {
            canvas.clearRect(0, 0, 1, 1);
            canvas.fillStyle = color;
            canvas.fillRect(0, 0, 1, 1);
            const [r, g, b, alpha] = canvas.getImageData(0, 0, 1, 1).data;
            return { brightness: 0.2126 * r + 0.7152 * g + 0.0722 * b, alpha };
        }
        const ink = sample(getComputedStyle(heading).color);
        for (let node = heading; node; node = node.parentElement) {
            const background = sample(getComputedStyle(node).backgroundColor);
            if (background.alpha === 255) return ink.brightness > background.brightness ? 'dark' : 'light';
        }
        return ink.brightness > sample('Canvas').brightness ? 'dark' : 'light';
    });
}

export function themeControl(page) {
    const name = /theme|dark|light|appearance/i;
    return page.getByRole('button', { name }).or(page.getByRole('switch', { name }));
}

export async function visitWebsite(page, url) {
    const home = new URL('/', url).href;
    await openPage(page, home);
    const headings = new Set();
    const bodies = new Set();
    for (const [name, path] of destinations) {
        const nav = page.getByRole('navigation').filter({ has: page.getByRole('link', { name: 'Home', exact: true }) });
        const links = nav.getByRole('link');
        const paths = await links.evaluateAll(anchors => anchors.map(a => new URL(a.href).href));
        expect(new Set(paths)).toEqual(new Set([...destinations.values()].map(path => new URL(path, home).href)));
        const link = nav.getByRole('link', { name, exact: true });
        await expect(link).toBeVisible();
        await link.click();
        const target = new URL(path, home).href;
        await expect(page).toHaveURL(target);
        const main = page.getByRole('main');
        const heading = main.getByRole('heading', { level: 1 });
        await expect(heading).toBeVisible();
        const title = (await heading.innerText()).trim();
        const body = (await main.innerText()).replace(title, '').trim();
        expect(title).not.toBe('');
        expect(body, `Page content beyond the heading on ${path}`).not.toBe('');
        headings.add(title);
        bodies.add(body);
        await openPage(page, target);
        await expect(heading).toHaveText(title);
        expect((await page.reload()).status()).toBe(200);
        await expect(heading).toHaveText(title);
        await nav.getByRole('link', { name: 'Home', exact: true }).click();
        await expect(page).toHaveURL(home);
    }
    expect(headings.size, 'Each destination has its own heading').toBe(4);
    expect(bodies.size, 'Each destination has its own body content').toBe(4);
}
