import { test } from './project.mjs';
import { findKbd } from './mate.mjs';
import { expect } from '@playwright/test';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';

test('Mate finds the Kbd recipe in the generated application', async ({ app }) => {
    const manifest = JSON.parse(await readFile(join(app.directory, 'composer.json'), 'utf8'));
    expect(manifest['require-dev']?.['xormania/uxor'], 'The host requires UXor for development').toBeTruthy();
    expect(manifest.require?.['xormania/uxor']).toBeUndefined();
    await findKbd(app.compose);
});
