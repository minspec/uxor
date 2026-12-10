// The cases of the monthly job's report tools (tools/monthly/*.mjs, tools/monthly/php-scope.php) and workflow invariants.
// The monthly workflow runs them before its reports; locally: node --test tools/monthly/
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { chmodSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { KIT_SCRIPT_URL, mergeFunctionCoverage, startJsCoverage } from '../../tests/e2e/coverage.ts';
import { stepIn } from '../tests/workflow-step.mjs';
import { summarize, markdown as infectionMarkdown } from './infection.mjs';
import { checkShards, codeLines, controllerName, declaredMethods, ranCharacters, report, scriptAssetPath } from './js-coverage.mjs';
import { parseClover } from './php-coverage.mjs';
import { collect, markdown as trendsMarkdown, screenshotChanges } from './trends.mjs';
import { gather as gatherTimings, markdown as timingsMarkdown, validateCompleteness } from './timings.mjs';
import { merge as mergeScreenshots, screenshotResults } from './screenshots.mjs';

const here = fileURLToPath(new URL('.', import.meta.url));
const repoRoot = fileURLToPath(new URL('../..', import.meta.url));
const run = (script, args) => spawnSync(process.execPath, [join(here, script), ...args], { encoding: 'utf8', env: { ...process.env, GITHUB_STEP_SUMMARY: '' } });
const scratch = () => mkdtempSync(join(tmpdir(), 'monthly-'));

test('controllerName and scriptAssetPath strip AssetMapper\'s digest for controllers and shared libraries', () => {
    assert.equal(controllerName('https://localhost/assets/controllers/uxor_tooltip_controller-a_bKK47.js'), 'uxor_tooltip_controller');
    assert.equal(controllerName('https://localhost/assets/controllers/uxor_calendar_controller--WTY0qc.js'), 'uxor_calendar_controller');
    assert.equal(controllerName('https://localhost/assets/vendor/@hotwired/stimulus/stimulus.index-abcdefg.js'), null);

    assert.equal(scriptAssetPath('https://localhost/assets/controllers/uxor_tooltip_controller-a_bKK47.js'), 'controllers/uxor_tooltip_controller');
    assert.equal(scriptAssetPath('https://localhost/assets/lib/uxor-dialog-a_bKK47.js'), 'lib/uxor-dialog');
    assert.equal(scriptAssetPath('https://localhost/assets/lib/uxor-dialog--WTY0qc.js'), 'lib/uxor-dialog');
    assert.equal(scriptAssetPath('https://localhost/assets/lib/uxor-pending-a_bKK47.js'), 'lib/uxor-pending');
    // undigested filename whose suffix after '-' is 7 chars must still match when knownKeys holds it
    assert.equal(scriptAssetPath('https://localhost/assets/lib/uxor-pending.js', new Set(['lib/uxor-pending'])), 'lib/uxor-pending');
    assert.equal(scriptAssetPath('https://localhost/assets/vendor/@hotwired/stimulus/stimulus.index-abcdefg.js'), null);

    assert.equal(KIT_SCRIPT_URL.test('https://localhost/assets/controllers/uxor_modal_controller-a_bKK47.js'), true);
    assert.equal(KIT_SCRIPT_URL.test('https://localhost/assets/lib/uxor-dialog-a_bKK47.js'), true);
    assert.equal(KIT_SCRIPT_URL.test('https://localhost/assets/vendor/@hotwired/turbo/turbo.es2017-esm-abcdefg.js'), false);
});

test('ranCharacters: an inner range with count 0 overrides the function that ran around it', () => {
    const ran = ranCharacters(10, [
        { functionName: '', ranges: [{ startOffset: 0, endOffset: 10, count: 1 }] },
        { functionName: 'm', ranges: [{ startOffset: 2, endOffset: 8, count: 3 }, { startOffset: 4, endOffset: 6, count: 0 }] },
    ]);
    assert.deepEqual([...ran], [1, 1, 1, 1, 0, 0, 1, 1, 1, 1]);
});

test('codeLines leaves out blank lines, line comments and doc comments, not code with a trailing comment', () => {
    const source = ['/**', ' * Doc.', ' */', '', 'a(); // note', '    // only a comment', '    /* one line */ b();', "c('image/*');", 'd();'].join('\n');
    assert.deepEqual([...codeLines(source).keys()], [4, 6, 7, 8]);
    assert.equal(source.slice(codeLines(source).get(6), codeLines(source).get(6) + 4), 'b();');
});

test('declaredMethods reads class members and top-level library functions, not control flow', () => {
    const source = [
        'export function helper(x) {',
        '    return x;',
        '}',
        'function internal() {}',
        'export default class extends Controller {',
        '    connect() {',
        '        if (x) {',
        '        }',
        '    }',
        '    get #canvas() {',
        '    }',
        '    async #load(a, b) {',
        '    }',
        '    static isFoo() {',
        '    }',
        '}',
        '',
    ].join('\n');
    assert.deepEqual(declaredMethods(source), ['helper', 'internal', 'connect', 'get #canvas', '#load', 'isFoo']);
});

test('mergeFunctionCoverage unions covered branches across V8 snapshots without losing either branch', () => {
    // Snapshot 1 ran [10..30), missed [30..60); Snapshot 2 ran [10..15) and [30..50), missed [15..30) and [50..60)
    const a = { functionName: 'f', ranges: [{ startOffset: 10, endOffset: 60, count: 1 }, { startOffset: 30, endOffset: 60, count: 0 }] };
    const b = { functionName: 'f', ranges: [{ startOffset: 10, endOffset: 60, count: 1 }, { startOffset: 15, endOffset: 30, count: 0 }, { startOffset: 50, endOffset: 60, count: 0 }] };
    const merged = mergeFunctionCoverage(a, b);
    const ranA = ranCharacters(60, [a]);
    const ranB = ranCharacters(60, [b]);
    const ranMerged = ranCharacters(60, [merged]);
    assert.deepEqual([...ranMerged], [...ranA].map((v, i) => v | ranB[i]));

    // Snapshot 2 ran the whole function (no inner 0 range): must clear Snapshot 1's uncovered range
    const full = { functionName: 'f', ranges: [{ startOffset: 10, endOffset: 60, count: 1 }] };
    const cleared = mergeFunctionCoverage(a, full);
    assert.deepEqual(cleared.ranges, [{ startOffset: 10, endOffset: 60, count: 2 }]);
});

test('startJsCoverage flushes CDP coverage before navigations, captures assets/lib, and records status overrides', async () => {
    const dir = scratch();
    const ctrlSource = 'export default class {\n    connect() {}\n    disconnect() {}\n}\n';
    const libSource = 'export function shared() { return 1; }\n';
    const ctrlUrl = 'https://localhost/assets/controllers/uxor_demo_controller-a_bKK47.js';
    const libUrl = 'https://localhost/assets/lib/uxor-shared-a_bKK47.js';
    const connectAt = ctrlSource.indexOf('connect()');
    const disconnectAt = ctrlSource.indexOf('disconnect()');

    let docPhase = 1;
    const cdpListeners = new Map();
    const pageListeners = new Map();
    const emit = (map, event, payload) => (map.get(event) ?? []).forEach((fn) => fn(payload));
    const on = (map, event, fn) => map.set(event, [...(map.get(event) ?? []), fn]);
    const off = (map, event, fn) => map.set(event, (map.get(event) ?? []).filter((f) => f !== fn));

    const cdp = {
        on: (event, fn) => on(cdpListeners, event, fn),
        off: (event, fn) => off(cdpListeners, event, fn),
        detach: async () => {},
        send: async (method, params) => {
            if ('Debugger.getScriptSource' === method) {
                return { scriptSource: params.scriptId.startsWith('lib') ? libSource : ctrlSource };
            }
            if ('Profiler.takePreciseCoverage' === method) {
                if (1 === docPhase) {
                    // Before reload: disconnect() ran in doc 1, shared() ran in lib
                    return {
                        result: [
                            {
                                scriptId: 'ctrl-1',
                                url: ctrlUrl,
                                functions: [
                                    { functionName: '', ranges: [{ startOffset: 0, endOffset: ctrlSource.length, count: 1 }] },
                                    { functionName: 'connect', ranges: [{ startOffset: connectAt, endOffset: disconnectAt - 1, count: 1 }] },
                                    { functionName: 'disconnect', ranges: [{ startOffset: disconnectAt, endOffset: ctrlSource.length - 2, count: 1 }] },
                                ],
                            },
                            {
                                scriptId: 'lib-1',
                                url: libUrl,
                                functions: [
                                    { functionName: '', ranges: [{ startOffset: 0, endOffset: libSource.length, count: 1 }] },
                                    { functionName: 'shared', ranges: [{ startOffset: 0, endOffset: libSource.length - 1, count: 1 }] },
                                ],
                            },
                        ],
                    };
                }
                // After reload: doc 1's scripts are gone from V8; doc 2 only ran connect(), never disconnect()
                return {
                    result: [
                        {
                            scriptId: 'ctrl-2',
                            url: ctrlUrl,
                            functions: [
                                { functionName: '', ranges: [{ startOffset: 0, endOffset: ctrlSource.length, count: 1 }] },
                                { functionName: 'connect', ranges: [{ startOffset: connectAt, endOffset: disconnectAt - 1, count: 1 }] },
                                { functionName: 'disconnect', ranges: [{ startOffset: disconnectAt, endOffset: ctrlSource.length - 2, count: 0 }] },
                            ],
                        },
                    ],
                };
            }
            return {};
        },
    };
    const mainFrame = {};
    const page = {
        context: () => ({
            browser: () => ({ browserType: () => ({ name: () => 'chromium' }) }),
            newCDPSession: async () => cdp,
        }),
        mainFrame: () => mainFrame,
        on: (event, fn) => on(pageListeners, event, fn),
        off: (event, fn) => off(pageListeners, event, fn),
        goto: async () => {
            emit(cdpListeners, 'Debugger.scriptParsed', { scriptId: 'ctrl-1', url: ctrlUrl });
            emit(cdpListeners, 'Debugger.scriptParsed', { scriptId: 'lib-1', url: libUrl });
        },
        reload: async () => {
            docPhase = 2;
            emit(cdpListeners, 'Debugger.scriptParsed', { scriptId: 'ctrl-2', url: ctrlUrl });
        },
        goBack: async () => {},
        goForward: async () => {},
    };
    const testInfo = { testId: 'nav-test', retry: 0, titlePath: ['motion', 'multi-nav'], project: { name: 'smoke' }, status: 'passed' };

    const stop = await startJsCoverage(page, testInfo, dir);
    await page.goto('/one');
    await page.reload();
    await stop();

    const saved = JSON.parse(readFileSync(join(dir, 'nav-test-0.json'), 'utf8'));
    assert.equal(saved.status, 'passed');
    assert.equal(saved.scripts.length, 2, 'captures both controller and assets/lib script');
    const ctrl = saved.scripts.find((s) => s.url === ctrlUrl);
    const disconnectFn = ctrl.functions.find((fn) => 'disconnect' === fn.functionName);
    assert.equal(disconnectFn.ranges[0].count, 1, 'pre-reload disconnect() execution survives reload');

    // Guard failure override marks recording as failed so js-coverage.mjs excludes it
    const stopFailed = await startJsCoverage(page, { ...testInfo, testId: 'guard-fail' }, dir);
    await stopFailed('failed');
    assert.equal(JSON.parse(readFileSync(join(dir, 'guard-fail-0.json'), 'utf8')).status, 'failed');
});

test('report merges controllers and assets/lib, excludes failed attempts, and fails closed on SHA-256 mismatch', () => {
    const root = scratch();
    const source = 'export default class {\n    a() {\n        x();\n    }\n    b() {\n        y();\n    }\n}\n';
    const libSource = 'export function util() {\n    return 1;\n}\n';
    for (const recipe of ['one', 'two']) {
        mkdirSync(join(root, recipe, 'assets/controllers'), { recursive: true });
        writeFileSync(join(root, recipe, 'manifest.json'), '{}');
        writeFileSync(join(root, recipe, `assets/controllers/${recipe}_controller.js`), source);
    }
    mkdirSync(join(root, 'shared/assets/lib'), { recursive: true });
    writeFileSync(join(root, 'shared/manifest.json'), '{}');
    writeFileSync(join(root, 'shared/assets/lib/uxor-pending.js'), libSource);

    mkdirSync(join(root, 'test-host/assets/controllers'), { recursive: true });
    writeFileSync(join(root, 'test-host/assets/controllers/own_controller.js'), source); // no manifest: not the kit's
    const a = source.indexOf('a()');
    const b = source.indexOf('b()');
    const script = (aCount, bCount) => ({
        url: 'https://localhost/assets/controllers/one_controller-abcdefg.js',
        functions: [
            { functionName: '', ranges: [{ startOffset: 0, endOffset: source.length, count: 1 }] },
            { functionName: 'a', ranges: [{ startOffset: a, endOffset: b - 5, count: aCount }] },
            { functionName: 'b', ranges: [{ startOffset: b, endOffset: source.length - 2, count: bCount }] },
            { functionName: 'this.element.addEventListener.once', ranges: [{ startOffset: b + 4, endOffset: b + 8, count: 0 }] },
        ],
    });
    const sha256 = createHash('sha256').update(source).digest('hex');
    const libSha = createHash('sha256').update(libSource).digest('hex');
    const libScript = {
        url: 'https://localhost/assets/lib/uxor-pending-abcdefg.js',
        sha256: libSha,
        functions: [
            { functionName: '', ranges: [{ startOffset: 0, endOffset: libSource.length, count: 1 }] },
            { functionName: 'util', ranges: [{ startOffset: 0, endOffset: libSource.length - 1, count: 1 }] },
        ],
    };
    const recordings = [
        { test: 't1', status: 'passed', scripts: [{ ...script(1, 0), sha256 }, libScript] },
        // failed attempt that ran b(): must be excluded from coverage
        { test: 't1-failed', status: 'failed', scripts: [{ ...script(1, 1), sha256 }] },
        { test: 't2', status: 'passed', scripts: [{ ...script(0, 0), sha256 }, { url: 'https://localhost/assets/controllers/own_controller-abcdefg.js', sha256, functions: [] }] },
    ];
    const result = report(root, recordings);
    assert.deepEqual(Object.keys(result.controllers), [
        'one/assets/controllers/one_controller.js',
        'shared/assets/lib/uxor-pending.js',
        'two/assets/controllers/two_controller.js',
    ]);
    assert.equal(result.recordings, 2);
    assert.equal(result.excluded, 1);
    const one = result.controllers['one/assets/controllers/one_controller.js'];
    assert.equal(one.loaded, true);
    assert.deepEqual(one.methods, { run: 1, total: 2 });
    assert.deepEqual(one.neverRun, ['b'], 'failed attempt running b() is excluded');
    assert.ok(one.lines.covered > 0 && one.lines.covered < one.lines.total);
    const shared = result.controllers['shared/assets/lib/uxor-pending.js'];
    assert.equal(shared.loaded, true);
    assert.deepEqual(shared.neverRun, []);
    const two = result.controllers['two/assets/controllers/two_controller.js'];
    assert.equal(two.loaded, false);
    assert.deepEqual(two.neverRun, ['a', 'b']);
    assert.equal(result.totals.neverRun, 3);

    // a served copy that is not the recipe's file fails closed instead of silently degrading to 0%
    assert.throws(
        () => report(root, [{ test: 't', status: 'passed', scripts: [{ ...script(1, 1), sha256: 'other' }] }]),
        /served script SHA-256 mismatch[\s\S]*one_controller\.js[\s\S]*served another copy/,
    );
});

test('js-coverage fails on missing recordings, missing/empty shards, and SHA-256 mismatch without writing output', () => {
    const empty = scratch();
    const result = run('js-coverage.mjs', ['--out', join(empty, 'out'), empty]);
    assert.equal(result.status, 2);
    assert.match(result.stderr, /no JS coverage to report: no recorded test/);

    // --shards 3 rejects missing shard 2/3 and empty shard 3/3
    const sharded = scratch();
    mkdirSync(join(sharded, 'raw/js-coverage-raw-1'), { recursive: true });
    mkdirSync(join(sharded, 'raw/js-coverage-raw-3'), { recursive: true });
    writeFileSync(join(sharded, 'raw/js-coverage-raw-1/t1-0.json'), JSON.stringify({ test: 't1', status: 'passed', scripts: [] }));
    const missingShard = run('js-coverage.mjs', ['--shards', '3', '--out', join(sharded, 'out'), join(sharded, 'raw')]);
    assert.equal(missingShard.status, 2);
    assert.match(missingShard.stderr, /shard 2\/3 missing/);
    assert.match(missingShard.stderr, /shard 3\/3 recorded no tests/);
    assert.equal(existsSync(join(sharded, 'out/js-coverage.json')), false);

    // checkShards accepts complete shards 1..3
    mkdirSync(join(sharded, 'raw/js-coverage-raw-2'), { recursive: true });
    writeFileSync(join(sharded, 'raw/js-coverage-raw-2/t2-0.json'), JSON.stringify({ test: 't2', status: 'passed', scripts: [] }));
    writeFileSync(join(sharded, 'raw/js-coverage-raw-3/t3-0.json'), JSON.stringify({ test: 't3', status: 'passed', scripts: [] }));
    assert.equal(checkShards([join(sharded, 'raw')], 3).length, 3);

    // Malformed recordings ({}, missing status, missing scripts) fail closed in checkShards and CLI without writing output
    for (const [label, payload, expected] of [
        ['empty object', {}, /missing status/],
        ['missing status', { test: 't', scripts: [] }, /missing status/],
        ['missing scripts', { test: 't', status: 'passed' }, /missing scripts/],
    ]) {
        const bad = scratch();
        mkdirSync(join(bad, 'raw/js-coverage-raw-1'), { recursive: true });
        writeFileSync(join(bad, 'raw/js-coverage-raw-1/t-0.json'), JSON.stringify(payload));
        assert.throws(() => checkShards([join(bad, 'raw')], 1), expected, label);
        const badCli = run('js-coverage.mjs', ['--shards', '1', '--out', join(bad, 'out'), join(bad, 'raw')]);
        assert.equal(badCli.status, 2, label);
        assert.match(badCli.stderr, expected, label);
        assert.equal(existsSync(join(bad, 'out/js-coverage.json')), false, label);
    }

    // SHA-256 mismatch on a real kit controller exits 3 and writes no js-coverage.json
    const staleDir = scratch();
    writeFileSync(
        join(staleDir, 't-0.json'),
        JSON.stringify({
            test: 't',
            status: 'passed',
            scripts: [{ url: 'https://localhost/assets/controllers/uxor_modal_controller-abcdefg.js', sha256: 'deadbeef', functions: [] }],
        }),
    );
    const mismatch = run('js-coverage.mjs', ['--out', join(staleDir, 'out'), staleDir]);
    assert.equal(mismatch.status, 3);
    assert.match(mismatch.stderr, /SHA-256 mismatch/);
    assert.equal(existsSync(join(staleDir, 'out/js-coverage.json')), false);
});

const clover = (statements, covered) => `<?xml version="1.0"?>
<coverage><project><package name="App">
<file name="/repo/data-table/src/UXor/DataTable/Filter.php">
<class name="App\\UXor\\DataTable\\Filter" namespace="App"><metrics methods="2" coveredmethods="1" statements="${statements}" coveredstatements="${covered}"/></class>
<line num="10" type="method" name="choices" visibility="public" count="3"/>
<line num="11" type="stmt" count="3"/>
<line num="15" type="method" name="label" visibility="public" count="0"/>
<line num="16" type="stmt" count="0"/>
<metrics loc="20" ncloc="18" classes="1" methods="2" coveredmethods="1" statements="${statements}" coveredstatements="${covered}"/>
</file></package></project></coverage>`;

test('parseClover reports each recipe file relative to the repository, with the methods no test runs', () => {
    const result = parseClover(clover(4, 3), '/repo');
    assert.deepEqual(result.files['data-table/src/UXor/DataTable/Filter.php'], {
        classes: ['App\\UXor\\DataTable\\Filter'],
        lines: { covered: 3, total: 4, pct: 75 },
        methods: { run: 1, total: 2 },
        neverRun: ['label'],
    });
    assert.deepEqual(result.totals.lines, { covered: 3, total: 4, pct: 75 });
});

test('php-coverage fails clearly without a report (no driver) and on a report that measured nothing', () => {
    const dir = scratch();
    const missing = run('php-coverage.mjs', ['--out', dir, join(dir, 'clover.xml')]);
    assert.equal(missing.status, 2);
    assert.match(missing.stderr, /no coverage driver \(pcov\) loaded/);
    writeFileSync(join(dir, 'empty.xml'), clover(0, 0));
    const empty = run('php-coverage.mjs', ['--out', dir, join(dir, 'empty.xml')]);
    assert.equal(empty.status, 3);
    assert.match(empty.stderr, /measured no line/);
});

test('php-scope.php verifies PSR-4 alignment for the real kit and fails closed on unmapped or broken recipe src/', (t) => {
    const probe = spawnSync('php', ['--version'], { encoding: 'utf8' });
    if (probe.error?.code === 'ENOENT') {
        t.skip('PHP CLI is unavailable');
        return;
    }
    const out = scratch();
    t.after(() => rmSync(out, { recursive: true, force: true }));
    const real = spawnSync('php', [join(here, 'php-scope.php'), '--timeout=45', out], { encoding: 'utf8' });
    assert.equal(real.status, 0, real.stdout + real.stderr);
    const phpunitXml = readFileSync(join(out, 'phpunit.xml'), 'utf8');
    const infectionJson = JSON.parse(readFileSync(join(out, 'infection.json5'), 'utf8'));
    assert.equal(infectionJson.timeout, 45);
    assert.ok(infectionJson.source.directories.some((dir) => dir.endsWith('/markdown-editor/src')));
    assert.match(phpunitXml, /markdown-editor\/src/);

    // Scratch repo with an unmapped recipe src/ fails closed
    const fake = scratch();
    t.after(() => rmSync(fake, { recursive: true, force: true }));
    mkdirSync(join(fake, 'alpha/src/UXor/Alpha'), { recursive: true });
    mkdirSync(join(fake, 'beta/src/UXor/Beta'), { recursive: true });
    mkdirSync(join(fake, 'test-host/src'), { recursive: true });
    writeFileSync(join(fake, 'alpha/manifest.json'), '{}');
    writeFileSync(join(fake, 'alpha/src/UXor/Alpha/A.php'), '<?php\n');
    writeFileSync(join(fake, 'beta/manifest.json'), '{}');
    writeFileSync(join(fake, 'beta/src/UXor/Beta/B.php'), '<?php\n');
    writeFileSync(join(fake, 'test-host/phpunit.dist.xml'), readFileSync(join(repoRoot, 'test-host/phpunit.dist.xml'), 'utf8'));
    writeFileSync(
        join(fake, 'test-host/composer.json'),
        JSON.stringify({ autoload: { 'psr-4': { 'App\\': 'src/', 'App\\UXor\\Alpha\\': '../alpha/src/UXor/Alpha/' } } }),
    );
    const unmapped = spawnSync('php', [join(here, 'php-scope.php'), `--root=${fake}`, join(fake, 'out')], { encoding: 'utf8' });
    assert.equal(unmapped.status, 1, unmapped.stdout + unmapped.stderr);
    assert.match(unmapped.stderr, /autoload\.psr-4 does not cover: beta\/src/);

    // Mapping both recipes passes, while a dangling PSR-4 mapping fails
    writeFileSync(
        join(fake, 'test-host/composer.json'),
        JSON.stringify({
            autoload: {
                'psr-4': {
                    'App\\': 'src/',
                    'App\\UXor\\Alpha\\': '../alpha/src/UXor/Alpha/',
                    'App\\UXor\\Beta\\': '../beta/src/UXor/Beta/',
                    'App\\UXor\\Ghost\\': '../ghost/src/UXor/Ghost/',
                },
            },
        }),
    );
    const broken = spawnSync('php', [join(here, 'php-scope.php'), `--root=${fake}`, join(fake, 'out2')], { encoding: 'utf8' });
    assert.equal(broken.status, 1, broken.stdout + broken.stderr);
    assert.match(broken.stderr, /points to missing directory "\.\.\/ghost\/src\/UXor\/Ghost\/"/);
});

const infectionLog = {
    stats: { totalMutantsCount: 3, killedCount: 1, notCoveredCount: 1, escapedCount: 1, errorCount: 0, syntaxErrorCount: 0, skippedCount: 0, ignoredCount: 0, timeOutCount: 0, msi: 33.3, mutationCodeCoverage: 66.6, coveredCodeMsi: 50 },
    escaped: [{ mutator: { mutatorName: 'CastString', originalFilePath: '/repo/data-table/src/A.php', originalStartLine: 12 }, diff: '-(string) $id\n+$id' }],
    uncovered: [{ mutator: { mutatorName: 'Coalesce', originalFilePath: '/repo/editor/src/B.php', originalStartLine: 3 }, diff: '-a ?? b\n+b ?? a' }],
};

test('Infection\'s log: the counts and every survivor, escaped and not covered, with its place', () => {
    const result = summarize(infectionLog, '/repo');
    assert.equal(result.stats.msi, 33.3);
    assert.deepEqual(result.survivors.map((m) => `${m.file}:${m.line} ${m.mutator} ${m.status}`), ['data-table/src/A.php:12 CastString escaped', 'editor/src/B.php:3 Coalesce not covered']);
    assert.match(infectionMarkdown(result, 1), /the first 1 of 2; all in survivors\.md/);
});

test('infection fails clearly without a log, with an invalid one and with no mutant', () => {
    const dir = scratch();
    assert.equal(run('infection.mjs', ['--out', dir, join(dir, 'infection.json')]).status, 2);
    writeFileSync(join(dir, 'bad.json'), '{');
    assert.equal(run('infection.mjs', ['--out', dir, join(dir, 'bad.json')]).status, 3);
    writeFileSync(join(dir, 'none.json'), JSON.stringify({ stats: { ...infectionLog.stats, totalMutantsCount: 0 } }));
    const none = run('infection.mjs', ['--out', dir, join(dir, 'none.json')]);
    assert.equal(none.status, 3);
    assert.match(none.stderr, /holds no mutant/);
    writeFileSync(join(dir, 'ok.json'), JSON.stringify(infectionLog));
    assert.equal(run('infection.mjs', ['--out', dir, join(dir, 'ok.json')]).status, 0);
});

const php = { totals: { lines: { covered: 3, total: 4, pct: 75 }, methods: { run: 1, total: 2 } }, files: { 'a.php': { lines: { pct: 75 }, neverRun: ['label'] } } };
const js = (pct, neverRun) => ({ totals: { lines: { covered: 1, total: 2, pct }, methods: { run: 1, total: 2 } }, controllers: { 'x/assets/controllers/x_controller.js': { lines: { pct }, neverRun } } });

test('trends: the first run says there is no previous run, and a missing report is "not reported", not 0', () => {
    const current = collect({ php, infection: null, js: js(50, ['b']) }, { ref: 'dev', commit: 'abcdef1234', date: '2026-11-03T04:37:00Z' });
    const text = trendsMarkdown(current, null, 'no earlier successful run of this workflow');
    assert.match(text, /\*\*No previous run\*\* to compare with: no earlier successful run of this workflow/);
    assert.match(text, /\| Infection MSI \| not reported \| — \|/);
    assert.match(text, /\| PHP lines \| 75% \| — \|/);
});

test('trends: the change since the previous run, and the methods that newly never run', () => {
    const previous = collect({ php, infection: { stats: { msi: 70, coveredMsi: 70, escaped: 5, notCovered: 0, total: 20 }, byFile: { 'a.php': 5 } }, js: js(60, []) }, { ref: 'dev', commit: '1111111', date: '2026-10-03T04:37:00Z' });
    const current = collect({ php, infection: { stats: { msi: 75.5, coveredMsi: 75.5, escaped: 4, notCovered: 0, total: 20 }, byFile: { 'a.php': 4 } }, js: js(50, ['b']) }, { ref: 'dev', commit: '2222222', date: '2026-11-03T04:37:00Z' });
    const text = trendsMarkdown(current, previous);
    assert.match(text, /\| Infection MSI \| 75\.5% \| 70% \| \+5\.5 \|/);
    assert.match(text, /\| JS controller lines \| 50% \| 60% \| -10 \|/);
    assert.match(text, /- `x\/assets\/controllers\/x_controller\.js` `b`/);
    assert.match(text, /- `a\.php` 5 → 4/);
});

test('trends.mjs writes monthly.json, the artifact the next run compares with', () => {
    const dir = scratch();
    writeFileSync(join(dir, 'php.json'), JSON.stringify(php));
    const result = run('trends.mjs', ['--out', dir, '--php', join(dir, 'php.json'), '--ref', 'dev', '--commit', 'abc', '--previous-note', 'none yet']);
    assert.equal(result.status, 0, result.stderr);
    const saved = JSON.parse(readFileSync(join(dir, 'monthly.json'), 'utf8'));
    assert.equal(saved.version, 1);
    assert.equal(saved.php.lines.pct, 75);
    assert.equal(saved.js, null);
});

// A Playwright JSON report holding the given tests: [project, file, line, title, results, annotations?]
const pwReport = (tests, errors = []) => ({
    config: { version: '1.58.2', projects: [] },
    errors,
    suites: [{
        title: 'f', file: 'f', specs: tests.map(([project, file, line, title, results, annotations = []]) => ({
            title, file, line, ok: true, tests: [{ projectName: project, status: 'expected', annotations, results }],
        })),
    }],
});
const timing = (step, durationMs, inpMs) => ({ type: 'timing', description: JSON.stringify({ step, durationMs, inpMs }) });

test('timings: per step, the median, the spread (p25–p75), min and max over every passed run, and the median INP', () => {
    const runs = [12, 10, 30, 11, 13].map((ms, i) => ['smoke', 'tests/e2e/counts.spec.ts', 35, 'dropdown', [{ status: 'passed', annotations: [timing('dropdown open', ms, i < 4 ? 40 + i : null), timing('dropdown close', 5, null)] }]]);
    // a failed run's timings are left out: the step may not have completed
    runs.push(['smoke', 'tests/e2e/counts.spec.ts', 35, 'dropdown', [{ status: 'failed', annotations: [timing('dropdown open', 999, 999)] }]]);
    const { steps } = gatherTimings([pwReport(runs)]);
    assert.deepEqual(steps['dropdown open'], { runs: 5, medianMs: 12, p25Ms: 11, p75Ms: 13, spreadMs: 2, minMs: 10, maxMs: 30, inpMedianMs: 41.5, inpSpreadMs: 1.5, inpRuns: 4 });
    assert.equal(steps['dropdown close'].inpMedianMs, null, 'no interaction recorded: null, not 0');
    const text = timingsMarkdown({ steps });
    assert.match(text, /\| dropdown open \| 5 \| 12 ms \| 11–13 ms \(2\) \| 10–30 ms \| 41\.5 ms \|/);
    assert.match(text, /\| dropdown close \| 5 \| 5 ms \| 5–5 ms \(0\) \| 5–5 ms \| — \|/);
});

test('timings.mjs enforces repeat and step completeness when --repeats or --expect-steps is passed', () => {
    const dir = scratch();
    writeFileSync(join(dir, 'results.json'), JSON.stringify(pwReport([['smoke', 'c.spec.ts', 1, 't', [{ status: 'passed', annotations: [] }]]])));
    const result = run('timings.mjs', ['--out', dir, join(dir, 'results.json')]);
    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /no timing/);

    const ok = scratch();
    const fiveClean = [10, 11, 12, 13, 14].map((ms) => ['smoke', 'tests/e2e/counts.spec.ts', 1, 'modal', [{ status: 'passed', annotations: [timing('modal open', ms, null)] }]]);
    writeFileSync(join(ok, 'results.json'), JSON.stringify(pwReport(fiveClean)));
    const written = run('timings.mjs', ['--repeats', '5', '--expect-steps', 'modal open', '--out', ok, join(ok, 'results.json')]);
    assert.equal(written.status, 0, written.stderr);
    assert.equal(JSON.parse(readFileSync(join(ok, 'timings.json'), 'utf8')).steps['modal open'].runs, 5);

    // 4 repeats instead of 5 fails without writing timings.json
    const shortDir = scratch();
    writeFileSync(join(shortDir, 'results.json'), JSON.stringify(pwReport(fiveClean.slice(0, 4))));
    const shortRun = run('timings.mjs', ['--repeats', '5', '--out', join(shortDir, 'out'), join(shortDir, 'results.json')]);
    assert.equal(shortRun.status, 1);
    assert.match(shortRun.stderr, /expected exactly 5/);
    assert.equal(existsSync(join(shortDir, 'out/timings.json')), false);

    // A retried attempt (failed then passed) is rejected under --repeats 5
    const retried = [...fiveClean.slice(0, 4), ['smoke', 'tests/e2e/counts.spec.ts', 1, 'modal', [{ status: 'failed', annotations: [] }, { status: 'passed', annotations: [timing('modal open', 15, null)] }]]];
    const retriedProblems = validateCompleteness([pwReport(retried)], gatherTimings([pwReport(retried)]), { repeats: 5 });
    assert.ok(retriedProblems.some((p) => /1 retried/.test(p)), retriedProblems.join('\n'));

    // A missing expected step fails closed
    const missingStep = validateCompleteness([pwReport(fiveClean)], gatherTimings([pwReport(fiveClean)]), { repeats: 5, expectedSteps: ['modal open', 'modal close'] });
    assert.ok(missingStep.some((p) => /missing expected step "modal close"/.test(p)), missingStep.join('\n'));

    // Invalid --repeats fails with 64
    assert.equal(run('timings.mjs', ['--repeats', '0', '--out', ok, join(ok, 'results.json')]).status, 64);
});

