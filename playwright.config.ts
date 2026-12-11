import { randomUUID } from 'node:crypto';
import { readdirSync, statSync, unlinkSync } from 'node:fs';
import { createRequire } from 'node:module';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { defineConfig, devices } from '@playwright/test';
import { playwrightImage } from './tests/e2e/playwright-image.mjs';
import { syncRecipeSpecs } from './tests/e2e/prepare-tests.mjs';

const require = createRequire(import.meta.url);
const { version } = require('@playwright/test/package.json');
const isCI = !!process.env.CI;
const root = fileURLToPath(new URL('.', import.meta.url));
const testHostPort = Number(process.env.TEST_HOST_PORT ?? 8000);
/*
 * TEST_HOST_URL points the tests at a test host already running, e.g. https://localhost from Docker (test-host/compose.yaml);
 * the specs then run PHP in its container. Without it, Playwright serves the test host with PHP's built-in server.
 */
const testHostURL = process.env.TEST_HOST_URL?.replace(/\/$/, '') || undefined;
const baseURL = testHostURL ?? `http://127.0.0.1:${testHostPort}`;
const configuredPhp = process.env.PHP_BINARY || (testHostURL ? join(root, 'tools/test-host-php') : 'php');
// A relative executable path refers to the checkout, even for commands that run inside test-host/.
const phpBinary = configuredPhp.includes('/') ? resolve(root, configuredPhp) : configuredPhp;
process.env.PHP_BINARY = phpBinary;
const shellQuote = (value: string) => `'${value.replaceAll("'", "'\\''")}'`;

/*
 * The browser runs in UXor's pinned Playwright image so screenshot comparisons use a reproducible browser runtime.
 * tools/playwright-image.json pins its digest; the tag must match this @playwright/test version
 * (tests/e2e/playwright-image.mjs). UXor maintains its own tests and screenshot baselines.
 * PW_BROWSER_SERVER overrides the managed command. PW_BROWSER_WS_ENDPOINT selects an already running server.
 */
const browserPort = Number(process.env.PW_BROWSER_PORT ?? 3000);
const externalBrowser = process.env.PW_BROWSER_WS_ENDPOINT;
const browserEndpoint = externalBrowser || `ws://127.0.0.1:${browserPort}/`;
// Temporary, with tools/ci/firefox-override.json: the managed server runs the Firefox build that file pins in place of
// the image's own when a Firefox project can run: no --project at all, or any --project value naming Firefox
let firefoxOverride = !process.argv.some((arg) => arg.startsWith('--project'));
for (let i = 0, inProject = false; i < process.argv.length; i++) {
    const arg = process.argv[i];
    inProject = arg === '--project' || (inProject && !arg.startsWith('-'));
    if ((inProject || arg.startsWith('--project=')) && /firefox/i.test(arg)) firefoxOverride = true;
}
const overrideMount = (file: string) => `-v ${shellQuote(join(root, 'tools/ci', file))}:/opt/uxor-firefox/${file}:ro`;
const browserServer =
    process.env.PW_BROWSER_SERVER ??
    [
        `docker run --rm --init -p 127.0.0.1:${browserPort}:3000`,
        ...(firefoxOverride ? [overrideMount('firefox-override.json'), overrideMount('firefox-override.sh')] : []),
        playwrightImage(version),
        ...(firefoxOverride ? ['sh /opt/uxor-firefox/firefox-override.sh'] : []),
        `npx -y playwright@${version} run-server --port 3000 --host 0.0.0.0`,
    ].join(' ');

/*
 * tests/e2e/prepare-tests.mjs prepares what the tests need, safely when several Playwright processes share this checkout:
 * the recipe specs' runnable copies in tests/e2e/examples/recipes/ (gitignored), which discovery (`--list`) needs, here
 * in the main process (workers load this config too; nothing is written when nothing changed), and the test host's CSS,
 * rebuilt when its sources changed, as the globalSetup: before the tests run, never for `--list`.
 */
