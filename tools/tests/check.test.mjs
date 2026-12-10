// Unit and CLI tests for tools/check: CLI parsing, --fast selection, --changed lane-to-command mapping,
// fail-closed missing-Tailwind handling, exit code propagation, and working-tree vs committed diff detection.
// Run: node --test tools/tests/check.test.mjs
import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import {
    UsageError,
    buildCheckPlan,
    commandsForLanes,
    formatChangedReport,
    formatSummaryTable,
    parseCiChangesOutput,
    parseCliArgs,
    resolveChangedFiles,
    runChecks,
    staticCheckDefinitions,
} from '../check';
import { REPO_ROOT } from '../lib/kit.mjs';

const checkScript = fileURLToPath(new URL('../check', import.meta.url));

test('parseCliArgs parses supported flags and rejects invalid combinations', () => {
    assert.deepEqual(parseCliArgs([]), {
        fast: false,
        changed: false,
        run: false,
        committed: false,
        allowMissingNpm: false,
        base: undefined,
        help: false,
    });

    assert.deepEqual(parseCliArgs(['--fast', '--allow-missing-npm', '--base', 'origin/dev']), {
        fast: true,
        changed: false,
        run: false,
        committed: false,
        allowMissingNpm: true,
        base: 'origin/dev',
        help: false,
    });

    assert.deepEqual(parseCliArgs(['--changed', '--run', '--committed', '--base=HEAD~2', '--fast']), {
        fast: true,
        changed: true,
        run: true,
        committed: true,
        allowMissingNpm: false,
        base: 'HEAD~2',
        help: false,
    });

    assert.equal(parseCliArgs(['-h']).help, true);
    assert.equal(parseCliArgs(['--help']).help, true);

    assert.throws(() => parseCliArgs(['--base']), UsageError);
    assert.throws(() => parseCliArgs(['--bogus']), UsageError);
    assert.throws(() => parseCliArgs(['--run']), UsageError);
    assert.throws(() => parseCliArgs(['--committed']), UsageError);
});

test('buildCheckPlan toggles tool-tests with --fast, filters lanes, and forwards --base to readme-pairing', () => {
    const full = buildCheckPlan({ root: REPO_ROOT, fast: false });
    const fast = buildCheckPlan({ root: REPO_ROOT, fast: true });

    assert.equal(full.at(-1).id, 'tool-tests');
    assert.ok(full.at(-1).args.includes('tools/tests/check.test.mjs'));
    assert.equal(fast.some((c) => c.id === 'tool-tests'), false);
    assert.equal(full.length, fast.length + 1);

    const expectedStaticIds = [
        'security-policy',
        'ontology',
        'llms-txt',
        'test-inventory',
        'name-check',
        'recipe-contracts',
        'check-kit-archive',
        'check-companions',
        'icon-lint',
        'fence-coverage',
        'readme-versions',
        'readme-pairing',
        'contrast',
        'recipe-imports',
        'js-duplication',
        'docs-lint',
        'release-plan-tests',
        'ci-changes-tests',
    ];
    assert.deepEqual(fast.map((c) => c.id), expectedStaticIds);

    const toolsOnly = buildCheckPlan({ root: REPO_ROOT, fast: true, selectedLanes: [] });
    assert.equal(toolsOnly.some((c) => c.id === 'security-policy'), true);
    assert.equal(toolsOnly.some((c) => c.id === 'docs-lint'), false);
    assert.equal(toolsOnly.some((c) => c.id === 'release-plan-tests'), false);

    const withContrast = buildCheckPlan({ root: REPO_ROOT, fast: true, selectedLanes: ['contrast'], base: 'HEAD~1' });
    const pairing = withContrast.find((c) => c.id === 'readme-pairing');
    assert.deepEqual(pairing.args, ['tools/readme-pairing.mjs', '--base', 'HEAD~1']);
    assert.equal(withContrast.some((c) => c.id === 'docs-lint'), true);
    assert.equal(withContrast.some((c) => c.id === 'release-plan-tests'), false);

    const withWorkflows = buildCheckPlan({ root: REPO_ROOT, fast: true, selectedLanes: ['workflows'] });
    assert.equal(withWorkflows.some((c) => c.id === 'release-plan-tests'), true);
    assert.equal(withWorkflows.some((c) => c.id === 'docs-lint'), false);
});

