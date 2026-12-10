// Execute the release workflow's shell where its launcher, evidence, provenance and required verdict meet.
// Network, Docker and browsers are not needed: a failed launcher is stubbed, while its summary and failure tools are real.
// Run: node --test tools/tests/release-checks-workflow.test.mjs
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { stepIn } from './workflow-step.mjs';

const root = fileURLToPath(new URL('../..', import.meta.url));
const file = '.github/workflows/release-checks.yml';
const workflow = readFileSync(join(root, file), 'utf8');
const indent = (line) => line.length - line.trimStart().length;
const unquote = (value) => value.replace(/\s+#.*$/, '').replace(/^(['"])(.*)\1$/, '$2');

function jobText(job, definition = workflow) {
    const lines = definition.split('\n');
    const first = lines.indexOf(`    ${job}:`);
    assert.ok(first >= 0, `missing job ${job}`);
    let end = first + 1;
    while (end < lines.length && !/^ {4}[a-z-]+:\s*$/.test(lines[end])) end++;
    return lines.slice(first, end).join('\n');
}

// Only this workflow's layout: a mapping per step, simple scalar values and multiline run/env/with values.
function steps(job) {
    const lines = jobText(job).split('\n');
    const list = [];
    let step;
    for (let i = lines.indexOf('        steps:') + 1; i < lines.length; i++) {
        const line = lines[i];
        if (/^ {12}- /.test(line)) list.push((step = { env: {}, with: {} }));
        const entry = /^ {12}(?:- | {2})([a-z-]+):\s?(.*)$/.exec(line);
        if (!entry || !step) continue;
        const [, key, value] = entry;
        if (key === 'run' && value.startsWith('|')) {
            const block = [];
            while (i + 1 < lines.length && (!lines[i + 1].trim() || indent(lines[i + 1]) > 14)) block.push(lines[++i]);
            const depth = Math.min(...block.filter((l) => l.trim()).map(indent));
            step.run = block.map((l) => l.slice(depth)).join('\n');
        } else if (key === 'with' || key === 'env') {
            while (i + 1 < lines.length && (!lines[i + 1].trim() || indent(lines[i + 1]) > 14)) {
                const item = /^ {18}([A-Za-z_][A-Za-z0-9_-]*):\s*(.*)$/.exec(lines[++i]);
                if (item) step[key][item[1]] = unquote(item[2]);
            }
        } else step[key] = unquote(value);
    }
    return list;
}

// Evaluate the scalar/boolean subset used by these conditions and checkout references. Unknown syntax fails closed.
function expressionValue(condition, context = {}, failed = false) {
    const expression = condition.replace(/^\$\{\{\s*|\s*\}\}$/g, '')
        .replace(/\b(success|failure|always|cancelled)\(\)/g, (_, name) => JSON.stringify({ success: !failed, failure: failed, always: true, cancelled: false }[name]))
        .replace(/\b(?:steps|github|needs|matrix|inputs)\.[A-Za-z0-9_.-]+/g, (path) => JSON.stringify(path.split('.').reduce((value, part) => value?.[part], context) ?? ''));
    const operators = expression.replace(/'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*"|\b(?:true|false|[0-9]+)\b/g, '');
    assert.match(operators, /^[\s!<>=&|().-]*$/, `unsupported condition ${condition}`);
    return Function(`return (${expression});`)();
}

function holds(condition, context = {}, failed = false) {
    if (!condition) return !failed;
    const explicitStatus = /\b(?:success|failure|always|cancelled)\(\)/.test(condition);
    return (explicitStatus || !failed) && Boolean(expressionValue(condition, context, failed));
}

function scratch(t) {
    const dir = mkdtempSync(join(tmpdir(), 'release-checks-workflow-'));
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    const bin = join(dir, 'bin');
    const temp = join(dir, 'temp');
    mkdirSync(bin);
    mkdirSync(temp);
    return { dir, bin, temp };
}

function shell(script, fx, extra = {}) {
    return spawnSync('bash', ['--noprofile', '--norc', '-eo', 'pipefail', '-c', script], {
        cwd: fx.dir,
        encoding: 'utf8',
        env: { PATH: `${fx.bin}:${process.env.PATH}`, RUNNER_TEMP: fx.temp, ...extra },
    });
}

function executable(fx, name, script) {
    writeFileSync(join(fx.bin, name), `#!/usr/bin/env bash\n${script}\n`);
    chmodSync(join(fx.bin, name), 0o755);
}

const result = (outcome, outputs = {}) => ({ outcome, conclusion: outcome, outputs });

test('a launcher failure retains its exit status and error, and missing browser evidence fails closed', (t) => {
    const fx = scratch(t);
    const error = 'Error: Project(s) "unknown-project" not found.';
    const stub = `echo '${error}' >&2\nexit 37`;
    executable(fx, 'node', stub);
    executable(fx, 'npx', stub);
    const launch = shell(stepIn(workflow, 'checks', 'tests').run, fx, { RELEASE_RUNNER: join(fx.dir, 'release-runner.mjs') });
    assert.equal(launch.status, 37, launch.stdout + launch.stderr);
    assert.match(launch.stdout + launch.stderr, /unknown-project/);

    const report = join(fx.dir, 'playwright-results/results.json');
    const output = join(fx.temp, 'summary-output');
    const summary = spawnSync(process.execPath, [join(root, 'tools/ci/playwright-summary.mjs'), report], {
        cwd: fx.dir, encoding: 'utf8', env: { PATH: process.env.PATH, TESTS_OUTCOME: 'failure', GITHUB_OUTPUT: output },
    });
    assert.equal(summary.status, 2, summary.stdout + summary.stderr);
    assert.equal(existsSync(report), false, 'no fabricated browser report');
    const browserAttempts = JSON.parse(readFileSync(join(fx.dir, 'playwright-results/failed-attempts.json'), 'utf8'));
    assert.equal(browserAttempts.status, 'missing');
    assert.equal(browserAttempts.counts, null, 'missing evidence is not measured zero failures');
    assert.deepEqual(browserAttempts.attempts, []);
});

test('missing structural evidence remains fatal, and required evidence and browser steps cannot be tolerated', (t) => {
    const fx = scratch(t);
    const check = steps('checks');
    for (const id of ['tests', 'evidence', 'results', 'properties']) {
        assert.notEqual(check.find((step) => step.id === id)?.['continue-on-error'], 'true', `${id} must remain fatal`);
    }
    const evidence = spawnSync(process.execPath, [join(root, 'tools/ci/release-evidence.mjs'), '--project', 'release', join(fx.dir, 'missing.json')], { encoding: 'utf8' });
    assert.equal(evidence.status, 1, evidence.stdout + evidence.stderr);
});

test('release checks run suite, production image, and cross-browser engines unconditionally fresh with no reuse skips', () => {
    assert.doesNotMatch(jobText('checks'), /^ {8}if:/m, 'checks has no skip condition');
    assert.doesNotMatch(jobText('prod-image'), /^ {8}if:/m, 'prod-image has no skip condition');
    assert.doesNotMatch(jobText('prod-image'), /\breuse\b/, 'prod-image never borrows a prior pass');
    assert.match(jobText('engines'), /^ {8}if: github\.event_name == 'pull_request'$/m, 'engines runs fresh on every PR into main');
    assert.match(jobText('engines'), /browser: \[firefox, webkit\]/);
});

test('the required verdict fails closed whenever any fresh release lane fails or is skipped', (t) => {
    const fx = scratch(t);
    const verdict = steps('verdict').find((step) => step.id === 'decide');
    for (const [event, changed, suite, complete, image, engines, expected] of [
        ['daily', 'success', 'success', 'success', 'success', 'skipped', 0],
        ['daily', 'success', 'failure', 'skipped', 'success', 'skipped', 1],
        ['daily', 'success', 'skipped', 'skipped', 'success', 'skipped', 1],
        ['daily', 'success', 'success', 'success', 'failure', 'skipped', 1],
        ['daily', 'success', 'success', 'success', 'cancelled', 'skipped', 1],
        ['daily', 'success', 'success', 'success', 'skipped', 'skipped', 1],
        ['daily', 'failure', 'skipped', 'skipped', 'skipped', 'skipped', 1],
        ['workflow_dispatch', 'success', 'success', 'success', 'success', 'skipped', 0],
        ['workflow_dispatch', 'success', 'skipped', 'skipped', 'skipped', 'skipped', 1],
        ['pull_request', 'success', 'success', 'success', 'success', 'success', 0],
        ['pull_request', 'success', 'failure', 'skipped', 'success', 'success', 1],
        ['pull_request', 'success', 'skipped', 'skipped', 'success', 'success', 1],
        ['pull_request', 'success', 'success', 'success', 'failure', 'success', 1],
        ['pull_request', 'success', 'success', 'success', 'skipped', 'success', 1],
        ['pull_request', 'success', 'success', 'success', 'success', 'failure', 1],
        ['pull_request', 'success', 'success', 'success', 'success', 'skipped', 1],
        ['pull_request', 'success', 'success', 'failure', 'success', 'success', 1],
        ['pull_request', 'failure', 'skipped', 'skipped', 'skipped', 'skipped', 1],
    ]) {
        const out = shell(verdict.run, fx, {
            EVENT: event, CHANGED: changed, SUITE: suite, COMPLETE: complete, PROD_IMAGE: image, ENGINES: engines,
        });
        assert.equal(out.status, expected, `${event}/${changed}/suite=${suite}/complete=${complete}/image=${image}/engines=${engines}: ${out.stdout}${out.stderr}`);
    }
    assert.match(jobText('verdict'), /^ {8}name: \$\{\{ github\.event_name == 'pull_request' && 'Release checks' \|\| /m, 'only the pull request publishes Release checks');
});

test('the verdict and the daily issue wait for the production image and read its result', () => {
    for (const job of ['verdict', 'issue']) {
        const text = jobText(job);
        const needs = /^ {8}needs:\s*\[([^\]]*)\]/m.exec(text)?.[1].split(',').map((name) => name.trim()) ?? [];
        assert.ok(needs.includes('prod-image'), `${job} needs prod-image: ${needs.join(', ')}`);
        assert.match(text, /^\s+PROD_IMAGE:\s*\$\{\{\s*needs\.prod-image\.result\s*\}\}\s*$/m, `${job} reads needs.prod-image.result as PROD_IMAGE`);
    }
});

test('the daily issue reports a failed production image, and closes only when all checks succeeded', (t) => {
    const issue = steps('issue').find((step) => step.run);
    for (const [image, closed, reported] of [
        ['success', true, false],
        ['failure', false, true],
        ['cancelled', false, true],
        ['skipped', false, true],
    ]) {
        const fx = scratch(t);
        executable(fx, 'gh', `echo "$*" >> "${join(fx.dir, 'gh.log')}"\nif [ "$1 $2" = "issue list" ]; then echo 7; fi`);
        const out = shell(issue.run, fx, { REPO: 'owner/repo', CHANGED: 'success', RESULT: 'success', COMPLETE: 'success', PROD_IMAGE: image, COMMIT: 'abc1234', RUN_URL: 'https://example.test/run' });
        assert.equal(out.status, 0, `${image}: ${out.stdout}${out.stderr}`);
        const calls = existsSync(join(fx.dir, 'gh.log')) ? readFileSync(join(fx.dir, 'gh.log'), 'utf8') : '';
        assert.equal(/^issue close 7\b/m.test(calls), closed, `production image ${image}: the issue ${closed ? 'is' : 'is not'} closed; gh calls:\n${calls}`);
        assert.equal(/^issue comment 7\b/m.test(calls), reported, `production image ${image}: the open issue ${reported ? 'gets' : 'gets no'} comment; gh calls:\n${calls}`);
    }
});

test('the schedule only starts the daily run on dev, and nothing else runs on it', () => {
    const start = steps('start');
    assert.equal(start.length, 1);
    assert.match(start[0].run, /^gh workflow run release-checks\.yml --repo "\$REPO" --ref dev -f daily=true$/);
    assert.doesNotMatch(jobText('start'), /actions\/checkout/);
    for (const job of ['changed', 'verdict']) {
        const condition = jobText(job).match(/^        if: (.*)$/m)[1];
        assert.equal(holds(condition, { github: { event_name: 'schedule' } }), false, `${job} does not run on the schedule`);
    }
    const issue = jobText('issue').match(/^        if: (.*)$/m)[1];
    const needs = { changed: { result: 'success' }, checks: { result: 'failure' }, complete: { result: 'skipped' }, 'prod-image': { result: 'success' } };
    for (const [event, daily, ref, expected] of [
        ['workflow_dispatch', true, 'refs/heads/dev', true],
        ['workflow_dispatch', true, 'refs/heads/feature', false],
        ['workflow_dispatch', false, 'refs/heads/dev', false],
        ['schedule', '', 'refs/heads/main', false],
        ['pull_request', '', 'refs/pull/7/merge', false],
    ]) {
        assert.equal(holds(issue, { github: { event_name: event, ref }, inputs: { daily }, needs }), expected, `issue: ${event}/${daily}/${ref}`);
    }
});

test('the matrix cannot publish baselines until all lanes and their frozen checkout succeeded', (t) => {
    assert.match(jobText('checks'), /fail-fast: false/);
    assert.match(jobText('checks'), /lane: \[release, dark, harsh\]/);
    assert.match(jobText('checks'), /RELEASE_LANE: \$\{\{ matrix.lane \}\}/);
    assert.doesNotMatch(jobText('checks'), /name: release-(?:checks-(?:pr-)?passed|baseline)/);
    const complete = jobText('complete').match(/^        if: (.*)$/m)[1];
    for (const state of ['success', 'failure', 'cancelled', 'skipped']) {
        assert.equal(holds(complete, { needs: { checks: { result: state } } }), state === 'success');
    }
    for (const lane of ['release', 'dark', 'harsh']) {
        const properties = steps('checks').find((step) => step.id === 'properties');
        assert.equal(holds(properties.if, { matrix: { lane }, steps: { start: result('success') } }), lane === 'release', 'PHP properties run once');
    }
    const verdict = steps('verdict').find((step) => step.id === 'decide');
    const fx = scratch(t);
    for (const state of ['failure', 'skipped', 'cancelled']) {
        const out = shell(verdict.run, fx, { EVENT: 'pull_request', CHANGED: 'success', SUITE: 'success', COMPLETE: state, PROD_IMAGE: 'success', ENGINES: 'success' });
        assert.equal(out.status, 1, 'no required pass without aggregate completion');
    }
    assert.equal(steps('complete').find((step) => step.id === 'provenance')['continue-on-error'], undefined);
    const record = steps('complete').find((step) => step.with.name === 'release-baseline');
    assert.ok(record.if.includes('success()'));
    assert.equal(record['continue-on-error'], undefined);
    for (const step of steps('checks').filter((step) => step.uses?.includes('upload-artifact'))) {
        assert.ok(step.with.name.includes('${{ matrix.lane }}'), 'concurrent lanes have distinct artifacts');
    }
});

test('Monthly runs for non-draft same-repository release branches (including synchronize) and uses the development baseline', (t) => {
    const monthly = readFileSync(join(root, '.github/workflows/monthly.yml'), 'utf8');
    assert.match(monthly, /^ {4}pull_request:\n {8}types: \[opened, synchronize, reopened, ready_for_review\]\n {8}branches: \[main\]/m);
    const check = jobText('eligible', monthly);
    const condition = check.match(/^ {8}if: (.*)$/m)[1];
    const eligibility = stepIn(monthly, 'eligible', 'select');
    assert.ok(eligibility?.run, 'the central eligibility decision can be exercised');
    assert.doesNotMatch(check, /actions: write|actions\/checkout/, 'eligibility reads only the event');

    const fx = scratch(t);
    const output = join(fx.temp, 'monthly-output');
    for (const [event, branch, repo, draft, eligible] of [
        ['pull_request', 'dev', 'example/project', false, true],
        ['pull_request', 'dev', 'example/project', true, false],
        ['pull_request', 'release/0.3.5', 'example/project', false, true],
        ['pull_request', 'release/0.3.5', 'example/project', true, false],
        ['pull_request', 'release-0.3.5', 'example/project', false, false],
        ['pull_request', 'topic/release-0.3.5', 'example/project', false, false],
        ['pull_request', 'release/0.3.5', 'fork/project', false, false],
        ['pull_request', 'dev', 'fork/project', false, false],
        ['pull_request', 'maintenance', 'example/project', false, false],
        ['pull_request', 'automation/release/0.3.5', 'example/project', false, false],
        ['pull_request', 'release/v0.3.5', 'example/project', false, false],
        ['pull_request', 'release/0.3.5-rc.1', 'example/project', false, false],
        ['pull_request', 'release-0.3.5/follow-up', 'example/project', false, false],
        ['workflow_dispatch', 'maintenance', 'example/project', false, true],
        ['schedule', 'main', 'example/project', false, false],
    ]) {
        const label = `${event}/${branch}/${repo}/draft=${draft}`;
        const github = { event_name: event, head_ref: branch, ref_name: branch, repository: 'example/project', event: { pull_request: { draft, head: { repo: { full_name: repo } } } } };
        writeFileSync(output, '');
        if (holds(condition, { github })) {
            const out = shell(eligibility.run, fx, {
                EVENT: event, BRANCH: branch, GITHUB_OUTPUT: output,
            });
            assert.equal(out.status, 0, `${label}: ${out.stdout}${out.stderr}`);
        }
        assert.equal(/^run=true$/m.test(readFileSync(output, 'utf8')), eligible, label);
    }

    for (const job of ['php', 'browsers', 'report']) {
        const text = jobText(job, monthly);
        assert.match(text, /^ {8}needs: .*\beligible\b/m, `${job} waits on the same eligibility decision`);
        assert.match(text, /needs\.eligible\.outputs\.run == 'true'/, `${job} uses the decision`);
    }
    const report = jobText('report', monthly);
    const baseline = report.match(/^ {18}REF: (.*)$/m)[1];
    assert.equal(expressionValue(baseline, { github: { event_name: 'pull_request', head_ref: 'release/0.3.5', ref_name: '270/merge' } }), 'dev');
    assert.equal(expressionValue(baseline, { github: { event_name: 'workflow_dispatch', ref_name: 'my-branch' } }), 'my-branch');
});

test('checkout provenance must match the frozen target before the workflow exposes a tested revision', (t) => {
    const fx = scratch(t);
    const actual = 'a'.repeat(40);
    executable(fx, 'git', `echo '${actual}'`);
    const provenance = stepIn(workflow, 'checks', 'provenance');
    const output = join(fx.temp, 'environment');
    for (const resolved of [actual, 'b'.repeat(40)]) {
        writeFileSync(output, '');
        const run = shell(provenance.run, fx, { RESOLVED_SHA: resolved, RESOLVED_REF: 'dev', GITHUB_ENV: output });
        if (resolved === actual) {
            assert.equal(run.status, 0, run.stdout + run.stderr);
            const values = Object.fromEntries(readFileSync(output, 'utf8').trim().split('\n').map((line) => line.split('=')));
            assert.deepEqual(values, { TESTED_SHA: actual, TESTED_REF: 'dev', RESOLVED_SHA: resolved, RESOLVED_REF: 'dev' });
        } else {
            assert.equal(run.status, 1, run.stdout + run.stderr);
            assert.match(run.stdout + run.stderr, /differs from resolved target/);
            assert.equal(readFileSync(output, 'utf8'), '', 'a mismatched checkout gets no tested revision');
        }
    }
});

for (const job of ['checks', 'engines', 'complete']) test(`${job} checkout trust rejects a substituted resolver revision and a moving dev head before executing target code`, (t) => {
    const fx = scratch(t);
    const git = (...args) => {
        const run = spawnSync('git', args, { cwd: fx.dir, encoding: 'utf8', env: { PATH: process.env.PATH } });
        assert.equal(run.status, 0, run.stdout + run.stderr);
        return run.stdout.trim();
    };
    git('init', '--initial-branch=dev');
    const commit = (text) => {
        writeFileSync(join(fx.dir, 'candidate.txt'), `${text}\n`);
        git('add', 'candidate.txt');
        git('-c', 'user.name=Local proof', '-c', 'user.email=proof@example.invalid', 'commit', '-m', 'test: candidate revision');
        return git('rev-parse', 'HEAD');
    };
    const eventSha = commit('reviewed event revision');
    git('checkout', '-b', 'outside-maintained-branch');
    const substitutedSha = commit('resolver-selected code outside the maintained branch');
    git('checkout', 'dev');
    const advancedDev = commit('dev advanced after target resolution');
    const checkout = steps(job).find((step) => step.id === 'checkout');
    const provenance = stepIn(workflow, job, 'provenance');
    const output = join(fx.temp, 'environment');
    const executed = join(fx.dir, 'target-executed');

    assert.equal(checkout.with.ref, '${{ github.sha }}', 'no event checks out a branch name');
    if (job === 'checks') assert.equal(checkout.with['sparse-checkout'], undefined, 'release-only specs and helpers require the full target checkout');
    for (const [name, event, resolved, expectedCheckout, expectedStatus] of [
        ['daily run cannot substitute another commit', 'workflow_dispatch', substitutedSha, eventSha, 1],
        ['daily run cannot be moved to an advanced dev', 'workflow_dispatch', advancedDev, eventSha, 1],
        ['pull request cannot substitute another commit', 'pull_request', substitutedSha, eventSha, 1],
        ['daily run retains its immutable event', 'workflow_dispatch', eventSha, eventSha, 0],
        ['pull request retains its immutable event', 'pull_request', eventSha, eventSha, 0],
    ]) {
        const ref = expressionValue(checkout.with.ref, {
            github: { event_name: event, sha: eventSha },
            needs: { changed: { outputs: { ref: resolved } } },
        });
        git('checkout', '--detach', ref);
        const actual = git('rev-parse', 'HEAD');
        writeFileSync(output, '');
        rmSync(executed, { force: true });
        const checked = shell(`${provenance.run}\nprintf 'target command ran\\n' > target-executed`, fx, {
            RESOLVED_SHA: resolved, RESOLVED_REF: event === 'workflow_dispatch' ? 'dev' : 'event', GITHUB_ENV: output,
        });
        assert.equal(checked.status, expectedStatus, `${name}: ${checked.stdout}${checked.stderr}`);
        assert.equal(actual, expectedCheckout, name);
        assert.equal(existsSync(executed), expectedStatus === 0, name);
        if (expectedStatus) {
            assert.match(checked.stdout + checked.stderr, /differs from resolved target/, name);
            assert.equal(readFileSync(output, 'utf8'), '', `${name}: no false tested revision is exported`);
        }
    }
});

test('issue classification names the first causal failure without turning advisory failures into failures', async () => {
    const { classifyFailure } = await import('../ci/release-failure.mjs');
    const check = steps('checks');
    const name = (id) => check.find((step) => step.id === id).name;
    const failed = result('failure');
    const passed = result('success');
    const advisory = { outcome: 'failure', conclusion: 'success' };
    for (const [context, status, category, id] of [
        [{ start: failed, tests: result('skipped'), results: failed }, 'not-reached', 'setup failure', 'start'],
        [{ tests: failed, evidence: failed, results: failed }, 'missing', 'Playwright invocation failure (report unavailable)', 'tests'],
        [{ tests: failed, evidence: passed, results: result('success', { failed: '1' }) }, 'valid', 'browser test failure', 'tests'],
        [{ tests: passed, evidence: failed, results: passed }, 'valid', 'incomplete release evidence', 'evidence'],
        [{ tests: passed, evidence: passed, properties: failed, results: passed }, 'valid', 'PHP property failure', 'properties'],
        [{ tests: passed, results: failed }, 'invalid', 'missing or invalid browser evidence', 'results'],
        [{ tests: passed, evidence: passed, properties: passed, results: passed, timings: advisory }, 'valid', '', null],
    ]) {
        assert.deepEqual(classifyFailure(context, status), { category, step: id ? name(id) : '' });
    }
});

test('issue classification CLI preserves unavailable counts and exports only its category and causal step', (t) => {
    const fx = scratch(t);
    const output = join(fx.temp, 'classification-output');
    const run = spawnSync(process.execPath, [join(root, 'tools/ci/release-failure.mjs')], {
        cwd: fx.dir, encoding: 'utf8', env: {
            PATH: process.env.PATH, GITHUB_OUTPUT: output, REPORT_STATUS: 'missing',
            RELEASE_STEPS: JSON.stringify({ tests: result('failure'), evidence: result('failure'), results: result('failure') }),
        },
    });
    assert.equal(run.status, 0, run.stdout + run.stderr);
    const data = JSON.parse(readFileSync(join(fx.dir, 'playwright-results/release-failure.json'), 'utf8'));
    assert.equal(data.category, 'Playwright invocation failure (report unavailable)');
    assert.equal(data.step, 'Playwright (release checks)');
    assert.equal(data.counts, undefined, 'classification does not manufacture browser measurements');
    const exported = Object.fromEntries(readFileSync(output, 'utf8').trim().split('\n').map((line) => line.split('=')));
    assert.deepEqual(exported, { category: data.category, step: data.step });
});

test('a valid report with a global error and no failed test does not claim a browser test failure', (t) => {
    const fx = scratch(t);
    mkdirSync(join(fx.dir, 'playwright-results'));
    const error = 'Error: Global setup failed before any browser test';
    writeFileSync(join(fx.dir, 'playwright-results/results.json'), JSON.stringify({
        config: { version: '1.58.2', rootDir: fx.dir, projects: [{ name: 'release' }, { name: 'release-dark' }, { name: 'release-harsh' }] },
        suites: [],
        errors: [{ message: error }],
        stats: { expected: 0, skipped: 0, unexpected: 0, flaky: 0 },
    }));
    const summaryOutput = join(fx.temp, 'summary-output');
    const summary = spawnSync(process.execPath, [join(root, 'tools/ci/playwright-summary.mjs'), 'playwright-results/results.json'], {
        cwd: fx.dir, encoding: 'utf8', env: { PATH: process.env.PATH, TESTS_OUTCOME: 'failure', GITHUB_OUTPUT: summaryOutput },
    });
    assert.equal(summary.status, 0, summary.stdout + summary.stderr);
    const outputs = Object.fromEntries(readFileSync(summaryOutput, 'utf8').trim().split('\n').map((line) => line.split('=')));
    assert.equal(outputs.status, 'valid');
    assert.equal(outputs.failed, '0');
    const attempts = JSON.parse(readFileSync(join(fx.dir, 'playwright-results/failed-attempts.json'), 'utf8'));
    assert.deepEqual(attempts.attempts, []);
    assert.deepEqual(attempts.globalErrors, [error]);
    assert.deepEqual(attempts.counts, { passed: 0, failed: 0, flaky: 0, skipped: 0 });

    const classified = spawnSync(process.execPath, [join(root, 'tools/ci/release-failure.mjs')], {
        cwd: fx.dir, encoding: 'utf8', env: {
            PATH: process.env.PATH, REPORT_STATUS: outputs.status,
            RELEASE_STEPS: JSON.stringify({ tests: result('failure'), evidence: result('failure'), results: result('success', outputs) }),
        },
    });
    assert.equal(classified.status, 0, classified.stdout + classified.stderr);
    const failure = JSON.parse(readFileSync(join(fx.dir, 'playwright-results/release-failure.json'), 'utf8'));
    assert.deepEqual(failure, { category: 'Playwright run failure (no failed test reported)', step: 'Playwright (release checks)' });
});

test("the release pull request plans its own number on its merge commit, after What to check's checkout", (t) => {
    const job = steps('changed');
    const checkout = job.findIndex((step) => step.uses?.startsWith('actions/checkout@'));
    const rehearsal = job.findIndex((step) => /tools\/release-plan\.sh\b[^\n]*--expect\b/.test(step.run ?? ''));
    assert.ok(checkout >= 0, 'What to check checks out the pull request');
    assert.ok(rehearsal >= 0, "What to check runs tools/release-plan.sh --expect on the pull request's merge commit");
    assert.ok(rehearsal > checkout, 'the plan runs after the checkout it reads');
    const step = job[rehearsal];
    assert.doesNotMatch(step.run, /\$\{\{/, 'the script reads GitHub values from its environment, not from expressions');

    const merge = 'c0ffee'.repeat(6) + 'c0ff';
    const github = (event, headRef) => ({
        event_name: event, head_ref: headRef, sha: merge, event: { pull_request: { head: { ref: headRef } } },
    });
    for (const event of ['push', 'schedule', 'workflow_dispatch']) {
        assert.equal(holds(step.if, { github: github(event, '') }), false, `the plan expects no number on ${event}`);
    }
    const planner = String.raw`printf '%s\n' "$*" >> "$PLAN_CALLS"
version= ref= notes=
while [ $# -gt 0 ]; do
    case "$1" in --expect) version=$2; shift ;; --ref) ref=$2; shift ;; --notes-dir) notes=$2; shift ;; esac
    shift
done
if [ -n "$notes" ] && [ -n "$version" ]; then mkdir -p "$notes" && echo '- notes' > "$notes/$version.md"; fi
[ -z "$version" ] || echo "$version $ref untagged"`;
    const plan = (headRef) => {
        const fx = scratch(t);
        mkdirSync(join(fx.dir, 'tools'));
        writeFileSync(join(fx.dir, 'tools/release-plan.sh'), `#!/usr/bin/env bash\n${planner}\n`);
        chmodSync(join(fx.dir, 'tools/release-plan.sh'), 0o755);
        const calls = join(fx.temp, 'plan-calls');
        const context = { github: github('pull_request', headRef) };
        if (!holds(step.if, context)) return { ran: false, calls: '' };
        const env = Object.fromEntries(Object.entries(step.env).map(([name, value]) =>
            [name, /^\$\{\{.*\}\}$/.test(value) ? String(expressionValue(value, context)) : value]));
        const run = shell(step.run, fx, {
            ...env, GITHUB_SHA: merge, GITHUB_HEAD_REF: headRef, GITHUB_EVENT_NAME: 'pull_request', PLAN_CALLS: calls,
        });
        assert.equal(run.status, 0, `the step for ${headRef}: ${run.stdout}${run.stderr}`);
        return { ran: true, calls: existsSync(calls) ? readFileSync(calls, 'utf8') : '' };
    };

    for (const version of ['0.3.6', '1.2.3']) {
        const release = plan(`release/${version}`);
        assert.ok(release.ran, `the step runs on the pull request of release/${version}`);
        const expecting = release.calls.split('\n').filter((line) => /(^|\s)--expect(\s|=)/.test(line));
        assert.equal(expecting.length > 0, true, `the planner is run with --expect: ${release.calls}`);
        for (const line of expecting) {
            const number = new RegExp(`(^|\\s)--expect(\\s|=)${version.replaceAll('.', '\\.')}(\\s|$)`);
            assert.match(line, number, `the number is release/${version}'s: ${line}`);
            assert.match(line, new RegExp(`(^|\\s)--ref(\\s|=)${merge}(\\s|$)`), `the ref is the merge commit: ${line}`);
        }
    }
    for (const headRef of ['dev', 'feature/release-notes']) {
        const other = plan(headRef);
        assert.doesNotMatch(other.calls, /--expect/, `no number is expected for ${headRef}`);
    }
});
