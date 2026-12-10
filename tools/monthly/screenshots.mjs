#!/usr/bin/env node
/*
 * The monthly job's cross-browser screenshots (docs/TESTING.md, *Monthly job*), report-only (owner decision 6c, A2):
 * reads the Playwright JSON report of a Firefox or WebKit run with PW_SCREENSHOTS=all, which compares every
 * @screenshot test with the Chromium baselines, and says of each test whether it matches, differs (with the ratio of
 * different pixels Playwright gives, when it gives one) or failed another way. A test counts as `differs` only when
 * it ended with status `failed` and every error in its last attempt is a screenshot comparison diff (including
 * `forms.spec.ts` `maxChannelDelta` parity assertions); any non-diff error (pageGuard, CSP, crash, timeout) classifies
 * the test as `error` instead of masking it behind a pixel diff. Unexecuted tests (no recorded attempt) fail closed.
 * The trends (trends.mjs) compare that with last month's. Tests are keyed by project (without the engine's suffix),
 * file and titles, not by line, so a line added above a test keeps it the same test next month:
 * `examples <file> › <title>`.
 *
 * Usage: node tools/monthly/screenshots.mjs --browser <firefox|webkit> --shard <n>/<total> --out <dir> <results.json>
 *        node tools/monthly/screenshots.mjs --merge --browsers firefox,webkit --shards <n> --out <dir> <screenshots-*.json>...
 * The first writes <dir>/screenshots-<browser>-<n>.json; the second merges the shards into <dir>/screenshots.json
 * ({ <browser>: { <test>: { status, ratio } } }) and <dir>/screenshots.md (also appended to $GITHUB_STEP_SUMMARY),
 * only when every shard 1..<n> of every engine named is there with no duplicates or duplicate test keys: a missing
 * or corrupted shard makes no report, never partial totals.
 * Exit status 0 (all tests match or differ by screenshot comparison only); 1 when the report has top-level Playwright
 * errors, holds no test, has unexecuted tests, or a shard/schema check fails; 2 when diagnostic output was written but
 * one or more tests failed other than by a screenshot comparison diff (CSP, console/page error, crash, timeout);
 * 64 on bad usage or an unreadable input.
 */
import { appendFileSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const ANSI = /\u001b\[[0-9;]*m/g;
const COMPARISON = /toHaveScreenshot|toMatchSnapshot|Screenshot comparison failed/;
const PARITY_SPEC = /(?:^|\/)forms\.spec\.ts$/;
const PARITY_DIFF = /\bpair\b[\s\S]*\btoBeLessThanOrEqual\b/;
const RATIO = /ratio ([\d.]+) of all image pixels/;

const stripAnsi = (text) => String(text ?? '').replace(ANSI, '');

/** Every test of the report with its key and spec file: the describe titles above the spec's, nested suites included. */
function* testsOf(suites = [], titles = []) {
    for (const suite of suites) {
        const path = suite.title && suite.title !== suite.file ? [...titles, suite.title] : titles;
        for (const spec of suite.specs ?? []) {
            for (const test of spec.tests ?? []) {
                const project = (test.projectName ?? '').replace(/-(firefox|webkit)$/, '');
                yield [`${project} ${spec.file} › ${[...path, spec.title].join(' › ')}`, test, spec.file ?? ''];
            }
        }
        yield* testsOf(suite.suites, path);
    }
}

const VALID_STATUSES = new Set(['matches', 'differs', 'error']);
const SHARD_PATTERN = /^([1-9]\d*)\/([1-9]\d*)$/;

const isPlainObject = (value) => null !== value && 'object' === typeof value && !Array.isArray(value);

export function screenshotResults(report, browser, shard = null) {
    if (!isPlainObject(report) || !Array.isArray(report.suites)) {
        throw new Error('Playwright JSON report is missing suites');
    }
    if (undefined !== report.errors && !Array.isArray(report.errors)) {
        throw new Error('Playwright JSON report has invalid top-level errors');
    }
    if (report.errors?.length) {
        const first = stripAnsi(report.errors[0]?.message ?? report.errors[0]?.value ?? String(report.errors[0])).split('\n')[0];
        throw new Error(`Playwright reported ${report.errors.length} top-level error${1 === report.errors.length ? '' : 's'}: ${first}`);
    }
    const tests = {};
    const unexecuted = [];
    for (const [key, test, file] of testsOf(report.suites)) {
        if (Object.hasOwn(tests, key)) {
            throw new Error(`duplicate test key in shard: ${key}`);
        }
        const last = test.results?.at(-1);
        if (!last) {
            unexecuted.push(key);
            continue;
        }
        if ('passed' === last.status) {
            tests[key] = { status: 'matches', ratio: null };
            continue;
        }
        const messages = (last.errors ?? []).map((error) => stripAnsi(error.message));
        const isParitySpec = PARITY_SPEC.test(file);
        const isComparison = (text) => COMPARISON.test(text) || (isParitySpec && PARITY_DIFF.test(text));
        if ('failed' === last.status && messages.length > 0 && messages.every(isComparison)) {
            const ratios = messages.map((text) => text.match(RATIO)).filter(Boolean).map((match) => Number(match[1]));
            tests[key] = { status: 'differs', ratio: ratios.length ? Math.max(...ratios) : null };
        } else {
            tests[key] = { status: 'error', ratio: null };
        }
    }
    if (unexecuted.length) {
        throw new Error(`${unexecuted.length} unexecuted test${1 === unexecuted.length ? '' : 's'} (no result recorded): ${unexecuted.slice(0, 5).join(', ')}`);
    }

    return { browser, shard, tests };
}

/**
 * The shards merged per engine; throws when expectedShards is invalid, any shard has a bad schema, unknown browser,
 * mismatched shard total, duplicate shard, missing shard 1..expectedShards, or duplicate test key.
 */
export function merge(shards, browsers, expectedShards) {
    if (!Number.isInteger(expectedShards) || expectedShards < 1) {
        throw new Error(`expectedShards must be a positive integer (got ${expectedShards})`);
    }
    if (!Array.isArray(browsers) || !browsers.length || browsers.some((b) => 'string' !== typeof b || !b.trim())) {
        throw new Error('browsers must be a non-empty list of engine names');
    }
    const allowedBrowsers = new Set(browsers);
    if (allowedBrowsers.size !== browsers.length) {
        throw new Error('duplicate browser in --browsers');
    }
    const seenShards = new Map(browsers.map((browser) => [browser, new Set()]));
    const merged = Object.fromEntries(browsers.map((browser) => [browser, {}]));

    for (const [index, entry] of shards.entries()) {
        if (!isPlainObject(entry)) {
            throw new Error(`shard #${index + 1}: expected JSON object`);
        }
        const { browser, shard, tests } = entry;
        if ('string' !== typeof browser || !allowedBrowsers.has(browser)) {
            throw new Error(`shard #${index + 1}: unexpected browser "${browser}"`);
        }
        const match = 'string' === typeof shard ? SHARD_PATTERN.exec(shard) : null;
        if (!match) {
            throw new Error(`${browser}: malformed shard declaration "${shard}"`);
        }
        const n = Number(match[1]);
        const total = Number(match[2]);
        if (total !== expectedShards) {
            throw new Error(`${browser}: shard ${shard} declares total ${total}, expected ${expectedShards}`);
        }
        if (n < 1 || n > expectedShards) {
            throw new Error(`${browser}: shard ${shard} out of range 1..${expectedShards}`);
        }
        if (!isPlainObject(tests)) {
            throw new Error(`${browser}: shard ${shard} has invalid tests map`);
        }
        const seen = seenShards.get(browser);
        if (seen.has(n)) {
            throw new Error(`${browser}: duplicate shard ${n}/${expectedShards}`);
        }
        seen.add(n);
        for (const [key, value] of Object.entries(tests)) {
            if (Object.hasOwn(merged[browser], key)) {
                throw new Error(`${browser}: duplicate test key "${key}" across shards`);
            }
            if (
                !isPlainObject(value) ||
                !VALID_STATUSES.has(value.status) ||
                (null !== value.ratio && ('number' !== typeof value.ratio || !Number.isFinite(value.ratio) || value.ratio < 0))
            ) {
                throw new Error(`${browser}: shard ${shard} has invalid result for "${key}"`);
            }
            merged[browser][key] = { status: value.status, ratio: value.ratio };
        }
    }

    for (const browser of browsers) {
        const seen = seenShards.get(browser);
        if (0 === seen.size) {
            throw new Error(`${browser}: no shard reported`);
        }
        for (let n = 1; n <= expectedShards; n++) {
            if (!seen.has(n)) {
                throw new Error(`${browser}: shard ${n}/${expectedShards} missing`);
            }
        }
        if (0 === Object.keys(merged[browser]).length) {
            throw new Error(`${browser}: no tests recorded`);
        }
    }

    for (const browser of Object.keys(merged)) {
        merged[browser] = Object.fromEntries(Object.entries(merged[browser]).sort(([a], [b]) => (a < b ? -1 : 1)));
    }

    return Object.fromEntries(Object.entries(merged).sort(([a], [b]) => (a < b ? -1 : 1)));
}

export function markdown(merged) {
    const out = ['## Screenshots in Firefox and WebKit (report only)', '', 'Every @screenshot test, compared with the Chromium baselines. A difference is expected (another engine renders); what to watch is what changed since last month (*Trends*).', ''];
    out.push('| Engine | Match | Differ | Other failure |', '|---|---:|---:|---:|');
    for (const [browser, tests] of Object.entries(merged)) {
        const count = (status) => Object.values(tests).filter((t) => t.status === status).length;
        out.push(`| ${browser} | ${count('matches')} | ${count('differs')} | ${count('error')} |`);
    }
    for (const [browser, tests] of Object.entries(merged)) {
        const errors = Object.entries(tests).filter(([, t]) => 'error' === t.status);
        if (errors.length) {
            out.push('', `**${browser}, failed other than by a difference:**`, ...errors.map(([key]) => `- \`${key}\``));
        }
    }

    return `${out.join('\n')}\n`;
}

function main(argv) {
    const value = (name) => (argv.includes(name) ? argv[argv.indexOf(name) + 1] : undefined);
    const out = value('--out');
    const browser = value('--browser');
    const shard = value('--shard');
    const shardsRaw = value('--shards');
    const browsers = value('--browsers')?.split(',');
    const isMerge = argv.includes('--merge');
    const files = argv.filter((arg, i) => !arg.startsWith('--') && !['--out', '--browser', '--shard', '--shards', '--browsers'].includes(argv[i - 1]));
    const expectedShards = isMerge && /^[1-9]\d*$/.test(shardsRaw ?? '') ? Number(shardsRaw) : null;
    if (!out || !files.length || (isMerge ? !browsers || null === expectedShards : !browser || !SHARD_PATTERN.test(shard ?? ''))) {
        console.error(
            'Usage: screenshots.mjs --browser <name> --shard <n>/<total> --out <dir> <results.json> | --merge --browsers <a,b> --shards <n> --out <dir> <screenshots-*.json>...',
        );
        return 64;
    }
    let inputs;
    try {
        inputs = files.map((file) => JSON.parse(readFileSync(file, 'utf8')));
    } catch (error) {
        console.error(`screenshots: unreadable input (${error.message})`);
        return 64;
    }
    mkdirSync(out, { recursive: true });
    if (!isMerge) {
        let result;
        try {
            result = screenshotResults(inputs[0], browser, shard);
        } catch (error) {
            console.error(`screenshots: incomplete shard (${error.message})`);
            return 1;
        }
        if (!Object.keys(result.tests).length) {
            console.error(`screenshots: no test in ${files[0]}: nothing was compared`);
            return 1;
        }
        writeFileSync(join(out, `screenshots-${browser}-${shard.split('/')[0]}.json`), `${JSON.stringify(result, null, 2)}\n`);
        const errored = Object.entries(result.tests).filter(([, t]) => 'error' === t.status);
        if (errored.length) {
            console.error(
                `screenshots: ${browser} shard ${shard} had ${errored.length} non-comparison failure${1 === errored.length ? '' : 's'}: ${errored
                    .slice(0, 5)
                    .map(([key]) => key)
                    .join(', ')}`,
            );
            return 2;
        }
        return 0;
    }
    let merged;
    try {
        merged = merge(inputs, browsers, expectedShards);
    } catch (error) {
        console.error(`screenshots: no report: ${error.message}`);
        return 1;
    }
    writeFileSync(join(out, 'screenshots.json'), `${JSON.stringify(merged, null, 2)}\n`);
    const text = markdown(merged);
    writeFileSync(join(out, 'screenshots.md'), text);
    if (process.env.GITHUB_STEP_SUMMARY) {
        appendFileSync(process.env.GITHUB_STEP_SUMMARY, text);
    }
    console.log(text);

    const errored = Object.entries(merged).flatMap(([engine, tests]) =>
        Object.entries(tests)
            .filter(([, t]) => 'error' === t.status)
            .map(([key]) => `${engine} ${key}`),
    );
    if (errored.length) {
        console.error(
            `screenshots: ${errored.length} non-comparison failure${1 === errored.length ? '' : 's'} across merged shards: ${errored.slice(0, 5).join(', ')}`,
        );
        return 2;
    }

    return 0;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
    process.exitCode = main(process.argv.slice(2));
}
