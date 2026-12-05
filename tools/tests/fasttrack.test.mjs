import assert from 'node:assert/strict';
import { execFile, spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { chmod, mkdtemp, mkdir, readFile, readdir, realpath, rm, stat, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';

const run = promisify(execFile);
const installer = process.env.UXOR_TEST_FASTTRACK_INSTALLER
    ?? new URL('../../fasttrack/install.sh', import.meta.url);

async function consumer(t, fixture) {
    const parent = await realpath(await mkdtemp(join(tmpdir(), 'uxor-fasttrack-')));
    t.after(() => rm(parent, { recursive: true, force: true }));
    const server = createServer(async (request, response) => {
        try {
            if (fixture && request.url === '/upstream.tar.gz') return response.end(fixture.archive);
            if (request.url !== '/install.sh') throw new Error('Unknown path');
            let source = await readFile(installer, 'utf8');
            if (fixture) {
                // Use the real fetch, checksum, extraction and launcher entrypoint with local inputs.
                const origin = `http://127.0.0.1:${server.address().port}`;
                source = source.replace('@FASTTRACK_COMMIT@', 'a'.repeat(40))
                    .replace(/^upstream_sha256=[a-f0-9]{64}$/m, 'upstream_sha256=' + fixture.digest)
                    .replace('https://codeload.github.com/dunglas/symfony-docker/tar.gz/$upstream', origin + '/upstream.tar.gz');
            }
            response.end(source);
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
        const script = (fixture ? 'umask 000; ' : '') + 'url=$1; shift; curl -fsSL "$url" | bash -s -- "$@"';
        const env = fixture ? { ...fixture.env, PROBE_PROJECT: join(parent, args[0]) } : process.env;
        try {
            const { stdout, stderr } = await run('bash', ['-o', 'pipefail', '-c', script, 'fasttrack', url, ...args],
                { cwd: parent, env, timeout: 30_000 });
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

test('The launcher checks directory permissions before using the project with Compose', async t => {
    const scratch = await mkdtemp(join(tmpdir(), 'uxor-path-fixture-'));
    t.after(() => rm(scratch, { recursive: true, force: true }));
    const upstream = join(scratch, 'upstream');
    await mkdir(upstream);
    await writeFile(join(upstream, 'compose.yaml'), '# Local fixture\nservices:\n  php: {}\n');
    await writeFile(join(upstream, 'compose.override.yaml'), 'services: {}\n');
    const { stdout: archive } = await run('tar', ['-czf', '-', '-C', scratch, 'upstream'], { encoding: 'buffer' });
    const receipt = join(scratch, 'project-compose');
    await writeFile(join(scratch, 'docker'), `#!/bin/sh
case "$1 $2" in
    'compose version'|'info --format') exit 0 ;;
esac
if [ "$1" = compose ] && [ ! -e "$PROBE_RECEIPT" ]; then
    "$PROBE_NODE" - "$PROBE_PROJECT" > "$PROBE_RECEIPT" <<'NODE'
const { statSync } = require('node:fs');
const { join } = require('node:path');
const project = process.argv[2];
const directory = statSync(project);
console.log((directory.mode & 0o7777).toString(8), directory.uid, directory.gid);
for (const file of ['compose.yaml', 'compose.override.yaml']) {
    console.log((statSync(join(project, file)).mode & 0o7777).toString(8));
}
NODE
fi
exit 67
`, { mode: 0o700 });
    const { parent, launch } = await consumer(t, {
        archive,
        digest: createHash('sha256').update(archive).digest('hex'),
        env: { PATH: scratch + ':/usr/bin:/bin', TMPDIR: scratch, HOME: scratch, LC_ALL: 'C',
            PROBE_NODE: process.execPath, PROBE_RECEIPT: receipt },
    });
    // Make the fixture paths traversable so the shared write bits are meaningful.
    await chmod(parent, 0o711);
    for (const example of [
        { title: 'An existing private destination reaches Compose', parentMode: 0o700, existing: 0o700, safe: true },
        { title: 'A traversable destination reaches Compose with protected base and override files', parentMode: 0o711, existing: 0o755, safe: true },
        { title: 'A sticky temporary parent admits a fresh private project with a permissive umask', parentMode: 0o1777, safe: true },
        { title: 'An empty shared destination is rejected', parentMode: 0o711, existing: 0o777 },
        { title: 'A shared non-sticky parent is rejected', parentMode: 0o777 },
        { title: 'A group-writable ancestor is rejected above a private intermediate directory', parentMode: 0o770, intermediate: true },
    ]) {
        await t.test(example.title, async () => {
            await rm(receipt, { force: true });
            const base = await mkdtemp(join(parent, 'workspace-'));
            await chmod(base, example.parentMode);
            const projectParent = example.intermediate ? join(base, 'private') : base;
            if (example.intermediate) await mkdir(projectParent, { mode: 0o700 });
            const project = join(projectParent, 'my-project');
            let original;
            if (example.existing) {
                await mkdir(project);
                await chmod(project, example.existing);
                original = await stat(project);
            }
            const { code, output } = await launch(project.slice(parent.length + 1));
            if (example.safe) {
                assert.ok(existsSync(receipt), 'The permitted destination must reach the first project Compose operation');
                const [projectMetadata, ...fileModes] = (await readFile(receipt, 'utf8')).trim().split('\n');
                const [mode, uid, gid] = projectMetadata.split(' ');
                assert.equal(Number.parseInt(mode, 8), example.existing ?? 0o700);
                assert.equal(Number(uid), original?.uid ?? process.geteuid());
                if (original) assert.equal(Number(gid), original.gid);
                if (example.existing === 0o755) {
                    assert.equal(fileModes.length, 2);
                    for (const value of fileModes) {
                        assert.match(value, /^[0-7]{3,4}$/);
                        assert.equal(Number.parseInt(value, 8) & 0o022, 0, 'Neither Compose file may grant shared write access');
                    }
                }
                return;
            }
            assert.equal(existsSync(receipt), false,
                'A project Compose call reached a destination writable by another user');
            assert.notEqual(code, 0, 'A shared path must be rejected');
            assert.match(output, /writ(?:able|e)|permission|private directory|shared directory/i, 'Explain the unsafe permissions');
            assert.ok(output.includes(base) || output.includes('my-project'), 'Identify the affected path');
            if (example.existing) {
                assert.deepEqual(await readdir(project), []);
                assert.equal((await stat(project)).mode & 0o7777, example.existing);
            } else {
                assert.deepEqual(await readdir(projectParent), []);
            }
        });
    }
});

test('A failed installation preserves its exit code and reports a failed cleanup step separately', async t => {
    const dir = await mkdtemp(join(tmpdir(), 'uxor-fasttrack-cleanup-'));
    t.after(() => rm(dir, { recursive: true, force: true }));
    const installerPath = typeof installer === 'string' ? installer : fileURLToPath(installer);
    const script = `
        source <(sed '/^main "\\$@"/,$d' "$1")
        work=$(mktemp -d "$2/work.XXXXXX")
        project=$2/app
        reserved=1 started=1 signal='' template=website suffix=fixture
        distribution_url=https://example.invalid
        HTTP_PORT=8080 HTTPS_PORT=8443 HTTP3_PORT=8443
        operation='installing the website template'
        compose() {
            if [[ $1 == stop ]]; then echo stop > "$project-stop-receipt"; return 73; fi
            return 0
        }
        trap finish EXIT
        exit 41
    `;
    const result = spawnSync('bash', ['-c', script, 'fixture', installerPath, dir], { encoding: 'utf8' });
    assert.ifError(result.error);
    assert.equal(readFileSync(join(dir, 'app-stop-receipt'), 'utf8').trim(), 'stop');
    assert.equal(result.status, 41, 'The launcher must return the original failure despite a cleanup error');
    const report = result.stdout + result.stderr;
    assert.match(report, /installing the website template[^\n]*\b41\b/i);
    assert.match(report, /stop[^\n]*\b73\b/i);
    assert.match(report, /Skipped ownership restoration/i);
});

test('Compose configuration names the /app/var volume and appends dev exclusions to .dockerignore', async t => {
    const dir = await mkdtemp(join(tmpdir(), 'uxor-fasttrack-compose-'));
    t.after(() => rm(dir, { recursive: true, force: true }));
    const project = join(dir, 'app');
    const work = join(dir, 'work');
    await mkdir(project);
    await mkdir(work);
    await writeFile(join(project, 'compose.yaml'), '---\nservices:\n  php:\n    ports:\n      - published: ${HTTP_PORT:-80}\n');
    await writeFile(join(project, 'compose.override.yaml'), `services:
  php:
    image: \${IMAGES_PREFIX:-}app-php-dev
    volumes:
      - ./:/app
      - /app/var
    environment:
      XDEBUG_MODE: "\${XDEBUG_MODE:-develop}"
`);
    await writeFile(join(project, '.dockerignore'), 'var/\nvendor/\n');
    const installerPath = typeof installer === 'string' ? installer : fileURLToPath(installer);
    const script = `
        source <(sed '/^main "\\$@"/,$d' "$1")
        project=$2 work=$3 compose_name=fasttrack-test
        HTTP_PORT=8080 HTTPS_PORT=8443 HTTP3_PORT=8443
        configure_compose
    `;
    const result = spawnSync('bash', ['-c', script, 'fixture', installerPath, project, work], { encoding: 'utf8' });
    assert.ifError(result.error);
    assert.equal(result.status, 0, result.stderr);
    const override = await readFile(join(project, 'compose.override.yaml'), 'utf8');
    assert.match(override, /^      - app_var:\/app\/var$/m);
    assert.doesNotMatch(override, /^      - \/app\/var$/m);
    assert.match(override, /^volumes:\n  app_var:$/m);
    const dockerignore = await readFile(join(project, '.dockerignore'), 'utf8');
    for (const pattern of [
        'mate/',
        '.uxor/',
        '.agents/',
        '.mcp.json',
        '.codex/',
        '.claude/',
        '.serena/',
        'auth.json',
        'config/secrets/*/*.decrypt.private.php',
    ]) {
        assert.ok(dockerignore.includes(pattern), `Expected .dockerignore to exclude ${pattern}`);
    }
});
