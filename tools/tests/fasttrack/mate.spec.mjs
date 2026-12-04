import { test } from './project.mjs';
import { findKbd } from './mate.mjs';

test('Mate finds the Kbd recipe in the generated application', async ({ app }) => {
    await findKbd(app.compose);
});
