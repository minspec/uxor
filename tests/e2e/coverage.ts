import { createHash } from 'node:crypto';
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import type { CDPSession, Page, TestInfo } from '@playwright/test';

/**
 * Opt-in V8 coverage of the kit's Stimulus controllers and shared libraries, for the monthly job
 * (.github/workflows/monthly.yml, docs/TESTING.md, *Monthly job*). Off unless JS_COVERAGE names an output directory:
 * then each test's page records Chromium's precise coverage via CDP (Chromium only; other browsers record nothing),
 * flushes snapshots before full navigations, frame navigations, page close and teardown so V8 never drops pre-navigation
 * execution counts, merges them per script, and writes the scripts served from /assets/controllers/ and /assets/lib/
 * to <JS_COVERAGE>/<test id>-<retry>.json: their URL, the SHA-256 of the served source and V8's merged functions with
 * their ranges and counts. tools/monthly/js-coverage.mjs merges the files and maps them to
 * <recipe>/assets/controllers/*.js and <recipe>/assets/lib/*.js; vendor and importmap packages are never written. A
 * page the test opens itself (context.newPage()) is not recorded.
 */
export const KIT_SCRIPT_URL = /\/assets\/(?:controllers|lib)\/[^/]+\.js(?:\?|$)/;

export type CoverageRange = { startOffset: number; endOffset: number; count: number };
export type FunctionCoverage = { functionName: string; ranges: CoverageRange[]; isBlockCoverage?: boolean };
export type ScriptSnapshot = { url: string; sha256: string; length: number; functions: FunctionCoverage[] };

type ScriptInfo = { sha256: string; length: number };
type CdpScriptCoverage = { scriptId: string; url: string; functions: FunctionCoverage[] };

const sortRanges = (ranges: readonly CoverageRange[]) =>
    [...ranges].sort((a, b) => a.startOffset - b.startOffset || b.endOffset - a.endOffset);

/** Whether `offset` ran under V8's nested ranges (applied outermost first, innermost wins). */
function ranAt(sortedRanges: readonly CoverageRange[], offset: number): boolean {
    let ran = false;
    for (const range of sortedRanges) {
        if (range.startOffset <= offset && offset < range.endOffset) {
            ran = range.count > 0;
        }
    }
    return ran;
}

/** Merges two V8 FunctionCoverage snapshots for the same function span without losing covered or uncovered branches. */
export function mergeFunctionCoverage(existing: FunctionCoverage, incoming: FunctionCoverage): FunctionCoverage {
    const [outerA] = existing.ranges;
    const [outerB] = incoming.ranges;
    const start = outerA.startOffset;
    const end = outerA.endOffset;
    const outerCount = outerA.count + outerB.count;
    const functionName = existing.functionName || incoming.functionName;
    const isBlockCoverage = Boolean(existing.isBlockCoverage || incoming.isBlockCoverage);

    if (1 === existing.ranges.length && 1 === incoming.ranges.length) {
        return { functionName, ranges: [{ startOffset: start, endOffset: end, count: outerCount }], isBlockCoverage };
    }

    const clamp = (offset: number) => Math.min(end, Math.max(start, offset));
    const offsets = new Set<number>([start, end]);
    for (const range of existing.ranges) {
        offsets.add(clamp(range.startOffset));
        offsets.add(clamp(range.endOffset));
    }
    for (const range of incoming.ranges) {
        offsets.add(clamp(range.startOffset));
        offsets.add(clamp(range.endOffset));
    }
    const points = [...offsets].sort((a, b) => a - b);
    const sortedA = sortRanges(existing.ranges);
    const sortedB = sortRanges(incoming.ranges);
    const outerRan = outerCount > 0;
    const ranges: CoverageRange[] = [{ startOffset: start, endOffset: end, count: outerCount }];

    let runStart: number | null = null;
    for (let i = 0; i < points.length - 1; i++) {
        const segStart = points[i];
        const segEnd = points[i + 1];
        if (segEnd <= segStart) {
            continue;
        }
        const ran = ranAt(sortedA, segStart) || ranAt(sortedB, segStart);
        if (ran !== outerRan) {
            if (null === runStart) {
                runStart = segStart;
            }
        } else if (null !== runStart) {
            ranges.push({ startOffset: runStart, endOffset: segStart, count: outerRan ? 0 : 1 });
            runStart = null;
        }
    }
    if (null !== runStart) {
        ranges.push({ startOffset: runStart, endOffset: points[points.length - 1], count: outerRan ? 0 : 1 });
    }

    return { functionName, ranges, isBlockCoverage };
}

/** Merges a single V8 ScriptCoverage snapshot into `store`, keyed by script URL and served SHA-256. */
export function mergeScriptCoverage(
    store: Map<string, ScriptSnapshot>,
    url: string,
    sha256: string,
    length: number,
    functions: readonly FunctionCoverage[],
): void {
    const key = `${url}\0${sha256}`;
    const existing = store.get(key);
    if (!existing) {
        store.set(key, {
            url,
            sha256,
            length,
            functions: functions
                .filter((fn) => fn.ranges.length > 0)
                .map((fn) => ({ ...fn, ranges: fn.ranges.map((range) => ({ ...range })) })),
        });
        return;
    }

    const bySpan = new Map<string, FunctionCoverage>();
    for (const fn of existing.functions) {
        if (fn.ranges.length > 0) {
            bySpan.set(`${fn.ranges[0].startOffset}:${fn.ranges[0].endOffset}`, fn);
        }
    }
    for (const fn of functions) {
        if (0 === fn.ranges.length) {
            continue;
        }
        const span = `${fn.ranges[0].startOffset}:${fn.ranges[0].endOffset}`;
        const prev = bySpan.get(span);
        bySpan.set(span, prev ? mergeFunctionCoverage(prev, fn) : { ...fn, ranges: fn.ranges.map((range) => ({ ...range })) });
    }
    existing.functions = [...bySpan.values()];
}

