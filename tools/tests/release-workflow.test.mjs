// .github/workflows/release.yml's check and release jobs, run step by step on a scratch repository whose main merges
// release pull requests from dev, with `gh`, `git push` and tools/tests/docker-install.sh stubbed: which versions get an
// install check (the check job, read-only), a tag and a Release (the release job, which runs no install), in which
// order, which one stays "Latest", and whether the jobs end green so that the website (`pages`, needs: release) is
// published. Each job gets a runner of its own (its own RUNNER_TEMP); the release job reads only the check job's outputs. Each run step runs as GitHub runs it: bash --noprofile --norc -eo
// pipefail. Our workflow's layout only (a mapping per step, `run: |` blocks), not YAML at large.
// Run: node --test tools/tests/*.test.mjs
import { spawnSync } from 'node:child_process';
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
function fixture() {
    const dir = mkdtempSync(join(tmpdir(), 'release-workflow-'));
    const repo = join(dir, 'repo');
    mkdirSync(join(repo, 'tools/tests'), { recursive: true });
    copyFileSync(join(root, 'tools/release-plan.sh'), join(repo, 'tools/release-plan.sh'));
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
    'release view') for v in \${GH_RELEASED:-} \${GH_RELEASED_LATE:-}; do [ "$v" = "$3" ] && exit 0; done; echo 'release not found' >&2; exit 1 ;;
    'release create')
        shift 2
        echo "gh release create $*" >> "$CALLS"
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
        if (step.uses) continue; // the checkout (the scratch repository is checked out)
        if (!step.run) continue;
        const script = join(temp, `step-${index}.sh`);
        const output = join(temp, `output-${index}`);
        writeFileSync(script, step.run);
        writeFileSync(output, '');
        const stepEnv = Object.fromEntries(Object.entries(step.env).map(([k, v]) => [k, expand(v, outputs, needs)]));
        const run = spawnSync('bash', ['--noprofile', '--norc', '-eo', 'pipefail', script], {
            cwd: fx.repo,
            encoding: 'utf8',
            env: { PATH: `${fx.bin}:${process.env.PATH}`, HOME: fx.dir, RUNNER_TEMP: temp, GITHUB_OUTPUT: output, CALLS: calls, ...env, ...stepEnv },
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

test('0.2.0 merged, 0.1.0 tagged without a Release: the install check, the tag and "Latest" are 0.2.0\'s; 0.1.0 is published from its notes, not Latest; the website follows', () => {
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

test("an older version's Release that cannot be published warns, and neither 0.2.0 nor the website waits on it", () => {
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

test('the new version fails its install check: no tag, no Release, the job fails and the website waits', () => {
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

test('every version released: nothing runs, and no website', () => {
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
    for (const job of ['check', 'release', 'sync-dev']) {
        assert.match(jobText(job), /persist-credentials: false/, `${job}: the checkout keeps no credentials`);
        assert.match(jobText(job), /^\s+ref: main\s*$/m, `${job}: checks out main by name; the commit CI passed on is read as history`);
    }
    assert.match(jobText('sync-dev'), /environment: release-sync/, 'sync-dev runs only in the release-sync environment');
    assert.match(jobText('sync-dev'), /permissions:\s*\n\s+contents: read/, 'sync-dev holds no GITHUB_TOKEN write scope');
    assert.match(jobText('sync-dev'), /always\(\)/, 'sync-dev can still run when release is skipped on a retry');
    assert.match(jobText('sync-dev'), /!cancelled\(\)/, 'sync-dev does not run on cancelled workflows');
    assert.match(jobText('sync-dev'), /needs\.check\.result == 'success'/, 'sync-dev requires check to succeed');
    assert.match(jobText('sync-dev'), /needs\.release\.result == 'success' \|\| needs\.release\.result == 'skipped'/, 'sync-dev runs after release succeeds or is skipped');
    assert.match(jobText('sync-dev'), /needs\.check\.outputs\.newest != ''/, 'sync-dev requires a newest version from check');
    assert.match(jobText('sync-dev'), /vars\.UXOR_RELEASE_SYNC_APP_CLIENT_ID != ''/, 'sync-dev skips cleanly when the App is not configured');
    assert.match(jobText('sync-dev'), /uses: actions\/create-github-app-token@[a-f0-9]{40}/, 'sync-dev uses a pinned GitHub App token action');
    assert.doesNotMatch(jobText('sync-dev'), /permission-workflows/, 'sync-dev intentionally omits workflows: write');
});

test('a release published by an overlapping run while this one waited: no second create, the job and the website go on', () => {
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

/** Runs the actual sync-dev bash step against a real bare origin repository and stubbed gh CLI. */
function runSyncDev(fx, { origin, ghState = {}, gitPushFailMsg = '' }) {
    const syncStep = steps(workflow, 'sync-dev').find((step) => step.id === 'sync');
    assert.ok(syncStep?.run, 'sync-dev has a sync step');
    const temp = mkdtempSync(join(fx.dir, 'sync-temp-'));
    const calls = join(temp, 'gh-calls');
    const summary = join(temp, 'summary.md');
    writeFileSync(calls, '');
    writeFileSync(summary, '');
    const bin = join(temp, 'bin');
    mkdirSync(bin);
    writeFileSync(join(bin, 'gh'), `#!/usr/bin/env bash
set -euo pipefail
echo "gh $*" >> "$GH_CALLS"
if [ "$1" = api ] && [[ "$*" == *"repos/"*"/pulls"* ]]; then
    if [ "\${GH_OPEN_PR_TRACK_ORIGIN:-}" = 1 ]; then
        head_sha=$(${realGit} --git-dir "$ORIGIN_GIT" rev-parse --verify "refs/heads/sync/$VERSION" 2>/dev/null || true)
        if [ -n "$head_sha" ]; then
            printf '[{"state":"open","html_url":"https://github.com/xormania/uxor/pull/999","base":{"ref":"dev"},"head":{"ref":"sync/%s","sha":"%s","repo":{"full_name":"xormania/uxor","name":"uxor","owner":{"login":"xormania"}}}}]\n' "$VERSION" "$head_sha"
        else
            echo '[]'
        fi
        exit 0
    fi
    printf '%s\n' "\${GH_PULLS_JSON:-[]}"
    exit 0
fi
case "$1 $2" in
    'pr create')
        echo "https://github.com/xormania/uxor/pull/999"
        exit 0 ;;
    'api users/'*)
        echo "123456"
        exit 0 ;;
esac
echo "gh: unexpected $*" >&2; exit 2
`);
    chmodSync(join(bin, 'gh'), 0o755);
    if (gitPushFailMsg) {
        writeFileSync(join(bin, 'git'), `#!/usr/bin/env bash
if [ "$1" = push ]; then
    printf '%s\n' "$GIT_PUSH_FAIL_MSG" >&2
    exit 1
fi
exec ${realGit} "$@"
`);
        chmodSync(join(bin, 'git'), 0o755);
    }
    const script = join(temp, 'sync.sh');
    writeFileSync(script, syncStep.run);
    const run = spawnSync('bash', ['--noprofile', '--norc', '-eo', 'pipefail', script], {
        cwd: fx.repo,
        encoding: 'utf8',
        env: {
            PATH: `${bin}:${process.env.PATH}`,
            HOME: fx.dir,
            RUNNER_TEMP: temp,
            GITHUB_STEP_SUMMARY: summary,
            GH_CALLS: calls,
            ORIGIN_GIT: origin,
            GIT_PUSH_FAIL_MSG: gitPushFailMsg,
            GH_TOKEN: 'app-token',
            APP_SLUG: 'uxor-release-sync',
            COMMIT: fx.rel2,
            VERSION: '0.2.0',
            REPO: 'xormania/uxor',
            REPO_OWNER: 'xormania',
            ...ghState,
        },
    });
    return {
        status: run.status,
        log: run.stdout + run.stderr,
        summary: readFileSync(summary, 'utf8'),
        ghCalls: readFileSync(calls, 'utf8').split('\n').filter(Boolean),
        originRef: (ref) => g(origin, 'rev-parse', '--verify', ref),
        hasOriginRef: (ref) => spawnSync(realGit, ['rev-parse', '--verify', ref], { cwd: origin }).status === 0,
    };
}

function withBareOrigin(fx) {
    const origin = join(fx.dir, 'origin.git');
    g(fx.dir, 'init', '-q', '--bare', origin);
    g(fx.repo, 'remote', 'add', 'origin', origin);
    g(fx.repo, 'push', '-q', 'origin', 'main', 'dev');
    return origin;
}

function pullJson({ url = 'https://github.com/xormania/uxor/pull/999', owner = 'xormania', repo = 'uxor', branch = 'sync/0.2.0', sha, base = 'dev' }) {
    return JSON.stringify([{
        state: 'open',
        html_url: url,
        base: { ref: base },
        head: {
            ref: branch,
            sha,
            repo: { full_name: `${owner}/${repo}`, name: repo, owner: { login: owner } },
        },
    }]);
}

function divergeDev(fx) {
    g(fx.repo, 'checkout', '-q', 'dev');
    writeFileSync(join(fx.repo, 'next-work.txt'), 'concurrent work on dev\n');
    g(fx.repo, 'add', 'next-work.txt');
    g(fx.repo, 'commit', '-qm', 'feat: concurrent work on dev');
    const divergedDev = g(fx.repo, 'rev-parse', 'HEAD');
    g(fx.repo, 'checkout', '-q', 'main');
    return divergedDev;
}

test('sync-dev fast-forwards dev to the tagged main merge commit without creating a pull request', () => {
    const fx = fixture();
    try {
        const origin = withBareOrigin(fx);
        const beforeDev = g(origin, 'rev-parse', 'refs/heads/dev');
        assert.notEqual(beforeDev, fx.rel2);
        const res = runSyncDev(fx, { origin });
        assert.equal(res.status, 0, res.log);
        assert.equal(res.originRef('refs/heads/dev'), fx.rel2, 'origin/dev fast-forwarded to main merge commit');
        assert.deepEqual(res.ghCalls, [], 'no pull request created on clean fast-forward');
        assert.match(res.summary, /Fast-forwarded dev/);

        // Re-running after dev is already synced is a clean no-op
        const rerun = runSyncDev(fx, { origin });
        assert.equal(rerun.status, 0, rerun.log);
        assert.deepEqual(rerun.ghCalls, []);
        assert.match(rerun.summary, /already contains 0\.2\.0/);
    } finally {
        rmSync(fx.dir, { recursive: true, force: true });
    }
});

test('sync-dev is retryable on a fresh run after release already succeeded and exits cleanly once dev matches main', () => {
    const fx = fixture();
    try {
        // Fresh run after 0.1.0 and 0.2.0 were already released: check succeeds with versions="" and newest="0.2.0",
        // so release is skipped while sync-dev still receives COMMIT and VERSION from check.outputs.
        const calls = join(fx.dir, 'retry-calls');
        writeFileSync(calls, '');
        process.env.RELEASE_TEST_COMMIT = g(fx.repo, 'rev-parse', 'main');
        const check = runSteps(fx, 'check', { GH_RELEASED: '0.1.0 0.2.0' }, calls);
        assert.equal(check.failed, false, check.log);
        assert.equal(check.outputs.versions, '', 'release job is skipped when all versions are already published');
        assert.equal(check.outputs.newest, '0.2.0', 'check still exposes newest version for sync-dev');
        assert.equal(check.outputs.commit, fx.rel2, 'check exposes main commit for sync-dev');

        const origin = withBareOrigin(fx);
        const res = runSyncDev(fx, {
            origin,
            ghState: { COMMIT: check.outputs.commit, VERSION: check.outputs.newest },
        });
        assert.equal(res.status, 0, res.log);
        assert.equal(res.originRef('refs/heads/dev'), fx.rel2, 'retryable sync-dev fast-forwards dev when release was skipped');
        assert.match(res.summary, /Fast-forwarded dev/);

        const noop = runSyncDev(fx, {
            origin,
            ghState: { COMMIT: check.outputs.commit, VERSION: check.outputs.newest },
        });
        assert.equal(noop.status, 0, noop.log);
        assert.match(noop.summary, /already contains 0\.2\.0/);
    } finally {
        rmSync(fx.dir, { recursive: true, force: true });
    }
});

test('sync-dev falls back to a sync pull request when dev diverged, and reuses an existing verified same-repo sync pull request', () => {
    const fx = fixture();
    try {
        const divergedDev = divergeDev(fx);
        const origin = withBareOrigin(fx);

        const res = runSyncDev(fx, { origin });
        assert.equal(res.status, 0, res.log);
        assert.equal(res.originRef('refs/heads/dev'), divergedDev, 'diverged dev is never force-pushed');
        const syncHead = res.originRef('refs/heads/sync/0.2.0');
        assert.equal(g(origin, 'merge-base', '--is-ancestor', fx.rel2, syncHead), '');
        assert.equal(g(origin, 'merge-base', '--is-ancestor', divergedDev, syncHead), '');
        assert.ok(
            res.ghCalls.some((c) => c.includes('repos/xormania/uxor/pulls') && c.includes('head=xormania:sync/0.2.0')),
            res.ghCalls.join('\n'),
        );
        assert.ok(res.ghCalls.some((c) => c.startsWith('gh pr create ') && c.includes('--base dev') && c.includes('--head sync/0.2.0')), res.ghCalls.join('\n'));
        assert.match(res.summary, /Opened sync pull request for 0\.2\.0/);

        // If the verified same-repo sync PR is already open at the exact pushed head, do not push again or open a duplicate PR
        const rerun = runSyncDev(fx, { origin, ghState: { GH_PULLS_JSON: pullJson({ sha: syncHead }) } });
        assert.equal(rerun.status, 0, rerun.log);
        assert.equal(rerun.originRef('refs/heads/sync/0.2.0'), syncHead, 'existing verified sync branch is not rewritten');
        assert.equal(rerun.ghCalls.some((c) => c.startsWith('gh pr create ')), false, 'no duplicate sync PR');
        assert.match(rerun.summary, /Sync pull request already open/);
    } finally {
        rmSync(fx.dir, { recursive: true, force: true });
    }
});

test('sync-dev ignores fork pull request impersonation on sync/<version> and creates a same-repo sync pull request', () => {
    const fx = fixture();
    try {
        const divergedDev = divergeDev(fx);
        const origin = withBareOrigin(fx);

        // An attacker opened a fork PR from attacker/uxor:sync/0.2.0 -> dev
        const forkPr = pullJson({
            url: 'https://github.com/xormania/uxor/pull/777',
            owner: 'attacker',
            repo: 'uxor',
            sha: divergedDev,
        });
        const res = runSyncDev(fx, { origin, ghState: { GH_PULLS_JSON: forkPr } });
        assert.equal(res.status, 0, res.log);
        const syncHead = res.originRef('refs/heads/sync/0.2.0');
        assert.equal(g(origin, 'merge-base', '--is-ancestor', fx.rel2, syncHead), '');
        assert.equal(g(origin, 'merge-base', '--is-ancestor', divergedDev, syncHead), '');
        assert.ok(
            res.ghCalls.some((c) => c.startsWith('gh pr create ') && c.includes('--base dev') && c.includes('--head sync/0.2.0')),
            'creates same-repo sync PR despite attacker fork PR',
        );
        assert.match(res.summary, /Opened sync pull request for 0\.2\.0/);
    } finally {
        rmSync(fx.dir, { recursive: true, force: true });
    }
});

test('sync-dev updates a stale same-repo sync pull request head and fails closed if the pull request head does not match the pushed commit', () => {
    const fx = fixture();
    try {
        const divergedDev = divergeDev(fx);
        const origin = withBareOrigin(fx);

        // Pre-seed origin/sync/0.2.0 at a stale commit that does NOT contain fx.rel2
        g(fx.repo, 'push', '-q', 'origin', `${divergedDev}:refs/heads/sync/0.2.0`);
        assert.equal(g(origin, 'rev-parse', 'refs/heads/sync/0.2.0'), divergedDev);

        // 1. When GitHub updates the open same-repo PR head after our push, sync-dev updates the branch and verifies the exact SHA
        const updated = runSyncDev(fx, { origin, ghState: { GH_OPEN_PR_TRACK_ORIGIN: '1' } });
        assert.equal(updated.status, 0, updated.log);
        const newHead = updated.originRef('refs/heads/sync/0.2.0');
        assert.notEqual(newHead, divergedDev, 'stale sync branch was updated');
        assert.equal(g(origin, 'merge-base', '--is-ancestor', fx.rel2, newHead), '');
        assert.equal(g(origin, 'merge-base', '--is-ancestor', divergedDev, newHead), '');
        assert.equal(updated.ghCalls.some((c) => c.startsWith('gh pr create ')), false, 'no duplicate PR when updating existing same-repo PR');
        assert.match(updated.summary, /Updated sync pull request for 0\.2\.0/);

        // 2. If the open same-repo PR still reports a stale SHA that does not match the pushed merge commit, fail closed
        g(fx.repo, 'push', '-qf', 'origin', `${divergedDev}:refs/heads/sync/0.2.0`);
        const stalePr = pullJson({ sha: divergedDev });
        const mismatch = runSyncDev(fx, { origin, ghState: { GH_PULLS_JSON: stalePr } });
        assert.notEqual(mismatch.status, 0, 'fails closed when existing PR head OID does not match pushed merge commit');
        assert.match(mismatch.log, /did not update to pushed commit/);
    } finally {
        rmSync(fx.dir, { recursive: true, force: true });
    }
});

test('sync-dev refuses to push workflow-touching fallback merges and reports least-privilege guidance on workflow push rejections', () => {
    const fx = fixture();
    try {
        // Add a workflow-modifying release commit on main (0.3.0) while dev diverged
        g(fx.repo, 'checkout', '-qb', 'release/0.3.0', 'main');
        mkdirSync(join(fx.repo, '.github/workflows'), { recursive: true });
        writeFileSync(join(fx.repo, '.github/workflows/ci.yml'), 'name: CI\n');
        writeFileSync(join(fx.repo, 'CHANGELOG.md'), '# Changelog\n\n## [Unreleased]\n\n## [0.3.0]\n\n### Changed\n\n- workflow\n\n## [0.2.0]\n\n### Added\n\n- second\n');
        g(fx.repo, 'add', '-A');
        g(fx.repo, 'commit', '-qm', 'chore(release): 0.3.0');
        g(fx.repo, 'checkout', '-q', 'main');
        g(fx.repo, 'merge', '-q', '--no-ff', 'release/0.3.0', '-m', 'Merge pull request #3: release 0.3.0');
        const rel3 = g(fx.repo, 'rev-parse', 'HEAD');
        divergeDev(fx);
        const origin = withBareOrigin(fx);

        const blocked = runSyncDev(fx, { origin, ghState: { COMMIT: rel3, VERSION: '0.3.0' } });
        assert.notEqual(blocked.status, 0, 'exits non-zero when fallback merge touches .github/workflows/');
        assert.equal(blocked.hasOriginRef('refs/heads/sync/0.3.0'), false, 'does not attempt to push workflow-modifying sync branch');
        assert.equal(blocked.ghCalls.some((c) => c.startsWith('gh pr create ')), false, 'does not attempt to open PR');
        assert.match(blocked.log, /uxor-release-sync.*lacks workflows: write/i);
        assert.match(blocked.summary, /uxor-release-sync.*lacks workflows: write/i);
        assert.match(blocked.summary, /merge origin\/main into dev locally/i);
    } finally {
        rmSync(fx.dir, { recursive: true, force: true });
    }

    // Also verify clear least-privilege reporting when GitHub rejects a push due to missing workflows permission
    const fx2 = fixture();
    try {
        divergeDev(fx2);
        const origin = withBareOrigin(fx2);
        const rejected = runSyncDev(fx2, {
            origin,
            gitPushFailMsg: 'remote: ! [remote rejected] sync/0.2.0 -> sync/0.2.0 (refusing to allow a GitHub App to create or update workflow `.github/workflows/release.yml` without `workflows` permission)',
        });
        assert.notEqual(rejected.status, 0, 'exits non-zero when GitHub rejects push for workflows permission');
        assert.match(rejected.log, /uxor-release-sync intentionally lacks workflows: write/);
        assert.match(rejected.summary, /uxor-release-sync intentionally lacks workflows: write/);
        assert.match(rejected.summary, /merge origin\/main into dev locally/i);
    } finally {
        rmSync(fx2.dir, { recursive: true, force: true });
    }
});
