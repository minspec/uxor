#!/usr/bin/env node
/**
 * CI lane planning and verdict (no artifact-marker reuse, no cross-run pass borrowing).
 *
 * Every selected lane runs fresh. Release branches (`refs/heads/release/*`), `refs/heads/main`,
 * and pull requests targeting `main` run every verification lane unconditionally fresh.
 *
 *   plan    --ref <ref> --event <push|pull_request|daily|dispatch|engines> [--base-ref <ref>]
 *           [--engines-on daily|every-push] [--engines true|false] [--chromium-shards <1-20>]
 *           --selection <file> [--github-output <file>] [--summary <file>]
 *   verdict --needs <needs.json> --plan <json> --event <push|pull_request|daily|dispatch|engines>
 *           [--summary <file>] [--github-output <file>]
 */
import { appendFileSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

export const LANES = [
    'lint-kit', 'php', 'static-site', 'runtime-export',
    'fresh-install', 'contrast', 'test-host', 'workflows', 'prod-image', 'engines',
];
export const DEFAULT_CHROMIUM_SHARDS = 8;
const IMPORTMAP_USERS = ['php', 'runtime-export', 'test-host', 'engines'];
const ENGINE_BROWSERS = ['firefox', 'webkit'];
const ENGINE_SHARDS = 3;
const ENGINE_DISPATCH_SHARDS = 4;
const TOOLKIT_BROWSER_JOB = 'Toolkit browser verification';
const CROSS_BROWSER_JOB = 'Cross-browser verification';
const RELEASE_REF = /^refs\/heads\/(?:main|release\/.+)$/;

function usage(message) {
    console.error(`plan-lanes: ${message}`);
    process.exit(2);
}

function parseOptions(argv) {
    const [command, ...rest] = argv;
    const opts = { command };
    for (let i = 0; i < rest.length; i += 2) {
        if (!rest[i].startsWith('--') || rest[i + 1] === undefined) usage(`bad argument ${rest[i]}`);
        opts[rest[i].slice(2)] = rest[i + 1];
    }
    return opts;
}

export function isReleaseTarget({ ref = '', baseRef = '', event = 'push' }) {
    if (RELEASE_REF.test(ref)) return true;
    if (event === 'pull_request' && baseRef === 'main') return true;
    return false;
}

export function parseSelection(text) {
    const selected = {};
    for (const line of text.split('\n')) {
        const match = /^([a-z0-9-]+)=(true|false)$/.exec(line.trim());
        if (match) selected[match[1]] = match[2] === 'true';
    }
    return selected;
}

export function buildBrowserMatrix({ testHost, engines, chromiumShards, engineShards }) {
    const labels = [];
    const config = {};
    const add = (title, browser, shards, projects) => {
        for (let shard = 1; shard <= shards; shard++) {
            const label = `${title} (${browser} ${shard}/${shards})`;
            labels.push(label);
            config[label] = {
                'artifact-browser': browser,
                shard: String(shard),
                shards: String(shards),
                projects,
            };
        }
    };
    if (testHost === 'run') add(TOOLKIT_BROWSER_JOB, 'chromium', chromiumShards, '--project=smoke --project=examples');
    if (engines === 'run') {
        for (const browser of ENGINE_BROWSERS) {
            add(CROSS_BROWSER_JOB, browser, engineShards, `--project=smoke-${browser} --project=examples-${browser}`);
        }
    }
    return { matrix: { label: labels }, config };
}

export function planLanes({
    ref = '',
    baseRef = '',
    event = 'push',
    enginesOn = 'daily',
    engines = false,
    chromiumShards = DEFAULT_CHROMIUM_SHARDS,
    selection = {},
}) {
    if (!Number.isInteger(chromiumShards) || chromiumShards < 1 || chromiumShards > 20) {
        throw new Error(`chromium-shards must be an integer 1-20, got ${chromiumShards}`);
    }
    const releaseTarget = isReleaseTarget({ ref, baseRef, event });
    const lanes = {};

    for (const lane of LANES) {
        if (lane === 'engines') continue;
        if (event === 'engines') {
            lanes[lane] = 'skip';
        } else if (releaseTarget) {
            lanes[lane] = 'run';
        } else {
            lanes[lane] = selection[lane] === false ? 'skip' : 'run';
        }
    }

    const wantEngines = event === 'engines'
        || engines
        || ref === 'refs/heads/main'
        || (event === 'pull_request' && baseRef === 'main')
        || (event === 'daily' && ref === 'refs/heads/dev')
        || (enginesOn === 'every-push' && lanes['test-host'] === 'run');
    lanes.engines = wantEngines ? 'run' : 'skip';

    const importmap = IMPORTMAP_USERS.some((lane) => lanes[lane] === 'run') ? 'run' : 'skip';
    const browsers = lanes['test-host'] === 'run' || lanes.engines === 'run' ? 'run' : 'skip';
    const engineShards = event === 'engines' ? ENGINE_DISPATCH_SHARDS : ENGINE_SHARDS;
    const { matrix, config } = buildBrowserMatrix({
        testHost: lanes['test-host'],
        engines: lanes.engines,
        chromiumShards,
        engineShards,
    });

    return {
        event,
        ref,
        releaseTarget,
        lanes,
        importmap,
        browsers,
        'browser-matrix': matrix,
        'browser-config': config,
    };
}

export function evaluateVerdict({ plan, needs, event = 'push' }) {
    const failures = [];
    const rows = [];

    const checkJob = (label, expected, actual) => {
        if (expected === 'run') {
            if (actual === 'success') {
                rows.push([label, 'passed']);
            } else {
                rows.push([label, actual || 'missing']);
                failures.push(`${label} expected success, got ${actual || 'missing'}`);
            }
        } else if (actual === 'skipped' || actual === undefined) {
            rows.push([label, 'skipped']);
        } else {
            rows.push([label, actual]);
            failures.push(`${label} was not selected (skip), got ${actual}`);
        }
    };

    checkJob('Changes', 'run', needs.changes?.result);

    if (event === 'engines') {
        checkJob('Quick checks', 'skip', needs.quick?.result);
    } else {
        checkJob('Quick checks', 'run', needs.quick?.result);
        const quickOut = needs.quick?.outputs ?? {};
        checkJob('Tool tests', 'run', quickOut.tools);
        checkJob('Contrast', plan.lanes.contrast, quickOut.contrast);
        checkJob('Workflows', plan.lanes.workflows, quickOut.workflows);
    }

    checkJob('Importmap packages', plan.importmap, needs.importmap?.result);
    checkJob('Lint kit', plan.lanes['lint-kit'], needs['lint-kit']?.result);
    checkJob('Kit PHP', plan.lanes.php, needs.php?.result);
    checkJob('Static site', plan.lanes['static-site'], needs['static-site']?.result);
    checkJob('Runtime export', plan.lanes['runtime-export'], needs['runtime-export']?.result);
    checkJob('Fresh install', plan.lanes['fresh-install'], needs['fresh-install']?.result);
    checkJob('Fresh install (Symfony Docker)', plan.lanes['fresh-install'], needs['docker-install']?.result);
    checkJob('Production image', plan.lanes['prod-image'], needs['prod-image']?.result);
    checkJob('Browser checks', plan.browsers, needs['test-host']?.result);

    const summary = [
        '### CI result',
        '',
        '| Lane | Result |',
        '|---|---|',
        ...rows.map(([label, status]) => `| ${label} | ${status} |`),
        '',
    ].join('\n');

    let enginesStatus = '';
    let enginesReport = '';
    if (event === 'daily' && plan.lanes.engines === 'run') {
        if (needs['test-host']?.result === 'success') {
            enginesStatus = 'passed';
            enginesReport = 'Daily Firefox and WebKit browser checks passed on dev';
        } else {
            enginesStatus = 'failed';
            enginesReport = `Daily Firefox and WebKit browser checks ended with ${needs['test-host']?.result || 'missing'} on dev`;
        }
    }

    return { ok: failures.length === 0, failures, rows, summary, enginesStatus, enginesReport };
}

function writeOutput(file, pairs) {
    if (!file) return;
    const lines = Object.entries(pairs).map(([k, v]) => `${k}=${v}`).join('\n') + '\n';
    appendFileSync(file, lines);
}

function main(argv) {
    const opts = parseOptions(argv);
    if (opts.command === 'plan') {
        if (!opts.selection) usage('plan needs --selection');
        const selection = parseSelection(readFileSync(opts.selection, 'utf8'));
        const plan = planLanes({
            ref: opts.ref ?? '',
            baseRef: opts['base-ref'] ?? '',
            event: opts.event ?? 'push',
            enginesOn: opts['engines-on'] ?? 'daily',
            engines: opts.engines === 'true',
            chromiumShards: opts['chromium-shards'] ? Number(opts['chromium-shards']) : DEFAULT_CHROMIUM_SHARDS,
            selection,
        });
        const outputs = {
            ...plan.lanes,
            importmap: plan.importmap,
            browsers: plan.browsers,
            'browser-matrix': JSON.stringify(plan['browser-matrix']),
            'browser-config': JSON.stringify(plan['browser-config']),
            plan: JSON.stringify({ lanes: plan.lanes, importmap: plan.importmap, browsers: plan.browsers }),
        };
        writeOutput(opts['github-output'], outputs);
        if (opts.summary) {
            const summary = [
                '### Planned lanes (fresh)',
                '',
                ...Object.entries(plan.lanes).map(([k, v]) => `- \`${k}\`: ${v}`),
                `- \`importmap\`: ${plan.importmap}`,
                '',
            ].join('\n');
            appendFileSync(opts.summary, summary);
        }
        return;
    }

    if (opts.command === 'verdict') {
        if (!opts.needs) usage('verdict needs --needs');
        const needs = JSON.parse(readFileSync(opts.needs, 'utf8'));
        if (needs.changes?.result !== 'success' || !opts.plan) {
            console.error(`::error::Changes ended with ${needs.changes?.result || 'missing'}: no lane plan, no verdict`);
            process.exitCode = 1;
            return;
        }
        const plan = JSON.parse(opts.plan);
        const result = evaluateVerdict({ plan, needs, event: opts.event ?? 'push' });
        if (opts.summary) appendFileSync(opts.summary, result.summary);
        writeOutput(opts['github-output'], {
            'engines-status': result.enginesStatus,
            'engines-report': result.enginesReport,
        });
        if (!result.ok) {
            for (const failure of result.failures) console.error(`::error::${failure}`);
            process.exitCode = 1;
        }
        return;
    }

    usage(`unknown command ${opts.command ?? '(none)'}`);
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
    main(process.argv.slice(2));
}
