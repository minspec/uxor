// The runner's public CLI, with a local test host and a stand-in for Playwright. No dependency downloads.
import assert from 'node:assert/strict';
import { spawn, spawnSync } from 'node:child_process';
import { once } from 'node:events';
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';

const root = fileURLToPath(new URL('../../', import.meta.url));
const runner = join(root, 'tools/plant-fault.py');
const catalog = join(root, 'tools/planted-faults.json');
const ids = [
    'calendar-select-nothing', 'calendar-change-twice', 'calendar-silent-removal', 'dropzone-remove-name',
    'popover-escape-focus', 'data-table-status-short', 'data-table-live-selection', 'data-table-live-status-short',
    'data-table-page-link-next', 'dropdown-disconnect-leak', 'dropdown-close-leak', 'modal-not-modal',
    'drawer-not-modal', 'theme-after-first-paint', 'lab-link-full-load', 'sidebar-not-permanent',
    'toast-region-not-permanent', 'importmap-not-reload-tracked', 'copy-button-stale-fallback', 'dialog-stream-rebind',
];

test('all named faults still match their sources exactly once, including the two layout edits', () => {
    const faults = JSON.parse(readFileSync(catalog));
    assert.deepEqual(Object.keys(faults).sort(), [...ids].sort());
    assert.equal(faults['theme-after-first-paint'].edits.length, 2);
    assert.equal(faults['dialog-stream-rebind'].edits.length, 2);
    for (const [name, fault] of Object.entries(faults)) {
        for (const { path, search, replace } of fault.edits) {
            const source = readFileSync(join(root, path), 'utf8');
            assert.equal(source.split(search).length - 1, 1, name);
            assert.notEqual(search, replace, name);
        }
        if (fault.expect !== undefined) {
            assert.equal(typeof fault.expect.test, 'string', `${name}: expect.test`);
            assert.ok(fault.expect.test.length > 0, `${name}: expect.test non-empty`);
            assert.equal(typeof fault.expect.assertion, 'string', `${name}: expect.assertion`);
            assert.ok(fault.expect.assertion.length > 0, `${name}: expect.assertion non-empty`);
        }
    }
});

