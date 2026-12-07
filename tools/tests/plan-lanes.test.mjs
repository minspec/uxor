import assert from 'node:assert/strict';
import { test } from 'node:test';
import { evaluateVerdict, LANES, parseSelection, planLanes } from '../ci/plan-lanes.mjs';

const noneSelected = Object.fromEntries(LANES.filter((l) => l !== 'engines').map((l) => [l, false]));

test('release branches, main pushes, and pull requests targeting main run every verification lane unconditionally fresh', () => {
    for (const input of [
        { ref: 'refs/heads/main', event: 'push', selection: noneSelected },
        { ref: 'refs/heads/release/0.3.8', event: 'push', selection: noneSelected },
        { ref: 'refs/pull/99/merge', baseRef: 'main', event: 'pull_request', selection: noneSelected },
    ]) {
        const plan = planLanes(input);
        assert.equal(plan.releaseTarget, true);
        for (const lane of LANES) {
            if (lane === 'engines') continue;
            assert.equal(plan.lanes[lane], 'run', `${input.ref}: ${lane} must run fresh`);
        }
        assert.equal(plan.importmap, 'run');
        assert.equal(plan.browsers, 'run');
        assert.ok(!Object.values(plan.lanes).includes('reuse'), 'no lane is ever reused');
    }

    const mainPlan = planLanes({ ref: 'refs/heads/main', event: 'push', selection: noneSelected });
    assert.equal(mainPlan.lanes.engines, 'run', 'main push runs Firefox and WebKit fresh');
    assert.equal(mainPlan['browser-matrix'].label.length, 8 + 3 + 3);

    const releaseBranchPlan = planLanes({ ref: 'refs/heads/release/0.3.8', event: 'push', selection: noneSelected });
    assert.equal(releaseBranchPlan.lanes['test-host'], 'run');
    assert.equal(releaseBranchPlan['browser-matrix'].label.length, 8);
});

test('feature branches and dev run only selected lanes fresh, with zero reuse', () => {
    const selection = parseSelection([
        'lint-kit=false',
        'php=true',
        'static-site=false',
        'runtime-export=false',
        'fresh-install=false',
        'contrast=true',
        'test-host=false',
        'workflows=false',
        'prod-image=false',
    ].join('\n'));
    const plan = planLanes({ ref: 'refs/heads/feat/example', event: 'push', selection });
    assert.equal(plan.releaseTarget, false);
    assert.equal(plan.lanes.php, 'run');
    assert.equal(plan.lanes.contrast, 'run');
    assert.equal(plan.lanes['test-host'], 'skip');
    assert.equal(plan.lanes.engines, 'skip');
    assert.equal(plan.importmap, 'run', 'php needs importmap');
    assert.equal(plan.browsers, 'skip');
    assert.deepEqual(plan['browser-matrix'].label, []);
});

test('daily run on dev and engines-only dispatch select Firefox and WebKit with expected shard counts', () => {
    const daily = planLanes({
        ref: 'refs/heads/dev',
        event: 'daily',
        selection: { ...noneSelected, 'fresh-install': true },
    });
    assert.equal(daily.lanes['fresh-install'], 'run');
    assert.equal(daily.lanes.engines, 'run');
    assert.equal(daily.lanes['test-host'], 'skip');
    assert.equal(daily.importmap, 'run');
    assert.equal(daily['browser-matrix'].label.length, 6);

    const enginesOnly = planLanes({ ref: 'refs/heads/release/0.3.8', event: 'engines', selection: noneSelected });
    assert.equal(enginesOnly.lanes.engines, 'run');
    assert.equal(enginesOnly.lanes['test-host'], 'skip');
    assert.equal(enginesOnly['browser-matrix'].label.length, 8);
});

test('verdict passes when every selected lane succeeded and unselected lanes were skipped, and fails closed otherwise', () => {
    const plan = planLanes({
        ref: 'refs/heads/feat/example',
        event: 'push',
        selection: { ...noneSelected, php: true, contrast: true },
    });
    const passingNeeds = {
        changes: { result: 'success' },
        quick: { result: 'success', outputs: { tools: 'success', contrast: 'success', workflows: 'skipped' } },
        importmap: { result: 'success' },
        'lint-kit': { result: 'skipped' },
        php: { result: 'success' },
        'static-site': { result: 'skipped' },
        'runtime-export': { result: 'skipped' },
        'fresh-install': { result: 'skipped' },
        'docker-install': { result: 'skipped' },
        'prod-image': { result: 'skipped' },
        'test-host': { result: 'skipped' },
    };
    const ok = evaluateVerdict({ plan, needs: passingNeeds, event: 'push' });
    assert.equal(ok.ok, true, ok.failures.join('\n'));

    const skippedSelected = evaluateVerdict({
        plan,
        needs: { ...passingNeeds, php: { result: 'skipped' } },
        event: 'push',
    });
    assert.equal(skippedSelected.ok, false);
    assert.match(skippedSelected.failures.join('\n'), /Kit PHP expected success, got skipped/);

    const failedQuickOutput = evaluateVerdict({
        plan,
        needs: { ...passingNeeds, quick: { result: 'success', outputs: { tools: 'success', contrast: 'failure', workflows: 'skipped' } } },
        event: 'push',
    });
    assert.equal(failedQuickOutput.ok, false);
    assert.match(failedQuickOutput.failures.join('\n'), /Contrast expected success, got failure/);
});

test('daily verdict exports engines status and report for the dev engines issue', () => {
    const plan = planLanes({
        ref: 'refs/heads/dev',
        event: 'daily',
        selection: { ...noneSelected, 'fresh-install': true },
    });
    const baseNeeds = {
        changes: { result: 'success' },
        quick: { result: 'success', outputs: { tools: 'success', contrast: 'skipped', workflows: 'skipped' } },
        importmap: { result: 'success' },
        'lint-kit': { result: 'skipped' },
        php: { result: 'skipped' },
        'static-site': { result: 'skipped' },
        'runtime-export': { result: 'skipped' },
        'fresh-install': { result: 'success' },
        'docker-install': { result: 'success' },
        'prod-image': { result: 'skipped' },
        'test-host': { result: 'success' },
    };
    const passed = evaluateVerdict({ plan, needs: baseNeeds, event: 'daily' });
    assert.equal(passed.ok, true);
    assert.equal(passed.enginesStatus, 'passed');

    const failed = evaluateVerdict({ plan, needs: { ...baseNeeds, 'test-host': { result: 'failure' } }, event: 'daily' });
    assert.equal(failed.ok, false);
    assert.equal(failed.enginesStatus, 'failed');
});
