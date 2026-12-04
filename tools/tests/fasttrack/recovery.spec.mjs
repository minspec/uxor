import { expect, test } from './project.mjs';

test('The reported recovery after interrupted startup produces a running website', async ({ app, page }) => {
    expect((await page.goto(app.url)).status()).toBe(200);
    await expect(page.getByRole('main').getByRole('heading', { level: 1 })).toBeVisible();
    await page.getByRole('navigation').getByRole('link', { name: 'Services', exact: true }).click();
    await expect(page).toHaveURL(new URL('/services', app.url).href);
});