test('screenshots: classifies differs only when every error is a comparison diff, handles forms parity, and fails on unexecuted tests', () => {
    const differs = { status: 'failed', errors: [{ message: 'Error: expect(page).toHaveScreenshot(expected) failed\n\n  1203 pixels (ratio 0.01 of all image pixels) are different.' }] };
    const size = { status: 'failed', errors: [{ message: 'Error: expect(page).toHaveScreenshot(expected) failed\n\n  Expected an image 800px by 600px, received 800px by 610px.' }] };
    const maskedCsp = {
        status: 'failed',
        errors: [
            { message: 'Error: expect(page).toHaveScreenshot(expected) failed\n\n  500 pixels (ratio 0.02 of all image pixels) are different.' },
            { message: 'Error: console errors, page errors, CSP violations or failed requests\n\nExpected: []\nReceived: ["csp: style-src blocked inline"]' },
        ],
    };
    const parityDiff = {
        status: 'failed',
        errors: [{ message: 'Error: photo pair\n\n\u001b[2mexpect(\u001b[22m\u001b[31mreceived\u001b[39m\u001b[2m).\u001b[22mtoBeLessThanOrEqual\u001b[2m(\u001b[22m\u001b[32mexpected\u001b[39m\u001b[2m)\u001b[22m\n\nExpected: <= 24\nReceived:    48' }],
    };
    const parityWithGuard = {
        status: 'failed',
        errors: [
            parityDiff.errors[0],
            { message: 'Error: console errors, page errors, CSP violations or failed requests' },
        ],
    };
    const other = { status: 'timedOut', errors: [{ message: 'Test timeout of 30000ms exceeded.' }] };
    const result = screenshotResults(pwReport([
        ['examples-firefox', 'alert/tests/alert.spec.ts', 8, 'default', [{ status: 'passed', errors: [] }]],
        ['examples-firefox', 'badge/tests/badge.spec.ts', 5, 'pill', [differs]],
        ['examples-firefox', 'card/tests/card.spec.ts', 3, 'image', [size]],
        ['examples-webkit', 'modal/tests/modal.spec.ts', 10, 'open', [maskedCsp]],
        ['smoke-firefox', 'tests/e2e/forms.spec.ts', 43, 'parity light', [parityDiff]],
        ['smoke-webkit', 'tests/e2e/forms.spec.ts', 43, 'parity dark', [parityWithGuard]],
        ['smoke-firefox', 'tests/e2e/forms.spec.ts', 40, 'timeout', [{ status: 'failed', errors: [] }, other]],
    ]), 'firefox', '2/3');
    assert.deepEqual(result, {
        browser: 'firefox',
        shard: '2/3',
        tests: {
            'examples alert/tests/alert.spec.ts › default': { status: 'matches', ratio: null },
            'examples badge/tests/badge.spec.ts › pill': { status: 'differs', ratio: 0.01 },
            'examples card/tests/card.spec.ts › image': { status: 'differs', ratio: null },
            'examples modal/tests/modal.spec.ts › open': { status: 'error', ratio: null },
            'smoke tests/e2e/forms.spec.ts › parity light': { status: 'differs', ratio: null },
            'smoke tests/e2e/forms.spec.ts › parity dark': { status: 'error', ratio: null },
            'smoke tests/e2e/forms.spec.ts › timeout': { status: 'error', ratio: null },
        },
    });

    // Unexecuted test (results: []) fails closed instead of silently skipping
    assert.throws(
        () => screenshotResults(pwReport([['examples-firefox', 'alert/tests/alert.spec.ts', 8, 'unrun', []]]), 'firefox', '1/3'),
        /1 unexecuted test/,
    );
    const crashDir = scratch();
    writeFileSync(join(crashDir, 'results.json'), JSON.stringify(pwReport([['examples-firefox', 'alert/tests/alert.spec.ts', 8, 'unrun', []]])));
    const cli = run('screenshots.mjs', ['--browser', 'firefox', '--shard', '1/3', '--out', crashDir, join(crashDir, 'results.json')]);
    assert.equal(cli.status, 1);
    assert.match(cli.stderr, /unexecuted test/);
    assert.equal(existsSync(join(crashDir, 'screenshots-firefox-1.json')), false);
    // Top-level Playwright report.errors fails closed without writing a shard file
    assert.throws(
        () => screenshotResults(pwReport([['examples-firefox', 'alert/tests/alert.spec.ts', 8, 'ok', [{ status: 'passed', errors: [] }]]], [{ message: 'Global setup crashed' }]), 'firefox', '1/3'),
        /1 top-level error: Global setup crashed/,
    );
    const topErrDir = scratch();
    writeFileSync(
        join(topErrDir, 'results.json'),
        JSON.stringify(pwReport([['examples-firefox', 'alert/tests/alert.spec.ts', 8, 'ok', [{ status: 'passed', errors: [] }]]], [{ message: 'Browser server disconnected' }])),
    );
    const topErrCli = run('screenshots.mjs', ['--browser', 'firefox', '--shard', '1/3', '--out', topErrDir, join(topErrDir, 'results.json')]);
    assert.equal(topErrCli.status, 1);
    assert.match(topErrCli.stderr, /top-level error: Browser server disconnected/);
    assert.equal(existsSync(join(topErrDir, 'screenshots-firefox-1.json')), false);

    // Pixel diff alone stays report-only (exit 0); a non-comparison error (CSP/pageGuard) writes diagnostics and exits 2
    const diffOnlyDir = scratch();
    writeFileSync(join(diffOnlyDir, 'results.json'), JSON.stringify(pwReport([['examples-firefox', 'badge/tests/badge.spec.ts', 5, 'pill', [differs]]])));
    const diffOnlyCli = run('screenshots.mjs', ['--browser', 'firefox', '--shard', '1/3', '--out', diffOnlyDir, join(diffOnlyDir, 'results.json')]);
    assert.equal(diffOnlyCli.status, 0, diffOnlyCli.stderr);
    assert.equal(existsSync(join(diffOnlyDir, 'screenshots-firefox-1.json')), true);

    const cspDir = scratch();
    writeFileSync(join(cspDir, 'results.json'), JSON.stringify(pwReport([['examples-webkit', 'modal/tests/modal.spec.ts', 10, 'open', [maskedCsp]]])));
    const cspCli = run('screenshots.mjs', ['--browser', 'webkit', '--shard', '1/3', '--out', cspDir, join(cspDir, 'results.json')]);
    assert.equal(cspCli.status, 2);
    assert.match(cspCli.stderr, /1 non-comparison failure.*examples modal\/tests\/modal\.spec\.ts/);
    assert.equal(existsSync(join(cspDir, 'screenshots-webkit-1.json')), true, 'diagnostic shard file is still written on non-comparison failure');
});

