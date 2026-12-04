import { test as base, expect } from '@playwright/test';
import { execFile } from 'node:child_process';
import { once } from 'node:events';
import { existsSync } from 'node:fs';
import { mkdtemp, rm } from 'node:fs/promises';
import { createServer } from 'node:net';
import { tmpdir } from 'node:os';
import { basename, join, resolve } from 'node:path';
import { promisify } from 'node:util';

const run = promisify(execFile);

async function freePort() {
    const server = createServer().listen(0, '127.0.0.1');
    await once(server, 'listening');
    const { port } = server.address();
    await new Promise(resolve => server.close(resolve));
    return String(port);
}

async function cleanProjects(parent, generated, env) {
    for (const cwd of generated) {
        if (!existsSync(join(cwd, 'compose.yaml'))) continue;
        const options = { cwd, env, timeout: 120_000 };
        const image = (await run('docker', ['compose', 'config', '--images', 'php'], options)).stdout.trim();
        await run('docker', ['compose', 'down', '--volumes', '--remove-orphans'], options);
        if (/^fasttrack-[a-z0-9]+-php-dev(?::latest)?$/.test(image)
            && (await run('docker', ['image', 'ls', '-q', image], options)).stdout.trim()) {
            await run('docker', ['image', 'rm', image], options);
        }
    }
    await rm(parent, { recursive: true, force: true });
}

export const test = base.extend({
    app: [async ({}, use, workerInfo) => {
        const installer = process.env.UXOR_FASTTRACK_TEST_URL;
        if (!installer) throw new Error('Set UXOR_FASTTRACK_TEST_URL to the served candidate install.sh URL.');
        const parent = await mkdtemp(join(tmpdir(), 'uxor-fasttrack-live-'));
        const name = `site-${basename(parent).slice(-6).toLowerCase()}`;
        const directory = join(parent, name);
        const env = { ...process.env };
        delete env.COMPOSE_PROJECT_NAME;
        delete env.COMPOSE_FILE;
        delete env.COMPOSE_ENV_FILES;
        for (const key of ['HTTP_PORT', 'HTTPS_PORT', 'HTTP3_PORT']) {
            env[key] ??= await freePort();
        }
        const recovery = workerInfo.project.name === 'fasttrack-recovery';
        const compose = async (...args) => (await run('docker', ['compose', ...args],
            { cwd: directory, env, timeout: 120_000, maxBuffer: 4_000_000 })).stdout;
        const generated = [directory];
        let setupFailed = false;
        try {
            const launch = recovery
                ? await (await import('./recovery.mjs')).interruptAndRecover({ parent, name, installer, env, compose })
                : { installer, args: workerInfo.project.name === 'fasttrack-website' ? [name, '--template', 'website'] : [name] };
            const script = 'url=$1; shift; curl -fsSL "$url" | bash -s -- "$@"';
            if (launch.backup) generated.push(launch.backup);
            const { stdout } = await run('bash', ['-o', 'pipefail', '-c', script, 'fasttrack', launch.installer, ...launch.args],
                { cwd: parent, env, timeout: 900_000, maxBuffer: 16_000_000 });
            function field(label) {
                const match = stdout.match(new RegExp(`^${label}:[ \\t]*(.+)$`, 'm'));
                expect(match, `Launcher reports ${label}`).toBeTruthy();
                return match[1].trim();
            }
            expect(resolve(parent, field('Project'))).toBe(directory);
            const url = new URL(field('URL'));
            expect(url.protocol).toMatch(/^https?:$/);
            const edit = field('Edit');
            expect(field('Stop')).toMatch(/docker compose .*\bstop\b/);
            expect(field('Start')).toMatch(/docker compose .*\bstart\b/);
            const revision = field('Installer revision');
            expect(revision).toMatch(/^[a-f0-9]{40}$/);
            await use({ directory, compose, url: url.href, edit, revision });
        } catch (error) {
            setupFailed = true;
            throw error;
        } finally {
            try {
                await cleanProjects(parent, generated, env);
            } catch (error) {
                if (!setupFailed) throw error;
                console.error(`Additional Fast Track cleanup failure at ${parent}: ${error.message}`);
            }
        }
    }, { scope: 'worker', timeout: 1_080_000 }],
});

export { expect };
