// Unit tests for tests/e2e/coverage.ts (CDP JS coverage collector used by the monthly workflow).
// Run: node --test tests/e2e/coverage.test.mjs
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { KIT_SCRIPT_URL, mergeFunctionCoverage, startJsCoverage } from './coverage.ts';

function ranCharacters(length, functions) {
    const ranges = functions.flatMap((fn) => fn.ranges).sort((a, b) => a.startOffset - b.startOffset || b.endOffset - a.endOffset);
    const counts = new Int8Array(length).fill(-1);
    for (const { startOffset, endOffset, count } of ranges) {
        counts.fill(count > 0 ? 1 : 0, Math.max(0, startOffset), Math.min(length, endOffset));
    }

    return counts.map((count) => (1 === count ? 1 : 0));
}

test('KIT_SCRIPT_URL matches recipe controllers and shared libraries, excluding vendor packages', () => {
    assert.equal(KIT_SCRIPT_URL.test('https://localhost/assets/controllers/uxor_modal_controller-a_bKK47.js'), true);
    assert.equal(KIT_SCRIPT_URL.test('https://localhost/assets/lib/uxor-dialog-a_bKK47.js'), true);
    assert.equal(KIT_SCRIPT_URL.test('https://localhost/assets/vendor/@hotwired/turbo/turbo.es2017-esm-abcdefg.js'), false);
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

test('startJsCoverage flushes CDP coverage before navigations, captures assets/lib, and records status overrides', async (t) => {
    const dir = mkdtempSync(join(tmpdir(), 'e2e-coverage-'));
    t.after(() => rmSync(dir, { recursive: true, force: true }));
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

    // Guard failure override marks recording as failed so js_coverage.py excludes it
    const stopFailed = await startJsCoverage(page, { ...testInfo, testId: 'guard-fail' }, dir);
    await stopFailed('failed');
    assert.equal(JSON.parse(readFileSync(join(dir, 'guard-fail-0.json'), 'utf8')).status, 'failed');
});