test('screenshots: the shards merge per engine strictly against expectedShards and reject corruption', () => {
    const shard = (browser, n, tests, total = 2) => ({ browser, shard: `${n}/${total}`, tests });
    const a = shard('webkit', 1, { 'examples a › x': { status: 'matches', ratio: null } });
    const b = shard('webkit', 2, { 'examples b › y': { status: 'differs', ratio: 0.2 } });
    const c = shard('firefox', 1, { 'examples a › x': { status: 'differs', ratio: 0.05 } });
    const d = shard('firefox', 2, {});
    assert.deepEqual(mergeScreenshots([a, b, c, d], ['firefox', 'webkit'], 2), {
        firefox: { 'examples a › x': { status: 'differs', ratio: 0.05 } },
        webkit: { 'examples a › x': { status: 'matches', ratio: null }, 'examples b › y': { status: 'differs', ratio: 0.2 } },
    });
    // Missing shard or missing engine
    assert.throws(() => mergeScreenshots([a, b, c], ['firefox', 'webkit'], 2), /firefox: shard 2\/2 missing/);
    assert.throws(() => mergeScreenshots([a, b], ['firefox', 'webkit'], 2), /firefox: no shard/);
    // Self-attested lone 1/1 cannot satisfy expectedShards=3
    assert.throws(() => mergeScreenshots([shard('webkit', 1, { 'examples a › x': { status: 'matches', ratio: null } }, 1)], ['webkit'], 3), /declares total 1, expected 3/);
    // Mixed totals rejected
    assert.throws(() => mergeScreenshots([a, shard('webkit', 2, { 'examples b › y': { status: 'matches', ratio: null } }, 3)], ['webkit'], 2), /declares total 3, expected 2/);
    // Malformed shard declaration (e.g. undefined or missing /total) rejected instead of NaN loop skip
    assert.throws(() => mergeScreenshots([{ browser: 'webkit', shard: undefined, tests: {} }], ['webkit'], 2), /malformed shard declaration/);
    // Duplicate shard rejected
    assert.throws(() => mergeScreenshots([a, a, b], ['webkit'], 2), /webkit: duplicate shard 1\/2/);
    // Duplicate test keys across shards rejected instead of silently overwriting
    assert.throws(
        () => mergeScreenshots([a, shard('webkit', 2, { 'examples a › x': { status: 'differs', ratio: 0.1 } })], ['webkit'], 2),
        /webkit: duplicate test key "examples a › x"/,
    );
});