if (!process.env.TEST_WORKER_INDEX) {
    syncRecipeSpecs();
    process.env.UXOR_PW_RUN_ID ??= randomUUID();
    // Prune stale per-run cache files left by earlier runs without interfering with concurrent sessions.
    const prepareDir = join(root, 'tests', '.prepare');
    try {
        const cutoff = Date.now() - 15 * 60_000;
        for (const name of readdirSync(prepareDir)) {
            if (/^(?:hostile-props|examples)-[a-z0-9-]+\.json$/i.test(name)) {
                const file = join(prepareDir, name);
                if (statSync(file).mtimeMs < cutoff) {
                    unlinkSync(file);
                }
            }
        }
    } catch {
        // tests/.prepare may not exist yet or another process may have removed a stale file
    }
    if (process.env.RELEASE_CHECKS && !process.env.SEED) {
        process.env.SEED = String(Math.floor(Math.random() * (2 ** 31 - 1)) + 1);
    }
}

/*
 * Two projects per browser. `smoke` covers the Toolkit through /lab and /forms, the layout fixture among them.
 * `examples` covers the recipe specs and README examples through /preview, and the layout fixture's page screenshots.
 * Chromium's projects keep their plain names; Firefox's and WebKit's add the browser suffix.
 *
 * Firefox and WebKit run the behavior tests only: every test tagged @screenshot (it compares pixels: a baseline, or two
 * screenshots with each other) is left out, as the baselines are Chromium's. PW_SCREENSHOTS=all turns them around: they
 * run the tagged tests only, compared with the same Chromium baselines, to report how far the other engines render
 * from them. Any difference fails that run, so its exit status is no verdict: the caller runs it apart from the
 * behavior tests and reports it, never gates on it (the baselines are never written from another browser).
 */
const crossBrowserScreenshots = 'all' === process.env.PW_SCREENSHOTS;
const desktop = { chromium: 'Desktop Chrome', firefox: 'Desktop Firefox', webkit: 'Desktop Safari' } as const;
const screenshot = /@screenshot/;

function browserProjects(browser: keyof typeof desktop) {
    const suffix = 'chromium' === browser ? '' : `-${browser}`;
    const other = 'chromium' !== browser;
    const screenshotsOnly = other && crossBrowserScreenshots;
    const skipScreenshots = other && !crossBrowserScreenshots;
    const toolkitSelection = {
        grep: screenshotsOnly ? screenshot : undefined,
        grepInvert: skipScreenshots ? screenshot : undefined,
    };

    return [
        {
            name: `smoke${suffix}`,
            testDir: './tests/e2e',
            // each test is its own unit for the shards (no spec shares state between its tests), so they balance
            fullyParallel: true,
            // the broad axe scans (a11y.spec.ts) run in Chromium only: Firefox and WebKit run the behavior; the
            // release checks' own specs (release.*.spec.ts) run in the `release` project only (below)
            testIgnore: ['examples/**', 'release.*.spec.ts', '**/*.test.mjs', ...(other ? ['a11y.spec.ts'] : [])],
            ...toolkitSelection,
            use: { ...devices[desktop[browser]] },
        },
        {
            name: `examples${suffix}`,
            testDir: './tests/e2e/examples',
            fullyParallel: true,
            ...toolkitSelection,
            snapshotPathTemplate: '{testDir}/../../../{arg}{ext}',
            use: { browserName: browser, viewport: { width: 800, height: 600 }, deviceScaleFactor: 1 },
        },
    ];
}

/*
 * The release checks (tier 3; docs/TESTING.md, *Release checks*), Chromium only (CDP, and the
 * timings' metrics), in three projects that exist only with RELEASE_CHECKS set, so CI and a plain local run never
 * select them. They are chosen by file and project, never by a tag: a tag starts with an at-sign, and that text, copied
 * into a commit message or a pull request, reads as a GitHub account reference.
 * - `release`: the release checks' own specs (release.*.spec.ts: timings, long session, fuzzing), which `smoke` ignores;
 * - `release-dark`: the overlay and editor specs in the dark theme (the system's, which the theme follows when nothing
 *   is chosen; `smoke` runs them in the light one);
 * - `release-harsh`: the heavy recipes' transitions (data tables, editor, date picker, autocomplete, chart) with the
 *   CPU 4 times slower, a slow network (tests/e2e/fixtures.ts, `harshConditions`) and a phone's viewport: their
 *   behavior still holds.
 * None compares screenshots: the baselines are the light theme's, at desktop and example sizes.
 */
