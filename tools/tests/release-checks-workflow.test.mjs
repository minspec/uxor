// Execute the release workflow's shell where its launcher, evidence and required verdict meet. Network, Docker and
// browsers are not needed: a failed launcher is stubbed, while its summary and diagnosis adapters are real tools.
// Run: node --test tools/tests/release-checks-workflow.test.mjs
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { chmodSync, copyFileSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { stepIn } from '../ci/step-attempts.mjs';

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
const context = (tests, outputs = {}) => ({
    github: { event_name: 'schedule' },
    steps: { tests: result(tests), results: result(outputs.status === 'valid' ? 'success' : 'failure', outputs), tested: result('success') },
});

test('a launcher failure retains its exit status and error, and missing browser evidence produces a captured-step diagnosis', (t) => {
    const fx = scratch(t);
    const error = 'Error: Project(s) "unknown-project" not found.';
    const stub = `echo '${error}' >&2\nexit 37`;
    executable(fx, 'node', stub);
    executable(fx, 'npx', stub);
    const launch = shell(stepIn(workflow, 'checks', 'tests').run, fx, { RELEASE_RUNNER: join(fx.dir, 'release-runner.mjs') });
    assert.equal(launch.status, 37, launch.stdout + launch.stderr);
    assert.match(launch.stdout + launch.stderr, /unknown-project/);
    assert.match(readFileSync(join(fx.temp, 'jev-tests.log'), 'utf8'), /unknown-project/);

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

    const attempts = join(fx.temp, 'release-step-attempts.json');
    const capture = steps('checks').find((step) => step.id === 'step-attempts');
    const adapter = spawnSync('bash', ['--noprofile', '--norc', '-eo', 'pipefail', '-c', capture.run], {
        cwd: root, encoding: 'utf8', env: {
            PATH: process.env.PATH, RUNNER_TEMP: fx.temp, GITHUB_JOB: 'checks',
            RELEASE_STEPS: JSON.stringify({ tests: result('failure') }),
        },
    });
    assert.equal(adapter.status, 0, adapter.stderr);
    const data = JSON.parse(readFileSync(attempts, 'utf8'));
    assert.equal(data.attempts.length, 1);
    assert.equal(data.attempts[0].testId, 'checks::tests');
    assert.match(data.attempts[0].error, /unknown-project/);
    assert.match(data.attempts[0].error, /Command:/);
});

test('diagnosis selects browser attempts or the failed launcher log, and stays advisory without a secret', () => {
    const diagnosis = steps('checks').filter((step) => step.uses?.endsWith('/jev-diagnosis'));
    const browser = diagnosis.find((step) => step.with.attempts?.endsWith('playwright-results/failed-attempts.json'));
    const captured = diagnosis.find((step) => step !== browser);
    const capture = steps('checks').find((step) => step.id === 'step-attempts');
    assert.ok(browser, 'browser-attempt diagnosis remains present');
    assert.ok(captured, 'a failed launcher without browser attempts can be diagnosed');
    assert.equal(capture.env.RELEASE_STEPS, '${{ toJSON(steps) }}');
    assert.equal(capture['continue-on-error'], 'true');
    assert.equal(captured.with.attempts, '${{ runner.temp }}/release-step-attempts.json');
    for (const step of diagnosis) {
        assert.equal(step['continue-on-error'], 'true');
        assert.ok(Number(step['timeout-minutes']) > 0 && Number(step['timeout-minutes']) <= 3);
    }
    assert.doesNotMatch(jobText('checks'), /\bsecrets\s*(?:\.|\[)/);
    for (const [name, tests, outputs, failed, expected] of [
        ['configuration failed before a report', 'failure', { status: 'missing' }, true, [false, true]],
        ['failed browser test', 'failure', { status: 'valid', failed: '1', flaky: '0' }, true, [true, false]],
        ['retry-recovered browser test', 'success', { status: 'valid', failed: '0', flaky: '1' }, false, [true, false]],
        ['complete pass', 'success', { status: 'valid', failed: '0', flaky: '0' }, false, [false, false]],
        ['setup failure before tests', 'skipped', { status: 'not-reached' }, true, [false, true]],
    ]) {
        const ctx = context(tests, outputs);
        ctx.steps['step-attempts'] = result(holds(capture.if, ctx, failed) ? 'success' : 'skipped');
        assert.deepEqual([holds(browser.if, ctx, failed), holds(captured.if, ctx, failed)], expected, name);
    }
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

test('the required verdict rejects a failed or skipped suite, production image and target resolution, retaining only the trusted skips', (t) => {
    const fx = scratch(t);
    const verdict = steps('verdict').find((step) => step.id === 'decide');
    // the production image runs when the suite does (needs.changed.outputs.run == 'true'): it must have succeeded then;
    // where the suite is trusted to be skipped it is skipped too, which passes, and a failed or cancelled one never does
    for (const [event, changed, run, suite, image, expected] of [
        ['daily', 'success', 'true', 'success', 'success', 0],
        ['daily', 'success', 'true', 'failure', 'success', 1],
        ['daily', 'success', 'true', 'skipped', 'success', 1],
        ['daily', 'success', 'true', 'success', 'failure', 1],
        ['daily', 'success', 'true', 'success', 'cancelled', 1],
        ['daily', 'success', 'true', 'success', 'skipped', 1],
        ['daily', 'success', 'true', 'success', '', 1],
        ['daily', 'failure', '', 'skipped', 'skipped', 1],
        ['daily', 'success', 'false', 'skipped', 'skipped', 0],
        ['daily', 'success', 'false', 'skipped', 'failure', 1],
        ['daily', 'success', 'false', 'skipped', 'cancelled', 1],
        ['workflow_dispatch', 'success', 'false', 'skipped', 'skipped', 1],
        ['workflow_dispatch', 'success', 'true', 'success', 'success', 0],
        ['workflow_dispatch', 'success', 'true', 'success', 'failure', 1],
        ['schedule', 'success', 'false', 'skipped', 'skipped', 1],
        ['pull_request', 'success', 'true', 'success', 'success', 0],
        ['pull_request', 'success', 'true', 'failure', 'success', 1],
        ['pull_request', 'success', 'true', 'skipped', 'success', 1],
        ['pull_request', 'success', 'true', 'success', 'failure', 1],
        ['pull_request', 'success', 'true', 'success', 'skipped', 1],
        ['pull_request', 'success', 'false', 'skipped', 'skipped', 0],
        ['pull_request', 'success', 'false', 'skipped', 'failure', 1],
        ['pull_request', 'failure', 'false', 'skipped', 'skipped', 1],
    ]) {
        const out = shell(verdict.run, fx, { EVENT: event, CHANGED: changed, RUN: run, SUITE: suite, COMPLETE: 'success', PROD_IMAGE: image, ENGINES: 'pass' });
        assert.equal(out.status, expected, `${event}/${changed}/${run}/suite ${suite}/production image ${image || 'no result'}: ${out.stdout}${out.stderr}`);
    }
    // a release pull request also needs a Firefox and WebKit pass on its head (CI defers them on pushes): without one it
    // fails, the suite passed or trusted to be skipped; the daily and manual runs do not look for one
    for (const [run, suite, image] of [['true', 'success', 'success'], ['false', 'skipped', 'skipped']]) {
        for (const [engines, started] of [['', ''], ['missing: engines: no_evidence: no marker', 'dispatched'], ['missing: engines: no_evidence: no marker', '']]) {
            const out = shell(verdict.run, fx, { EVENT: 'pull_request', CHANGED: 'success', RUN: run, SUITE: suite, COMPLETE: 'success', PROD_IMAGE: image, ENGINES: engines, START: started, BRANCH: 'dev' });
            assert.equal(out.status, 1, `pull request, run ${run}, engines '${engines}'`);
            assert.match(out.stdout + out.stderr, /no Firefox\/WebKit pass for this release's head: .*re-run Release checks when it passes/);
            if (started === 'dispatched') assert.match(out.stdout + out.stderr, /started a Firefox and WebKit run on dev/);
            if (engines && !started) assert.match(out.stdout + out.stderr, /could not start one/);
        }
    }
    // the daily and manual runs do not look for one: they publish under their own names (Release checks (daily), Release
    // checks (manual)), never the one main's ruleset requires, so their pass cannot stand in for the pull request's
    for (const event of ['daily', 'workflow_dispatch']) {
        const out = shell(verdict.run, fx, { EVENT: event, CHANGED: 'success', RUN: 'true', SUITE: 'success', COMPLETE: 'success', PROD_IMAGE: 'success', ENGINES: '' });
        assert.equal(out.status, 0, `${event}: no engines requirement`);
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

test('the release image has a direct build fallback unless a same-repository pull request produces verified evidence', (t) => {
    const fx = scratch(t);
    const image = steps('prod-image');
    const reuse = image.find((step) => step.id === 'reuse');
    const docker = image.filter((step) => /docker\/setup-buildx-action/.test(step.uses ?? '') || ['build', 'prod-image'].includes(step.id));
    assert.equal(docker.length, 3);
    assert.ok(holds(reuse.if, { github: { event_name: 'pull_request', repository: 'example/repo', event: { pull_request: { head: { repo: { full_name: 'example/repo' } } } } } }));
    assert.equal(holds(reuse.if, { github: { event_name: 'pull_request', repository: 'example/repo', event: { pull_request: { head: { repo: { full_name: 'fork/repo' } } } } } }), false);
    assert.equal(holds(reuse.if, { github: { event_name: 'workflow_dispatch' } }), false);
    const output = join(fx.temp, 'reuse-output');
    for (const verified of [false, true]) {
        executable(fx, 'node', verified ? 'echo "Verified CI evidence"' : 'echo "No matching pass"; exit 1');
        writeFileSync(output, '');
        const result = shell(reuse.run, fx, { GITHUB_OUTPUT: output, GITHUB_STEP_SUMMARY: join(fx.temp, 'summary') });
        assert.equal(result.status, 0, result.stdout + result.stderr);
        const pass = readFileSync(output, 'utf8').trim() === 'pass=true';
        assert.equal(pass, verified);
        for (const step of docker) {
            assert.equal(holds(step.if, { steps: { reuse: { outputs: { pass: pass ? 'true' : '' } } } }), !verified, step.name ?? step.uses);
        }
    }
});

test('the daily issue reports a failed production image, and closes only when it succeeded too', (t) => {
    const issue = steps('issue').find((step) => step.run);
    for (const [image, closed, reported] of [
        ['success', true, false],
        ['failure', false, true],
        ['cancelled', false, true],
        ['skipped', false, true],
    ]) {
        const fx = scratch(t);
        // gh: an open issue, number 7; every call recorded
        executable(fx, 'gh', `echo "$*" >> "${join(fx.dir, 'gh.log')}"\nif [ "$1 $2" = "issue list" ]; then echo 7; fi`);
        const out = shell(issue.run, fx, { REPO: 'owner/repo', CHANGED: 'success', RUN: 'true', RESULT: 'success', COMPLETE: 'success', PROD_IMAGE: image, COMMIT: 'abc1234', RUN_URL: 'https://example.test/run' });
        assert.equal(out.status, 0, `${image}: ${out.stdout}${out.stderr}`);
        const calls = existsSync(join(fx.dir, 'gh.log')) ? readFileSync(join(fx.dir, 'gh.log'), 'utf8') : '';
        assert.equal(/^issue close 7\b/m.test(calls), closed, `production image ${image}: the issue ${closed ? 'is' : 'is not'} closed; gh calls:\n${calls}`);
        assert.equal(/^issue comment 7\b/m.test(calls), reported, `production image ${image}: the open issue ${reported ? 'gets' : 'gets no'} comment; gh calls:\n${calls}`);
    }
    // the issue's suite already passed on dev's head: no image ran, and the issue closes as before
    const fx = scratch(t);
    executable(fx, 'gh', `echo "$*" >> "${join(fx.dir, 'gh.log')}"\nif [ "$1 $2" = "issue list" ]; then echo 7; fi`);
    const out = shell(issue.run, fx, { REPO: 'owner/repo', CHANGED: 'success', RUN: 'false', RESULT: 'skipped', COMPLETE: 'skipped', PROD_IMAGE: 'skipped', COMMIT: 'abc1234', RUN_URL: 'https://example.test/run' });
    assert.equal(out.status, 0, `${out.stdout}${out.stderr}`);
    assert.match(readFileSync(join(fx.dir, 'gh.log'), 'utf8'), /^issue close 7\b/m, 'nothing ran today: the issue closes');
});

test('only a passing daily run on dev records a reusable pass marker', () => {
    const check = steps('complete');
    const record = check.find((step) => step.id === 'tested');
    const upload = check.find((step) => step.with.name?.startsWith('release-checks-passed-'));
    assert.ok(record && upload);
    for (const [event, daily, ref, failed, recorded, expected] of [
        ['workflow_dispatch', true, 'refs/heads/dev', false, 'success', true],
        ['workflow_dispatch', true, 'refs/heads/feature', false, 'success', false],
        ['workflow_dispatch', false, 'refs/heads/dev', false, 'success', false],
        ['pull_request', '', 'refs/pull/7/merge', false, 'success', false],
        ['schedule', '', 'refs/heads/main', false, 'success', false],
        ['workflow_dispatch', true, 'refs/heads/dev', true, 'success', false],
        ['workflow_dispatch', true, 'refs/heads/dev', false, 'failure', false],
    ]) {
        const ctx = { github: { event_name: event, ref }, inputs: { daily }, steps: { tested: result(recorded) } };
        assert.equal(holds(record.if, ctx, failed) && holds(upload.if, ctx, failed), expected, `${event}/${daily}/${ref}/${failed}/${recorded}`);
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
    const needs = { changed: { result: 'success' }, checks: { result: 'failure' }, complete: { result: 'skipped' } };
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

test('the matrix cannot publish passes or baselines until all lanes and their frozen checkout succeeded', (t) => {
    assert.match(jobText('checks'), /fail-fast: false/);
    assert.match(jobText('checks'), /lane: \[release, dark, harsh\]/);
    assert.match(jobText('checks'), /RELEASE_LANE: \$\{\{ matrix.lane \}\}/);
    assert.doesNotMatch(jobText('checks'), /name: release-(?:checks-(?:pr-)?passed|baseline)/);
    const complete = jobText('complete').match(/^        if: (.*)$/m)[1];
    for (const state of ['success', 'failure', 'cancelled', 'skipped']) {
        assert.equal(holds(complete, { needs: { changed: { outputs: { run: 'true' } }, checks: { result: state } } }), state === 'success');
    }
    for (const lane of ['release', 'dark', 'harsh']) {
        const properties = steps('checks').find((step) => step.id === 'properties');
        assert.equal(holds(properties.if, { matrix: { lane }, steps: { start: result('success') } }), lane === 'release', 'PHP properties run once');
    }
    const verdict = steps('verdict').find((step) => step.id === 'decide');
    const fx = scratch(t);
    for (const complete of ['failure', 'skipped', 'cancelled']) {
        const out = shell(verdict.run, fx, { EVENT: 'pull_request', CHANGED: 'success', RUN: 'true', SUITE: 'success', COMPLETE: complete });
        assert.equal(out.status, 1, 'no required pass without aggregate completion');
    }
    assert.equal(steps('complete').find((step) => step.id === 'provenance')['continue-on-error'], undefined);
    const record = steps('complete').find((step) => step.with.name === 'release-baseline');
    assert.ok(record.if.includes('success()'));
    assert.equal(record['continue-on-error'], undefined);
    for (const step of steps('checks').filter((step) => step.uses?.includes('upload-artifact') || step.uses?.includes('jev-diagnosis'))) {
        assert.ok((step.with.name ?? step.with.artifact).includes('${{ matrix.lane }}'), 'concurrent lanes have distinct artifacts');
    }
});

test('the daily run reuses only an unexpired same-repository daily pass on dev from this workflow revision', (t) => {
    const fx = scratch(t);
    // gh's --jq filtering is part of the trust decision, so use jq against the API fixtures instead of prefiltering
    // canned ids in the stub. jq, like bash and git, is available on the workflow's Ubuntu runner.
    executable(fx, 'gh', `
case "$2" in
    */actions/artifacts?*) echo "$2" >> "$API_CALLS"; payload="$API_ARTIFACTS" ;;
    */actions/runs/73) payload="$API_RUN" ;;
    *) echo "unexpected API path: $2" >&2; exit 2 ;;
esac
printf '%s' "$payload" | jq -r "$4"`);
    const target = 'a'.repeat(40);
    const definition = 'b'.repeat(40);
    const compare = steps('changed').find((step) => step.id === 'compare');
    for (const [name, modify, expected] of [
        ['trusted daily pass', () => {}, 'false'],
        ['a run on another branch', (a, run) => { run.head_branch = 'feature'; }, 'true'],
        ['an old scheduled pass', (a, run) => { run.event = 'schedule'; }, 'true'],
        ['a pull request pass', (a, run) => { run.event = 'pull_request'; }, 'true'],
        ['old workflow revision', (a, run) => { run.head_sha = 'c'.repeat(40); }, 'true'],
        ['failed daily run', (a, run) => { run.conclusion = 'failure'; }, 'true'],
        ['another workflow', (a, run) => { run.path = '.github/workflows/ci.yml'; }, 'true'],
        ['fork artifact', (a) => { a.workflow_run.head_repository_id = 11; }, 'true'],
        ['expired artifact', (a) => { a.expired = true; }, 'true'],
    ]) {
        const artifact = { expired: false, workflow_run: { id: 73, repository_id: 10, head_repository_id: 10 } };
        const run = { id: 73, path: file, event: 'workflow_dispatch', head_branch: 'dev', head_sha: definition, conclusion: 'success' };
        modify(artifact, run);
        const output = join(fx.temp, 'compare-output');
        const calls = join(fx.temp, 'api-calls');
        writeFileSync(output, '');
        writeFileSync(calls, '');
        const actual = shell(compare.run, fx, {
            EVENT: 'daily', REPO: 'example/project', WORKFLOW_SHA: definition, GITHUB_SHA: target,
            GITHUB_OUTPUT: output, GITHUB_STEP_SUMMARY: join(fx.temp, 'summary'), API_CALLS: calls,
            API_ARTIFACTS: JSON.stringify({ artifacts: [artifact] }), API_RUN: JSON.stringify(run),
        });
        assert.equal(actual.status, 0, `${name}: ${actual.stdout}${actual.stderr}`);
        const values = Object.fromEntries(readFileSync(output, 'utf8').trim().split('\n').map((line) => line.split('=')));
        assert.equal(values.run, expected, name);
        assert.equal(values.ref, target, name);
        assert.equal(values.target_ref, 'dev', name);
        assert.match(readFileSync(calls, 'utf8'), new RegExp(`name=release-checks-passed-v2-${target}&`), 'legacy marker names are never queried');
    }
});

test('a pull request skips the suite only after a same-repository pass on the same base, with nothing it reads changed since', (t) => {
    const fx = scratch(t);
    mkdirSync(join(fx.dir, 'tools/ci'), { recursive: true });
    copyFileSync(join(root, 'tools/ci/release-runtime.mjs'), join(fx.dir, 'tools/ci/release-runtime.mjs'));
    executable(fx, 'gh', `
case "$2" in
    */workflows/release-checks.yml/runs?*) payload="$API_RUNS" ;;
    */actions/runs/81/artifacts?*) payload="$API_ARTIFACTS" ;;
    */actions/runs/81) [ "$FAIL_API" != producer ] || exit 1; payload="$API_PRODUCER" ;;
    */actions/artifacts/91/zip) [ "$FAIL_API" != zip ] || exit 1; cat "$MARKER_ZIP"; exit 0 ;;
    */git/commits/*) [ "$FAIL_API" != commit ] || exit 1; payload="$API_MERGE" ;;
    *) echo "unexpected API path: $2" >&2; exit 2 ;;
esac
printf '%s' "$payload" | jq -r "$4"`);
    const git = (...args) => {
        const out = spawnSync('git', ['-c', 'user.name=Local proof', '-c', 'user.email=proof@example.invalid', ...args], { cwd: fx.dir, encoding: 'utf8' });
        assert.equal(out.status, 0, out.stderr);
        return out.stdout.trim();
    };
    const commit = (path, text) => {
        mkdirSync(join(fx.dir, path, '..'), { recursive: true });
        writeFileSync(join(fx.dir, path), text);
        git('add', path);
        git('commit', '-q', '-m', `test: ${path}`);
        return git('rev-parse', 'HEAD');
    };
    // The merge commit a pull_request run tests: the base first, the pull request's head second
    const merge = (base, head) => {
        git('checkout', '-q', '--detach', base);
        git('merge', '-q', '--no-ff', '-m', 'test: merge', head);
        return git('rev-parse', 'HEAD');
    };
    git('init', '-q', '--initial-branch=main');
    commit('kit.css', 'base CSS');
    const base = commit('composer.json', '{"require":{"php":">=8.4"}}');
    const passed = commit('calendar/Calendar.html.twig', 'passed');
    commit('CHANGELOG.md', 'release');
    commit('docs/RECIPES.md', 'recipes');
    commit('docs/TESTING.md', 'docs');
    commit('website/templates/layout.html.twig', 'website navigation');
    commit('packages/uxor/resources/guides.json', 'published guides');
    commit('AGENTS.md', 'rules');
    commit('README.md', 'root package links');
    commit('CONTRIBUTING.md', 'release documentation');
    commit('tools/llms-txt.mjs', 'discovery generator');
    commit('tools/tests/llms-txt.test.mjs', 'generator tests');
    commit('composer.json', '{"require":{"php":">=8.4"},"scripts":{"docs:check":"node tools/llms-txt.mjs --check"}}');
    const docs = commit('packages/uxor/INSTRUCTIONS.md', 'package');
    const code = commit('calendar/Calendar.html.twig', 'changed');
    git('checkout', '-q', docs);
    const recorder = commit('packages/uxor/resources/browser/diagnostics.mjs', 'browser recorder');
    git('checkout', '-q', docs);
    const recorderHelper = commit('packages/uxor/resources/browser/diagnostics-helper.mjs', 'browser recorder helper');
    git('checkout', '-q', docs);
    const workflowChange = commit('.github/workflows/release-checks.yml', 'changed');
    git('checkout', '-q', docs);
    const releaseSpec = commit('tests/e2e/release.long-session.spec.ts', 'release test');
    git('checkout', '-q', docs);
    const leakDetector = commit('tests/e2e/leak-detector.mjs', 'long-session helper');
    git('checkout', '-q', base);
    const movedBase = commit('main-only.txt', 'moved');
    const provenMerge = merge(base, passed);
    const futureMerge = merge(base, docs);
    const provenTree = git('rev-parse', `${provenMerge}^{tree}`);
    const compare = steps('changed').find((step) => step.id === 'compare');
    const marker = (b, h) => ({
        id: 91, name: `release-checks-pr-passed-v1-${b}-${h}`, expired: false,
        created_at: new Date(Date.now() - 60_000).toISOString().replace(/\.\d{3}Z$/, 'Z'),
    });
    for (const [name, tested, modify, expected] of [
        ['only paths the suite never reads', merge(base, docs), () => {}, 'false'],
        ['same head', merge(base, passed), () => {}, 'false'],
        ['a path the suite reads', merge(base, code), () => {}, 'true'],
        ['recorder imported by release Playwright tests', merge(base, recorder), () => {}, 'true'],
        ['a new helper beside the browser recorder', merge(base, recorderHelper), () => {}, 'true'],
        ['the workflow itself', merge(base, workflowChange), () => {}, 'true'],
        ['the long-session release spec', merge(base, releaseSpec), () => {}, 'true'],
        ['the leak detector that its release spec imports', merge(base, leakDetector), () => {}, 'true'],
        ['the base moved since', merge(movedBase, docs), () => {}, 'true'],
        ['the earlier run left no marker', merge(base, docs), (runs, artifacts) => { artifacts.length = 1; }, 'true'],
        ['an expired marker', merge(base, docs), (runs, artifacts) => { artifacts[1].expired = true; }, 'true'],
        ['an unexpired marker older than two weeks', merge(base, docs), (runs, artifacts) => {
            artifacts[1].created_at = '2026-01-01T00:00:00Z';
        }, 'true'],
        ['another base in the marker', merge(base, docs), (runs, artifacts) => { artifacts[1] = marker(movedBase, passed); }, 'true'],
        ['a fork run', merge(base, docs), (runs) => { runs[0].head_repository.full_name = 'fork/project'; }, 'true'],
        ['an unknown commit in the marker', merge(base, docs), (runs, artifacts) => { artifacts[1] = marker(base, 'd'.repeat(40)); }, 'true'],
        ['no earlier run', merge(base, docs), (runs) => { runs.length = 0; }, 'true'],
        ['not a merge commit', docs, () => {}, 'true'],
        ['an unknown commit under test', 'f'.repeat(40), () => {}, 'true'],
        ['a marker named for a future head the producer did not test', futureMerge, (runs, artifacts) => { artifacts[1] = marker(base, docs); }, 'true'],
        ['a forged future merge in both the marker name and contents', futureMerge, (runs, artifacts, proof) => {
            artifacts[1] = marker(base, docs);
            proof.content = `${futureMerge}\n`;
            proof.commit = { sha: futureMerge, parents: [{ sha: base }, { sha: docs }] };
        }, 'true'],
        ['producer head differs from the recorded head', futureMerge, (runs, artifacts, proof) => { proof.run.head_sha = docs; }, 'true'],
        ['producer was a manual run', futureMerge, (runs, artifacts, proof) => { proof.run.event = 'workflow_dispatch'; }, 'true'],
        ['producer was another workflow', futureMerge, (runs, artifacts, proof) => { proof.run.path = '.github/workflows/ci.yml'; }, 'true'],
        ['producer was unsuccessful', futureMerge, (runs, artifacts, proof) => { proof.run.conclusion = 'failure'; }, 'true'],
        ['producer repository differs', futureMerge, (runs, artifacts, proof) => { proof.run.repository.full_name = 'other/project'; }, 'true'],
        ['producer head repository differs', futureMerge, (runs, artifacts, proof) => { proof.run.head_repository.full_name = 'fork/project'; }, 'true'],
        ['recorded merge base differs', futureMerge, (runs, artifacts, proof) => { proof.commit.parents[0].sha = movedBase; }, 'true'],
        ['recorded merge tree differs from the producer head', futureMerge, (runs, artifacts, proof) => {
            proof.commit.tree.sha = git('rev-parse', `${futureMerge}^{tree}`);
        }, 'true'],
        ['recorded commit is not the requested SHA', futureMerge, (runs, artifacts, proof) => { proof.commit.sha = 'd'.repeat(40); }, 'true'],
        ['recorded commit is not a two-parent merge', futureMerge, (runs, artifacts, proof) => { proof.commit.parents.length = 1; }, 'true'],
        ['malformed commit text', futureMerge, (runs, artifacts, proof) => { proof.content = 'not a commit'; }, 'true'],
        ['missing commit entry', futureMerge, (runs, artifacts, proof) => { proof.filename = '../commit'; }, 'true'],
        ['extra archive entry', futureMerge, (runs, artifacts, proof) => { proof.extra = true; }, 'true'],
        ['oversized archive', futureMerge, (runs, artifacts, proof) => { proof.oversized = true; }, 'true'],
        ['unavailable producer metadata', futureMerge, (runs, artifacts, proof) => { proof.fail = 'producer'; }, 'true'],
        ['unavailable artifact contents', futureMerge, (runs, artifacts, proof) => { proof.fail = 'zip'; }, 'true'],
        ['unavailable recorded merge', futureMerge, (runs, artifacts, proof) => { proof.fail = 'commit'; }, 'true'],
    ]) {
        const runs = [{ id: 81, head_repository: { full_name: 'example/project' } }];
        const artifacts = [{ name: 'release-checks-results', expired: false }, marker(base, passed)];
        const proof = {
            run: { head_sha: passed, path: file, event: 'pull_request', conclusion: 'success',
                repository: { full_name: 'example/project' }, head_repository: { full_name: 'example/project' } },
            commit: { sha: provenMerge, parents: [{ sha: base }, { sha: passed }], tree: { sha: provenTree } },
            content: `${provenMerge}\n`, filename: 'commit', extra: false, fail: '', oversized: false,
        };
        modify(runs, artifacts, proof);
        const zip = join(fx.temp, 'marker.zip');
        const zipped = spawnSync('python3', ['-c', `import sys, zipfile
with zipfile.ZipFile(sys.argv[1], 'w') as archive:
    archive.writestr(sys.argv[2], sys.argv[3])
    if sys.argv[4] == 'true': archive.writestr('extra', 'data')`, zip, proof.filename, proof.content, String(proof.extra)], { encoding: 'utf8' });
        assert.equal(zipped.status, 0, zipped.stderr);
        if (proof.oversized) writeFileSync(zip, Buffer.alloc(65537));
        const output = join(fx.temp, 'compare-output');
        writeFileSync(output, '');
        const actual = shell(compare.run, fx, {
            EVENT: 'pull_request', REPO: 'example/project', GITHUB_SHA: tested, GITHUB_REF_NAME: '170/merge',
            GITHUB_OUTPUT: output, GITHUB_STEP_SUMMARY: join(fx.temp, 'summary'),
            API_RUNS: JSON.stringify({ workflow_runs: runs }), API_ARTIFACTS: JSON.stringify({ artifacts }),
            API_PRODUCER: JSON.stringify(proof.run), API_MERGE: JSON.stringify(proof.commit), MARKER_ZIP: zip, FAIL_API: proof.fail,
        });
        assert.equal(actual.status, 0, `${name}: ${actual.stdout}${actual.stderr}`);
        const values = Object.fromEntries(readFileSync(output, 'utf8').trim().split('\n').map((line) => line.split('=')));
        assert.equal(values.run, expected, `${name}: ${actual.stdout}${actual.stderr}`);
        assert.equal(values.ref, tested, name);
        assert.equal(values.target_ref, '170/merge', name);
    }
});

test('Monthly runs for same-repository release branches marked ready and uses the development baseline', (t) => {
    const monthly = readFileSync(join(root, '.github/workflows/monthly.yml'), 'utf8');
    assert.match(monthly, /^ {4}pull_request:\n {8}types: \[ready_for_review\]\n {8}branches: \[main\]/m);
    const check = jobText('eligible', monthly);
    const condition = check.match(/^ {8}if: (.*)$/m)[1];
    const eligibility = stepIn(monthly, 'eligible', 'select');
    assert.ok(eligibility?.run, 'the central eligibility decision can be exercised');
    assert.doesNotMatch(check, /actions: write|actions\/checkout/, 'eligibility reads only the event');

    const fx = scratch(t);
    const output = join(fx.temp, 'monthly-output');
    for (const [event, branch, repo, eligible] of [
        ['pull_request', 'dev', 'example/project', true],
        ['pull_request', 'release/0.3.5', 'example/project', true],
        ['pull_request', 'release-0.3.5', 'example/project', true],
        ['pull_request', 'claude/release-0.3.5', 'example/project', true],
        ['pull_request', 'release/0.3.5', 'fork/project', false],
        ['pull_request', 'dev', 'fork/project', false],
        ['pull_request', 'maintenance', 'example/project', false],
        ['pull_request', 'automation/release/0.3.5', 'example/project', false],
        ['pull_request', 'release/v0.3.5', 'example/project', false],
        ['pull_request', 'release/0.3.5-rc.1', 'example/project', false],
        ['pull_request', 'release-0.3.5/follow-up', 'example/project', false],
        ['workflow_dispatch', 'maintenance', 'example/project', true],
        ['schedule', 'main', 'example/project', false],
    ]) {
        const label = `${event}/${branch}/${repo}`;
        const github = { event_name: event, head_ref: branch, ref_name: branch, repository: 'example/project', event: { pull_request: { head: { repo: { full_name: repo } } } } };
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

test('only a passing pull request run records the base and head it tested, from the merge commit itself', (t) => {
    const check = steps('complete');
    const record = check.find((step) => step.id === 'tested-pr');
    const upload = check.find((step) => step.with.name?.startsWith('release-checks-pr-passed-v1-'));
    assert.ok(record && upload);
    for (const [event, failed, recorded, expected] of [
        ['pull_request', false, 'success', true],
        ['pull_request', true, 'success', false],
        ['pull_request', false, 'failure', false],
        ['schedule', false, 'success', false],
        ['workflow_dispatch', false, 'success', false],
    ]) {
        const ctx = { github: { event_name: event }, steps: { 'tested-pr': result(recorded) } };
        assert.equal(holds(record.if, ctx, failed) && holds(upload.if, ctx, failed), expected, `${event}/${failed}/${recorded}`);
    }
    const fx = scratch(t);
    const git = (...args) => {
        const out = spawnSync('git', ['-c', 'user.name=Local proof', '-c', 'user.email=proof@example.invalid', ...args], { cwd: fx.dir, encoding: 'utf8' });
        assert.equal(out.status, 0, out.stderr);
        return out.stdout.trim();
    };
    git('init', '-q', '--initial-branch=main');
    git('commit', '-q', '--allow-empty', '-m', 'test: base');
    const base = git('rev-parse', 'HEAD');
    git('checkout', '-q', '-b', 'topic');
    git('commit', '-q', '--allow-empty', '-m', 'test: head');
    const head = git('rev-parse', 'HEAD');
    git('checkout', '-q', '--detach', base);
    git('merge', '-q', '--no-ff', '-m', 'test: merge', head);
    // the checkout is shallow: the parents come from the commit object, not from history
    const shallow = join(fx.temp, 'shallow');
    assert.equal(spawnSync('git', ['clone', '-q', '--depth=1', `file://${fx.dir}`, shallow]).status, 0);
    const output = join(fx.temp, 'record-output');
    writeFileSync(output, '');
    const out = shell(record.run, { ...fx, dir: shallow }, { GITHUB_OUTPUT: output });
    assert.equal(out.status, 0, out.stderr);
    assert.equal(readFileSync(output, 'utf8'), `base=${base}\nhead=${head}\n`);
    git('checkout', '-q', head);
    const single = shell(record.run, fx, { GITHUB_OUTPUT: output });
    assert.notEqual(single.status, 0, 'a commit that is not a merge records no marker');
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

for (const job of ['checks', 'complete']) test(`${job} checkout trust rejects a substituted resolver revision and a moving dev head before executing target code`, (t) => {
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

    // Render the actual checkout action's ref, perform that checkout using real Git, then run the actual provenance
    // shell. Only after it passes may a target command run. Resolver output is not its own source of trust: the
    // immutable triggering event must independently agree with the frozen target. The daily run is a dispatch on dev:
    // it executes the dev commit it was started on, even when dev advances while it runs.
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
        [{ tests: passed, evidence: passed, properties: passed, results: passed, timings: advisory, diagnosis: advisory }, 'valid', '', null],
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
    // Shape captured from locked Playwright 1.58.2 after a real globalSetup exception: discovery succeeds, the
    // run exits 1 and writes a valid JSON report, but no browser test has an attempt. No browser install is needed
    // for this regression; the summary and classifier are the actual CLI tools, not substitutes for them.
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
    // The step's own script with the planner stubbed: the stub answers as the planner would, a row and a notes file.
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
