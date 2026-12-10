#!/usr/bin/env node
/*
 * The monthly job's timings (docs/TESTING.md, *Monthly job*), report-only: reads the Playwright
 * JSON reports of the interaction-count specs run with PW_TIMINGS set and repeated, where each counted step left a
 * `timing` annotation ({ step, durationMs, inpMs, metrics? }, tests/e2e/counts.ts), and gives per step the median, the
 * spread (25th to 75th percentile), min and max over every passed run, the median INP and its spread, and for a
 * step that recorded them (the release checks' timings), the same for each of its `metrics`
 * (tools/ci/release-timings.mjs). A failed run's timings are left out: its step may not have completed. With
 * `--repeats <n>`, every spec and every timed step must have exactly `n` clean passed runs (no failures, retries or
 * unexecuted attempts); with `--expect-steps <a,b,...>`, every named step must be present. No threshold: they come
 * later, from the measured spread.
 *
 * Usage: node tools/monthly/timings.mjs --out <dir> [--repeats <n>] [--expect-steps <step,...>] <results.json>...
 * Writes <dir>/timings.json and <dir>/timings.md (also appended to $GITHUB_STEP_SUMMARY). Exit status 0; 1 when no
 * step was timed or completeness checks fail (never a partial report); 64 on bad usage or an unreadable report.
 */
import { appendFileSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

/** Every test of a Playwright JSON report with its spec key, nested suites included. */
function* specTestsOf(suites = [], titles = []) {
    for (const suite of suites) {
        const path = suite.title && suite.title !== suite.file ? [...titles, suite.title] : titles;
        for (const spec of suite.specs ?? []) {
            for (const test of spec.tests ?? []) {
                const project = test.projectName ?? '';
                yield [`${project} ${spec.file} › ${[...path, spec.title].join(' › ')}`.trim(), test];
            }
        }
        yield* specTestsOf(suite.suites, path);
    }
}

/** Every test of a Playwright JSON report, nested suites included. */
function* testsOf(suites = []) {
    for (const [, test] of specTestsOf(suites)) {
        yield test;
    }
}

/** The timings each passed run recorded. */
function* timingsOf(test) {
    for (const result of test.results ?? []) {
        if ('passed' !== result.status) continue;
        for (const annotation of result.annotations ?? []) {
            if ('timing' === annotation.type && annotation.description) {
                yield JSON.parse(annotation.description);
            }
        }
    }
}

/** The value at fraction `p` of the sorted values, interpolated between the two nearest. */
function quantile(sorted, p) {
    const at = (sorted.length - 1) * p;
    const low = Math.floor(at);
    const value = sorted[low] + (sorted[Math.min(low + 1, sorted.length - 1)] - sorted[low]) * (at - low);

    return Math.round(value * 10) / 10;
}

export function gather(reports) {
    const byStep = new Map();
    for (const report of reports) {
        for (const test of testsOf(report.suites)) {
            for (const { step, durationMs, inpMs, metrics } of timingsOf(test)) {
                const entry = byStep.get(step) ?? byStep.set(step, { durations: [], inps: [], metrics: {} }).get(step);
                entry.durations.push(durationMs);
                if (null !== inpMs && undefined !== inpMs) {
                    entry.inps.push(inpMs);
                }
                for (const [name, value] of Object.entries(metrics ?? {})) {
                    if ('number' === typeof value) {
                        (entry.metrics[name] ??= []).push(value);
                    }
                }
            }
        }
    }
    const steps = {};
    for (const [step, { durations, inps, metrics }] of [...byStep].sort(([a], [b]) => (a < b ? -1 : 1))) {
        const sorted = [...durations].sort((a, b) => a - b);
        const inpSorted = [...inps].sort((a, b) => a - b);
        const p25Ms = quantile(sorted, 0.25);
        const p75Ms = quantile(sorted, 0.75);
        steps[step] = {
            runs: sorted.length,
            medianMs: quantile(sorted, 0.5),
            p25Ms,
            p75Ms,
            spreadMs: Math.round((p75Ms - p25Ms) * 10) / 10,
            minMs: sorted[0],
            maxMs: sorted[sorted.length - 1],
            inpMedianMs: inpSorted.length ? quantile(inpSorted, 0.5) : null,
            // the INP samples' spread (25th to 75th percentile), as the duration's
            inpSpreadMs: inpSorted.length ? Math.round((quantile(inpSorted, 0.75) - quantile(inpSorted, 0.25)) * 10) / 10 : null,
            inpRuns: inpSorted.length,
        };
        // the release checks' extra metrics (tests/e2e/counts.ts, `time`): total blocking time, the renderer's style,
        // layout and script time; only when a run recorded them
        if (Object.keys(metrics).length) {
            steps[step].metrics = Object.fromEntries(
                Object.entries(metrics).sort(([a], [b]) => (a < b ? -1 : 1)).map(([name, values]) => {
                    const sortedValues = [...values].sort((a, b) => a - b);
                    const p25 = quantile(sortedValues, 0.25);
                    const p75 = quantile(sortedValues, 0.75);
                    return [name, { runs: sortedValues.length, median: quantile(sortedValues, 0.5), p25, p75, spread: Math.round((p75 - p25) * 10) / 10 }];
                }),
            );
        }
    }

    return { steps };
}

/**
 * Validates repeat and step completeness across Playwright JSON reports.
 * Returns a list of problem messages (empty when complete).
 */
export function validateCompleteness(reports, timings, { repeats, expectedSteps } = {}) {
    const problems = [];
    for (const report of reports) {
        if (report.errors?.length) {
            problems.push(`Playwright reported ${report.errors.length} global error${1 === report.errors.length ? '' : 's'}`);
        }
    }

    if (undefined !== repeats) {
        const specs = new Map(); // specKey => { total, cleanPassed, unexecuted, nonPassing, retried }
        for (const report of reports) {
            for (const [specKey, test] of specTestsOf(report.suites)) {
                const entry = specs.get(specKey) ?? specs.set(specKey, { total: 0, cleanPassed: 0, unexecuted: 0, nonPassing: 0, retried: 0 }).get(specKey);
                entry.total++;
                const results = test.results ?? [];
                if (0 === results.length) {
                    entry.unexecuted++;
                } else if (results.some((r) => 'passed' !== r.status)) {
                    if ('passed' === results.at(-1).status) {
                        entry.retried++;
                    } else {
                        entry.nonPassing++;
                    }
                } else if (results.length > 1) {
                    entry.retried++;
                } else {
                    entry.cleanPassed++;
                }
            }
        }
        for (const [specKey, entry] of [...specs].sort(([a], [b]) => (a < b ? -1 : 1))) {
            if (entry.total !== repeats || entry.cleanPassed !== repeats) {
                const details = [];
                if (entry.unexecuted) details.push(`${entry.unexecuted} unexecuted`);
                if (entry.nonPassing) details.push(`${entry.nonPassing} failed/skipped`);
                if (entry.retried) details.push(`${entry.retried} retried`);
                const suffix = details.length ? ` (${details.join(', ')})` : '';
                problems.push(`${specKey}: ${entry.cleanPassed} clean passed run(s) of ${entry.total}, expected exactly ${repeats}${suffix}`);
            }
        }
        for (const [step, value] of Object.entries(timings.steps)) {
            if (value.runs !== repeats) {
                problems.push(`step "${step}": ${value.runs} run(s), expected exactly ${repeats}`);
            }
        }
    }

    if (undefined !== expectedSteps) {
        for (const step of expectedSteps) {
            if (!(step in timings.steps)) {
                problems.push(`missing expected step "${step}"`);
            }
        }
    }

    return problems;
}

export function markdown({ steps }) {
    const out = [
        '## Timings (report only)',
        '',
        'Each step of the interaction-count specs, repeated in Chromium: from the step\'s action until the update it waits for has landed, Playwright\'s round trips included, and the longest interaction it caused (INP, Event Timing). No threshold yet.',
        '',
        '| Step | Runs | Median | Spread (p25–p75) | Min–max | INP median |',
        '|---|---:|---:|---:|---:|---:|',
    ];
    for (const [step, t] of Object.entries(steps)) {
        out.push(`| ${step} | ${t.runs} | ${t.medianMs} ms | ${t.p25Ms}–${t.p75Ms} ms (${t.spreadMs}) | ${t.minMs}–${t.maxMs} ms | ${null === t.inpMedianMs ? '—' : `${t.inpMedianMs} ms`} |`);
    }

    return `${out.join('\n')}\n`;
}

function parseArgs(argv) {
    const options = { files: [] };
    for (let i = 0; i < argv.length; i++) {
        const arg = argv[i];
        if ('--out' === arg || '--repeats' === arg || '--expect-steps' === arg) {
            if (undefined === argv[i + 1]) {
                return null;
            }
            options[arg.slice(2)] = argv[++i];
        } else if (arg.startsWith('--')) {
            return null;
        } else {
            options.files.push(arg);
        }
    }
    if (!options.out || !options.files.length) {
        return null;
    }
    if (undefined !== options.repeats) {
        if (!/^[1-9]\d*$/.test(options.repeats)) {
            return null;
        }
        options.repeats = Number(options.repeats);
    }
    if (undefined !== options['expect-steps']) {
        const expected = options['expect-steps'].split(',').map((s) => s.trim()).filter(Boolean);
        if (!expected.length) {
            return null;
        }
        options.expectedSteps = expected;
    }

    return options;
}

function main(argv) {
    const options = parseArgs(argv);
    if (!options) {
        console.error('Usage: node tools/monthly/timings.mjs --out <dir> [--repeats <n>] [--expect-steps <step,...>] <results.json>...');
        return 64;
    }
    let reports;
    let timings;
    try {
        reports = options.files.map((file) => JSON.parse(readFileSync(file, 'utf8')));
        timings = gather(reports);
    } catch (error) {
        console.error(`timings: unreadable report (${error.message})`);
        return 64;
    }
    if (!Object.keys(timings.steps).length) {
        console.error(`timings: no timing in ${options.files.join(', ')}: were the specs run with PW_TIMINGS set, and did any pass?`);
        return 1;
    }
    if (undefined !== options.repeats || undefined !== options.expectedSteps) {
        const problems = validateCompleteness(reports, timings, { repeats: options.repeats, expectedSteps: options.expectedSteps });
        if (problems.length) {
            const detail = problems.map((problem) => `- ${problem}`).join('\n');
            console.error(`timings: incomplete timing run:\n${detail}`);
            if (process.env.GITHUB_STEP_SUMMARY) {
                appendFileSync(process.env.GITHUB_STEP_SUMMARY, `## Timings\n\n**Incomplete timing run:**\n${detail}\n`);
            }
            return 1;
        }
    }
    mkdirSync(options.out, { recursive: true });
    writeFileSync(join(options.out, 'timings.json'), `${JSON.stringify(timings, null, 2)}\n`);
    const text = markdown(timings);
    writeFileSync(join(options.out, 'timings.md'), text);
    if (process.env.GITHUB_STEP_SUMMARY) {
        appendFileSync(process.env.GITHUB_STEP_SUMMARY, text);
    }
    console.log(text);

    return 0;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
    process.exitCode = main(process.argv.slice(2));
}