test('parseCiChangesOutput and commandsForLanes map every CI lane to concrete local commands', () => {
    const parsed = parseCiChangesOutput([
        'lint-kit=true',
        'php=true',
        'static-site=false',
        'runtime-export=false',
        'fresh-install=false',
        'contrast=true',
        'test-host=true',
        'workflows=false',
        'prod-image=false',
    ].join('\n'));
    assert.deepEqual(parsed.selected, ['lint-kit', 'php', 'contrast', 'test-host']);
    assert.equal(parsed.lanes.php, true);
    assert.equal(parsed.lanes.workflows, false);

    const emptyGroups = commandsForLanes([]);
    assert.deepEqual(emptyGroups.map((g) => g.lane), ['tools']);
    assert.deepEqual(emptyGroups[0].commands, ['tools/check']);

    const allLanes = [
        'lint-kit',
        'php',
        'static-site',
        'runtime-export',
        'fresh-install',
        'contrast',
        'test-host',
        'workflows',
        'prod-image',
    ];
    const allGroups = commandsForLanes(allLanes, { base: 'origin/dev' });
    assert.deepEqual(allGroups.map((g) => g.lane), [
        'tools',
        'contrast',
        'workflows',
        'lint-kit',
        'php',
        'static-site',
        'runtime-export',
        'test-host',
        'fresh-install',
        'prod-image',
    ]);

    const joined = allGroups.flatMap((g) => g.commands).join('\n');
    assert.match(joined, /tools\/check --base origin\/dev/);
    assert.match(joined, /tools\/check --fast --base origin\/dev/);
    assert.match(joined, /CREATE_SNAPSHOTS=false bin\/phpunit/);
    assert.match(joined, /phpstan analyse -c tools\/phpstan\.neon/);
    assert.match(joined, /npx playwright test --project=smoke --project=examples --workers=2/);
    assert.match(joined, /website\/playwright\.config\.ts/);
    assert.match(joined, /ux-toolkit-kit-lint/);
    assert.match(joined, /tools\/tests\/fresh-install\.sh/);
    assert.match(joined, /tools\/tests\/prod-image\.sh/);
    assert.match(joined, /actionlint/);
    assert.doesNotMatch(joined, /npm run check/);

    const report = formatChangedReport({
        base: '1234567890abcdef',
        committed: false,
        files: ['alert/templates/components/Alert.html.twig'],
        selected: parsed.selected,
        laneGroups: commandsForLanes(parsed.selected),
    });
    assert.match(report, /Changed files \(1234567\.\.working-tree\): 1/);
    assert.match(report, /Selected CI lanes: lint-kit, php, contrast, test-host/);
});

test('runChecks runs all checks without short-circuiting and propagates failures and missing-Tailwind policy', () => {
    const sample = [
        { id: 'zero-ok', lane: 'tools', command: 'node', args: ['ok.mjs'] },
        { id: 'zero-fail', lane: 'tools', command: 'node', args: ['fail.mjs'] },
        { id: 'needs-tw', lane: 'contrast', command: 'node', args: ['tw.mjs'], requiresTailwind: true },
        { id: 'after-fail', lane: 'tools', command: 'node', args: ['after.mjs'] },
    ];

    const executed = [];
    const runner = (check) => {
        executed.push(check.id);
        if (check.id === 'zero-fail') {
            return { exitCode: 2, durationMs: 15, output: 'boom from zero-fail' };
        }
        return { exitCode: 0, durationMs: 10, output: 'ok' };
    };

    // Fail-closed when tailwindcss/theme.css is missing: runs every non-Tailwind check, fails Tailwind check clearly
    const missingFail = runChecks(sample, { hasTailwind: false, allowMissingNpm: false, runner });
    assert.deepEqual(executed, ['zero-ok', 'zero-fail', 'after-fail']);
    assert.equal(missingFail.ok, false);
    assert.equal(missingFail.passed, 2);
    assert.equal(missingFail.failed, 2);
    assert.equal(missingFail.skipped, 0);
    const table = formatSummaryTable(missingFail);
    assert.match(table, /--- FAIL: zero-fail \(exit 2\) ---/);
    assert.match(table, /boom from zero-fail/);
    assert.match(table, /tailwindcss\/theme\.css not found/);
    assert.match(table, /Summary: 2 passed, 2 failed, 0 skipped/);

    // With --allow-missing-npm, Tailwind checks skip cleanly instead of failing
    executed.length = 0;
    const onlyZeroAndTw = [sample[0], sample[2]];
    const missingSkip = runChecks(onlyZeroAndTw, { hasTailwind: false, allowMissingNpm: true, runner });
    assert.deepEqual(executed, ['zero-ok']);
    assert.equal(missingSkip.ok, true);
    assert.equal(missingSkip.passed, 1);
    assert.equal(missingSkip.failed, 0);
    assert.equal(missingSkip.skipped, 1);
    assert.match(formatSummaryTable(missingSkip), /SKIP needs-tw:/);

    // When Tailwind is available, every check runs
    executed.length = 0;
    const allPass = runChecks(onlyZeroAndTw, { hasTailwind: true, runner });
    assert.deepEqual(executed, ['zero-ok', 'needs-tw']);
    assert.equal(allPass.ok, true);
    assert.equal(allPass.passed, 2);
});