test('served confirmation gates Playwright, propagates failures, and preserves an occupied checkout', async (t) => {
    const dir = mkdtempSync(join(tmpdir(), 'uxor-fault-test-'));
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    const repo = join(dir, 'occupied');
    const scratch = join(dir, 'scratch');
    const bin = join(dir, 'bin');
    mkdirSync(bin);
    mkdirSync(scratch);
    const clone = spawnSync('git', ['clone', '--quiet', '--shared', '--', root, repo], { encoding: 'utf8' });
    assert.equal(clone.status, 0, clone.stderr);
    const occupied = join(repo, 'test-host/templates/base.html.twig');
    writeFileSync(occupied, 'in-progress work that must survive\n');
    const executable = (name, source) => {
        const path = join(bin, name);
        writeFileSync(path, source);
        chmodSync(path, 0o755);
    };
    executable('composer', `#!/bin/sh
set -eu
cat >public/index.php <<'PHP'
<?php
if (str_starts_with($_SERVER['REQUEST_URI'], '/lab/data-table-frame')) {
    echo '<a href="?sort=name&amp;page=3" aria-label="Page 3">3</a>',
         '<a aria-label="Page 2" class="pagination" href="?sort=name&amp;page=', getenv('SERVED_PAGE'), '">2</a>';
    return;
}
$layout = file_get_contents(__DIR__.'/../templates/base.html.twig');
echo getenv('SERVE_STALE') ? 'old page' : str_replace("{{ path('app_lab') }}", '/lab', $layout);
PHP
printf '%s\\n' '<?php' > bin/console
`);
    executable('npm', `#!/bin/sh
set -eu
mkdir -p node_modules/.bin
cat >node_modules/.bin/playwright <<'PLAYWRIGHT'
#!/bin/sh
printf '%s\\n' "$TEST_HOST_URL" "$@" > "$PLANT_TEST_ARGS"
if [ -n "$WAIT_FOR_SIGNAL" ]; then exec sleep 60; fi
exit 19
PLAYWRIGHT
chmod +x node_modules/.bin/playwright
`);
    const log = join(dir, 'args');
    const options = {
        cwd: repo, encoding: 'utf8', timeout: 25000,
        env: { ...process.env, PATH: bin + ':' + process.env.PATH, TMPDIR: scratch,
            PLANT_TEST_ARGS: log, TEST_HOST_URL: 'https://occupied.invalid' },
    };
    const args = [runner, 'lab-link-full-load', '--', 'tests/e2e/smoke.spec.ts', '--retries=0'];
    for (const stale of [true, false]) {
        const result = spawnSync('python3', args, {
            ...options, env: { ...options.env, SERVE_STALE: stale ? '1' : '' },
        });
        const output = result.stdout + result.stderr;
        if (stale) {
            assert.match(output, /not served/i);
            assert.notEqual(result.status, 0);
            assert.equal(existsSync(log), false);
        } else {
            const confirmed = output.match(/Confirmed the planted fault at (http:\/\/127\.0\.0\.1:\d+)$/m);
            assert.ok(confirmed, output);
            assert.equal(result.status, 19, output);
            assert.deepEqual(readFileSync(log, 'utf8').trim().split('\n'), [confirmed[1], 'test', 'tests/e2e/smoke.spec.ts', '--retries=0']);
        }
        assert.equal(readFileSync(occupied, 'utf8'), 'in-progress work that must survive\n');
        assert.deepEqual(readdirSync(scratch), []);
    }

    // Page 3 may already exist on the clean page. Only the destination of the Page 2 link proves this mutation.
    for (const [page, flags, status, message] of [
        ['2', [], 1, /planted fault is not served/i],
        ['3', [], 0, /confirmed the planted fault/i],
        ['2', ['--baseline'], 0, /confirmed the clean baseline/i],
        ['3', ['--baseline'], 1, /marker already served in the clean baseline/i],
    ]) {
        const result = spawnSync('python3', [runner, 'data-table-page-link-next', '--confirm-only', ...flags], {
            ...options, env: { ...options.env, SERVED_PAGE: page },
        });
        const output = result.stdout + result.stderr;
        assert.equal(result.status, status, output);
        assert.match(output, message);
    }

    rmSync(log);
    const child = spawn('python3', args, { ...options, env: { ...options.env, WAIT_FOR_SIGNAL: '1' } });
    const ended = once(child, 'exit');
    try {
        for (let i = 0; !existsSync(log) && child.exitCode === null && i < 200; i++) await delay(50);
        assert.ok(existsSync(log), 'Playwright started');
        child.kill('SIGTERM');
        assert.deepEqual(await ended, [130, null]);
        assert.equal(readFileSync(occupied, 'utf8'), 'in-progress work that must survive\n');
        assert.deepEqual(readdirSync(scratch), []);
    } finally {
        if (child.exitCode === null) child.kill('SIGKILL');
    }
});

