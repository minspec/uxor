// Cases for tools/ci/jev-observe.mjs: silent per-run telemetry aggregation and bounded Tier 2 experiments
// (run-triage, flaky-triage, ci-slowdown) against a local HTTP stand-in for TypeSafe.
// Run: node --test tools/tests/jev-observe.test.mjs
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../..', import.meta.url));
const script = join(root, 'tools/ci/jev-observe.mjs');
const POLICY = JSON.parse(readFileSync(join(root, 'tools/ci/jev-ci.json'), 'utf8'));
const KEY = 'fixture-observe-key-never-publish';

function answer(question, choice, confidence) {
    const keys = Object.keys(question.criteria);
    const rest = (1 - 0.9) / Math.max(1, keys.length - 1);
    return {
        type: 'choice',
        choice,
        confidence,
        probabilities: Object.fromEntries(keys.map((key) => [key, key === choice ? 0.9 : rest])),
    };
}

function makeAssessment({
    job = 'fresh-install',
    project = 'step',
    outcome = 'failed',
    status = 'assessed',
    rubric = 'non_browser',
    likelyCause = 'environment_failure',
    fkChoice = 'environment_failure',
    fkConf = 0.92,
    ceConf = 0.88,
    shard = null,
    testId = 'fresh-install::install',
    title = 'Fresh install',
    excerptText = 'Container setup failed while installing dependencies (exit 137).',
    candidates = [{ id: 'excerpt_0', source: 'test_error', line_start: 1, line_end: 5, text: excerptText }],
    selectedSource = 'test_error',
    inputTokens = 1100,
    outputTokens = 85,
    elapsed = 0.11,
    reason = undefined,
} = {}) {
    const base = {
        version: 1,
        status,
        job,
        rubric,
        attempt: { testId, project, file: '.github/workflows/ci.yml', line: 1253, title, shard, retry: 0, status: 'failed', outcome, durationMs: 34000, startTime: '2026-12-05T02:32:55.000Z', errorLocation: null },
        elapsed_seconds: elapsed,
    };
    if (status !== 'assessed') return { ...base, reason: reason ?? 'cap' };
    return {
        ...base,
        likely_cause: likelyCause,
        selected_excerpt: selectedSource ? { id: 'excerpt_0', source: selectedSource, line_start: 1, line_end: 5, text: excerptText } : null,
        request: { model: 'jev-1.13.0', state: { job, test: base.attempt, candidates }, questions: {} },
        response: {
            model: 'jev-1.13.0',
            answers: {
                failure_kind: { type: 'choice', choice: fkChoice, confidence: fkConf, probabilities: { [fkChoice]: 0.9, unknown: 0.1 } },
                causal_excerpt: { type: 'choice', choice: 'excerpt_0', confidence: ceConf, probabilities: { excerpt_0: 0.9, none: 0.1 } },
            },
            usage: { input_tokens: inputTokens, output_tokens: outputTokens },
        },
    };
}

