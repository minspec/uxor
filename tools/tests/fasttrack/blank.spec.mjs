import { test } from './project.mjs';
import { addFirstRoute } from './blank.mjs';

test('The default application starts blank and serves a route written by its owner', async ({ page, app }) => {
    await addFirstRoute(page, app);
});
