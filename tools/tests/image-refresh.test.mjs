import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { delimiter, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { apply, discover, refresher, updateDockerfile } from '../ci/image-refresh.mjs';

const digest = (value) => 'sha256:' + value.repeat(64);
const browser = (version) => 'mcr.microsoft.com/playwright:v' + version + '-noble';

function scratch(t) {
    const dir = realpathSync(mkdtempSync(join(tmpdir(), 'uxor-image-refresh-')));
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    const git = (...args) => execFileSync('git', args, { cwd: dir, encoding: 'utf8' }).trim();
    git('init', '--quiet');
    const put = (path, value, mode = 0o644) => {
        const file = join(dir, path);
        mkdirSync(dirname(file), { recursive: true });
        writeFileSync(file, typeof value === 'string' ? value : JSON.stringify(value) + '\n', { mode });
    };
    put('package-lock.json', { packages: { 'node_modules/@playwright/test': { version: '1.58.2' } } });
    put('tools/playwright-image.json', JSON.stringify({ image: browser('1.58.2') + '@' + digest('a') }, null, 4) + '\n');
    git('add', '-A');
    git('-c', 'user.name=xor', '-c', 'user.email=127287135+xormania@users.noreply.github.com', 'commit', '--quiet', '-m', 'fixture');
    return { dir, git, put };
}

const knownPlatforms = new Set(['linux/amd64', 'linux/arm64']);
const simulatedInspection = (reference) => ({
    digest: reference.endsWith('@' + digest('a')) ? digest('a') : digest('b'),
    platforms: knownPlatforms,
});

test('deduplicates upstream lookups and leaves named contexts and stage aliases intact', () => {
    const seen = [];
    const refresh = refresher((reference) => {
        seen.push(reference);
        return simulatedInspection(reference);
    });
    const dockerfile = [
        'ARG PHP=php:8.5-cli-bookworm@' + digest('a'),
        'FROM ${PHP} AS base',
        'FROM uxor-runtime',
        'FROM --platform=linux/amd64 php:8.5-cli-bookworm@' + digest('a') + ' AS php',
        'RUN echo php:8.5-cli-bookworm@' + digest('a'),
    ].join('\n');
    const rewritten = updateDockerfile(dockerfile, refresh);
    assert.deepEqual(rewritten.split('\n').map((line) => line.includes(digest('b'))), [true, false, false, true, false]);
    assert.equal(seen.length, 2);
});

test('refuses lost prior platforms, invalid digests and option-like image names', () => {
    const refresh = refresher((reference) => reference.includes('@')
        ? { digest: digest('a'), platforms: knownPlatforms }
        : { digest: digest('b'), platforms: new Set(['linux/amd64']) });
    assert.throws(() => refresh('php:8.5-cli-bookworm', digest('a')), /loses an existing or required platform/);
    assert.throws(() => refresh('--metadata', digest('a')), /Unsupported/);
    assert.throws(() => refresh('php:8.5-cli-bookworm', 'invalid'), /Unsupported/);
});

test('a candidate refreshes the root Playwright digest pin and keeps package-lock.json untouched', (t) => {
    const { dir, git } = scratch(t);
    const plan = discover(dir, { inspect: simulatedInspection });
    assert.equal(git('status', '--porcelain'), '');
    assert.deepEqual(plan.files.map(({ path }) => path), ['tools/playwright-image.json']);
    assert.match(plan.files[0].after, /:v1\.58\.2-noble@sha256:b{64}/);
    assert.deepEqual(apply(dir, plan), ['tools/playwright-image.json']);
    assert.doesNotMatch(git('status', '--porcelain'), /^ M package-lock\.json/m);
});

test('rejects stale, out-of-scope and mismatched-version edits before writing any file', (t) => {
    const { dir, git, put } = scratch(t);
    const plan = discover(dir, { inspect: simulatedInspection });
    const altered = structuredClone(plan);
    altered.files[0].after = JSON.stringify({ image: browser('1.59.0') + '@' + digest('b') }, null, 4) + '\n';
    assert.throws(() => apply(dir, altered), /does not match its locked browser client/);
    assert.throws(() => apply(dir, { ...plan, files: [{ path: '../outside', before: plan.files[0].before, after: 'x' }] }), /Invalid or stale/);
    assert.throws(() => apply(dir, { ...plan, files: [...plan.files, { path: '../outside', after: 'x' }] }), /exact candidate commit/);
    assert.equal(git('status', '--porcelain'), '');
    put('tools/playwright-image.json', JSON.stringify({ image: browser('1.58.2') + '@' + digest('c') }, null, 4) + '\n');
    assert.throws(() => apply(dir, plan), /Invalid or stale/);
    assert.match(readFileSync(join(dir, 'tools/playwright-image.json'), 'utf8'), new RegExp(digest('c')));
});

const script = fileURLToPath(new URL('../ci/image-refresh.mjs', import.meta.url));

function fakeGitHub(fixture, { old = '', foreign = false } = {}) {
    const { dir, git, put } = fixture;
    const base = git('rev-parse', 'HEAD');
    const tree = 'c'.repeat(40);
    const commit = 'd'.repeat(40);
    put('bin/gh', '#!' + process.execPath + '\n' + `
const fs = require('node:fs');
const argv = process.argv.slice(2);
const input = argv.includes('--input') ? JSON.parse(fs.readFileSync(0, 'utf8')) : null;
fs.appendFileSync(process.env.MOCK_GH_CALLS, JSON.stringify({ argv, input }) + '\\n');
const old = process.env.MOCK_GH_OLD;
const member = 'uxor-image-refresh[bot]';
const base = process.env.MOCK_GH_BASE;
const path = argv.find((item) => item.startsWith('repos/'));
let output;
if (path.endsWith('/git/ref/heads/dev')) output = { object: { sha: base } };
else if (path.endsWith('/git/matching-refs/heads/maintenance/image-pins')) {
    output = old ? [{ ref: 'refs/heads/maintenance/image-pins', object: { sha: old } }] : [];
} else if (path.includes('/commits/') && !path.includes('/git/')) {
    output = { author: { login: process.env.MOCK_GH_FOREIGN ? 'unrelated' : member } };
} else if (path.endsWith('/pulls') && !input) {
    output = old ? [{ state: 'open', user: { login: member }, base: { ref: 'dev' }, head: { sha: old }, html_url: 'https://github.com/example/repo/pull/10' }] : [];
} else if (path.endsWith('/git/trees')) output = { sha: '${tree}' };
else if (path.includes('/git/commits/')) output = { tree: { sha: 'e'.repeat(40) } };
else if (path.endsWith('/git/commits')) output = { sha: '${commit}' };
else if (path.includes('/git/refs')) output = { object: { sha: '${commit}' } };
else if (path.endsWith('/pulls') && input) output = { html_url: 'https://github.com/example/repo/pull/10' };
else throw new Error('Unexpected mock call: ' + argv.join(' '));
console.log(JSON.stringify(output));
`, 0o755);
    put('plan.json', discover(dir, { inspect: simulatedInspection }));
    const callLog = join(dir, 'calls.jsonl');
    const result = spawnSync(process.execPath, [script, 'propose', '--root', dir, '--plan', join(dir, 'plan.json')], {
        encoding: 'utf8', env: {
            ...process.env, PATH: join(dir, 'bin') + delimiter + process.env.PATH,
            GITHUB_REPOSITORY: 'example/repo', IMAGE_REFRESH_APP_SLUG: 'uxor-image-refresh',
            MOCK_GH_CALLS: callLog, MOCK_GH_BASE: base, MOCK_GH_OLD: old, MOCK_GH_FOREIGN: foreign ? '1' : '',
        },
    });
    const writes = readFileSync(callLog, 'utf8').trim().split('\n').map(JSON.parse).filter(({ input }) => input);
    return { result, writes, base, tree, commit };
}

test('first automated proposal creates only the automation branch and one complete reviewable PR', (t) => {
    const { result, writes, base, tree, commit } = fakeGitHub(scratch(t));
    assert.equal(result.status, 0, result.stderr);
    assert.deepEqual(writes.map(({ argv }) => argv[3]), [
        'repos/example/repo/git/trees', 'repos/example/repo/git/commits', 'repos/example/repo/git/refs', 'repos/example/repo/pulls',
    ]);
    assert.deepEqual(writes[1].input.parents, [base]);
    assert.equal(writes[1].input.tree, tree);
    assert.deepEqual(writes[2].input, { ref: 'refs/heads/maintenance/image-pins', sha: commit });
    assert.equal(writes[3].input.base, 'dev');
    assert.equal(writes[3].input.head, 'maintenance/image-pins');
});

test('updates the existing PR as a fast-forward and refuses a branch owned by somebody else', (t) => {
    const old = 'f'.repeat(40);
    const { result, writes, base, commit } = fakeGitHub(scratch(t), { old });
    assert.equal(result.status, 0, result.stderr);
    assert.equal(writes.length, 3);
    assert.deepEqual(writes[1].input.parents, [old, base]);
    assert.deepEqual(writes[2].input, { sha: commit, force: false });
    assert.equal(writes[2].argv[3], 'repos/example/repo/git/refs/heads/maintenance/image-pins');
    const unrelated = fakeGitHub(scratch(t), { old, foreign: true });
    assert.equal(unrelated.result.status, 1);
    assert.match(unrelated.result.stderr, /non-automation head/);
    assert.deepEqual(unrelated.writes, []);
});
