// Run the independent workflow's actual diagnosis shell on a fake clock: the total budget must cap each diagnosis at
// what remains and stop later ones without failing the advisory step, even when several successful shards collected
// recovered failures. SECONDS is a plain variable, and a stand-in for `timeout` records each budget and spends all of
// it, as a diagnosis stopped at its limit would; so the case reads no wall time. The real `timeout` stopping a slow
// process is the tool's own behavior and is not exercised here.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';

const root = fileURLToPath(new URL('../..', import.meta.url));
const workflow = readFileSync(join(root, '.github/workflows/jev.yml'), 'utf8');
const step = workflow.match(/            - name: Jev diagnosis\n([\s\S]*?)(?=\n            # Silent telemetry)/)?.[1];
assert.ok(step, 'the Jev diagnosis step exists');
const shell = step.match(/              run: \|\n([\s\S]*)/)?.[1].split('\n').map((line) => line.slice(18)).join('\n');
assert.ok(shell, 'the diagnosis step has its shell');
const observeStep = workflow.match(/            - name: Jev silent observation\n([\s\S]*?)(?=\n            # One assessment)/)?.[1];
assert.ok(observeStep, 'the Jev silent observation step exists');
const foundStep = workflow.match(/            - name: Anything to diagnose\n([\s\S]*?)(?=\n            - name: The trusted branch)/)?.[1];
assert.ok(foundStep, 'the Anything to diagnose step exists');
const foundShell = foundStep.match(/              run: \|\n([\s\S]*)/)?.[1].split('\n').map((line) => line.slice(18)).join('\n');
assert.ok(foundShell, 'the Anything to diagnose step has its shell');

test('the total diagnosis budget caps each diagnosis, stops later ones and leaves the advisory step successful', () => {
    const jobMinutes = Number(workflow.match(/        timeout-minutes: (\d+)/)?.[1]);
    const stepMinutes = Number(step.match(/              timeout-minutes: (\d+)/)?.[1]);
    const observeMinutes = Number(observeStep.match(/              timeout-minutes: (\d+)/)?.[1]);
    const totalSeconds = Number(step.match(/                  JEV_TOTAL_SECONDS: (\d+)/)?.[1]);
    assert.ok(totalSeconds < stepMinutes * 60 && stepMinutes + observeMinutes <= jobMinutes - 4,
        'setup and upload have at least four minutes outside diagnosis and silent observation');
    const dir = mkdtempSync(join(tmpdir(), 'uxor-jev-budget-'));
    try {
        const inputs = join(dir, 'inputs');
        for (const name of ['a', 'b', 'c']) {
            mkdirSync(join(inputs, name), { recursive: true });
            writeFileSync(join(inputs, name, 'failed-attempts.json'), '{"attempts":[]}');
            writeFileSync(join(inputs, name, 'meta.json'), '{"job":"Recovered shard","shard":"1"}');
        }
        mkdirSync(join(dir, 'trusted/tools/ci'), { recursive: true });
        writeFileSync(join(dir, 'trusted/tools/ci/jev-diagnosis.mjs'), "console.log('diagnostic started');\n");
        const budgets = join(dir, 'budgets');
        const clock = [
            'unset SECONDS; SECONDS=0',
            'timeout() { printf \'%s\\n\' "$1" >> "$BUDGETS"; local budget=$1; shift; "$@"; SECONDS=$((SECONDS + budget)); return 124; }',
        ].join('\n');
        const run = spawnSync('bash', ['--noprofile', '--norc', '-eo', 'pipefail', '-c', `${clock}\n${shell}`], {
            cwd: dir,
            env: { ...process.env, INPUTS: inputs, OUT: join(dir, 'out'), JEV_TOTAL_SECONDS: '200', BUDGETS: budgets },
            encoding: 'utf8',
            timeout: 10000,
        });
        assert.equal(run.status, 0, run.stderr);
        assert.deepEqual(readFileSync(budgets, 'utf8').split('\n').filter(Boolean), ['110', '90'], 'each diagnosis gets at most 110 seconds, and the second what remains');
        assert.equal((run.stdout.match(/diagnostic started/g) ?? []).length, 2, run.stdout);
        assert.match(run.stdout, /total diagnosis budget is spent/);
        assert.match(step, /continue-on-error: true/);
    } finally {
        rmSync(dir, { recursive: true, force: true });
    }
});

test('a single-artifact flat download is normalized into a job directory, and fast green metrics stay skipped', () => {
    const dir = mkdtempSync(join(tmpdir(), 'uxor-jev-found-'));
    try {
        // 1. Flat single artifact extracted directly into $INPUTS (actions/download-artifact v8 single-match behavior)
        const inputs = join(dir, 'inputs-single');
        const metrics = join(dir, 'metrics-none');
        const outSingle = join(dir, 'out-single');
        mkdirSync(inputs, { recursive: true });
        writeFileSync(join(inputs, 'failed-attempts.json'), '{"schema":1,"status":"valid","attempts":[]}');
        writeFileSync(join(inputs, 'meta.json'), '{"job":"fresh-install","shard":""}');
        writeFileSync(join(inputs, 'server.log'), 'log line\n');
        const single = spawnSync('bash', ['--noprofile', '--norc', '-eo', 'pipefail', '-c', foundShell], {
            cwd: dir,
            env: { ...process.env, INPUTS: inputs, METRICS: metrics, GITHUB_OUTPUT: outSingle },
            encoding: 'utf8',
            timeout: 10000,
        });
        assert.equal(single.status, 0, single.stderr);
        const outputsSingle = readFileSync(outSingle, 'utf8');
        assert.match(outputsSingle, /^inputs=true$/m);
        assert.match(outputsSingle, /^any=true$/m);
        assert.equal(JSON.parse(readFileSync(join(inputs, 'single/meta.json'), 'utf8')).job, 'fresh-install');
        assert.equal(readFileSync(join(inputs, 'single/server.log'), 'utf8'), 'log line\n');

        // 2. Fast green CI run with ci-metrics below threshold and no failed attempts: skipped completely
        const emptyInputs = join(dir, 'inputs-empty');
        const fastMetrics = join(dir, 'metrics-fast');
        const outFast = join(dir, 'out-fast');
        mkdirSync(fastMetrics, { recursive: true });
        writeFileSync(join(fastMetrics, 'ci-metrics.json'), JSON.stringify({
            schema: 1, run: { wallMs: 120000 }, retried: [], jobs: [{ name: 'Quick checks', conclusion: 'success' }],
        }));
        const fast = spawnSync('bash', ['--noprofile', '--norc', '-eo', 'pipefail', '-c', foundShell], {
            cwd: dir,
            env: { ...process.env, INPUTS: emptyInputs, METRICS: fastMetrics, GITHUB_OUTPUT: outFast },
            encoding: 'utf8',
            timeout: 10000,
        });
        assert.equal(fast.status, 0, fast.stderr);
        assert.match(fast.stdout, /nothing for Jev to diagnose/);

        // 3. Slow green CI run (>= 360s) with no failed attempts: selects metrics=true and any=true for silent observation
        const slowMetrics = join(dir, 'metrics-slow');
        const outSlow = join(dir, 'out-slow');
        mkdirSync(slowMetrics, { recursive: true });
        writeFileSync(join(slowMetrics, 'ci-metrics.json'), JSON.stringify({
            schema: 1, run: { wallMs: 420000 }, retried: [], jobs: [{ name: 'Package', conclusion: 'success' }],
        }));
        const slow = spawnSync('bash', ['--noprofile', '--norc', '-eo', 'pipefail', '-c', foundShell], {
            cwd: dir,
            env: { ...process.env, INPUTS: emptyInputs, METRICS: slowMetrics, GITHUB_OUTPUT: outSlow },
            encoding: 'utf8',
            timeout: 10000,
        });
        assert.equal(slow.status, 0, slow.stderr);
        const outputsSlow = readFileSync(outSlow, 'utf8');
        assert.doesNotMatch(outputsSlow, /^inputs=true$/m);
        assert.match(outputsSlow, /^metrics=true$/m);
        assert.match(outputsSlow, /^any=true$/m);

        // 4. Oversized ci-metrics.json (> 8 MiB) is skipped before jq parses it
        const hugeMetrics = join(dir, 'metrics-huge');
        const outHuge = join(dir, 'out-huge');
        mkdirSync(hugeMetrics, { recursive: true });
        writeFileSync(join(hugeMetrics, 'ci-metrics.json'), `{"run":{"wallMs":999999},"pad":"${'x'.repeat(8_400_000)}"}`);
        const huge = spawnSync('bash', ['--noprofile', '--norc', '-eo', 'pipefail', '-c', foundShell], {
            cwd: dir,
            env: { ...process.env, INPUTS: emptyInputs, METRICS: hugeMetrics, GITHUB_OUTPUT: outHuge },
            encoding: 'utf8',
            timeout: 10000,
        });
        assert.equal(huge.status, 0, huge.stderr);
        assert.match(huge.stdout, /nothing for Jev to diagnose/);
    } finally {
        rmSync(dir, { recursive: true, force: true });
    }
});