async function runObserve({ jobs = {}, metrics = null, policy = (p) => p, respond, env = {} } = {}) {
    const dir = mkdtempSync(join(tmpdir(), 'jev-observe-'));
    const requests = [];
    const server = createServer((req, res) => {
        const chunks = [];
        req.on('data', (chunk) => chunks.push(chunk));
        req.on('end', () => {
            const raw = Buffer.concat(chunks).toString('utf8');
            const body = JSON.parse(raw);
            requests.push({ raw, body, headers: req.headers });
            const reply = respond(body, requests.length - 1);
            res.writeHead(reply.status, { 'content-type': 'application/json', ...(reply.headers ?? {}) });
            res.end(typeof reply.body === 'string' ? reply.body : JSON.stringify(reply.body));
        });
    });
    await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
    const endpoint = `http://127.0.0.1:${server.address().port}/v1/systemone`;
    const policyFile = join(dir, 'jev-ci.json');
    writeFileSync(policyFile, JSON.stringify(policy(structuredClone({ ...POLICY, connection: { ...POLICY.connection, endpoint } }))));

    const outDir = join(dir, 'out');
    mkdirSync(outDir, { recursive: true });
    for (const [jobDir, assessments] of Object.entries(jobs)) {
        assessments.forEach((assessment, idx) => {
            const attemptDir = join(outDir, jobDir, 'assessment', 'attempts', `${String(idx + 1).padStart(2, '0')}-case`);
            mkdirSync(attemptDir, { recursive: true });
            writeFileSync(join(attemptDir, 'assessment.json'), JSON.stringify(assessment, null, 2));
        });
    }

    const metricsFile = join(dir, 'ci-metrics.json');
    if (metrics !== null) {
        writeFileSync(metricsFile, JSON.stringify(metrics, null, 2));
    }

    const stepSummary = join(dir, 'step-summary.md');
    writeFileSync(stepSummary, '');

    const run = await new Promise((resolve) => {
        const args = [script, '--assessments', outDir, '--output', outDir, '--config', policyFile];
        if (metrics !== null) args.push('--metrics', metricsFile);
        const child = spawn(process.execPath, args, {
            env: {
                PATH: process.env.PATH,
                GITHUB_STEP_SUMMARY: stepSummary,
                GITHUB_REPOSITORY: 'xormania/uxor',
                GITHUB_SHA: 'a'.repeat(40),
                GITHUB_RUN_ID: '999',
                GITHUB_RUN_ATTEMPT: '1',
                SOURCE_WORKFLOW: 'CI',
                SOURCE_BRANCH: 'release/0.3.7',
                SOURCE_EVENT: 'push',
                SOURCE_CONCLUSION: 'failure',
                TYPESAFE_API_KEY: KEY,
                ...env,
            },
        });
        let stdout = '';
        let stderr = '';
        child.stdout.on('data', (c) => { stdout += c; });
        child.stderr.on('data', (c) => { stderr += c; });
        child.on('close', (code) => resolve({ code, stdout, stderr }));
    });
    server.close();

    const readJsonIf = (path) => (existsSync(path) ? JSON.parse(readFileSync(path, 'utf8')) : null);
    const result = {
        ...run,
        requests,
        stepSummary: readFileSync(stepSummary, 'utf8'),
        telemetry: readJsonIf(join(outDir, 'telemetry.json')),
        runTriage: readJsonIf(join(outDir, 'experiments/run-triage.json')),
        flakyTriage: readJsonIf(join(outDir, 'experiments/flaky-triage.json')),
        ciSlowdown: readJsonIf(join(outDir, 'experiments/ci-slowdown.json')),
        rawFiles: ['telemetry.json', 'experiments/run-triage.json', 'experiments/flaky-triage.json', 'experiments/ci-slowdown.json']
            .map((rel) => (existsSync(join(outDir, rel)) ? readFileSync(join(outDir, rel), 'utf8') : '')).join('\n'),
    };
    rmSync(dir, { recursive: true, force: true });
    return result;
}

