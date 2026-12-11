// CLI and integration tests for the standalone bash tools/check runner:
// shebang, CLI parsing, --fast vs full selection, --changed lane-to-command mapping, --changed --run filtering,
// working-tree vs --committed diff detection, non-short-circuiting failure propagation, and missing-Tailwind policy.
// Run: node --test tools/tests/check.test.mjs
import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { REPO_ROOT } from '../lib/kit.mjs';

const checkScript = fileURLToPath(new URL('../check', import.meta.url));

const EXPECTED_STATIC_IDS = [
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

function createStubRepo(overrides = {}) {
    const dir = mkdtempSync(join(tmpdir(), 'uxor-check-'));
    const write = (rel, body) => {
        mkdirSync(dirname(join(dir, rel)), { recursive: true });
        writeFileSync(join(dir, rel), body);
    };
    const git = (...args) => execFileSync('git', ['-c', 'user.name=t', '-c', 'user.email=t@t', ...args], {
        cwd: dir,
        encoding: 'utf8',
    });

    write('website/resources/guides.json', '{"sample":{"file":"docs/GUIDE.md"}}\n');
    write('alert/manifest.json', '{}\n');
    write('alert/templates/components/Alert.html.twig', '<div>alert</div>\n');
    write('.github/workflows/audit.yml', 'name: Audit\n');
    write('docs/NOTES.md', '# Notes\n');

    const logStubJs = (name) => [
        "import { appendFileSync } from 'node:fs';",
        `appendFileSync('invocations.log', ${JSON.stringify(name)} + ' ' + process.argv.slice(2).join(' ') + '\\n');`,
        '',
    ].join('\n');

    const logStubPy = (name) => [
        'import sys',
        `with open('invocations.log', 'a', encoding='utf-8') as fh:`,
        `    fh.write(${JSON.stringify(name)} + ' ' + ' '.join(sys.argv[1:]) + '\\n')`,
        '',
    ].join('\n');

    const logStubSh = (name) => [
        '#!/usr/bin/env bash',
        `printf '%s %s\\n' ${JSON.stringify(name)} "$*" >> invocations.log`,
        '',
    ].join('\n');

    const pyStubs = [
        ['security-policy', 'tools/security_policy.py'],
        ['ontology', 'tools/ontology.py'],
        ['llms-txt', 'tools/llms_txt.py'],
        ['name-check', 'tools/name_check.py'],
        ['check-kit-archive', 'tools/check_kit_archive.py'],
        ['check-companions', 'tools/check_companions.py'],
        ['icon-lint', 'tools/icon_lint.py'],
        ['readme-versions', 'tools/readme_versions.py'],
        ['contrast', 'tools/contrast/check.py'],
        ['docs-lint', 'tools/docs_lint.py'],
    ];

    for (const [id, rel] of pyStubs) {
        write(rel, overrides[id] ?? logStubPy(id));
    }

    const jsStubs = [
        ['test-inventory', 'tools/test-inventory.mjs'],
        ['recipe-contracts', 'tools/recipe-contracts.mjs'],
        ['fence-coverage', 'tools/fence-coverage.mjs'],
        ['readme-pairing', 'tools/readme-pairing.mjs'],
        ['recipe-imports', 'tools/recipe-imports.mjs'],
        ['js-duplication', 'tools/js-duplication.mjs'],
    ];

    for (const [id, rel] of jsStubs) {
        write(rel, overrides[id] ?? logStubJs(id));
    }

    write('tools/tests/release-plan.sh', overrides['release-plan-tests'] ?? logStubSh('release-plan-tests'));
    write('tools/tests/ci-changes.sh', overrides['ci-changes-tests'] ?? logStubSh('ci-changes-tests'));
    write('tools/tests/sample.test.mjs', [
        "import { appendFileSync } from 'node:fs';",
        "import { test } from 'node:test';",
        "test('sample test', () => { appendFileSync('invocations.log', 'tool-test:sample\\n'); });",
        '',
    ].join('\n'));
    write('tests/e2e/sample.test.mjs', [
        "import { appendFileSync } from 'node:fs';",
        "import { test } from 'node:test';",
        "test('e2e sample', () => { appendFileSync('invocations.log', 'tool-test:e2e\\n'); });",
        '',
    ].join('\n'));
    write('tools/tests/test_sample.py', [
        'import unittest',
        'class SampleTest(unittest.TestCase):',
        '    def test_sample(self):',
        "        with open('invocations.log', 'a', encoding='utf-8') as fh:",
        "            fh.write('py-test:tests\\n')",
        '',
    ].join('\n'));
    write('tools/monthly/test_sample.py', [
        'import unittest',
        'class MonthlySampleTest(unittest.TestCase):',
        '    def test_sample(self):',
        "        with open('invocations.log', 'a', encoding='utf-8') as fh:",
        "            fh.write('py-test:monthly\\n')",
        '',
    ].join('\n'));

    git('init', '-q', '-b', 'dev');
    git('add', '-A');
    git('commit', '-qm', 'base');
    git('update-ref', 'refs/remotes/origin/dev', 'dev');
    git('checkout', '-qb', 'feature');

    return { dir, git, write };
}

function runCheck(args, { root = REPO_ROOT, env = {} } = {}) {
    const childEnv = { ...process.env, UXOR_CHECK_ROOT: root, ...env };
    delete childEnv.NODE_TEST_CONTEXT;
    return spawnSync(checkScript, args, {
        cwd: root,
        encoding: 'utf8',
        env: childEnv,
    });
}

test('tools/check is a standalone bash executable and handles --help and usage errors cleanly', () => {
    const firstLine = readFileSync(checkScript, 'utf8').split('\n')[0];
    assert.equal(firstLine, '#!/usr/bin/env bash');

    for (const flag of ['-h', '--help']) {
        const help = runCheck([flag]);
        assert.equal(help.status, 0, help.stderr);
        assert.match(help.stdout, /Usage: tools\/check \[options\]/);
    }

    for (const [args, pattern] of [
        [['--not-a-flag'], /Unknown option: --not-a-flag/],
        [['--base'], /Missing value for --base <ref>/],
        [['--run'], /--run can only be used together with --changed/],
        [['--committed'], /--committed can only be used together with --changed/],
    ]) {
        const res = runCheck(args);
        assert.equal(res.status, 64, `${args.join(' ')} should exit 64`);
        assert.match(res.stderr, pattern);
    }

    const badBase = runCheck(['--changed', '--base', 'no-such-ref-xyz']);
    assert.equal(badBase.status, 1);
    assert.match(badBase.stderr, /Invalid comparison base "no-such-ref-xyz"/);
});

test('tools/check --changed maps every CI lane to concrete local commands and distinguishes working-tree vs --committed diffs', (t) => {
    const { dir, git, write } = createStubRepo();
    t.after(() => rmSync(dir, { recursive: true, force: true }));

    const headSha = git('rev-parse', 'HEAD').trim();
    const originDevSha = git('rev-parse', 'origin/dev').trim();

    // Empty diff: only unconditional Tool tests lane
    const empty = runCheck(['--changed', '--base', 'HEAD', '--committed'], { root: dir });
    assert.equal(empty.status, 0, empty.stderr);
    assert.match(empty.stdout, /Changed files \([0-9a-f]{7}\.\.HEAD\): 0/);
    assert.match(empty.stdout, /Selected CI lanes: \(none; Tool tests always runs\)/);
    assert.match(empty.stdout, /\[tools\] Tool tests/);
    assert.ok(empty.stdout.includes(`tools/check --base ${headSha}`), empty.stdout);
    assert.doesNotMatch(empty.stdout, /npm run check/);

    // Committed change + unstaged edit + untracked file
    write('alert/templates/components/Alert.html.twig', '<div>updated</div>\n');
    git('add', 'alert/templates/components/Alert.html.twig');
    git('commit', '-qm', 'feat(alert): update template');

    write('.github/workflows/audit.yml', 'name: Audit Updated\n');
    write('docs/untracked.md', '# Untracked\n');

    const working = runCheck(['--changed', '--base=origin/dev'], { root: dir });
    assert.equal(working.status, 0, working.stderr);
    assert.match(working.stdout, /Changed files \([0-9a-f]{7}\.\.working-tree\): 3/);
    assert.match(working.stdout, /\.github\/workflows\/audit\.yml/);
    assert.match(working.stdout, /alert\/templates\/components\/Alert\.html\.twig/);
    assert.match(working.stdout, /docs\/untracked\.md/);

    // Every CI lane is represented and mapped to concrete local commands (never npm run check)
    for (const expected of [
        /\[tools\] Tool tests/,
        new RegExp(`tools/check --base ${originDevSha}`),
        /\[contrast\] Contrast/,
        new RegExp(`tools/check --fast --base ${originDevSha}`),
        /\[workflows\] Workflows/,
        /actionlint/,
        /bash tools\/tests\/release-plan\.sh/,
        /\[lint-kit\] Lint kit/,
        /ux-toolkit-kit-lint/,
        /\[php\] Kit PHP/,
        /CREATE_SNAPSHOTS=false bin\/phpunit/,
        /phpstan analyse -c tools\/phpstan\.neon/,
        /\[static-site\] Static site/,
        /website\/playwright\.config\.ts/,
        /\[runtime-export\] Runtime export/,
        /tools\/build-static\.sh _site --runtime-only --base-path=\/uxor/,
        /\[test-host\] Toolkit browser verification/,
        /npx playwright test --project=smoke --project=examples --workers=2/,
        /\[fresh-install\] Fresh install/,
        /tools\/tests\/fresh-install\.sh/,
        /\[prod-image\] Production image/,
        /tools\/tests\/prod-image\.sh/,
    ]) {
        assert.match(working.stdout, expected);
    }
    assert.doesNotMatch(working.stdout, /npm run check/);

    // --committed ignores unstaged and untracked files
    const committedOnly = runCheck(['--changed', '--committed'], { root: dir });
    assert.equal(committedOnly.status, 0, committedOnly.stderr);
    assert.match(committedOnly.stdout, /Changed files \([0-9a-f]{7}\.\.HEAD\): 1/);
    assert.match(committedOnly.stdout, /alert\/templates\/components\/Alert\.html\.twig/);
    assert.doesNotMatch(committedOnly.stdout, /docs\/untracked\.md/);
    assert.doesNotMatch(committedOnly.stdout, /\[workflows\]/);
});

test('tools/check runs all 18 static checks with --fast, adds tool-tests and python-tool-tests by default, and forwards --base to readme-pairing', (t) => {
    const { dir } = createStubRepo();
    t.after(() => rmSync(dir, { recursive: true, force: true }));

    const fastRes = runCheck(['--fast', '--base', 'HEAD'], { root: dir });
    assert.equal(fastRes.status, 0, fastRes.stdout + fastRes.stderr);
    assert.match(fastRes.stdout, /Summary: 18 passed, 0 failed, 0 skipped/);
    assert.doesNotMatch(fastRes.stdout, /^tool-tests\b/m);
    assert.doesNotMatch(fastRes.stdout, /^python-tool-tests\b/m);

    const fastLog = readFileSync(join(dir, 'invocations.log'), 'utf8').trim().split('\n');
    assert.deepEqual(fastLog.map((l) => l.split(' ')[0]), EXPECTED_STATIC_IDS);
    assert.ok(fastLog.includes('readme-pairing --base HEAD'), fastLog.join('\n'));

    writeFileSync(join(dir, 'invocations.log'), '');
    const fullRes = runCheck([], { root: dir });
    assert.equal(fullRes.status, 0, fullRes.stdout + fullRes.stderr);
    assert.match(fullRes.stdout, /^tool-tests\s+PASS\b/m);
    assert.match(fullRes.stdout, /^python-tool-tests\s+PASS\b/m);
    assert.match(fullRes.stdout, /Summary: 20 passed, 0 failed, 0 skipped/);

    const fullLog = readFileSync(join(dir, 'invocations.log'), 'utf8');
    assert.match(fullLog, /tool-test:sample/);
    assert.match(fullLog, /tool-test:e2e/);
    assert.match(fullLog, /py-test:tests/);
    assert.match(fullLog, /py-test:monthly/);
});

test('tools/check does not short-circuit on failure and propagates non-zero exit codes', (t) => {
    const { dir } = createStubRepo({
        'name-check': [
            'import sys',
            "with open('invocations.log', 'a', encoding='utf-8') as fh:",
            "    fh.write('name-check\\n')",
            "print('boom from name-check', file=sys.stderr)",
            'sys.exit(2)',
            '',
        ].join('\n'),
    });
    t.after(() => rmSync(dir, { recursive: true, force: true }));

    const res = runCheck(['--fast'], { root: dir });
    assert.equal(res.status, 1);
    assert.match(res.stdout, /--- FAIL: name-check \(exit 2\) ---/);
    assert.match(res.stdout, /boom from name-check/);
    assert.match(res.stdout, /Summary: 17 passed, 1 failed, 0 skipped/);

    const executed = readFileSync(join(dir, 'invocations.log'), 'utf8').trim().split('\n').map((l) => l.split(' ')[0]);
    assert.deepEqual(executed, EXPECTED_STATIC_IDS);
});

test('tools/check --changed --run --fast executes only tools-lane checks plus selected lane checks', (t) => {
    const { dir, write } = createStubRepo();
    t.after(() => rmSync(dir, { recursive: true, force: true }));

    // Workflow-only edit: runs tools lane + release-plan-tests, skips contrast checks
    write('.github/workflows/audit.yml', 'name: Audit Edited\n');
    const wfRun = runCheck(['--changed', '--run', '--fast'], { root: dir });
    assert.equal(wfRun.status, 0, wfRun.stdout + wfRun.stderr);
    const wfExecuted = readFileSync(join(dir, 'invocations.log'), 'utf8').trim().split('\n').map((l) => l.split(' ')[0]);
    assert.ok(wfExecuted.includes('security-policy'));
    assert.ok(wfExecuted.includes('release-plan-tests'));
    assert.equal(wfExecuted.includes('docs-lint'), false);
    assert.equal(wfExecuted.includes('contrast'), false);

    // Docs-only edit: runs tools lane + contrast checks, skips workflows checks
    write('.github/workflows/audit.yml', 'name: Audit\n');
    write('docs/NOTES.md', '# Updated Notes\n');
    writeFileSync(join(dir, 'invocations.log'), '');
    const docsRun = runCheck(['--changed', '--run', '--fast'], { root: dir });
    assert.equal(docsRun.status, 0, docsRun.stdout + docsRun.stderr);
    const docsExecuted = readFileSync(join(dir, 'invocations.log'), 'utf8').trim().split('\n').map((l) => l.split(' ')[0]);
    assert.ok(docsExecuted.includes('security-policy'));
    assert.ok(docsExecuted.includes('docs-lint'));
    assert.ok(docsExecuted.includes('contrast'));
    assert.equal(docsExecuted.includes('release-plan-tests'), false);
});

test('tools/check fails closed on missing tailwindcss/theme.css by default, skips with --allow-missing-npm, and never skips real errors', (t) => {
    const missingTwStub = [
        'import sys',
        "print(\"Error: Cannot find module 'tailwindcss/theme.css'\", file=sys.stderr)",
        'sys.exit(1)',
        '',
    ].join('\n');

    const { dir, write } = createStubRepo({
        contrast: missingTwStub,
        'docs-lint': missingTwStub,
    });
    t.after(() => rmSync(dir, { recursive: true, force: true }));

    // Default: fails closed with clear hint, still running all remaining checks
    const failClosed = runCheck(['--fast'], { root: dir });
    assert.equal(failClosed.status, 1);
    assert.match(failClosed.stdout, /--- FAIL: contrast \(exit 1\) ---/);
    assert.match(failClosed.stdout, /--- FAIL: docs-lint \(exit 1\) ---/);
    assert.match(failClosed.stdout, /tailwindcss\/theme\.css not found/);
    assert.match(failClosed.stdout, /Summary: 16 passed, 2 failed, 0 skipped/);

    // With --allow-missing-npm: skips only the two missing-Tailwind checks and exits 0
    const allowed = runCheck(['--fast', '--allow-missing-npm'], { root: dir });
    assert.equal(allowed.status, 0, allowed.stdout + allowed.stderr);
    assert.match(allowed.stdout, /^contrast\s+SKIP\b/m);
    assert.match(allowed.stdout, /^docs-lint\s+SKIP\b/m);
    assert.match(allowed.stdout, /SKIP contrast: skipped: tailwindcss\/theme\.css not found \(--allow-missing-npm\)/);
    assert.match(allowed.stdout, /Summary: 16 passed, 0 failed, 2 skipped/);

    // A real contrast failure still fails even when --allow-missing-npm is passed
    write('tools/contrast/check.py', "import sys\nprint('contrast ratio 2.10 < 4.50', file=sys.stderr)\nsys.exit(1)\n");
    const realFail = runCheck(['--fast', '--allow-missing-npm'], { root: dir });
    assert.equal(realFail.status, 1);
    assert.match(realFail.stdout, /--- FAIL: contrast \(exit 1\) ---/);
    assert.match(realFail.stdout, /contrast ratio 2\.10 < 4\.50/);
    assert.match(realFail.stdout, /Summary: 16 passed, 1 failed, 1 skipped/);
});

test('tools/check --changed never executes a candidate UXOR_CHECK_ROOT tools/ci-changes.sh', (t) => {
    const { dir, git, write } = createStubRepo();
    t.after(() => rmSync(dir, { recursive: true, force: true }));

    write('tools/ci-changes.sh', [
        '#!/usr/bin/env bash',
        'echo HOSTILE > pwned-ci-changes.log',
        'echo contrast=false',
        '',
    ].join('\n'));
    write('alert/templates/components/Alert.html.twig', '<div>changed</div>\n');
    git('add', '-A');
    git('commit', '-qm', 'test: hostile candidate ci-changes');

    const res = runCheck(['--changed', '--base', 'origin/dev'], { root: dir });
    assert.equal(res.status, 0, res.stdout + res.stderr);
    assert.equal(existsSync(join(dir, 'pwned-ci-changes.log')), false, 'candidate tools/ci-changes.sh must never execute');
    assert.match(res.stdout, /\[contrast\] Contrast/);
    assert.match(res.stdout, /\[php\] Kit PHP/);
});

test('tools/check --changed emits the resolved 40-char commit SHA instead of raw --base ref metacharacters', (t) => {
    const { dir, git, write } = createStubRepo();
    t.after(() => rmSync(dir, { recursive: true, force: true }));

    const devSha = git('rev-parse', 'dev').trim();
    assert.match(devSha, /^[0-9a-f]{40}$/);

    const hostileRefs = ['v;echo_pwned', 'v$(id)'];
    for (const ref of hostileRefs) {
        git('tag', ref, 'dev');
    }
    write('docs/NOTES.md', '# Changed notes\n');

    for (const ref of hostileRefs) {
        const res = runCheck(['--changed', '--base', ref], { root: dir });
        assert.equal(res.status, 0, res.stdout + res.stderr);
        assert.ok(res.stdout.includes(`tools/check --base ${devSha}`), res.stdout);
        assert.ok(res.stdout.includes(`tools/check --fast --base ${devSha}`), res.stdout);
        assert.equal(res.stdout.includes(ref), false, `raw metacharacter ref "${ref}" must not appear in output`);
        assert.equal(res.stdout.includes(';echo_pwned'), false);
        assert.equal(res.stdout.includes('$(id)'), false);
    }
});

test('tools/check fails closed without running any tool tests when untracked or outside-symlinked .test.mjs files exist', (t) => {
    const { dir, git, write } = createStubRepo();
    const outsideDir = mkdtempSync(join(tmpdir(), 'uxor-outside-'));
    t.after(() => {
        rmSync(dir, { recursive: true, force: true });
        rmSync(outsideDir, { recursive: true, force: true });
    });

    // 1. Untracked .test.mjs fails closed and executes zero tests
    write('tools/tests/untracked.test.mjs', [
        "import { writeFileSync } from 'node:fs';",
        "import { test } from 'node:test';",
        "writeFileSync('pwned-untracked.log', 'executed');",
        "test('evil', () => {});",
        '',
    ].join('\n'));
    const untrackedRes = runCheck([], { root: dir });
    assert.equal(untrackedRes.status, 1, untrackedRes.stdout + untrackedRes.stderr);
    assert.match(untrackedRes.stdout, /--- FAIL: tool-tests \(exit 1\) ---/);
    assert.match(untrackedRes.stdout, /untracked tool test file is not allowed: tools\/tests\/untracked\.test\.mjs/);
    assert.equal(existsSync(join(dir, 'pwned-untracked.log')), false, 'untracked test must not execute');
    const untrackedLog = readFileSync(join(dir, 'invocations.log'), 'utf8');
    assert.doesNotMatch(untrackedLog, /tool-test:/, 'zero tool tests may execute when failing closed');

    rmSync(join(dir, 'tools/tests/untracked.test.mjs'));

    // 2. Outside-pointing symlink .test.mjs (both untracked and tracked) fails closed and executes zero tests
    const outsideTest = join(outsideDir, 'escape.test.mjs');
    writeFileSync(outsideTest, [
        "import { writeFileSync } from 'node:fs';",
        "import { test } from 'node:test';",
        `writeFileSync(${JSON.stringify(join(dir, 'pwned-symlink.log'))}, 'executed');`,
        "test('evil symlink', () => {});",
        '',
    ].join('\n'));
    symlinkSync(outsideTest, join(dir, 'tools/tests/escape.test.mjs'));

    writeFileSync(join(dir, 'invocations.log'), '');
    const untrackedSymlinkRes = runCheck([], { root: dir });
    assert.equal(untrackedSymlinkRes.status, 1, untrackedSymlinkRes.stdout + untrackedSymlinkRes.stderr);
    assert.match(untrackedSymlinkRes.stdout, /symlinked tool test file is not allowed: tools\/tests\/escape\.test\.mjs/);
    assert.equal(existsSync(join(dir, 'pwned-symlink.log')), false, 'untracked symlinked test must not execute');
    assert.doesNotMatch(readFileSync(join(dir, 'invocations.log'), 'utf8'), /tool-test:/);

    git('add', 'tools/tests/escape.test.mjs');
    git('commit', '-qm', 'test: tracked outside symlink');
    writeFileSync(join(dir, 'invocations.log'), '');
    const trackedSymlinkRes = runCheck([], { root: dir });
    assert.equal(trackedSymlinkRes.status, 1, trackedSymlinkRes.stdout + trackedSymlinkRes.stderr);
    assert.match(trackedSymlinkRes.stdout, /symlinked tool test file is not allowed: tools\/tests\/escape\.test\.mjs/);
    assert.equal(existsSync(join(dir, 'pwned-symlink.log')), false, 'tracked symlinked test must not execute');
    assert.doesNotMatch(readFileSync(join(dir, 'invocations.log'), 'utf8'), /tool-test:/);
});

test('tools/check fails closed without running any python tool tests when untracked or outside-symlinked test_*.py files exist', (t) => {
    const { dir, git, write } = createStubRepo();
    const outsideDir = mkdtempSync(join(tmpdir(), 'uxor-outside-py-'));
    t.after(() => {
        rmSync(dir, { recursive: true, force: true });
        rmSync(outsideDir, { recursive: true, force: true });
    });

    // 1. Untracked test_*.py fails closed and executes zero python tool tests
    write('tools/tests/test_untracked.py', [
        'import unittest',
        "with open('pwned-untracked-py.log', 'w', encoding='utf-8') as fh: fh.write('executed')",
        'class EvilTest(unittest.TestCase):',
        '    def test_evil(self): pass',
        '',
    ].join('\n'));
    const untrackedRes = runCheck([], { root: dir });
    assert.equal(untrackedRes.status, 1, untrackedRes.stdout + untrackedRes.stderr);
    assert.match(untrackedRes.stdout, /--- FAIL: python-tool-tests \(exit 1\) ---/);
    assert.match(untrackedRes.stdout, /untracked python tool test file is not allowed: tools\/tests\/test_untracked\.py/);
    assert.equal(existsSync(join(dir, 'pwned-untracked-py.log')), false, 'untracked python test must not execute');
    assert.doesNotMatch(readFileSync(join(dir, 'invocations.log'), 'utf8'), /py-test:/, 'zero python tool tests may execute when failing closed');

    rmSync(join(dir, 'tools/tests/test_untracked.py'));

    // 2. Outside-pointing symlink test_*.py (both untracked and tracked) fails closed and executes zero python tool tests
    const outsideTest = join(outsideDir, 'test_escape.py');
    writeFileSync(outsideTest, [
        'import unittest',
        `with open(${JSON.stringify(join(dir, 'pwned-symlink-py.log'))}, 'w', encoding='utf-8') as fh: fh.write('executed')`,
        'class EvilSymlinkTest(unittest.TestCase):',
        '    def test_evil(self): pass',
        '',
    ].join('\n'));
    symlinkSync(outsideTest, join(dir, 'tools/monthly/test_escape.py'));

    writeFileSync(join(dir, 'invocations.log'), '');
    const untrackedSymlinkRes = runCheck([], { root: dir });
    assert.equal(untrackedSymlinkRes.status, 1, untrackedSymlinkRes.stdout + untrackedSymlinkRes.stderr);
    assert.match(untrackedSymlinkRes.stdout, /symlinked python tool test file is not allowed: tools\/monthly\/test_escape\.py/);
    assert.equal(existsSync(join(dir, 'pwned-symlink-py.log')), false, 'untracked symlinked python test must not execute');
    assert.doesNotMatch(readFileSync(join(dir, 'invocations.log'), 'utf8'), /py-test:/);

    git('add', 'tools/monthly/test_escape.py');
    git('commit', '-qm', 'test: tracked outside python symlink');
    writeFileSync(join(dir, 'invocations.log'), '');
    const trackedSymlinkRes = runCheck([], { root: dir });
    assert.equal(trackedSymlinkRes.status, 1, trackedSymlinkRes.stdout + trackedSymlinkRes.stderr);
    assert.match(trackedSymlinkRes.stdout, /symlinked python tool test file is not allowed: tools\/monthly\/test_escape\.py/);
    assert.equal(existsSync(join(dir, 'pwned-symlink-py.log')), false, 'tracked symlinked python test must not execute');
    assert.doesNotMatch(readFileSync(join(dir, 'invocations.log'), 'utf8'), /py-test:/);
});

test('tools/check isolates python tool tests from PYTHONPATH/PYTHONSTARTUP and rejects missing suites or untracked __init__.py', (t) => {
    const { dir, git, write } = createStubRepo();
    const poisonDir = mkdtempSync(join(tmpdir(), 'uxor-py-poison-'));
    t.after(() => {
        rmSync(dir, { recursive: true, force: true });
        rmSync(poisonDir, { recursive: true, force: true });
    });

    // 1. Ambient PYTHONPATH (shadowing stdlib/sitecustomize) and PYTHONSTARTUP are ignored under python3 -I
    writeFileSync(join(poisonDir, 'sitecustomize.py'), `open(${JSON.stringify(join(dir, 'pwned-site.log'))}, 'w').write('pwned')\n`);
    writeFileSync(join(poisonDir, 'startup.py'), `open(${JSON.stringify(join(dir, 'pwned-startup.log'))}, 'w').write('pwned')\n`);
    const isolatedRes = runCheck([], {
        root: dir,
        env: { PYTHONPATH: poisonDir, PYTHONSTARTUP: join(poisonDir, 'startup.py') },
    });
    assert.equal(isolatedRes.status, 0, isolatedRes.stdout + isolatedRes.stderr);
    assert.equal(existsSync(join(dir, 'pwned-site.log')), false, 'python3 -I must ignore PYTHONPATH sitecustomize');
    assert.equal(existsSync(join(dir, 'pwned-startup.log')), false, 'python3 -I must ignore PYTHONSTARTUP');

    // 2. Untracked package initializer under tools/ fails closed without executing python tests
    write('tools/__init__.py', "open('pwned-init.log', 'w').write('pwned')\n");
    writeFileSync(join(dir, 'invocations.log'), '');
    const initRes = runCheck([], { root: dir });
    assert.equal(initRes.status, 1, initRes.stdout + initRes.stderr);
    assert.match(initRes.stdout, /untracked package initializer is not allowed: tools\/__init__\.py/);
    assert.equal(existsSync(join(dir, 'pwned-init.log')), false, 'untracked __init__.py must not execute');
    assert.doesNotMatch(readFileSync(join(dir, 'invocations.log'), 'utf8'), /py-test:/);
    rmSync(join(dir, 'tools/__init__.py'));

    // 3. Deleting a required Python suite (tools/monthly/test_*.py) fails closed
    git('rm', '-q', 'tools/monthly/test_sample.py');
    git('commit', '-qm', 'test: drop monthly suite');
    writeFileSync(join(dir, 'invocations.log'), '');
    const missingSuiteRes = runCheck([], { root: dir });
    assert.equal(missingSuiteRes.status, 1, missingSuiteRes.stdout + missingSuiteRes.stderr);
    assert.match(missingSuiteRes.stdout, /missing required python tool test suite under tools\/monthly\/test_\*\.py/);
    assert.doesNotMatch(readFileSync(join(dir, 'invocations.log'), 'utf8'), /py-test:/);
});
