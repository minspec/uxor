// Regression guard for tools/ci-changes.sh: non-runtime repository metadata, docs, and offline tools must not
// silently fall through to the kit catch-all and launch the 8-shard Chromium browser job (`test-host=true`).
// Run: node --test tools/tests/ci-changes-audit.test.mjs
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { test } from 'node:test';
import { REPO_ROOT as root } from '../lib/kit.mjs';

const ALLOWED_TEST_HOST_NON_RECIPE_PATHS = new Set([
    '.github/workflows/ci.yml',
    'kit.css',
    'kit.js',
    'manifest.json',
    'package.json',
    'package-lock.json',
    'playwright.config.ts',
    'tests/shard-timings.json',
    'tools/ci-changes.sh',
    'tools/ci/background.mjs',
    'tools/ci/browser-checkout.patterns',
    'tools/ci/firefox-override.json',
    'tools/ci/firefox-override.sh',
    'tools/ci/plan-lanes.mjs',
    'tools/ci/playwright-summary.mjs',
    'tools/ci/run-provenance.mjs',
    'tools/ci/shard-plan.mjs',
    'tools/ci/wait-for-job.mjs',
    'tools/test-host-php',
    'tools/playwright-image.json',
    'tools/playwright-image.mjs',
    'tools/prepare-tests.mjs',
    'tools/sync-test-host',
    'tools/tests/ci-changes.sh',
    'tools/tests/prod-image.sh',
    'tools/tests/sync-test-host.sh',
]);

const ALLOWED_TEST_HOST_PREFIXES = [
    'test-host/',
    'tests/e2e/',
    'tools/kit/',
    'tools/tests/fixtures/sync-test-host/',
];

const RECIPE_CODE_RE = /^[a-z0-9-]+\/(?:templates|assets|src|config|tests)\/|^[a-z0-9-]+\/(?:manifest\.json|README\.md)$/;

test('every tracked file outside runtime, recipes, and browser harnesses skips the test-host browser shards unless allowlisted', () => {
    const tracked = execFileSync('git', ['ls-files', '-z'], { cwd: root, encoding: 'utf8', maxBuffer: 16 * 1024 * 1024 })
        .split('\0')
        .filter(Boolean);

    const candidates = tracked.filter((path) =>
        !ALLOWED_TEST_HOST_NON_RECIPE_PATHS.has(path)
        && !ALLOWED_TEST_HOST_PREFIXES.some((prefix) => path.startsWith(prefix))
        && !RECIPE_CODE_RE.test(path),
    );

    const batchOut = execFileSync('bash', ['tools/ci-changes.sh'], {
        cwd: root,
        input: `${candidates.join('\n')}\n`,
        encoding: 'utf8',
    });
    const unexpected = [];
    if (/^test-host=true$/m.test(batchOut)) {
        for (const path of candidates) {
            const out = execFileSync('bash', ['tools/ci-changes.sh'], {
                cwd: root,
                input: `${path}\n`,
                encoding: 'utf8',
            });
            if (/^test-host=true$/m.test(out)) {
                unexpected.push(path);
            }
        }
    }

    assert.deepEqual(
        unexpected,
        [],
        'Unexpected non-runtime paths select test-host=true (8 Chromium browser shards) in tools/ci-changes.sh; ' +
            'classify them explicitly in tools/ci-changes.sh (or allowlist in tools/tests/ci-changes-audit.test.mjs if they truly affect browser tests): ' +
            unexpected.join(', '),
    );
});

test('ci.yml comparison-base resolution walks recent verified green runs on the target branch with fail-closed checks', () => {
    const ci = readFileSync(join(root, '.github/workflows/ci.yml'), 'utf8');
    assert.match(ci, /-f event=push -f "branch=\$target" -f status=success -f per_page=20/);
    assert.match(ci, /git merge-base --is-ancestor "\$sha" "\$common"/);
    assert.match(ci, /git merge-base --is-ancestor "\$base" "\$sha"/);
    assert.match(ci, /select\(\.name == "CI result"\)/);
});