test('aggregates silent telemetry and runs run-triage, flaky-triage and ci-slowdown with zero warnings or summary writes', async () => {
    const metrics = {
        schema: 1,
        run: { wallMs: 440000, jobs: 2, longestJob: 'Fresh install', longestJobMs: 249000 },
        browsers: { chromium: { shards: 8, reported: 8, imbalance: 0.22, wallMs: { min: 45000, max: 62000, mean: 52000 }, setupMs: { mean: 35000 } } },
        shards: [{ browser: 'chromium', shard: 2, shards: 8, wallMs: 62000, retries: 1, utilisation: 0.85, dockerCache: { ratio: 0.9 }, npmCacheHit: true, job: { setupMs: 35000, queuedMs: 4000 } }],
        retried: [{ browser: 'chromium', shard: '2/8', title: 'modal focus' }],
        jobs: [
            { name: 'Fresh install', conclusion: 'failure', queuedMs: 3000, durationMs: 249000, steps: [{ name: 'Fresh install', conclusion: 'failure', durationMs: 189000 }] },
            { name: 'Browser checks (chromium 2/8)', conclusion: 'success', queuedMs: 4000, durationMs: 112000, steps: [{ name: 'Playwright tests', conclusion: 'success', durationMs: 62000 }] },
        ],
    };
    const jobs = {
        'jev-input-ci-fresh-install-999-1': [
            makeAssessment({
                job: 'fresh-install',
                project: 'step',
                outcome: 'failed',
                rubric: 'non_browser',
                excerptText: `Container setup failed (exit 137) Bearer secret.tok-123 ${KEY}`,
            }),
        ],
        'jev-input-ci-chromium-2-999-1': [
            makeAssessment({
                job: 'Browser checks (chromium 2/8)',
                project: 'smoke',
                outcome: 'flaky',
                rubric: 'browser',
                shard: 'chromium 2/8',
                testId: 'modal@smoke',
                title: 'modal focus',
                likelyCause: 'timing_assertion',
                fkChoice: 'timing_assertion',
                fkConf: 0.72,
                ceConf: 0.95,
                candidates: [
                    { id: 'excerpt_0', source: 'test_error', line_start: 1, line_end: 4, text: 'Error: expect(modal).toBeFocused() timed out' },
                    { id: 'excerpt_1', source: 'server_log', line_start: 12, line_end: 13, text: 'php-1 | 2026-12-05T02:32:56Z GET /lab/modal 200' },
                ],
                selectedSource: 'server_log',
            }),
        ],
    };

    const run = await runObserve({
        jobs,
        metrics,
        respond: (req) => {
            if (req.questions.run_pattern) {
                return { status: 200, body: { model: req.model, answers: {
                    run_pattern: answer(req.questions.run_pattern, 'shared_environment_failure', 0.91),
                    first_job_to_inspect: answer(req.questions.first_job_to_inspect, 'job_0', 0.89),
                }, usage: { input_tokens: 420, output_tokens: 45 } } };
            }
            if (req.questions.flaky_cause) {
                return { status: 200, body: { model: req.model, answers: {
                    flaky_cause: answer(req.questions.flaky_cause, 'test_synchronization', 0.84),
                }, usage: { input_tokens: 380, output_tokens: 25 } } };
            }
            if (req.questions.slowdown_cause) {
                return { status: 200, body: { model: req.model, answers: {
                    slowdown_cause: answer(req.questions.slowdown_cause, 'test_retries_or_timeouts', 0.58),
                    primary_bottleneck: answer(req.questions.primary_bottleneck, 'job_0', 0.86),
                }, usage: { input_tokens: 510, output_tokens: 40 } } };
            }
            throw new Error(`unexpected questions: ${Object.keys(req.questions)}`);
        },
    });

    assert.equal(run.code, 0, run.stderr);
    assert.equal(run.stderr, '');
    assert.equal(run.stepSummary, '', 'silent observation never writes to GITHUB_STEP_SUMMARY');
    assert.doesNotMatch(run.stdout, /::warning|::error/, 'silent observation never emits workflow annotations');
    assert.equal(run.requests.length, 3, 'one call each for run_triage, flaky_triage and ci_slowdown');

    // Credential scrubbing across requests and written artifacts
    for (const text of [...run.requests.map((r) => r.raw), run.rawFiles, run.stdout]) {
        assert.ok(!text.includes(KEY), 'API key is scrubbed everywhere');
        assert.ok(!text.includes('secret.tok-123'), 'bearer token is scrubbed everywhere');
    }

    // Telemetry counts
    assert.equal(run.telemetry.assessments.jobs, 2);
    assert.equal(run.telemetry.assessments.total, 2);
    assert.equal(run.telemetry.assessments.by_rubric.non_browser, 1);
    assert.equal(run.telemetry.assessments.by_rubric.browser, 1);
    assert.equal(run.telemetry.assessments.outcomes.failed, 1);
    assert.equal(run.telemetry.assessments.outcomes.flaky, 1);
    assert.equal(run.telemetry.assessments.candidate_counts.single, 1);
    assert.equal(run.telemetry.assessments.candidate_counts.multiple, 1);
    assert.equal(run.telemetry.assessments.server_log_candidates, 1);
    assert.equal(run.telemetry.assessments.server_log_selected, 1);
    assert.equal(run.telemetry.assessments.usage.input_tokens, 2200);
    assert.equal(run.telemetry.assessments.usage.output_tokens, 170);
    assert.equal(run.telemetry.experiments.run_triage.usage.input_tokens, 420);

    // Experiments + confidence gating
    assert.equal(run.runTriage.status, 'assessed');
    assert.equal(run.runTriage.decisions.run_pattern.selected, 'shared_environment_failure');
    assert.equal(run.runTriage.decisions.first_job_to_inspect.selected, 'job_0');
    assert.equal(run.flakyTriage.status, 'assessed');
    assert.equal(run.flakyTriage.items[0].decisions.flaky_cause.selected, 'test_synchronization');
    assert.equal(run.flakyTriage.items[0].request.state.shard_timing.shard, '2/8');
    assert.equal(run.ciSlowdown.status, 'assessed');
    assert.equal(run.ciSlowdown.decisions.slowdown_cause.selected, 'unknown', 'confidence 0.58 below 0.65 falls back to unknown');
    assert.equal(run.ciSlowdown.decisions.slowdown_cause.raw_choice, 'test_retries_or_timeouts');
    assert.equal(run.ciSlowdown.decisions.primary_bottleneck.selected, 'job_0');
});

