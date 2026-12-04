import { test as base, expect } from '@playwright/test';
import { execFile } from 'node:child_process';
import { existsSync } from 'node:fs';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { basename, join, resolve } from 'node:path';
import { promisify } from 'node:util';

const run = promisify(execFile);

export const test = base.extend({
    app: [async ({}, use, workerInfo) => {
        const installer = process.env.UXOR_FASTTRACK_TEST_URL;
        if (!installer) throw new Error('Set UXOR_FASTTRACK_TEST_URL to the served candidate install.sh URL.');
        const parent = await mkdtemp(join(tmpdir(), 'uxor-fasttrack-live-'));
        const name = `site-${basename(parent).slice(-6).toLowerCase()}`;
        const directory = join(parent, name);
        const env = { ...process.env, COMPOSE_PROJECT_NAME: name };
        const args = workerInfo.project.name === 'fasttrack-website' ? ['--template', 'website'] : [];
        const compose = async (...args) => (await run('docker', ['compose', ...args],
            { cwd: directory, env, timeout: 120_000, maxBuffer: 4_000_000 })).stdout;
        try {
            const script = 'url=$1; shift; curl -fsSL "$url" | bash -s -- "$@"';
            const { stdout } = await run('bash', ['-o', 'pipefail', '-c', script, 'fasttrack', installer, name, ...args],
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
            expect(field('Stop')).toContain('docker compose stop');
            expect(field('Start')).toContain('docker compose start');
            await use({ directory, compose, url: url.href, edit });
        } finally {
            if (['compose.yaml', 'compose.yml', 'docker-compose.yaml', 'docker-compose.yml']
                .some(file => existsSync(join(directory, file)))) {
                await compose('down', '--volumes', '--remove-orphans');
            }
            await rm(parent, { recursive: true, force: true });
        }
    }, { scope: 'worker', timeout: 1_080_000 }],
});

export { expect };
