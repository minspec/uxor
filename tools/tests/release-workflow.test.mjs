// .github/workflows/release.yml's check and release jobs, run step by step on a scratch repository whose main merges
// release pull requests from dev, with `gh`, `git push` and tools/tests/docker-install.sh stubbed: which versions get an
// install check (the check job, read-only), a tag and a Release (the release job, which runs no install), in which
// order, which one stays "Latest", and whether the jobs end green so that the gallery (`pages`, needs: release) is
// published. Each job gets a runner of its own (its own RUNNER_TEMP); the release job reads only the check job's outputs. Each run step runs as GitHub runs it: bash --noprofile --norc -eo
// pipefail. Our workflow's layout only (a mapping per step, `run: |` blocks), not YAML at large.
// Run: node --test tools/tests/*.test.mjs
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { chmodSync, copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';
import assert from 'node:assert/strict';

const root = fileURLToPath(new URL('../..', import.meta.url));
const workflow = readFileSync(join(root, '.github/workflows/release.yml'), 'utf8');
const realGit = spawnSync('sh', ['-c', 'command -v git'], { encoding: 'utf8' }).stdout.trim();

const indent = (line) => line.length - line.trimStart().length;
const unquote = (value) => value.trim().replace(/^(['"])(.*)\1$/, '$2');

/** The steps of a job: name, id, if, env, continue-on-error, uses and run. */
function steps(text, job) {
    const lines = text.split('\n');
    const start = lines.findIndex((line) => line === `    ${job}:`);
    assert.ok(start >= 0, `no job ${job}`);
    const head = lines.findIndex((line, i) => i > start && /^ {8}steps:\s*$/.test(line));
    const list = [];
    let step = null;
    for (let i = head + 1; i < lines.length; i++) {
        const line = lines[i];
        if (line.trim() && indent(line) <= 8) break;
        if (/^ {12}- /.test(line)) list.push((step = { env: {} }));
        const key = /^ {12}(?:- | {2})([a-z-]+):\s?(.*)$/.exec(line);
        if (!key) continue;
        const [, name, value] = key;
        if (name === 'run' && /^\|/.test(value)) {
            const block = [];
            while (i + 1 < lines.length && (!lines[i + 1].trim() || indent(lines[i + 1]) > 14)) block.push(lines[++i]);
            const depth = Math.min(...block.filter((l) => l.trim()).map(indent));
            step.run = block.map((l) => l.slice(depth)).join('\n').replace(/\n+$/, '\n');
        } else if (name === 'env' || name === 'with') {
            while (i + 1 < lines.length && (!lines[i + 1].trim() || indent(lines[i + 1]) > 14)) {
                const entry = /^\s+([A-Za-z_][A-Za-z0-9_-]*):\s*(.*)$/.exec(lines[++i]);
                if (entry && name === 'env') step.env[entry[1]] = unquote(entry[2].replace(/\s+#.*$/, ''));
            }
        } else {
            step[name] = unquote(value.replace(/\s+#.*$/, ''));
        }
    }
    return list;
}

/** A job's `outputs:` mapping: name → `steps.<id>.outputs.<name>` or `needs.<job>.outputs.<name>`. */
function jobOutputs(text, job) {
    const lines = text.split('\n');
    const start = lines.findIndex((line) => line === `    ${job}:`);
    const head = lines.findIndex((line, i) => i > start && /^ {8}outputs:\s*$/.test(line));
    const map = {};
    for (let i = head + 1; i < lines.length && indent(lines[i]) > 8; i++) {
        const entry = /^\s+([a-z-]+):\s*\$\{\{\s*(.*?)\s*\}\}/.exec(lines[i]);
        if (entry) map[entry[1]] = entry[2];
    }
    return map;
}

/** `${{ steps.<id>.outputs.<name> }}`, `${{ needs.check.outputs.<name> }}`, from the outputs so far. */
function expand(value, outputs, needs = {}) {
    return value.replace(/\$\{\{\s*(.*?)\s*\}\}/g, (_, expression) => {
        if (/^github\.token$/.test(expression)) return 'token';
        if (expression === 'github.repository') return 'example/uxor';
        if (expression === 'github.server_url') return 'https://github.com';
        // the commit CI passed on: the scratch repository's main
        if (expression === 'github.event.workflow_run.head_sha || github.sha') return process.env.RELEASE_TEST_COMMIT ?? '';
        const need = /^needs\.check\.outputs\.([a-z0-9_-]+)$/.exec(expression);
        if (need) return needs[need[1]] ?? '';
        const output = /^steps\.([a-z0-9_-]+)\.outputs\.([a-z0-9_-]+)$/.exec(expression);
        assert.ok(output, `unknown expression ${expression}`);
        return outputs[output[1]]?.[output[2]] ?? '';
    });
}

/** A step's `if:`, the subset this job uses: success(), failure(), always(), !cancelled(), an output compared. */
function holds(condition, outputs, failed) {
    if (condition === undefined) return !failed;
    const terms = condition.replace(/^\$\{\{\s*|\s*\}\}$/g, '').split(/\s*&&\s*/);
    let status = null;
    const values = terms.map((term) => {
        if (term === 'failure()') return (status = failed);
        if (term === 'success()') return (status = !failed);
        if (term === 'always()' || term === '!cancelled()') return (status = true);
        const compare = /^steps\.([a-z0-9_-]+)\.outputs\.([a-z0-9_-]+)\s*(==|!=)\s*'(.*)'$/.exec(term);
        assert.ok(compare, `unknown condition ${term}`);
        const value = outputs[compare[1]]?.[compare[2]] ?? '';
        return compare[3] === '==' ? value === compare[4] : value !== compare[4];
    });
    return (status === null ? !failed : true) && values.every(Boolean);
}

const g = (cwd, ...args) => {
    const run = spawnSync(realGit, ['-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'tag.gpgSign=false', '-c', 'commit.gpgSign=false', ...args], { cwd, encoding: 'utf8' });
    assert.equal(run.status, 0, `git ${args.join(' ')}: ${run.stderr}`);
    return run.stdout.trim();
};

/**
 * A scratch repository like main after the 0.2.0 release: 0.1.0's and 0.2.0's release pull requests merged (newest
 * first in CHANGELOG.md), with tools/release-plan.sh, a stubbed tools/tests/docker-install.sh and manifest.json.
 */
function fixture({ fasttrack = false, earlierFasttrack = false } = {}) {
    const dir = mkdtempSync(join(tmpdir(), 'release-workflow-'));
    const repo = join(dir, 'repo');
    mkdirSync(join(repo, 'tools/tests'), { recursive: true });
    copyFileSync(join(root, 'tools/release-plan.sh'), join(repo, 'tools/release-plan.sh'));
    const helper = 'tools/ci/fasttrack-release.py';
    if (existsSync(join(root, helper))) {
        mkdirSync(join(repo, 'tools/ci'), { recursive: true });
        copyFileSync(join(root, helper), join(repo, helper));
    }
    // today's install check fails on what it cannot install (DOCKER_FAIL: refs), like the recipes 0.1.0 lacks
    writeFileSync(join(repo, 'tools/tests/docker-install.sh'), `#!/usr/bin/env bash
set -euo pipefail
echo "docker-install $KIT_REF" >> "$CALLS"
for ref in \${DOCKER_FAIL:-}; do
    if [ "$ref" = "$KIT_REF" ]; then echo "install of $KIT_REF failed: no recipe data-table" >&2; exit 1; fi
done
`);
    chmodSync(join(repo, 'tools/tests/docker-install.sh'), 0o755);
    writeFileSync(join(repo, 'manifest.json'), '{ "name": "UXor" }\n');
    const changelog = (body) => writeFileSync(join(repo, 'CHANGELOG.md'), `# Changelog\n\n## [Unreleased]\n${body}`);
    g(dir, 'init', '-q', '-b', 'main', repo);
    if (earlierFasttrack) {
        mkdirSync(join(repo, 'fasttrack'));
        mkdirSync(join(repo, 'packages/website'), { recursive: true });
        writeFileSync(join(repo, 'fasttrack/install.sh'), '#!/bin/sh\n# First release\n');
        writeFileSync(join(repo, 'packages/website/home.txt'), 'First release page\n');
    }
    changelog('\n### Added\n\n- first\n');
    g(repo, 'add', '-A');
    g(repo, 'commit', '-qm', 'start');
    g(repo, 'checkout', '-qb', 'dev');
    changelog('\n## [0.1.0] - 2026-10-01\n\n### Added\n\n- first\n');
    g(repo, 'commit', '-qam', 'chore: release 0.1.0');
    g(repo, 'checkout', '-q', 'main');
    g(repo, 'merge', '-q', '--no-ff', 'dev', '-m', 'Merge pull request #1: release 0.1.0');
    const rel1 = g(repo, 'rev-parse', 'HEAD');
    g(repo, 'checkout', '-q', 'dev');
    g(repo, 'merge', '-q', 'main');
    if (fasttrack) {
        mkdirSync(join(repo, 'fasttrack'), { recursive: true });
        mkdirSync(join(repo, 'packages/website'), { recursive: true });
        writeFileSync(join(repo, 'fasttrack/install.sh'), '#!/bin/sh\n');
        writeFileSync(join(repo, 'packages/website/home.txt'), 'The release page\n');
        // The publisher calls the distribution builder at its public interface.
        // Save its inputs inside the output to check the exact files passed to gh.
        writeFileSync(join(repo, 'tools/build-fasttrack'), `#!/usr/bin/env python3
import argparse
import os
from pathlib import Path
import subprocess
parser = argparse.ArgumentParser()
for key in ['ref', 'base-url', 'output']:
    parser.add_argument('--' + key, required=True)
args = parser.parse_args()
if os.environ.get('DISTRIBUTION_FAIL'):
    parser.exit(1, 'Selected distribution could not be built\\n')
directory = Path(args.output)
directory.mkdir(parents=True, exist_ok=True)
(directory / 'install.sh').write_text(args.ref + '\\n' + args.base_url + '\\n')
website = subprocess.check_output(['git', 'show', args.ref + ':packages/website/home.txt'])
(directory / 'website.tar.gz').write_bytes(website + os.environ.get('ARTIFACT_CHANGE', '').encode())
`, { mode: 0o755 });
        g(repo, 'add', 'tools/build-fasttrack', 'fasttrack', 'packages/website');
    }
    changelog('\n## [0.2.0] - 2026-10-11\n\n### Added\n\n- second\n\n## [0.1.0] - 2026-10-01\n\n### Added\n\n- first\n');
    g(repo, 'commit', '-qam', 'chore: release 0.2.0');
    g(repo, 'checkout', '-q', 'main');
    g(repo, 'merge', '-q', '--no-ff', 'dev', '-m', 'Merge pull request #2: release 0.2.0');
    const rel2 = g(repo, 'rev-parse', 'HEAD');

    // gh: `release view` finds the versions of GH_RELEASED; `release create` logs its arguments, fails for GH_FAIL
    const bin = join(dir, 'bin');
    mkdirSync(bin);
    writeFileSync(join(bin, 'gh'), `#!/usr/bin/env bash
set -euo pipefail
case "$1 $2" in
    'release view')
        if [ "$3" = "\${GH_ASSET_VERSION:-0.2.0}" ] && [ -n "\${GH_ASSET_RELEASE:-}" ]; then
            if [ "\${5:-}" = isDraft ]; then jq -r .isDraft "$GH_ASSET_RELEASE"; else cat "$GH_ASSET_RELEASE"; fi
            exit 0
        fi
        for v in \${GH_RELEASED:-} \${GH_RELEASED_LATE:-}; do [ "$v" = "$3" ] && { echo false; exit 0; }; done
        echo 'release not found' >&2; exit 1 ;;
    'release upload'|'release edit') echo "gh $*" >> "$CALLS"; exit 0 ;;
    'release create')
        shift 2
        echo "gh release create $*" >> "$CALLS"
        for asset do
            case "\${asset##*/}" in
                install.sh|website.tar.gz)
                    cp -- "$asset" "$CALLS.$1.\${asset##*/}" ;;
            esac
        done
        for v in \${GH_FAIL:-}; do [ "$v" = "$1" ] && { echo "HTTP 422: $1 failed" >&2; exit 1; }; done
        exit 0 ;;
esac
echo "gh: unexpected $*" >&2; exit 2
`);
    // git: a push is logged, not sent
    writeFileSync(join(bin, 'git'), `#!/usr/bin/env bash
if [ "$1" = push ]; then echo "git $*" >> "$CALLS"; exit 0; fi
exec ${realGit} "$@"
`);
    chmodSync(join(bin, 'gh'), 0o755);
    chmodSync(join(bin, 'git'), 0o755);
    return { dir, repo, bin, rel1, rel2 };
}

/** One job's run steps in order, as GitHub runs them on a fresh runner: its failure, its outputs, the log. */
function runSteps(fx, job, env, calls, needs = {}) {
    const temp = mkdtempSync(join(fx.dir, `${job}-temp-`));
    const outputs = {};
    let failed = false;
    let log = '';
    for (const [index, step] of steps(workflow, job).entries()) {
        if (!holds(step.if, outputs, failed)) continue;
        if (step.uses) continue; // the checkout (the scratch repository is checked out) and the Jev step
        if (!step.run) continue;
        const script = join(temp, `step-${index}.sh`);
        const output = join(temp, `output-${index}`);
        writeFileSync(script, step.run);
        writeFileSync(output, '');
        const stepEnv = Object.fromEntries(Object.entries(step.env).map(([k, v]) => [k, expand(v, outputs, needs)]));
        const run = spawnSync('bash', ['--noprofile', '--norc', '-eo', 'pipefail', script], {
            cwd: fx.repo,
            encoding: 'utf8',
            env: { PATH: `${fx.bin}:${process.env.PATH}`, HOME: fx.dir, RUNNER_TEMP: temp, GITHUB_OUTPUT: output,
                GITHUB_REPOSITORY: 'example/uxor', GITHUB_SERVER_URL: 'https://github.com', CALLS: calls, ...env, ...stepEnv },
        });
        log += `--- ${job}: ${step.name} (exit ${run.status})\n${run.stdout}${run.stderr}`;
        if (step.id) {
            outputs[step.id] = Object.fromEntries(readFileSync(output, 'utf8').split('\n').filter(Boolean).map((l) => [l.slice(0, l.indexOf('=')), l.slice(l.indexOf('=') + 1)]));
        }
        if (run.status !== 0 && step['continue-on-error'] !== 'true') failed = true;
    }
    const mapped = Object.fromEntries(Object.entries(jobOutputs(workflow, job)).map(([name, expression]) => [name, expand(`\${{ ${expression} }}`, outputs, needs)]));
    return { failed, outputs: mapped, log, temp };
}

/** The check job, then the release job when the check passed and found versions (`if: needs.check.outputs.versions != ''`). */
function runJob(fx, env = {}, between = () => {}) {
    const calls = join(fx.dir, 'calls');
    writeFileSync(calls, '');
    process.env.RELEASE_TEST_COMMIT = g(fx.repo, 'rev-parse', 'main');
    const check = runSteps(fx, 'check', env, calls);
    let log = check.log;
    let failed = check.failed;
    let release = null;
    if (!check.failed && check.outputs.versions !== '') {
        between();
        release = runSteps(fx, 'release', env, calls, check.outputs);
        log += release.log;
        failed = release.failed;
    }
    const versions = check.outputs.versions ?? '';
    return {
        failed,
        // pages: needs: release, if: needs.release.outputs.versions != ''
        pages: !failed && release !== null && versions !== '',
        versions,
        calls: readFileSync(calls, 'utf8').split('\n').filter(Boolean),
        log,
        notes: (version) => {
            const file = release && join(release.temp, 'notes', `${version}.md`);
            return file && existsSync(file) ? readFileSync(file, 'utf8') : null;
        },
    };
}

const creates = (calls) => calls.filter((c) => c.startsWith('gh release create '));
const installs = (calls) => calls.filter((c) => c.startsWith('docker-install '));

test('The release attaches the launcher and website built for the exact version commit', (t) => {
    const fx = fixture({ fasttrack: true });
    t.after(() => rmSync(fx.dir, { recursive: true, force: true }));
    writeFileSync(join(fx.repo, 'packages/website/home.txt'), 'Next release\n');
    g(fx.repo, 'commit', '-qam', 'change the page after the release commit');
    const job = runJob(fx, { GH_RELEASED: '0.1.0' });
    assert.equal(job.failed, false, job.log);
    const files = ['install.sh', 'website.tar.gz'].map(name => join(fx.dir, `calls.0.2.0.${name}`));
    for (const file of files) {
        assert.ok(existsSync(file), `Expected gh release create to attach ${file}: ${creates(job.calls)}`);
    }
    const [ref, url] = readFileSync(files[0], 'utf8').trim().split('\n');
    assert.equal(ref, fx.rel2);
    assert.equal(url.replace(/\/$/, ''), 'https://github.com/example/uxor/releases/download/0.2.0');
    assert.equal(readFileSync(files[1], 'utf8'), 'The release page\n');
});

test('A failed candidate distribution build leaves the release and tag unpublished', (t) => {
    const fx = fixture({ fasttrack: true });
    t.after(() => rmSync(fx.dir, { recursive: true, force: true }));
    const job = runJob(fx, { GH_RELEASED: '0.1.0', DISTRIBUTION_FAIL: '1' });
    assert.equal(job.failed, true, 'A failed distribution build must fail the release');
    assert.match(job.log, /Selected distribution could not be built/);
    assert.deepEqual(creates(job.calls), []);
    assert.deepEqual(job.calls.filter(call => call.startsWith('git push')), []);
    assert.equal(job.pages, false);
});

test('Changed asset bytes after read-only qualification prevent publication', (t) => {
    const fx = fixture({ fasttrack: true });
    t.after(() => rmSync(fx.dir, { recursive: true, force: true }));
    const env = { GH_RELEASED: '0.1.0' };
    const job = runJob(fx, env, () => { env.ARTIFACT_CHANGE = 'different build'; });
    assert.equal(job.failed, true, job.log);
    assert.match(job.log, /differ|digest|qualif/i);
    assert.deepEqual(creates(job.calls), []);
    assert.deepEqual(job.calls.filter(call => call.startsWith('git push')), []);
});

test('An older published Fasttrack release with a missing asset leaves the new version free to publish', (t) => {
    const fx = fixture({ fasttrack: true, earlierFasttrack: true });
    t.after(() => rmSync(fx.dir, { recursive: true, force: true }));
    g(fx.repo, 'tag', '-a', '0.1.0', fx.rel1, '-m', 'UXor 0.1.0');
    const file = join(fx.dir, 'older-public-release.json');
    const installer = fx.rel1 + '\nhttps://github.com/example/uxor/releases/download/0.1.0\n';
    writeFileSync(file, JSON.stringify({ tagName: '0.1.0', isDraft: false, isPrerelease: false, name: '0.1.0',
        body: '\n### Added\n\n- first\n', assets: [{ name: 'install.sh', state: 'uploaded',
            digest: 'sha256:' + createHash('sha256').update(installer).digest('hex') }] }));
    const job = runJob(fx, { GH_ASSET_RELEASE: file, GH_ASSET_VERSION: '0.1.0' });
    assert.equal(job.failed, false, job.log);
    assert.deepEqual(installs(job.calls), [`docker-install ${fx.rel2}`]);
    assert.deepEqual(creates(job.calls).map(call => call.split(' ')[3]), ['0.2.0']);
    assert.ok(existsSync(join(fx.dir, 'calls.0.2.0.install.sh')));
    assert.ok(existsSync(join(fx.dir, 'calls.0.2.0.website.tar.gz')));
    assert.equal(job.calls.some(call => /^gh release (edit|upload) 0\.1\.0\b/.test(call)), false);
    assert.equal(job.pages, true);
});

for (const scenario of ['partial draft', 'complete public release', 'mismatched draft', 'incomplete public release']) {
    test(`The release reconciles a ${scenario} against the qualified files`, (t) => {
        const fx = fixture({ fasttrack: true });
        t.after(() => rmSync(fx.dir, { recursive: true, force: true }));
        g(fx.repo, 'tag', '-a', '0.2.0', fx.rel2, '-m', 'UXor 0.2.0');
        const file = join(fx.dir, 'existing-release.json');
        const contents = {
            'install.sh': fx.rel2 + '\nhttps://github.com/example/uxor/releases/download/0.2.0\n',
            'website.tar.gz': 'The release page\n',
        };
        const names = scenario === 'complete public release' ? Object.keys(contents) : ['install.sh'];
        const assets = names.map(name => ({ name, state: 'uploaded',
            digest: 'sha256:' + createHash('sha256').update(scenario === 'mismatched draft' ? 'unrelated' : contents[name]).digest('hex'),
        }));
        writeFileSync(file, JSON.stringify({ tagName: '0.2.0', isDraft: scenario.includes('draft'), isPrerelease: false,
            name: '0.2.0', body: '\n### Added\n\n- second\n', assets }));
        const job = runJob(fx, { GH_RELEASED: '0.1.0', GH_ASSET_RELEASE: file });
        assert.deepEqual(creates(job.calls), []);
        assert.deepEqual(job.calls.filter(call => call.startsWith('git push')), []);
        const uploads = job.calls.filter(call => call.startsWith('gh release upload '));
        const edits = job.calls.filter(call => call.startsWith('gh release edit '));
        if (scenario === 'partial draft') {
            assert.equal(job.failed, false, job.log);
            assert.equal(uploads.length, 1);
            assert.match(uploads[0], /^gh release upload 0\.2\.0 \S+\/website\.tar\.gz$/);
            assert.equal(edits.length, 1);
            assert.match(edits[0], /--draft=false/);
            assert.ok(job.calls.indexOf(uploads[0]) < job.calls.indexOf(edits[0]));
        } else {
            assert.deepEqual([...uploads, ...edits], []);
            assert.equal(job.failed, scenario !== 'complete public release', job.log);
            if (job.failed) assert.match(job.log, /missing|mismatch/i);
        }
    });
}

test('0.2.0 merged, 0.1.0 tagged without a Release: the install check, the tag and "Latest" are 0.2.0\'s; 0.1.0 is published from its notes, not Latest; the gallery follows', () => {
    const fx = fixture();
    try {
        g(fx.repo, 'tag', '-a', '0.1.0', fx.rel1, '-m', 'UXor 0.1.0');
        const job = runJob(fx, { DOCKER_FAIL: `0.1.0 ${fx.rel1}` });
        assert.equal(job.versions, '0.2.0 0.1.0', job.log);
        assert.deepEqual(installs(job.calls), [`docker-install ${fx.rel2}`], job.log);
        assert.deepEqual(job.calls.filter((c) => c.startsWith('git push')), ['git push origin refs/tags/0.2.0'], job.log);
        const made = creates(job.calls);
        assert.equal(made.length, 2, job.log);
        assert.match(made[0], /^gh release create 0\.2\.0 /, 'the newest version first');
        assert.doesNotMatch(made[0], /--latest=false/);
        assert.match(made[1], /^gh release create 0\.1\.0 .*--verify-tag/);
        assert.match(made[1], /--latest=false/, 'an older version never takes "Latest" from 0.2.0');
        assert.match(job.notes('0.1.0'), /^- first$/m);
        assert.equal(job.failed, false, job.log);
        assert.equal(job.pages, true);
        assert.equal(g(fx.repo, 'rev-parse', '0.2.0^{commit}'), fx.rel2);
    } finally {
        rmSync(fx.dir, { recursive: true, force: true });
    }
});

test("an older version's Release that cannot be published warns, and neither 0.2.0 nor the gallery waits on it", () => {
    const fx = fixture();
    try {
        g(fx.repo, 'tag', '-a', '0.1.0', fx.rel1, '-m', 'UXor 0.1.0');
        const job = runJob(fx, { GH_FAIL: '0.1.0' });
        assert.match(creates(job.calls)[0], /^gh release create 0\.2\.0 /, job.log);
        assert.match(job.log, /::warning::.*0\.1\.0/);
        assert.equal(job.failed, false, job.log);
        assert.equal(job.pages, true);
    } finally {
        rmSync(fx.dir, { recursive: true, force: true });
    }
});

test("an older version without a tag gets no install check and no tag: a warning says how to tag it by hand", () => {
    const fx = fixture();
    try {
        const job = runJob(fx, { DOCKER_FAIL: fx.rel1 });
        assert.deepEqual(installs(job.calls), [`docker-install ${fx.rel2}`], job.log);
        assert.deepEqual(job.calls.filter((c) => c.startsWith('git push')), ['git push origin refs/tags/0.2.0'], job.log);
        assert.deepEqual(creates(job.calls).map((c) => c.split(' ')[3]), ['0.2.0'], job.log);
        assert.match(job.log, new RegExp(`::warning::.*0\\.1\\.0.*${fx.rel1}`));
        assert.equal(job.failed, false, job.log);
        assert.equal(job.pages, true);
    } finally {
        rmSync(fx.dir, { recursive: true, force: true });
    }
});

test('the new version fails its install check: no tag, no Release, the job fails and the gallery waits', () => {
    const fx = fixture();
    try {
        g(fx.repo, 'tag', '-a', '0.1.0', fx.rel1, '-m', 'UXor 0.1.0');
        const job = runJob(fx, { DOCKER_FAIL: fx.rel2 });
        assert.deepEqual(installs(job.calls), [`docker-install ${fx.rel2}`], job.log);
        assert.deepEqual(job.calls.filter((c) => c.startsWith('git push')), [], job.log);
        assert.deepEqual(creates(job.calls), [], job.log);
        assert.equal(job.failed, true);
        assert.equal(job.pages, false);
    } finally {
        rmSync(fx.dir, { recursive: true, force: true });
    }
});

test('a re-run after the tag was pushed and before the Release: 0.2.0 is published, Latest, without a second install check', () => {
    const fx = fixture();
    try {
        g(fx.repo, 'tag', '-a', '0.1.0', fx.rel1, '-m', 'UXor 0.1.0');
        g(fx.repo, 'tag', '-a', '0.2.0', fx.rel2, '-m', 'UXor 0.2.0');
        const job = runJob(fx, { GH_RELEASED: '0.1.0' });
        assert.equal(job.versions, '0.2.0', job.log);
        assert.deepEqual(installs(job.calls), [], job.log);
        assert.deepEqual(job.calls.filter((c) => c.startsWith('git push')), [], job.log);
        const made = creates(job.calls);
        assert.equal(made.length, 1, job.log);
        assert.match(made[0], /^gh release create 0\.2\.0 .*--verify-tag/);
        assert.doesNotMatch(made[0], /--latest=false/);
        assert.equal(job.failed, false, job.log);
        assert.equal(job.pages, true);
    } finally {
        rmSync(fx.dir, { recursive: true, force: true });
    }
});

test('every version released: nothing runs, and no gallery', () => {
    const fx = fixture();
    try {
        const job = runJob(fx, { GH_RELEASED: '0.1.0 0.2.0' });
        assert.equal(job.versions, '');
        assert.deepEqual(job.calls, []);
        assert.equal(job.failed, false, job.log);
        assert.equal(job.pages, false);
    } finally {
        rmSync(fx.dir, { recursive: true, force: true });
    }
});

test('the tag disappears between the install check and the release: no tag without its own install check', () => {
    const fx = fixture();
    try {
        g(fx.repo, 'tag', '-a', '0.1.0', fx.rel1, '-m', 'UXor 0.1.0');
        g(fx.repo, 'tag', '-a', '0.2.0', fx.rel2, '-m', 'UXor 0.2.0');
        const job = runJob(fx, { GH_RELEASED: '0.1.0' }, () => g(fx.repo, 'tag', '-d', '0.2.0'));
        assert.deepEqual(installs(job.calls), [], job.log);
        assert.deepEqual(job.calls.filter((c) => c.startsWith('git push')), [], job.log);
        assert.deepEqual(creates(job.calls), [], job.log);
        assert.match(job.log, /::error::0\.2\.0: the install of [0-9a-f]+ was not checked/);
        assert.equal(job.failed, true);
        assert.equal(job.pages, false);
    } finally {
        rmSync(fx.dir, { recursive: true, force: true });
    }
});

test('the release job runs no install check and keeps no git credentials; the check job cannot write', () => {
    const release = steps(workflow, 'release');
    assert.ok(release.every((step) => !/docker-install/.test(step.run ?? '')), 'the release job runs no install check');
    const jobText = (job) => {
        const lines = workflow.split('\n');
        const start = lines.indexOf(`    ${job}:`);
        let end = start + 1;
        while (end < lines.length && !/^ {4}[a-z-]+:\s*$/.test(lines[end])) end++;
        return lines.slice(start, end).join('\n');
    };
    assert.match(jobText('check'), /permissions:\s*\n\s+contents: read/);
    assert.doesNotMatch(jobText('check'), /: write/);
    for (const job of ['check', 'release']) {
        assert.match(jobText(job), /persist-credentials: false/, `${job}: the checkout keeps no credentials`);
        assert.match(jobText(job), /^\s+ref: main\s*$/m, `${job}: checks out main by name; the commit CI passed on is read as history`);
    }
});

test('a release published by an overlapping run while this one waited: no second create, the job and the gallery go on', () => {
    const fx = fixture();
    try {
        g(fx.repo, 'tag', '-a', '0.1.0', fx.rel1, '-m', 'UXor 0.1.0');
        // the check job saw 0.2.0 unreleased; the other run published it before this release job ran
        const env = { GH_RELEASED: '0.1.0' };
        const job = runJob(fx, env, () => {
            g(fx.repo, 'tag', '-a', '0.2.0', fx.rel2, '-m', 'UXor 0.2.0');
            env.GH_RELEASED_LATE = '0.2.0';
        });
        assert.deepEqual(creates(job.calls), [], job.log);
        assert.match(job.log, /0\.2\.0: already released/);
        assert.equal(job.failed, false, job.log);
        assert.equal(job.pages, true);
    } finally {
        rmSync(fx.dir, { recursive: true, force: true });
    }
});