test('staticCheckDefinitions marks only contrast and docs-lint as requiring Tailwind', () => {
    const twChecks = staticCheckDefinitions().filter((c) => c.requiresTailwind).map((c) => c.id);
    assert.deepEqual(twChecks, ['contrast', 'docs-lint']);
});

test('resolveChangedFiles includes committed, unstaged, and untracked changes by default, and respects --committed', (t) => {
    const dir = mkdtempSync(join(tmpdir(), 'uxor-check-'));
    t.after(() => rmSync(dir, { recursive: true, force: true }));
    const git = (...args) => execFileSync('git', ['-c', 'user.name=t', '-c', 'user.email=t@t', ...args], {
        cwd: dir,
        encoding: 'utf8',
    });
    const write = (rel, body) => {
        mkdirSync(dirname(join(dir, rel)), { recursive: true });
        writeFileSync(join(dir, rel), body);
    };

    git('init', '-q', '-b', 'dev');
    write('a.txt', 'one\n');
    write('b.txt', 'one\n');
    git('add', '-A');
    git('commit', '-qm', 'base');
    git('update-ref', 'refs/remotes/origin/dev', 'dev');
    git('checkout', '-qb', 'feature');

    write('a.txt', 'two\n');
    git('add', 'a.txt');
    git('commit', '-qm', 'change a');

    write('b.txt', 'unstaged\n');
    write('untracked.txt', 'new\n');

    const working = resolveChangedFiles({ root: dir });
    assert.deepEqual(working.files, ['a.txt', 'b.txt', 'untracked.txt']);

    const committedOnly = resolveChangedFiles({ root: dir, committed: true });
    assert.deepEqual(committedOnly.files, ['a.txt']);

    assert.throws(() => resolveChangedFiles({ root: dir, base: 'no-such-ref-xyz' }), /Invalid comparison base/);
});

test('CLI: tools/check handles --help, usage errors, and --changed cleanly', () => {
    const help = spawnSync(checkScript, ['--help'], { cwd: REPO_ROOT, encoding: 'utf8' });
    assert.equal(help.status, 0, help.stderr);
    assert.match(help.stdout, /Usage: tools\/check \[options\]/);

    const bad = spawnSync(checkScript, ['--not-a-flag'], { cwd: REPO_ROOT, encoding: 'utf8' });
    assert.equal(bad.status, 64);
    assert.match(bad.stderr, /Unknown option: --not-a-flag/);

    const changed = spawnSync(checkScript, ['--changed', '--base', 'HEAD', '--committed'], {
        cwd: REPO_ROOT,
        encoding: 'utf8',
    });
    assert.equal(changed.status, 0, changed.stderr);
    assert.match(changed.stdout, /Changed files \([0-9a-f]{7}\.\.HEAD\): 0/);
    assert.match(changed.stdout, /\[tools\] Tool tests/);
});