const releaseSpecs = (names: string[]) => names.map((name) => `${name}.spec.ts`);
const releaseProjects = [
    {
        name: 'release',
        testDir: './tests/e2e',
        testMatch: 'release.*.spec.ts',
        fullyParallel: true,
        grepInvert: /@screenshot/,
        use: { ...devices['Desktop Chrome'] },
    },
    {
        name: 'release-dark',
        testDir: './tests/e2e',
        testMatch: releaseSpecs([
            'lab.overlays', 'dropdown', 'lab.popover', 'popover', 'lab.tooltip', 'lab.live-modal', 'lab.live-drawer',
            'lab.editor', 'editor', 'lab.markdown-editor', 'markdown-editor',
        ]),
        fullyParallel: true,
        grepInvert: /@screenshot/,
        use: { ...devices['Desktop Chrome'], colorScheme: 'dark' as const },
    },
    {
        name: 'release-harsh',
        testDir: './tests/e2e',
        testMatch: releaseSpecs(['lab.data-table-frame', 'lab.data-table-live', 'lab.editor', 'lab.date-picker', 'date-picker', 'lab.autocomplete', 'chart', 'lab.chart']),
        fullyParallel: true,
        grepInvert: /@screenshot/,
        timeout: 120_000,
        expect: { timeout: 20_000 },
        use: {
            // a phone (Pixel 7's viewport, scale and touch), launched as Chromium, as every project here
            viewport: devices['Pixel 7'].viewport,
            deviceScaleFactor: devices['Pixel 7'].deviceScaleFactor,
            isMobile: devices['Pixel 7'].isMobile,
            hasTouch: devices['Pixel 7'].hasTouch,
            userAgent: devices['Pixel 7'].userAgent,
            browserName: 'chromium' as const,
            harshConditions: true,
            actionTimeout: 20_000,
            navigationTimeout: 60_000,
        },
    },
];

export default defineConfig({
    globalSetup: './tests/e2e/prepare-tests.mjs',
    forbidOnly: isCI,
    retries: isCI ? 1 : 0,
    // Baselines are committed: never write screenshots unless asked with --update-snapshots.
    updateSnapshots: 'none',
    // CI also writes every test's attempts and outcome to playwright-results/results.json, uploaded green or red
    reporter: isCI ? [['list'], ['html', { open: 'never' }], ['json', { outputFile: 'playwright-results/results.json' }]] : 'list',

    expect: {
        toHaveScreenshot: { animations: 'disabled', caret: 'hide' },
    },

    use: {
        baseURL,
        // Caddy's local certificate authority signs https://localhost
        ignoreHTTPSErrors: !!testHostURL,
        // The browser runs in a container: by default its requests to the test host's loopback address go through the test
        // process (exposeNetwork), which works wherever the container cannot reach the host's loopback (Docker Desktop).
        // PW_DIRECT_NETWORK=1 says the browser server shares the host's network (`docker run --network host`, as CI's
        // browser job starts it), so the browser reaches the test host itself
        connectOptions: { wsEndpoint: browserEndpoint, ...(process.env.PW_DIRECT_NETWORK ? {} : { exposeNetwork: '<loopback>' }) },
        trace: 'retain-on-failure',
    },

    projects: [
        // Chromium: every test, the screenshots included
        ...browserProjects('chromium'),
        // Firefox and WebKit: every behavior test, no screenshot comparison
        ...browserProjects('firefox'),
        ...browserProjects('webkit'),
        // the release checks (above): only with RELEASE_CHECKS set, so a plain local run stays the behavior suite
        // (release-checks.yml sets it)
        ...(process.env.RELEASE_CHECKS ? releaseProjects : []),
    ],

    webServer: [
        ...(testHostURL
            ? []
            : [
                  {
                      // Match the PHP used by discovery and setup. The router passes static files through and sends
                      // /lab and AssetMapper routes to Symfony. The upload limits are independent of php.ini.
                      command: `${shellQuote(phpBinary)} -d upload_max_filesize=2M -d post_max_size=8M -S 127.0.0.1:${testHostPort} -t test-host/public tools/test-host-router.php`,
                      url: `${baseURL}/lab/autocomplete`,
                      reuseExistingServer: false,
                      timeout: 30_000,
                  },
              ]),
        ...(externalBrowser
            ? []
            : [
                  {
                      command: browserServer,
                      url: `http://127.0.0.1:${browserPort}/json`,
                      reuseExistingServer: false,
                      timeout: 5 * 60_000,
                      // SIGTERM, not Playwright's default SIGKILL of the process group: `docker run` passes it to the
                      // server, which exits, and --rm removes its container. A SIGKILL ends only the docker client and
                      // leaves the container running after the tests.
                      gracefulShutdown: { signal: 'SIGTERM', timeout: 10_000 },
                  },
              ]),
    ],
});
