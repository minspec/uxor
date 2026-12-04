import { test } from './project.mjs';
import { visitWebsite } from './website.mjs';
import { editWebsite } from './edit.mjs';

test('Visitors can follow, directly open, reload and return home from every website page', async ({ page, app }) => {
    await visitWebsite(page, app.url);
});

test('Host edits to two pages and a theme role stay visible after a stop and start', async ({ page, app }) => {
    await editWebsite(page, app);
});