test('screenshots.mjs --merge requires --shards, fails on missing/corrupt shards, and exits 2 on non-comparison errors', () => {
    const dir = scratch();
    writeFileSync(join(dir, 'a.json'), JSON.stringify({ browser: 'webkit', shard: '1/2', tests: {} }));
    // Missing --shards is a usage error (64)
    assert.equal(run('screenshots.mjs', ['--merge', '--browsers', 'webkit', '--out', dir, join(dir, 'a.json')]).status, 64);

    const result = run('screenshots.mjs', ['--merge', '--browsers', 'webkit', '--shards', '2', '--out', dir, join(dir, 'a.json')]);
    assert.equal(result.status, 1);
    assert.match(result.stderr, /webkit: shard 2\/2 missing/);
    assert.throws(() => readFileSync(join(dir, 'screenshots.json')));

    // Merged shards containing an error write diagnostics and exit 2
    const errDir = scratch();
    writeFileSync(join(errDir, 'w1.json'), JSON.stringify({ browser: 'webkit', shard: '1/2', tests: { 'examples a › x': { status: 'matches', ratio: null } } }));
    writeFileSync(join(errDir, 'w2.json'), JSON.stringify({ browser: 'webkit', shard: '2/2', tests: { 'examples b › y': { status: 'error', ratio: null } } }));
    const errMerge = run('screenshots.mjs', ['--merge', '--browsers', 'webkit', '--shards', '2', '--out', join(errDir, 'out'), join(errDir, 'w1.json'), join(errDir, 'w2.json')]);
    assert.equal(errMerge.status, 2);
    assert.match(errMerge.stderr, /1 non-comparison failure across merged shards: webkit examples b › y/);
    assert.equal(existsSync(join(errDir, 'out/screenshots.json')), true);
    assert.equal(existsSync(join(errDir, 'out/screenshots.md')), true);
});

