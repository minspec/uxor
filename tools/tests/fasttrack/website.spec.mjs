import { test } from './project.mjs';
import { visitWebsite } from './website.mjs';
import { editWebsite } from './edit.mjs';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { expect } from '@playwright/test';
import { execFileSync } from 'node:child_process';

test('The generated website declares the runtime dependencies that render its pages and styles', async ({ app }) => {
    const manifest = JSON.parse(await readFile(join(app.directory, 'composer.json'), 'utf8'));
    for (const dependency of ['symfony/twig-bundle', 'symfony/asset-mapper', 'symfonycasts/tailwind-bundle']) {
        expect(manifest.require?.[dependency], `The generated application requires ${dependency}`).toBeTruthy();
    }
});

test('The generated website includes the selected UXor notices alongside the host license', async ({ app }) => {
    for (const name of ['LICENSE', 'NOTICE']) {
        const selected = execFileSync('git', ['show', `${app.revision}:${name}`], { encoding: 'utf8' });
        expect(await readFile(join(app.directory, 'licenses/uxor', name), 'utf8')).toBe(selected);
        const atRoot = await readFile(join(app.directory, name), 'utf8').catch(error => {
            if (error.code !== 'ENOENT' || name === 'LICENSE') throw error;
        });
        expect(atRoot, `The website leaves the app-root ${name} to the host`).not.toBe(selected);
    }
});

test('Visitors can follow, directly open, reload and return home from every website page', async ({ page, app }) => {
    await visitWebsite(page, app.url);
});

test('Host edits to two pages and a theme role stay visible after a stop and start', async ({ page, app }) => {
    const info = test.info();
    await editWebsite(page, app, async name => {
        const label = `${name}-edited-${app.revision}`;
        const path = info.outputPath(label + '.png');
        await page.screenshot({ path });
        await info.attach(label, { path, contentType: 'image/png' });
    });
});
