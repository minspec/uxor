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
const step = workflow.match(/            - name: Jev diagnosis\n([\s\S]*?)(?=\n            # One assessment)/)?.[1];
assert.ok(step, 'the Jev diagnosis step exists');
const shell = step.match(/              run: \|\n([\s\S]*)/)?.[1].split('\n').map((line) => line.slice(18)).join('\n');
assert.ok(shell, 'the diagnosis step has its shell');

test('the total diagnosis budget caps each diagnosis, stops later ones and leaves the advisory step successful', () => {
    const jobMinutes = Number(workflow.match(/        timeout-minutes: (\d+)/)?.[1]);
    const stepMinutes = Number(step.match(/              timeout-minutes: (\d+)/)?.[1]);
    const totalSeconds = Number(step.match(/                  JEV_TOTAL_SECONDS: (\d+)/)?.[1]);
    assert.ok(totalSeconds < stepMinutes * 60 && stepMinutes <= jobMinutes - 4, 'setup and upload have at least four minutes outside the diagnosis step');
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