test('trends: timings, screenshots, error rows, and differs/error/match transitions next to last month\'s', () => {
    const steps = (open, inp) => ({ 'modal open': { runs: 5, medianMs: open, p25Ms: open, p75Ms: open, spreadMs: 0, minMs: open, maxMs: open, inpMedianMs: inp, inpRuns: 5 } });
    const shots = (pill, card) => ({
        firefox: { 'examples badge:5 › pill': pill, 'examples card:3 › image': card, 'examples alert:8 › default': { status: 'matches', ratio: null } },
    });
    const previous = collect({ timings: { steps: steps(10, 40) }, screenshots: shots({ status: 'matches', ratio: null }, { status: 'differs', ratio: 0.02 }) }, { ref: 'dev', commit: '1111111' });
    const current = collect({ timings: { steps: steps(14, 38) }, screenshots: shots({ status: 'differs', ratio: 0.01 }, { status: 'differs', ratio: 0.05 }) }, { ref: 'dev', commit: '2222222' });
    const text = trendsMarkdown(current, previous);
    assert.match(text, /\| Firefox screenshots differing from the Chromium baselines \| 2\/3 \| 1\/3 \| \+1 \|/);
    assert.match(text, /\| Firefox screenshot errors \(failed other than by a difference\) \| 0\/3 \| 0\/3 \| = \|/);
    assert.match(text, /\| WebKit screenshots differing from the Chromium baselines \| not reported \| not reported \| +\|/);
    assert.match(text, /\| WebKit screenshot errors \(failed other than by a difference\) \| not reported \| not reported \| +\|/);
    assert.match(text, /\| modal open \| 14 ms \| 10 ms \| \+4 \| 38 ms \| 40 ms \|/);
    assert.match(text, /\*\*Screenshots that differ now and matched last time:\*\* \n- firefox `examples badge:5 › pill` \(ratio 0\.01\)/);
    assert.match(text, /\*\*Screenshots whose difference changed:\*\* \n- firefox `examples card:3 › image` 0\.02 → 0\.05/);

    // Error transitions: differs -> error, matches -> error, new -> error, error -> matches, error -> differs
    const changes = screenshotChanges(
        {
            webkit: {
                a: { status: 'error', ratio: null },
                b: { status: 'error', ratio: null },
                c: { status: 'matches', ratio: null },
                d: { status: 'differs', ratio: 0.04 },
                e: { status: 'error', ratio: null },
            },
        },
        {
            webkit: {
                a: { status: 'differs', ratio: 0.02 },
                b: { status: 'matches', ratio: null },
                c: { status: 'error', ratio: null },
                d: { status: 'error', ratio: null },
            },
        },
    );
    assert.deepEqual(changes.newlyErrored, [
        'webkit `a` (differs → error)',
        'webkit `b` (matches → error)',
        'webkit `e` (new → error)',
    ]);
    assert.deepEqual(changes.recovered, [
        'webkit `c` (error → matches)',
        'webkit `d` (error → differs, ratio 0.04)',
    ]);
    const errPrev = collect({ screenshots: { webkit: { a: { status: 'differs', ratio: 0.02 }, c: { status: 'error', ratio: null } } } }, { ref: 'dev', commit: '1111111' });
    const errNow = collect({ screenshots: { webkit: { a: { status: 'error', ratio: null }, c: { status: 'error', ratio: null } } } }, { ref: 'dev', commit: '2222222' });
    const errMd = trendsMarkdown(errNow, errPrev);
    assert.match(errMd, /\| WebKit screenshots differing from the Chromium baselines \| 0\/2 \| 1\/2 \| -1 \|/);
    assert.match(errMd, /\| WebKit screenshot errors \(failed other than by a difference\) \| 2\/2 \| 1\/2 \| \+1 \|/);
    assert.match(errMd, /\*\*Screenshots that error now \(failed other than by a difference\):\*\* \n- webkit `a` \(differs → error\)/);

    // a previous monthly.json with null timings/screenshots (their job failed) compares cleanly
    const partial = collect({ php }, { ref: 'dev', commit: '0000000' });
    assert.match(trendsMarkdown(current, partial), /\| modal open \| 14 ms \| — \| +\|/);
});