test('missing credential, fast green metrics and empty inputs stay silent, make no HTTP calls and exit 0', async () => {
    const fastMetrics = {
        schema: 1,
        run: { wallMs: 120000, jobs: 1, longestJob: 'Quick checks', longestJobMs: 45000 },
        browsers: {},
        shards: [],
        retried: [],
        jobs: [{ name: 'Quick checks', conclusion: 'success', durationMs: 45000, steps: [] }],
    };
    const empty = await runObserve({
        jobs: {},
        metrics: fastMetrics,
        respond: () => { throw new Error('should not call provider'); },
    });
    assert.equal(empty.code, 0, empty.stderr);
    assert.equal(empty.requests.length, 0);
    assert.equal(empty.runTriage.status, 'not_applicable');
    assert.equal(empty.flakyTriage.status, 'not_applicable');
    assert.equal(empty.ciSlowdown.status, 'not_applicable');
    assert.equal(empty.ciSlowdown.reason, 'below_threshold');

    const noKey = await runObserve({
        jobs: { single: [makeAssessment()] },
        metrics: null,
        env: { TYPESAFE_API_KEY: '' },
        respond: () => { throw new Error('should not call provider'); },
    });
    assert.equal(noKey.code, 0, noKey.stderr);
    assert.equal(noKey.requests.length, 0);
    assert.equal(noKey.runTriage.status, 'unavailable');
    assert.equal(noKey.runTriage.reason, 'missing_credential');
    assert.equal(noKey.telemetry.assessments.total, 1);
});

test('run_triage state includes workflow_conclusion and uncaptured failed jobs alongside flaky assessments', async () => {
    const metrics = {
        schema: 1,
        run: { wallMs: 180000, jobs: 2, longestJob: 'Browser checks (chromium 1/8)', longestJobMs: 120000 },
        browsers: {},
        shards: [],
        retried: [{ browser: 'chromium', shard: '1/8', title: 'modal focus' }],
        jobs: [
            { name: 'Browser checks (chromium 1/8)', conclusion: 'success', durationMs: 120000, steps: [] },
            { name: 'Fresh install', conclusion: 'failure', durationMs: 15000, steps: [{ name: 'Checkout', conclusion: 'failure', durationMs: 10000 }] },
            { name: 'CI result', conclusion: 'failure', durationMs: 5000, steps: [] },
        ],
    };
    const run = await runObserve({
        jobs: {
            'jev-input-ci-chromium-1-999-1': [
                makeAssessment({ job: 'Browser checks (chromium 1/8)', project: 'smoke', outcome: 'flaky', rubric: 'browser', shard: 'chromium 1/8' }),
            ],
        },
        metrics,
        env: { SOURCE_CONCLUSION: 'failure' },
        respond: (req) => {
            if (req.questions.run_pattern) {
                return { status: 200, body: { model: req.model, answers: {
                    run_pattern: answer(req.questions.run_pattern, 'shared_environment_failure', 0.88),
                    first_job_to_inspect: answer(req.questions.first_job_to_inspect, 'none', 0.82),
                }, usage: { input_tokens: 200, output_tokens: 20 } } };
            }
            if (req.questions.flaky_cause) {
                return { status: 200, body: { model: req.model, answers: {
                    flaky_cause: answer(req.questions.flaky_cause, 'unknown', 0.8),
                }, usage: { input_tokens: 150, output_tokens: 15 } } };
            }
            return { status: 200, body: { model: req.model, answers: {
                slowdown_cause: answer(req.questions.slowdown_cause, 'unknown', 0.8),
                primary_bottleneck: answer(req.questions.primary_bottleneck, 'none', 0.8),
            }, usage: { input_tokens: 150, output_tokens: 15 } } };
        },
    });
    assert.equal(run.code, 0, run.stderr);
    const triageState = run.runTriage.request.state;
    assert.equal(triageState.workflow_conclusion, 'failure');
    assert.deepEqual(triageState.uncaptured_failed_jobs, [
        { job: 'Fresh install', conclusion: 'failure', failed_steps: ['Checkout'] },
    ]);
});

test('collectAssessments caps excessive job directories and attempt records cleanly', async () => {
    const oversizedJobs = Object.fromEntries(
        Array.from({ length: 12 }, (_, j) => [
            `job-${String(j).padStart(2, '0')}`,
            Array.from({ length: 30 }, () => makeAssessment()),
        ]),
    );
    const run = await runObserve({
        jobs: oversizedJobs,
        metrics: null,
        env: { TYPESAFE_API_KEY: '' },
        respond: () => { throw new Error('should not call provider'); },
    });
    assert.equal(run.code, 0, run.stderr);
    assert.equal(run.telemetry.assessments.total, 200, 'aggregate assessment records are capped at 200');
});
