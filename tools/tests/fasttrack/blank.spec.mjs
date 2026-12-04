import { test } from './project.mjs';
import { addFirstRoute } from './blank.mjs';
import { execFileSync } from 'node:child_process';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

test('The default application starts blank and serves a route written by its owner', async ({ page, app }) => {
    await addFirstRoute(page, app);
});

for (const [script, behavior] of [
    ['ownership.sh', 'Generated files use the owner seen by the container while the host mount keeps its owner'],
    ['handoff.sh', 'Reported commands target the generated app under conflicting Compose settings'],
]) {
    test(behavior, async ({ app }) => {
        const image = (await app.compose('images', '-q', 'php')).trim();
        const scratch = await mkdtemp(join(tmpdir(), 'fasttrack-candidate-'));
        try {
            const installer = join(scratch, 'install.sh');
            const response = await fetch(process.env.UXOR_FASTTRACK_TEST_URL);
            if (!response.ok) throw new Error(`Could not download the candidate installer: HTTP ${response.status}`);
            await writeFile(installer, Buffer.from(await response.arrayBuffer()));
            execFileSync('bash', [fileURLToPath(new URL(script, import.meta.url)), image, installer], { timeout: 30_000 });
        } finally {
            await rm(scratch, { recursive: true, force: true });
        }
    });
}