test('monthly.yml removes silent-pass traps and queries previous baselines by branch and workflow_dispatch', (t) => {
    const monthly = readFileSync(join(repoRoot, '.github/workflows/monthly.yml'), 'utf8');
    assert.match(monthly, /--with-uncovered/, 'Infection counts uncovered lines');
    assert.match(monthly, /merge-multiple:\s*false[\s\S]*js-coverage\.mjs --shards 3/, 'JS coverage keeps shards separate and verifies all 3');
    assert.match(monthly, /timings\.mjs --repeats 5/, 'timings verifies exact repeat count');
    assert.match(monthly, /counts\.spec\.ts --project=smoke --repeat-each=5 --workers=1 --retries=0/, 'timings disables retries');
    assert.match(monthly, /PW_DIRECT_NETWORK:\s*'1'/, 'browsers use direct host network');
    assert.match(monthly, /tools\/ci\/shard-plan\.mjs/, 'browsers use shard-plan.mjs');

    const reportJob = monthly.slice(monthly.indexOf('\n    report:\n'));
    assert.doesNotMatch(reportJob, /continue-on-error:\s*true/, 'report never swallows download-artifact errors');
    assert.doesNotMatch(reportJob, /no screenshot report[\s\S]{0,120}exit 0/, '0 screenshot files must fail, never exit 0');
    assert.match(reportJob, /screenshots\.mjs --merge --browsers firefox,webkit --shards 3/, 'screenshots merge passes explicit trusted shard count');
    assert.ok(
        reportJob.indexOf('id: previous') > 0 && reportJob.indexOf('id: previous') < reportJob.indexOf('uses: actions/checkout@'),
        'report fetches previous baseline with GH_TOKEN before actions/checkout or running candidate code',
    );
    assert.match(reportJob, /if:\s*\$\{\{\s*success\(\) && needs\.php\.result == 'success' && needs\.browsers\.result == 'success'\s*\}\}[\s\S]{0,140}name:\s*monthly-trends/, 'monthly-trends uploads only on full success');

    // Execute the actual "The previous run's numbers" shell block with a stub gh CLI
    const prevStep = stepIn(monthly, 'report', 'previous');
    assert.ok(prevStep?.run);
    const fx = scratch();
    t.after(() => rmSync(fx, { recursive: true, force: true }));
    const bin = join(fx, 'bin');
    const temp = join(fx, 'temp');
    mkdirSync(bin);
    mkdirSync(temp);
    const ghLog = join(fx, 'gh.log');
    const outFile = join(temp, 'github-output');
    writeFileSync(outFile, '');
    writeFileSync(
        join(bin, 'gh'),
        `#!/usr/bin/env bash
printf '%s\\n' "$*" >> "${ghLog}"
if [ "$1" = api ]; then
    printf '%s\\n' 102 101
    exit 0
fi
if [ "$1" = run ] && [ "$2" = download ]; then
    id=$3
    dir=""
    while [ $# -gt 0 ]; do
        if [ "$1" = --dir ]; then dir=$2; shift; fi
        shift
    done
    if [ "$id" = 102 ]; then
        exit 1
    fi
    mkdir -p "$dir"
    printf '{"ref":"dev","version":1}\\n' > "$dir/monthly.json"
    exit 0
fi
exit 1
`,
    );
    chmodSync(join(bin, 'gh'), 0o755);
    const res = spawnSync('bash', ['--noprofile', '--norc', '-eo', 'pipefail', '-c', prevStep.run], {
        cwd: fx,
        encoding: 'utf8',
        env: { PATH: `${bin}:${process.env.PATH}`, RUNNER_TEMP: temp, GITHUB_OUTPUT: outFile, REPO: 'example/project', RUN_ID: '200', REF: 'dev' },
    });
    assert.equal(res.status, 0, res.stdout + res.stderr);
    const calls = readFileSync(ghLog, 'utf8');
    assert.match(calls, /api --paginate -X GET repos\/example\/project\/actions\/workflows\/monthly\.yml\/runs -f branch=dev -f event=workflow_dispatch -f status=success -f per_page=100/);
    assert.match(calls, /select\(\.id != 200 and \.event != "schedule"\)/);
    const outputs = readFileSync(outFile, 'utf8');
    assert.match(outputs, /file=.*\/previous\/101\/monthly\.json/);
});
