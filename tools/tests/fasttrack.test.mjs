import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { mkdtemp, mkdir, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { promisify } from 'node:util';

const run = promisify(execFile);
const installer = process.env.UXOR_TEST_FASTTRACK_INSTALLER
    ?? new URL('../../fasttrack/install.sh', import.meta.url);

async function consumer(t) {
    const parent = await mkdtemp(join(tmpdir(), 'uxor-fasttrack-'));
    t.after(() => rm(parent, { recursive: true, force: true }));
    const server = createServer(async (request, response) => {
        try {
            if (request.url !== '/install.sh') throw new Error('Unknown path');
            response.end(await readFile(installer));
        } catch {
            response.writeHead(404).end();
        }
    });
    await new Promise((resolve, reject) => {
        server.once('error', reject);
        server.listen(0, '127.0.0.1', resolve);
    });
    t.after(() => new Promise((resolve) => server.close(resolve)));
    const url = `http://127.0.0.1:${server.address().port}/install.sh`;

    async function launch(...args) {
        const script = 'url=$1; shift; curl -fsSL "$url" | bash -s -- "$@"';
        try {
            const { stdout, stderr } = await run('bash', ['-o', 'pipefail', '-c', script, 'fasttrack', url, ...args],
                { cwd: parent, timeout: 30_000 });
            return { code: 0, output: stdout + stderr };
        } catch (error) {
            assert.equal(error.killed, false, 'Launcher exceeded the timeout');
            assert.equal(typeof error.code, 'number', error.message);
            return { code: error.code, output: error.stdout + error.stderr };
        }
    }
    return { parent, launch };
}

test('The launcher explains an unknown template and leaves the destination absent', async (t) => {
    const { parent, launch } = await consumer(t);
    const { code, output } = await launch('my-project', '--template', 'absent-template');
    assert.notEqual(code, 0, output);
    assert.match(output, /absent-template/, 'Expected the rejected template name. Received: ' + output);
    assert.match(output, /\bwebsite\b|\b(?:omit|without|leave out)\b.*--template/i,
        'Expected a supported template or advice to omit the option. Received: ' + output);
    assert.deepEqual(await readdir(parent), [], 'An unsupported template left files behind');
});

test('The launcher refuses an occupied destination and preserves its contents', async (t) => {
    const { parent, launch } = await consumer(t);
    const destination = join(parent, 'my-project');
    await mkdir(destination);
    const marker = join(destination, 'app-notes.txt');
    await writeFile(marker, 'Existing project\n');
    const { code, output } = await launch('my-project');
    assert.notEqual(code, 0, output);
    assert.match(output, /my-project/, 'Expected a destination diagnostic. Received: ' + output);
    assert.deepEqual(await readdir(destination), ['app-notes.txt']);
    assert.equal(await readFile(marker, 'utf8'), 'Existing project\n');
});