export async function startJsCoverage(
    page: Page,
    testInfo: TestInfo,
    outputDir: string | undefined = process.env.JS_COVERAGE,
): Promise<(statusOverride?: TestInfo['status']) => Promise<void>> {
    if (!outputDir || 'chromium' !== page.context().browser()?.browserType().name()) {
        return async () => {};
    }

    const cdp: CDPSession = await page.context().newCDPSession(page);
    const parsed = new Map<string, { url: string; infoPromise: Promise<ScriptInfo | null> }>();
    const sourceByUrl = new Map<string, ScriptInfo>();
    const merged = new Map<string, ScriptSnapshot>();

    const onScriptParsed = (event: { scriptId: string; url?: string }) => {
        if (!event.url || !KIT_SCRIPT_URL.test(event.url)) {
            return;
        }
        const url = event.url;
        const infoPromise = cdp
            .send('Debugger.getScriptSource', { scriptId: event.scriptId })
            .then(({ scriptSource }: { scriptSource: string }) => {
                const info: ScriptInfo = {
                    sha256: createHash('sha256').update(scriptSource).digest('hex'),
                    length: scriptSource.length,
                };
                sourceByUrl.set(url, info);
                return info;
            })
            .catch(() => null);
        parsed.set(event.scriptId, { url, infoPromise });
    };
    cdp.on('Debugger.scriptParsed', onScriptParsed);

    await cdp.send('Debugger.enable');
    await cdp.send('Debugger.setSkipAllPauses', { skip: true });
    await cdp.send('Profiler.enable');
    await cdp.send('Profiler.startPreciseCoverage', { callCount: true, detailed: true });

    let stopped = false;
    let flushing: Promise<void> = Promise.resolve();
    const flush = (): Promise<void> => {
        if (stopped) {
            return flushing;
        }
        flushing = flushing.then(async () => {
            if (stopped) {
                return;
            }
            let response: { result: CdpScriptCoverage[] };
            try {
                response = await cdp.send('Profiler.takePreciseCoverage');
            } catch {
                return; // the page or CDP session already closed
            }
            for (const entry of response.result ?? []) {
                const meta = parsed.get(entry.scriptId);
                const url = meta?.url ?? entry.url;
                if (!url || !KIT_SCRIPT_URL.test(url)) {
                    continue;
                }
                const info = (meta ? await meta.infoPromise : null) ?? sourceByUrl.get(url);
                if (!info) {
                    continue;
                }
                mergeScriptCoverage(merged, url, info.sha256, info.length, entry.functions ?? []);
            }
        });
        return flushing;
    };

    // Snapshot coverage before Playwright-driven full navigations so V8 never discards pre-navigation script counters.
    const navMethods = ['goto', 'reload', 'goBack', 'goForward'] as const;
    const pageRecord = page as unknown as Record<string, unknown>;
    const savedNav = navMethods.map((method) => ({
        method,
        hasOwn: Object.prototype.hasOwnProperty.call(page, method),
        raw: pageRecord[method],
        bound: (page[method] as (...args: unknown[]) => Promise<unknown>).bind(page),
    }));
    for (const { method, bound } of savedNav) {
        pageRecord[method] = async (...args: unknown[]) => {
            if (parsed.size > 0) {
                await flush();
            }
            return bound(...args);
        };
    }

    // Also flush on page-initiated navigations (forms/links without Turbo), frame navigations and page close.
    const onRequest = (request: { isNavigationRequest(): boolean; frame(): unknown }) => {
        if (parsed.size > 0 && request.isNavigationRequest() && request.frame() === page.mainFrame()) {
            void flush();
        }
    };
    const onFrameNavigated = (frame: unknown) => {
        if (parsed.size > 0 && frame === page.mainFrame()) {
            void flush();
        }
    };
    const onClose = () => {
        if (parsed.size > 0) {
            void flush();
        }
    };
    page.on('request', onRequest);
    page.on('framenavigated', onFrameNavigated);
    page.on('close', onClose);

    return async (statusOverride?: TestInfo['status']) => {
        try {
            await flush();
        } finally {
            stopped = true;
            for (const { method, hasOwn, raw } of savedNav) {
                if (hasOwn) {
                    pageRecord[method] = raw;
                } else {
                    delete pageRecord[method];
                }
            }
            page.off('request', onRequest);
            page.off('framenavigated', onFrameNavigated);
            page.off('close', onClose);
            cdp.off?.('Debugger.scriptParsed', onScriptParsed);
            try {
                await cdp.send('Profiler.stopPreciseCoverage');
                await cdp.send('Profiler.disable');
                await cdp.send('Debugger.disable');
                await cdp.detach();
            } catch {
                // the test closed its page: nothing left to stop
            }
        }

        mkdirSync(outputDir, { recursive: true });
        writeFileSync(
            join(outputDir, `${testInfo.testId}-${testInfo.retry}.json`),
            JSON.stringify({
                test: testInfo.titlePath.join(' › '),
                project: testInfo.project.name,
                status: statusOverride ?? testInfo.status,
                scripts: [...merged.values()],
            }),
        );
    };
}