test('--judge classifies detected, survived, empty_selection, unrelated_failure, and baseline results', (t) => {
    const dir = mkdtempSync(join(tmpdir(), 'uxor-fault-judge-'));
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    const repo = join(dir, 'repo');
    const scratch = join(dir, 'scratch');
    const bin = join(dir, 'bin');
    mkdirSync(bin);
    mkdirSync(scratch);
    const clone = spawnSync('git', ['clone', '--quiet', '--shared', '--', root, repo], { encoding: 'utf8' });
    assert.equal(clone.status, 0, clone.stderr);
    const executable = (name, source) => {
        const path = join(bin, name);
        writeFileSync(path, source);
        chmodSync(path, 0o755);
    };
    executable('composer', `#!/bin/sh
set -eu
cat >public/index.php <<'PHP'
<?php
if ($_SERVER['REQUEST_URI'] === '/lab') {
    echo '<script type="importmap">{"imports":{"/assets/controllers/uxor_calendar_controller.js":"/assets/cal.js"}}</script>';
    return;
}
echo file_get_contents(__DIR__.'/../assets/controllers/uxor_calendar_controller.js');
PHP
printf '%s\\n' '<?php' > bin/console
`);
    executable('npm', `#!/bin/sh
set -eu
mkdir -p node_modules/.bin
cat >node_modules/.bin/playwright <<'PLAYWRIGHT'
#!/bin/sh
if [ -n "\${PLAYWRIGHT_JSON_OUTPUT_NAME:-}" ] && [ -n "\${MOCK_PW_REPORT:-}" ]; then
    printf '%s' "$MOCK_PW_REPORT" > "$PLAYWRIGHT_JSON_OUTPUT_NAME"
fi
exit "\${MOCK_PW_EXIT:-0}"
PLAYWRIGHT
chmod +x node_modules/.bin/playwright
`);

    const runJudge = (faultName, flags, report, exitCode) => {
        const result = spawnSync('python3', [runner, faultName, '--judge', ...flags, '--', 'tests/e2e/calendar.spec.ts'], {
            cwd: repo,
            encoding: 'utf8',
            timeout: 25000,
            env: {
                ...process.env,
                PATH: bin + ':' + process.env.PATH,
                TMPDIR: scratch,
                MOCK_PW_REPORT: report ? JSON.stringify(report) : '',
                MOCK_PW_EXIT: String(exitCode),
            },
        });
        assert.deepEqual(readdirSync(scratch), []);
        return result;
    };

    const parseSummary = (stdout) => {
        const start = stdout.indexOf('{');
        assert.ok(start >= 0, `expected JSON summary in stdout:\n${stdout}`);
        return JSON.parse(stdout.slice(start));
    };

    const passingReport = {
        suites: [{
            title: 'calendar.spec.ts',
            specs: [{
                title: 'a pick dispatches one input and one change event on the hidden input',
                tests: [{ projectName: 'smoke', status: 'expected', results: [{ status: 'passed' }] }],
            }],
        }],
        errors: [],
    };
    const matchingFailReport = {
        suites: [{
            title: 'calendar.spec.ts',
            specs: [{
                title: 'a pick dispatches one input and one change event on the hidden input',
                tests: [{
                    projectName: 'smoke',
                    status: 'unexpected',
                    results: [{
                        status: 'failed',
                        error: { message: 'expect.poll failed\n\x1b[31m+ "change": 2,\x1b[39m' },
                    }],
                }],
            }],
        }],
        errors: [],
    };
    const unrelatedFailReport = {
        suites: [{
            title: 'calendar.spec.ts',
            specs: [{
                title: 'unrelated spec title',
                tests: [{
                    projectName: 'smoke',
                    status: 'unexpected',
                    results: [{ status: 'failed', error: { message: 'net::ERR_CONNECTION_REFUSED' } }],
                }],
            }],
        }],
        errors: [],
    };
    const emptyReport = { suites: [], errors: [] };

    // 1. Clean baseline passing -> exit 0, baseline_passed.
    const basePass = runJudge('calendar-change-twice', ['--baseline'], passingReport, 0);
    assert.equal(basePass.status, 0, basePass.stdout + basePass.stderr);
    assert.equal(parseSummary(basePass.stdout).verdict, 'baseline_passed');

    // 2. Clean baseline failing -> exit 1, baseline_failed.
    const baseFail = runJudge('calendar-change-twice', ['--baseline'], matchingFailReport, 1);
    assert.equal(baseFail.status, 1, baseFail.stdout + baseFail.stderr);
    assert.equal(parseSummary(baseFail.stdout).verdict, 'baseline_failed');

    // 3. Planted fault detected with matching test + ANSI-stripped assertion -> exit 0, detected.
    const detected = runJudge('calendar-change-twice', [], matchingFailReport, 1);
    assert.equal(detected.status, 0, detected.stdout + detected.stderr);
    const detectedSummary = parseSummary(detected.stdout);
    assert.equal(detectedSummary.verdict, 'detected');
    assert.match(detectedSummary.matchedTest, /a pick dispatches one input and one change event/);

    // 4. Planted fault passing all tests -> exit 1, survived.
    const survived = runJudge('calendar-change-twice', [], passingReport, 0);
    assert.equal(survived.status, 1, survived.stdout + survived.stderr);
    assert.equal(parseSummary(survived.stdout).verdict, 'survived');

    // 5. Empty Playwright selection -> exit 1, empty_selection.
    const empty = runJudge('calendar-change-twice', [], emptyReport, 0);
    assert.equal(empty.status, 1, empty.stdout + empty.stderr);
    assert.equal(parseSummary(empty.stdout).verdict, 'empty_selection');

    // 6. Failure on wrong test or assertion -> exit 1, unrelated_failure.
    const unrelated = runJudge('calendar-change-twice', [], unrelatedFailReport, 1);
    assert.equal(unrelated.status, 1, unrelated.stdout + unrelated.stderr);
    assert.equal(parseSummary(unrelated.stdout).verdict, 'unrelated_failure');

    // 7. Fault lacking an expect clause fails before running Playwright.
    const missingExpect = runJudge('lab-link-full-load', [], passingReport, 0);
    assert.notEqual(missingExpect.status, 0);
    assert.match(missingExpect.stderr, /no 'expect' clause/i);
});
