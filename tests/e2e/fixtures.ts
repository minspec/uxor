import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { test as base, expect, type BrowserContext, type Frame, type Locator, type Page, type Request } from '@playwright/test';
import { recordBrowserDiagnostics } from './browser-diagnostics.mjs';
import { startJsCoverage } from './coverage';

const require = createRequire(import.meta.url);
let axeScript: string | undefined;

function getAxeScript(): string {
    if (!axeScript) {
        const axe = createRequire(require.resolve('@axe-core/playwright'))('axe-core') as { source: string };
        axeScript = `${axe.source}\n;window.axe.configure({ allowedOrigins: ['<same_origin>'], branding: { application: 'playwright' } });`;
    }
    return axeScript;
}

const PLACEHOLDER_IMAGE = fileURLToPath(new URL('./examples/placeholder.png', import.meta.url));

type CollectedError = { message: string; httpStatus?: number; url?: string };

/** A known frame visit or event stream that the app closes during the test. */
export type CancelledRequest = { url: string; method: 'GET' | 'POST'; count: number } & (
    { frame: string } | { accept: 'text/event-stream' }
);

type Guard = Awaited<ReturnType<typeof guardPage>>;

/**
 * The slow network of the harsh conditions: Chrome DevTools' "Slow 4G" preset (150 ms of latency, 1.6 Mbit/s down,
 * 750 kbit/s up, with DevTools' own adjustment factors), on every request of the page.
 */
export const HARSH_NETWORK = { offline: false, latency: 150 * 3.75, downloadThroughput: (1.6 * 1024 * 1024 * 0.9) / 8, uploadThroughput: (750 * 1024 * 0.9) / 8 };

/** How each engine names a request the page cancelled (an aborted fetch, a navigation away): Chromium, Firefox, WebKit. */
const CANCELLED = ['net::ERR_ABORTED', 'NS_BINDING_ABORTED', 'Load request cancelled'];

/**
 * The one request type the guard excuses when the browser cancels a request and requests it again: an image. Firefox,
 * under Playwright's request interception (the route below, for requests leaving the test host), cancels a frame's images
 * at a same-document navigation and requests them again (the website's preview frames do it as they load). Every other
 * type keeps the usual handling. Calibrated in smoke.spec.ts ("the page guard", "a cancelled local subresource").
 */
const REQUESTED_AGAIN = 'image';

/**
 * WebKit's rejection of a fetch the document still runs when a full load replaces it (a reload, a `goto`): Turbo's
 * prefetch of a link under the pointer rethrows it, unhandled. Dropped in WebKit only, from the full load's request
 * until its document replaces the one on screen; a navigation that fails or leaves the document in place (a 204) ends
 * that window. Calibrated in smoke.spec.ts ("the page guard").
 */
// "Fetch API cannot load <url> due to access control checks.", which Playwright cuts at the URL's "://"
const FETCH_CANCELLED_BY_UNLOAD = [/TypeError: Load failed$/, / due to access control checks\.$/];

/**
 * Firefox's rejection of Turbo's prefetch (a link under the pointer) when a full load cancels its request: Turbo
 * (8.0.23, `PrefetchCache.putLater`) runs `request.perform()` with no catch, and `perform()` rethrows every error but
 * an AbortError, so the TypeError Firefox gives the document's fetches at unload is unhandled. Dropped in Firefox
 * only, for this exact message thrown from Turbo's prefetch (`perform` called by `putLater`, in Turbo's module of the
 * test host), when, as it is thrown, the rejection is its own request's: no prefetch request still runs, and the last one to
 * end failed as cancelled, on the document on screen (after its last commit), never paired before. Firefox reports
 * the error before or after the full load's request, so check() then asks for that load: a main-frame navigation
 * request after that commit, and the document it commits. Calibrated in smoke.spec.ts ("the page guard").
 */
const PREFETCH_CANCELLED_BY_UNLOAD = 'NetworkError when attempting to fetch resource.';
/** Thrown by Turbo's `perform()` (its first frame), from the timer of `putLater` (Turbo's module of the test host). */
const fromTurboPrefetch = (stack: string, baseURL: string | undefined) => {
    const frames = stack.split('\n').map((line) => line.trim());
    const inTurbo = (frame: string, fn: string) => frame.startsWith(`at ${fn} (${baseURL}/assets/vendor/@hotwired/turbo/`);
    return inTurbo(frames[1] ?? '', 'perform') && frames.some((frame) => inTurbo(frame, 'setTimeout handler*putLater'));
};

/**
 * Playwright's WebKit screenshot preparation (`inPagePrepareForScreenshots(..., syncAnimations = true)`) appends a
 * nonce-less `<style>body {}</style>` to `document.head` on every `screenshot()` / `toHaveScreenshot()` (Chromium and
 * Firefox do not toggle a stylesheet). Under the test host's strict `style-src 'self' 'nonce-...'` policy, WebKit logs
 * a `style-src` CSP console error and fires `securitypolicyviolation`. Excused strictly in WebKit when
 * `PW_SCREENSHOTS=all` (cross-browser screenshot comparison runs), never on behavior tests or in Chromium/Firefox.
 */
const WEBKIT_SYNC_STYLE_CONSOLE = /^Refused to apply (?:a stylesheet|inline style) because .*\bstyle-src(?:-elem)?\b.*Content Security Policy\.?$/;
const WEBKIT_SYNC_STYLE_CSP = /^style-src(?:-elem)? blocked inline on \S+(?:: body \{\})?$/;

/**
 * Records every Content Security Policy violation of the page and its frames. The test host enforces a strict policy
 * (test-host/src/EventListener/SecurityHeadersListener.php): a violation means some markup needs `'unsafe-inline'`.
 * Chromium also logs each one as a console error.
 */
export async function recordCspViolations(page: Page): Promise<string[]> {
    const violations: string[] = [];
    await Promise.all([
        page.exposeBinding('__recordCspViolation', (_source, violation: string) => void violations.push(violation)),
        page.addInitScript(() => {
            document.addEventListener(
                'securitypolicyviolation',
                (event) => {
                    const blocked = event.blockedURI || 'inline';
                    const sample = event.sample ? `: ${event.sample}` : '';
                    (window as any).__recordCspViolation(`${event.effectiveDirective} blocked ${blocked} on ${event.documentURI}${sample}`);
                },
                true,
            );
        }),
    ]);

    return violations;
}

/** Records preloads and runtime imports of the lazy autocomplete packages. */
export function collectAutocompleteAssetRequests(page: Page): string[] {
    const paths: string[] = [];
    page.on('request', (request) => {
        const path = new URL(request.url()).pathname;
        if (/^\/assets\/(?:@symfony\/ux-autocomplete|vendor\/(?:tom-select|@orchidjs))\//.test(path)) {
            paths.push(path);
        }
    });
    return paths;
}

/**
 * The guard's route leaves the test host's own URLs and in-browser blob: and data: URLs to the browser. WebKit can send
 * object URLs through Playwright's route interception, where the placeholder would replace the actual preview.
 * Playwright's server, beside the browser, matches a RegExp or a glob itself and hands the test's process only
 * the requests that match, while a function makes it hand over every request of the page and wait for the answer, the
 * test host's own scripts, styles and fonts included (in CI, a round trip from the browser's container to the runner and
 * back). The guard sees the test host's requests through the page's events, never through this route.
 */
export function leavingTheTestHost(baseURL: string | undefined): RegExp {
    const local = `${baseURL}/`.replace(/[\\^$.*+?()[\]{}|/]/g, (character) => `\\${character}`);
    return new RegExp(`^(?!${local}|blob:|data:)`);
}

/**
 * The checks every test of every project runs. Requests leaving the test host are blocked (images get a local placeholder),
 * and the test fails on a console error, an uncaught page error, a Content Security Policy violation, or a local
 * request that fails or answers >= 400.
 *
 * `allowHttpError(url, status)` accepts exactly that response, `url` being a RegExp or 'document' (the page's own
 * document, in the main frame): the response itself and Chromium's matching "Failed to load resource" console message
 * are dropped, nothing else.
 *
 * `allowCancelledRequest({ url, method, frame, count })` accepts at most `count` requests that fail as cancelled
 * (CANCELLED: each engine's text) and match all of: this exact URL (same origin), this method, and the `Turbo-Frame`
 * header naming `frame`. For a closed EventSource, `accept: 'text/event-stream'` matches the stream's Accept header.
 * Any other failed request, or one more than `count`, still fails the test.
 */
export async function guardPage(page: Page, baseURL: string | undefined) {
    const errors: CollectedError[] = [];
    const allowed: { url: RegExp | 'document'; status: number }[] = [];
    const cancellable: CancelledRequest[] = [];
    const documents = new Set<string>(); // the URLs the main frame navigated to
    // a full load's request, from its start until its document replaces the one on screen (or it fails: no document)
    let pendingDocument: Request | null = null;
    const engine = page.context().browser()?.browserType().name();
    const webkit = 'webkit' === engine;
    const webkitScreenshotSyncStyle = webkit && 'all' === process.env.PW_SCREENSHOTS;
    // in order of the events: local prefetch requests (when each ended, cancelled or not), main-frame navigation
    // requests and documents (commits), and Turbo's prefetch rejections (PREFETCH_CANCELLED_BY_UNLOAD) with the request
    // each one ends, if any, and the last commit before it; check() asks for the full load after that commit
    type Prefetch = { ended?: number; cancelled?: boolean; paired?: boolean };
    let step = 0;
    const prefetches = new Map<Request, Prefetch>();
    const prefetchRejections: { request: Prefetch | null; previousCommit: number }[] = [];
    const navigations: number[] = [];
    const commits: number[] = [];
    const prefetchEnded = (request: Request, cancelled: boolean) => {
        const prefetch = prefetches.get(request);
        if (prefetch) {
            prefetch.ended = ++step;
            prefetch.cancelled = cancelled;
        }
    };
    const isLocal = (url: string) => url.startsWith(`${baseURL}/`);
    const [cspViolations] = await Promise.all([
        recordCspViolations(page),
        page.route(leavingTheTestHost(baseURL), (route) => ('image' === route.request().resourceType() ? route.fulfill({ path: PLACEHOLDER_IMAGE }) : route.abort())),
    ]);

    // a local image the browser cancelled, held until check(): excused only if the same URL is requested again from the
    // same frame, by the same document (no navigation request of that frame between the two requests), after the
    // cancellation, and that request is received (an answer below 400). Decided in check(), from what was recorded
    let order = 0;
    const documentsOf = new WeakMap<Frame, number>(); // the navigation requests of each frame so far
    const sent = new WeakMap<Request, { order: number; documents: number }>();
    const answered = new WeakMap<Request, number>();
    const received: { url: string; frame: Frame; order: number; documents: number }[] = [];
    const cancelledImages: { request: Request; failedAt: number }[] = [];
    page.on('request', (request) => {
        if (request.isNavigationRequest()) {
            documentsOf.set(request.frame(), (documentsOf.get(request.frame()) ?? 0) + 1);
        }
        sent.set(request, { order: ++order, documents: documentsOf.get(request.frame()) ?? 0 });
    });
    page.on('response', (response) => answered.set(response.request(), response.status()));
    page.on('requestfinished', (request) => {
        const status = answered.get(request);
        const at = sent.get(request);
        if (undefined !== status && status < 400 && undefined !== at) {
            received.push({ url: request.url(), frame: request.frame(), ...at });
        }
    });
    const requestedAgain = ({ request, failedAt }: { request: Request; failedAt: number }) =>
        received.some((again) => again.url === request.url() && again.frame === request.frame() && again.order > failedAt && again.documents === sent.get(request)?.documents);

    page.on('request', (request) => {
        if (request.isNavigationRequest() && request.frame() === page.mainFrame()) {
            documents.add(request.url());
            pendingDocument = request;
            navigations.push(++step);
        } else if ('prefetch' === request.headers()['x-sec-purpose'] && isLocal(request.url())) {
            prefetches.set(request, {});
        }
    });
    page.on('framenavigated', (frame) => {
        if (frame === page.mainFrame()) {
            pendingDocument = null;
            commits.push(++step);
        }
    });
    page.on('console', (message) => {
        const url = message.location().url;
        // a blocked request leaving the test host logs its failure at its own URL
        if ('error' !== message.type() || (url && !isLocal(url))) {
            return;
        }
        if (webkitScreenshotSyncStyle && WEBKIT_SYNC_STYLE_CONSOLE.test(message.text())) {
            return;
        }
        const failedLoad = message.text().match(/^Failed to load resource: the server responded with a status of (\d+)/);
        errors.push({
            message: `console: ${message.text()}`,
            httpStatus: failedLoad ? Number(failedLoad[1]) : undefined,
            url: failedLoad ? url : undefined,
        });
    });
    page.on('pageerror', (error) => {
        // the document being replaced: what it still had running is cancelled, which nobody sees
        if (webkit && pendingDocument && FETCH_CANCELLED_BY_UNLOAD.some((pattern) => pattern.test(error.message))) {
            return;
        }
        if ('firefox' === engine && PREFETCH_CANCELLED_BY_UNLOAD === error.message && fromTurboPrefetch(error.stack ?? '', baseURL)) {
            // the request this rejection ends: none still running, the last to end, cancelled on this document
            const previousCommit = commits.at(-1) ?? 0;
            const requests = [...prefetches.values()];
            const last = requests.reduce<Prefetch | null>((latest, request) => ((request.ended ?? 0) > (latest?.ended ?? 0) ? request : latest), null);
            const own = requests.every((request) => undefined !== request.ended) && last?.cancelled && !last.paired && last.ended! > previousCommit ? last : null;
            if (own) {
                own.paired = true;
            }
            prefetchRejections.push({ request: own, previousCommit });
            return;
        }
        errors.push({ message: `pageerror: ${error.message}` });
    });
    page.on('requestfinished', (request) => prefetchEnded(request, false));
    page.on('response', (response) => {
        if (response.status() >= 400 && isLocal(response.url())) {
            errors.push({ message: `http ${response.status()}: ${response.url()}`, httpStatus: response.status(), url: response.url() });
        }
    });
    page.on('requestfailed', (request) => {
        if (request === pendingDocument) {
            pendingDocument = null; // the document on screen stays (a 204 answer, a download)
        }
        const aborted = CANCELLED.includes(request.failure()?.errorText ?? '');
        prefetchEnded(request, aborted);
        // Turbo 8 prefetches a link on hover and cancels the request when the pointer leaves it
        const cancelledPrefetch = 'prefetch' === request.headers()['x-sec-purpose'] && aborted;
        // a request the test interrupts on purpose (allowCancelledRequest), each allowance used at most `count` times
        const expected =
            aborted &&
            cancellable.find(
                (allowance) =>
                    allowance.count > 0 &&
                    allowance.url === request.url() &&
                    allowance.method === request.method() &&
                    ('frame' in allowance ? allowance.frame === request.headers()['turbo-frame'] : allowance.accept === request.headers().accept),
            );
        if (expected) {
            expected.count--;
        } else if (isLocal(request.url()) && aborted && REQUESTED_AGAIN === request.resourceType()) {
            cancelledImages.push({ request, failedAt: ++order });
        } else if (isLocal(request.url()) && !cancelledPrefetch) {
            errors.push({ message: `requestfailed: ${request.method()} ${request.url()} ${request.failure()?.errorText}` });
        }
    });

    const isAllowed = ({ httpStatus, url }: CollectedError) =>
        undefined !== httpStatus &&
        undefined !== url &&
        allowed.some((a) => a.status === httpStatus && ('document' === a.url ? documents.has(url) : a.url.test(url)));

    return {
        allowHttpError: (url: RegExp | 'document', status: number) => void allowed.push({ url, status }),
        allowCancelledRequest: (allowance: CancelledRequest) => {
            if (!isLocal(allowance.url)) {
                throw new Error(`allowCancelledRequest: ${allowance.url} is not a URL of the test host`);
            }
            cancellable.push({ ...allowance });
        },
        reset: () => {
            errors.length = 0;
            allowed.length = 0;
            cancellable.length = 0;
            documents.clear();
            pendingDocument = null;
            step = 0;
            prefetches.clear();
            prefetchRejections.length = 0;
            navigations.length = 0;
            commits.length = 0;
            cspViolations.length = 0;
            order = 0;
            received.length = 0;
            cancelledImages.length = 0;
        },
        check: () => {
            // each of Turbo's prefetch rejections, its own request cancelled, needs the full load that cancelled it: a
            // main-frame navigation request after the last commit before the rejection, and the document it commits
            const unmatchedRejections = prefetchRejections.filter(({ request, previousCommit }) => {
                const load = navigations.find((navigation) => navigation > previousCommit);
                return null === request || undefined === load || !commits.some((commit) => commit > load);
            });
            const unexpected = [
                ...errors.filter((error) => !isAllowed(error)).map(({ message }) => message),
                ...unmatchedRejections.map(() => `pageerror: ${PREFETCH_CANCELLED_BY_UNLOAD}`),
                ...cspViolations
                    .filter((violation) => !(webkitScreenshotSyncStyle && WEBKIT_SYNC_STYLE_CSP.test(violation)))
                    .map((violation) => `csp: ${violation}`),
                ...cancelledImages
                    .filter((cancelled) => !requestedAgain(cancelled))
                    .map(({ request }) => `requestfailed: ${request.method()} ${request.url()} ${request.failure()?.errorText}`),
            ];
            expect(unexpected, 'console errors, page errors, CSP violations or failed requests').toEqual([]);
        },
    };
}

/**
 * The checks of guardPage() on every test; a test expecting an HTTP error allows it with `allowHttpError`, a test
 * interrupting a frame visit on purpose allows its cancelled request with `allowCancelledRequest`.
 */
export const guardedTest = base.extend<{
    pageGuard: Guard;
    allowHttpError: (url: RegExp, status: number) => void;
    allowCancelledRequest: (allowance: CancelledRequest) => void;
    /** Status expected specifically from a main-frame document, such as the rendered 404 page. */
    documentStatus: number | undefined;
    browserDiagnostics: void;
}>({
    documentStatus: [undefined, { option: true }],
    browserDiagnostics: [recordBrowserDiagnostics, { auto: true }],
    pageGuard: [
        async ({ page, baseURL, documentStatus }, use, testInfo) => {
            const guard = await guardPage(page, baseURL);
            if (documentStatus !== undefined) guard.allowHttpError('document', documentStatus);
            const stopCoverage = await startJsCoverage(page, testInfo); // JS_COVERAGE only (monthly job)
            await use(guard);
            let guardFailed = false;
            try {
                guard.check();
            } catch (error) {
                guardFailed = true;
                throw error;
            } finally {
                await stopCoverage(guardFailed ? 'failed' : undefined);
            }
        },
        { auto: true },
    ],
    allowHttpError: async ({ pageGuard }, use) => use(pageGuard.allowHttpError),
    allowCancelledRequest: async ({ pageGuard }, use) => use(pageGuard.allowCancelledRequest),
});

export const test = guardedTest.extend<{
    harshConditions: boolean;
    harsh: void;
    fileChoosers: void;
}>({
    /**
     * The page's file choosers are intercepted from its creation, before its first navigation. A test waits for one
     * with `page.waitForEvent('filechooser')` just before the key press or click that opens it, but the first listener
     * only asks Playwright's server to intercept, without waiting for it, and the server handles that request beside the
     * press: when the press reached the browser first, the chooser opened unintercepted and the wait timed out (CI run
     * 43973800407). With this listener the interception is in place long before any test's action, and a test's own
     * listener sends nothing.
     */
    fileChoosers: [
        async ({ page }, use) => {
            page.on('filechooser', () => {});
            await use();
        },
        { auto: true },
    ],
    /**
     * The release checks' harsh conditions (tier 3; the `release-harsh` project of
     * playwright.config.ts): the page's CPU 4 times slower and a slow network (HARSH_NETWORK), set before the test
     * starts, in Chromium (CDP). The project adds a phone's viewport and touch.
     */
    harshConditions: [false, { option: true }],
    harsh: [
        async ({ page, harshConditions, browserName }, use) => {
            if (harshConditions && 'chromium' === browserName) {
                const cdp = await page.context().newCDPSession(page);
                await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 });
                await cdp.send('Network.enable');
                await cdp.send('Network.emulateNetworkConditions', HARSH_NETWORK);
            }
            await use();
        },
        { auto: true },
    ],
});

export { expect };

export type WarmVisitOptions = {
    /** Preview theme for `<html class="dark">` (also inferred from `?theme=dark`). */
    theme?: 'light' | 'dark';
    /** Media emulation override applied only when changed on the reused page. */
    reducedMotion?: 'reduce' | 'no-preference';
    /** Wait for `document.fonts.ready` before returning. */
    waitForFonts?: boolean;
};

export type WarmVisitResult = {
    status: number | null;
    hasEditorPreview: boolean;
};

export type WarmTurboOptions = {
    timers?: 'real' | 'fake';
    fixedTime?: Date;
    /** Install `trackListeners()` before the first load so listener-leak checks work on warm pages. */
    trackListeners?: boolean;
    /** Move the virtual pointer to `(0, 0)` before navigating so previous clicks never trigger hover/prefetch. */
    resetPointer?: boolean;
};

type WarmSlot = {
    context: BrowserContext;
    page: Page;
    guard: Guard;
    key: string;
    viewport: { width: number; height: number } | null;
    colorScheme: 'light' | 'dark' | 'no-preference' | null;
    reducedMotion: 'reduce' | 'no-preference' | null;
    loaded: boolean;
};

type WarmPageHandle = {
    context: BrowserContext;
    page: Page;
    guard: Guard;
    slot: WarmSlot | null;
};

type WarmTestFixtures = {
    _warmPage: WarmPageHandle;
    context: BrowserContext;
    page: Page;
    pageGuard: Guard;
    allowHttpError: (url: RegExp, status: number) => void;
    allowCancelledRequest: (allowance: CancelledRequest) => void;
    documentStatus: number | undefined;
    browserDiagnostics: void;
    harshConditions: boolean;
    harsh: void;
    fileChoosers: void;
    warmVisit: (url: string, options?: WarmVisitOptions) => Promise<WarmVisitResult>;
};

type WarmWorkerFixtures = {
    _warmSlot: { slot: WarmSlot | null };
};

/**
 * A Playwright `test` fixture that keeps one warm `BrowserContext` + `Page` per worker and navigates between
 * independent tests with `Turbo.visit(url, { action: 'replace' })` instead of tearing down and re-downloading all
 * CSS/JS/importmap assets on every test.
 *
 * Isolation guarantees:
 * - Before every warm navigation: clears `localStorage`, `sessionStorage`, Turbo's snapshot cache, `data-turbo-permanent`
 *   attributes, open `<dialog>`s, scroll position, `<html>` theme/style attributes, and test helper globals, plus resets
 *   the page guard (and fake clock / pointer when configured).
 * - Automatically falls back to a fresh per-test context on retries (`testInfo.retry > 0`), `JS_COVERAGE`,
 *   `PROFILER_COLLECT=1`, `PW_WARM_TURBO=0`, `documentStatus !== undefined`, or `harshConditions === true`.
 * - Because `pageGuard` depends on `_warmPage`, Playwright checks `guard.check()` before `_warmPage` tears down: any
 *   test or guard failure closes and discards the warm context cleanly so traces/`error-context.md` are captured and the
 *   next test starts on a fresh context.
 */
export function createWarmTurboTest({ timers = 'real', fixedTime = new Date('2026-03-15T10:00:00Z'), trackListeners: enableListenerTracker = false, resetPointer = false }: WarmTurboOptions = {}) {
    return base.extend<WarmTestFixtures, WarmWorkerFixtures>({
        documentStatus: [undefined, { option: true }],
        harshConditions: [false, { option: true }],
        browserDiagnostics: [recordBrowserDiagnostics, { auto: true }],
        _warmSlot: [
            async ({}, use) => {
                const holder: { slot: WarmSlot | null } = { slot: null };
                await use(holder);
                if (holder.slot) {
                    const old = holder.slot;
                    holder.slot = null;
                    await old.context.close().catch(() => {});
                }
            },
            { scope: 'worker' },
        ],
        _warmPage: async (
            {
                _warmSlot,
                browser,
                baseURL,
                viewport,
                deviceScaleFactor,
                colorScheme,
                reducedMotion,
                ignoreHTTPSErrors,
                hasTouch,
                isMobile,
                userAgent,
                locale,
                timezoneId,
                documentStatus,
                harshConditions,
            },
            use,
            testInfo,
        ) => {
            const contextOptions: Parameters<typeof browser.newContext>[0] = {};
            if (undefined !== baseURL) contextOptions.baseURL = baseURL;
            if (undefined !== viewport) contextOptions.viewport = viewport;
            if (undefined !== deviceScaleFactor) contextOptions.deviceScaleFactor = deviceScaleFactor;
            if (undefined !== colorScheme) contextOptions.colorScheme = colorScheme;
            if (undefined !== reducedMotion) contextOptions.reducedMotion = reducedMotion;
            if (undefined !== ignoreHTTPSErrors) contextOptions.ignoreHTTPSErrors = ignoreHTTPSErrors;
            if (undefined !== hasTouch) contextOptions.hasTouch = hasTouch;
            if (undefined !== isMobile) contextOptions.isMobile = isMobile;
            if (undefined !== userAgent) contextOptions.userAgent = userAgent;
            if (undefined !== locale) contextOptions.locale = locale;
            if (undefined !== timezoneId) contextOptions.timezoneId = timezoneId;

            const createPage = async () => {
                const context = await browser.newContext(contextOptions);
                const page = await context.newPage();
                page.on('filechooser', () => {});
                const setup: Promise<unknown>[] = [guardPage(page, baseURL)];
                if (enableListenerTracker) {
                    setup.push(trackListeners(page));
                }
                if ('fake' === timers) {
                    setup.push(page.clock.install({ time: fixedTime }));
                }
                const [guard] = (await Promise.all(setup)) as [Guard];
                return { context, page, guard };
            };

            const forceFresh =
                Boolean(process.env.JS_COVERAGE) ||
                '1' === process.env.PROFILER_COLLECT ||
                '0' === process.env.PW_WARM_TURBO ||
                testInfo.retry > 0 ||
                undefined !== documentStatus ||
                harshConditions;

            if (forceFresh) {
                const { context, page, guard } = await createPage();
                try {
                    await use({ context, page, guard, slot: null });
                } finally {
                    await context.close().catch(() => {});
                }
                return;
            }

            const key = JSON.stringify({
                baseURL,
                deviceScaleFactor,
                ignoreHTTPSErrors,
                hasTouch,
                isMobile,
                userAgent,
                locale,
                timezoneId,
            });
            const wantViewport = viewport ?? null;
            let slot = _warmSlot.slot;
            const sameViewport =
                slot &&
                ((null === wantViewport && null === slot.viewport) ||
                    (null !== wantViewport && null !== slot.viewport && wantViewport.width === slot.viewport.width && wantViewport.height === slot.viewport.height));

            if (!slot || slot.key !== key || slot.page.isClosed() || (null === wantViewport && null !== slot.viewport)) {
                if (slot) {
                    _warmSlot.slot = null;
                    await slot.context.close().catch(() => {});
                }
                const { context, page, guard } = await createPage();
                slot = {
                    context,
                    page,
                    guard,
                    key,
                    viewport: wantViewport ? { ...wantViewport } : null,
                    colorScheme: colorScheme ?? null,
                    reducedMotion: reducedMotion ?? null,
                    loaded: false,
                };
                _warmSlot.slot = slot;
            } else {
                if (!sameViewport && wantViewport) {
                    await slot.page.setViewportSize(wantViewport);
                    slot.viewport = { ...wantViewport };
                }
                slot.guard.reset();
            }

            try {
                await use({ context: slot.context, page: slot.page, guard: slot.guard, slot });
            } finally {
                if (testInfo.status !== testInfo.expectedStatus || testInfo.errors.length > 0 || slot.page.isClosed()) {
                    if (_warmSlot.slot === slot) {
                        _warmSlot.slot = null;
                    }
                    await slot.context.close().catch(() => {});
                }
            }
        },
        context: async ({ _warmPage }, use) => {
            await use(_warmPage.context);
        },
        page: async ({ _warmPage }, use) => {
            await use(_warmPage.page);
        },
        pageGuard: [
            async ({ _warmPage, documentStatus }, use, testInfo) => {
                if (undefined !== documentStatus) {
                    _warmPage.guard.allowHttpError('document', documentStatus);
                }
                const stopCoverage = await startJsCoverage(_warmPage.page, testInfo);
                await use(_warmPage.guard);
                let guardFailed = false;
                try {
                    _warmPage.guard.check();
                } catch (error) {
                    guardFailed = true;
                    throw error;
                } finally {
                    await stopCoverage(guardFailed ? 'failed' : undefined);
                }
            },
            { auto: true },
        ],
        allowHttpError: async ({ pageGuard }, use) => use(pageGuard.allowHttpError),
        allowCancelledRequest: async ({ pageGuard }, use) => use(pageGuard.allowCancelledRequest),
        fileChoosers: [
            async ({}, use) => {
                // Already attached when the page was created in _warmPage.
                await use();
            },
            { auto: true },
        ],
        harsh: [
            async ({ page, harshConditions, browserName }, use) => {
                if (harshConditions && 'chromium' === browserName) {
                    const cdp = await page.context().newCDPSession(page);
                    await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 });
                    await cdp.send('Network.enable');
                    await cdp.send('Network.emulateNetworkConditions', HARSH_NETWORK);
                }
                await use();
            },
            { auto: true },
        ],
        warmVisit: async ({ _warmPage, baseURL, colorScheme, reducedMotion }, use) => {
            await use(async (url, visitOptions = {}) => {
                const { page, slot } = _warmPage;
                const resolved = new URL(url, baseURL);
                const theme = visitOptions.theme ?? ('dark' === resolved.searchParams.get('theme') ? 'dark' : undefined);
                const wantColorScheme = visitOptions.theme ?? colorScheme ?? null;
                const wantReducedMotion = visitOptions.reducedMotion ?? reducedMotion ?? null;

                if (!slot) {
                    if (undefined !== visitOptions.theme || undefined !== visitOptions.reducedMotion) {
                        await page.emulateMedia({
                            colorScheme: visitOptions.theme,
                            reducedMotion: visitOptions.reducedMotion,
                        });
                    }
                } else if (wantColorScheme !== slot.colorScheme || wantReducedMotion !== slot.reducedMotion) {
                    await page.emulateMedia({
                        colorScheme: wantColorScheme ?? undefined,
                        reducedMotion: wantReducedMotion ?? undefined,
                    });
                    slot.colorScheme = wantColorScheme;
                    slot.reducedMotion = wantReducedMotion;
                }

                const canWarmNavigate = Boolean(slot?.loaded && !page.isClosed() && baseURL && page.url().startsWith(`${baseURL}/`));
                if (canWarmNavigate) {
                    if ('fake' === timers) {
                        await page.clock.setSystemTime(fixedTime);
                    }
                    if (resetPointer) {
                        await page.mouse.move(0, 0);
                    }
                    try {
                        const targetHref = resolved.href;
                        const dark = 'dark' === theme;
                        const outcome = await page.evaluate(
                            async ({ targetHref, dark, waitForFonts }) => {
                                const turbo = (window as any).Turbo;
                                if (!turbo || 'function' !== typeof turbo.visit) {
                                    return { fallback: true as const };
                                }
                                try {
                                    localStorage.clear();
                                } catch {}
                                try {
                                    sessionStorage.clear();
                                } catch {}
                                for (const el of document.querySelectorAll('[data-turbo-permanent]')) {
                                    el.removeAttribute('data-turbo-permanent');
                                }
                                for (const dialog of document.querySelectorAll<HTMLDialogElement>('dialog[open]')) {
                                    try {
                                        dialog.close();
                                    } catch {}
                                }
                                try {
                                    (document.activeElement as HTMLElement | null)?.blur?.();
                                } catch {}
                                const w = window as any;
                                delete w.__vmStart;
                                delete w.__sameDocument;
                                delete w.__firstFrames;
                                delete w.__firstFramesNoRender;
                                delete w.__eventCounts;
                                delete w.__dropzoneEvents;
                                delete w.__uxorCopied;
                                if (location.hash) {
                                    history.replaceState(history.state, '', location.pathname + location.search);
                                }
                                turbo.cache?.clear?.();
                                const html = document.documentElement;
                                delete html.dataset.themeChoice;
                                html.removeAttribute('style');
                                html.removeAttribute('aria-busy');
                                html.removeAttribute('data-turbo-preview');

                                let status: number | null = null;
                                await new Promise<void>((resolve, reject) => {
                                    let settled = false;
                                    const finish = (error?: Error) => {
                                        if (settled) return;
                                        settled = true;
                                        document.removeEventListener('turbo:before-fetch-response', onResponse);
                                        document.removeEventListener('turbo:before-render', onBeforeRender);
                                        document.removeEventListener('turbo:load', onLoad);
                                        document.removeEventListener('turbo:fetch-request-error', onError);
                                        if (error) reject(error);
                                        else resolve();
                                    };
                                    const onResponse = (event: any) => {
                                        status = event.detail?.fetchResponse?.statusCode ?? null;
                                    };
                                    const onBeforeRender = () => {
                                        html.className = dark ? 'dark' : '';
                                        delete html.dataset.themeChoice;
                                    };
                                    const onLoad = () => finish();
                                    const onError = () => finish(new Error('turbo:fetch-request-error'));
                                    document.addEventListener('turbo:before-fetch-response', onResponse);
                                    document.addEventListener('turbo:before-render', onBeforeRender);
                                    document.addEventListener('turbo:load', onLoad);
                                    document.addEventListener('turbo:fetch-request-error', onError);
                                    turbo.visit(targetHref, { action: 'replace' });
                                });
                                turbo.cache?.clear?.();
                                window.scrollTo(0, 0);
                                if (waitForFonts) {
                                    await document.fonts.ready;
                                }
                                return {
                                    fallback: false as const,
                                    status,
                                    hasEditorPreview: null !== document.querySelector('[data-uxor-editor-target="preview"]'),
                                };
                            },
                            { targetHref, dark, waitForFonts: Boolean(visitOptions.waitForFonts) },
                        );

                        if (!outcome.fallback) {
                            return { status: outcome.status, hasEditorPreview: outcome.hasEditorPreview };
                        }
                    } catch {
                        // Turbo fell back to a full load or could not navigate in place: recover cleanly with page.goto.
                    }
                }

                const response = await page.goto(url);
                if (slot) {
                    slot.loaded = true;
                }
                const hasEditorPreview = await page.evaluate(async (waitForFonts) => {
                    if (waitForFonts) {
                        await document.fonts.ready;
                    }
                    return null !== document.querySelector('[data-uxor-editor-target="preview"]');
                }, Boolean(visitOptions.waitForFonts));
                return { status: response?.status() ?? null, hasEditorPreview };
            });
        },
    });
}

/** Reads a preview's decoded CSS background, independent of the URL scheme the controller uses. */
export function decodedBackgroundImage(image: Locator): Promise<{ url: string; width: number } | null> {
    return image.evaluate(async (element) => {
        const match = /^url\("(.*)"\)$/.exec(getComputedStyle(element).backgroundImage);
        if (!match) {
            return null;
        }

        const [, url] = match;
        const probe = new Image();
        probe.src = url;

        return probe.decode().then(() => ({ url, width: probe.naturalWidth }), () => null);
    });
}

/**
 * Pauses Playwright's clock, installed before the page loaded (`page.clock.install()`): from then on only `runFor()`
 * moves time, so no timer of the page fires between two steps of the test, however slow the run. Installed and not
 * paused, the clock keeps real time. `pauseAt()` takes a time ahead of the page's: the clock moves 1 s on first,
 * firing the timers due by then, so call it once the page is ready and before the steps that start the timers.
 */
export async function pauseClock(page: Page): Promise<void> {
    await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1000));
}

/**
 * Waits until the current Turbo visit has rendered the server's response. A visit to a page Turbo has cached first
 * shows that snapshot as a preview (`data-turbo-preview` on <html>), so the new page's content is visible while its
 * request is still running, and going Back or away then cancels the request. Turbo marks <html> `aria-busy` from
 * the start of a visit to its end.
 */
export async function turboVisitDone(page: Page): Promise<void> {
    const html = page.locator('html');
    await expect(html).not.toHaveAttribute('aria-busy');
    await expect(html).not.toHaveAttribute('data-turbo-preview');
}

/**
 * The connected Stimulus controllers of `identifier`, and the elements carrying it: after repeated Turbo visits, each
 * element must have exactly one. Reads the test host's application (`window.Stimulus`, set in
 * test-host/assets/stimulus_bootstrap.js).
 */
export async function stimulusControllers(page: Page, identifier: string): Promise<{ controllers: number; elements: number; distinctElements: number }> {
    return page.evaluate((id) => {
        const controllers = ((window as any).Stimulus.controllers as { identifier: string; element: Element }[]).filter((controller) => controller.identifier === id);
        return {
            controllers: controllers.length,
            elements: document.querySelectorAll(`[data-controller~="${id}"]`).length,
            distinctElements: new Set(controllers.map((controller) => controller.element)).size,
        };
    }, identifier);
}

/** The checks of a document markDocument() marked. */
export type SameDocument = { expectKept: () => Promise<void>; expectReplaced: () => Promise<void> };

/**
 * Marks the document on screen, to check that what follows kept it (Turbo rendered the next page in place) or replaced
 * it (a full load). `expectKept()` fails at once when the marker is gone: a link or form fell back to a full load (a
 * Turbo Drive regression, a `data-turbo="false"` too many, a 500 answered with a full load). `expectReplaced()` waits
 * for the full load the step started, a new document without the marker.
 */
export async function markDocument(page: Page): Promise<SameDocument> {
    await page.evaluate(() => ((window as any).__sameDocument = true));

    return {
        expectKept: async () => {
            expect(await page.evaluate(() => (window as any).__sameDocument), 'the document marked is still on screen: no full load').toBe(true);
        },
        expectReplaced: async () => {
            await expect.poll(() => page.evaluate(() => (window as any).__sameDocument), { message: 'a full load replaced the document marked' }).toBeUndefined();
        },
    };
}

/**
 * Records, in each document the page loads from now on, whether `<html>` has the `dark` class when `<body>` starts
 * parsing, i.e. before the first paint: a flash of the wrong theme reads as the other value. Call it before the
 * `goto`; the reader returns the value of the document on screen.
 */
export async function recordDarkAtFirstBody(page: Page): Promise<() => Promise<boolean | undefined>> {
    await page.addInitScript(() => {
        new MutationObserver((_, observer) => {
            if (document.body) {
                (window as any).__darkAtFirstBody = document.documentElement.classList.contains('dark');
                observer.disconnect();
            }
        }).observe(document, { childList: true, subtree: true });
    });

    return () => page.evaluate(() => (window as any).__darkAtFirstBody as boolean | undefined);
}

/**
 * Counts the events of each of `types` that reach `document` from now on (bubbling), only those whose target matches
 * the CSS selector `target` when given; the reader returns them by type, each type present (`{ change: 1 }`). Each
 * call counts on its own: a second one in the same document starts from zero and leaves the first one's numbers alone.
 * The current document only: Turbo visits keep it, a full load ends it (the reader then fails).
 */
export async function countEvents(page: Page, types: readonly string[], target?: string): Promise<() => Promise<Record<string, number>>> {
    const id = await page.evaluate(
        ({ types, target }) => {
            const counts: Record<string, number> = Object.fromEntries(types.map((type) => [type, 0]));
            for (const type of types) {
                document.addEventListener(type, (event) => {
                    if (!target || (event.target instanceof Element && event.target.matches(target))) {
                        counts[type]++;
                    }
                });
            }
            return ((window as any).__eventCounts ??= [] as Record<string, number>[]).push(counts) - 1;
        },
        { types, target },
    );

    return () => page.evaluate((id) => ({ ...(window as any).__eventCounts[id] }) as Record<string, number>, id);
}

/**
 * Records, from now on, each UX Dropzone event of `types` reaching `document`, in order, with the file names it carries
 * (`change`: the input's files; `remove`: the removed file; `pre-add`: the files offered to its listeners; `reject`: its
 * reason, then its files); the reader returns them, as `change a.txt,b.txt` or `reject max_files c.txt`.
 */
export async function recordDropzoneEvents(
    page: Page,
    types: readonly string[] = ['dropzone:change', 'dropzone:remove', 'dropzone:clear'],
): Promise<() => Promise<string[]>> {
    const id = await page.evaluate((types) => {
        const log: string[] = [];
        const names = (files: unknown): string =>
            files instanceof File ? files.name : files instanceof FileList || Array.isArray(files) ? [...files].map((file: File) => file.name).join(',') : '';
        for (const type of types) {
            document.addEventListener(type, (event) => {
                const detail = (event as CustomEvent).detail;
                const carried = 'dropzone:reject' === type ? `${detail.reason} ${names(detail.files)}` : 'dropzone:pre-add' === type ? names(detail.files) : names(detail);
                log.push(`${type.slice('dropzone:'.length)} ${carried}`.trim());
            });
        }

        return ((window as any).__dropzoneEvents ??= [] as string[][]).push(log) - 1;
    }, types);

    return () => page.evaluate((id) => [...(window as any).__dropzoneEvents[id]] as string[], id);
}

/** The UX Dropzone events of an add, in the order 3.8 dispatches them: files left out, the files offered, the change. */
export const dropzoneAddEvents = ['dropzone:reject', 'dropzone:pre-add', 'dropzone:change'] as const;

/** The Dropzone (its `dropzone-assist` wrapper) around the file input `#id`. */
export const zoneOf = (page: Page, id: string) => page.locator(`[data-controller~="uxor-dropzone-assist"]:has(#${id})`);

/** The names of the files the input holds. */
export const fileNames = (target: Locator) => target.evaluate((element: HTMLInputElement) => [...(element.files ?? [])].map((file) => file.name));

/** Drops files on the input as the browser does: the drop event, then the files set on the input and its change event. */
export const dropFiles = (target: Locator, files: { name: string; type: string }[]) =>
    target.evaluate((element: HTMLInputElement, files) => {
        const dataTransfer = new DataTransfer();
        for (const { name, type } of files) {
            dataTransfer.items.add(new File([name], name, { type }));
        }
        element.dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer }));
        element.files = dataTransfer.files;
        element.dispatchEvent(new Event('change', { bubbles: true }));
    }, files);

/** Whether the `<dialog>` is open, and shown modal (`:modal`: the page behind it inert, the dialog in the top layer). */
export function dialogState(dialog: Locator): Promise<{ open: boolean; modal: boolean }> {
    return dialog.evaluate((element: HTMLDialogElement) => ({ open: element.open, modal: element.matches(':modal') }));
}

/**
 * Waits until every element of the page naming a controller in `data-controller` has that controller connected
 * (lazy ones loaded): the widgets are mounted, so a scan or a check reads what they render, not the server's markup
 * before them. Fails naming the elements and identifiers still waiting. Reads the test host's application
 * (`window.Stimulus`); a controller's own asynchronous work after `connect()` (an editor's mount) is the spec's to await.
 * `csrf-protection` is left out: Symfony's csrf_protection_controller.js is a module of document listeners whose
 * default export is a string, so no controller ever connects for it.
 */
export async function controllersConnected(page: Page): Promise<void> {
    await expect
        .poll(
            () =>
                page.evaluate(() => {
                    const app = (window as any).Stimulus;
                    if (!app) {
                        return ['no Stimulus application on window.Stimulus'];
                    }
                    const connected = new Map<Element, Set<string>>();
                    for (const { element, identifier } of app.controllers as { element: Element; identifier: string }[]) {
                        (connected.get(element) ?? connected.set(element, new Set()).get(element)!).add(identifier);
                    }
                    const waiting: string[] = [];
                    for (const element of document.querySelectorAll('[data-controller]')) {
                        for (const identifier of element.getAttribute('data-controller')!.split(/\s+/).filter((id) => id && 'csrf-protection' !== id)) {
                            if (!connected.get(element)?.has(identifier)) {
                                waiting.push(`${element.localName}${element.id ? `#${element.id}` : ''}: ${identifier}`);
                            }
                        }
                    }
                    return waiting;
                }),
            { message: 'controllers named in data-controller and not connected', intervals: [15, 30, 50, 100, 250] },
        )
        .toEqual([]);
}

/*
 * The one listener tracker, an init script installed once per document whoever asks first: it wraps
 * `addEventListener` and `removeEventListener` and keeps, per target and per `<type>[ capture]`, the listeners the
 * page's scripts add (Playwright's own, added by scripts without a URL, the specs' init scripts and evaluations, are
 * left out). Two views, each with the rules its reader always had, so no count changes:
 *
 * - `__listenerCounts()` (trackCounts, counts.ts): `document`, `window` and the elements still in the document (an
 *   element by its tag name). `{ once: true }` listeners are left out (one still waiting at the end of a step, a
 *   dialog's `transitionend`, is there or not depending on timing, and a count that gates must not be), and a listener
 *   added with an `AbortSignal` leaves when the signal aborts.
 * - `__globalListeners()` (trackGlobalListeners): `document` and `window` only, every explicit add minus every explicit
 *   remove: `{ once: true }` listeners and `AbortSignal` removals are not followed.
 */
function installListenerTracker() {
    const w = window as any;
    if (w.__listenerCounts) {
        return;
    }
    const add = EventTarget.prototype.addEventListener;
    const remove = EventTarget.prototype.removeEventListener;
    type Registry = Map<EventTarget, Map<string, Set<unknown>>>;
    const live: Registry = new Map();
    const all: Registry = new Map();
    const keyOf = (type: string, options?: boolean | AddEventListenerOptions) =>
        `${type}${('boolean' === typeof options ? options : Boolean(options?.capture)) ? ' capture' : ''}`;
    const fromPage = () => /\bhttps?:\/\//.test(new Error().stack ?? '');
    const keep = (registry: Registry, target: EventTarget, key: string, listener: unknown) => {
        const keys = registry.get(target) ?? registry.set(target, new Map()).get(target)!;
        (keys.get(key) ?? keys.set(key, new Set()).get(key)!).add(listener);
    };
    const forget = (registry: Registry, target: EventTarget, key: string, listener: unknown) => registry.get(target)?.get(key)?.delete(listener);
    const isGlobal = (target: EventTarget) => target === document || target === window;

    EventTarget.prototype.addEventListener = function (type: string, listener: any, options?: any) {
        if (listener && fromPage()) {
            const key = keyOf(type, options);
            const object = options && 'object' === typeof options ? (options as AddEventListenerOptions) : undefined;
            if (isGlobal(this)) {
                keep(all, this, key, listener);
            }
            if (!object?.once) {
                keep(live, this, key, listener);
                object?.signal?.addEventListener('abort', () => forget(live, this, key, listener), { once: true });
            }
        }
        return add.call(this, type, listener, options);
    };
    EventTarget.prototype.removeEventListener = function (type: string, listener: any, options?: any) {
        const key = keyOf(type, options);
        forget(live, this, key, listener);
        if (isGlobal(this) && fromPage()) {
            forget(all, this, key, listener);
        }
        return remove.call(this, type, listener, options);
    };
    const count = (registry: Registry) => {
        const counts: Record<string, number> = {};
        for (const [target, keys] of registry) {
            const name = target === document ? 'document' : target === window ? 'window' : target instanceof Element && target.isConnected ? target.localName : null;
            if (null === name) {
                continue;
            }
            for (const [key, listeners] of keys) {
                if (listeners.size) {
                    counts[`${name} ${key}`] = (counts[`${name} ${key}`] ?? 0) + listeners.size;
                }
            }
        }
        return counts;
    };
    w.__listenerCounts = () => count(live);
    w.__globalListeners = () => count(all);
}

/**
 * Installs the listener tracker (above) in every document of the page from now on: call it before the first `goto`.
 * trackGlobalListeners() and trackCounts() (counts.ts) read it; both may install it in one page.
 */
export async function trackListeners(page: Page): Promise<void> {
    await page.addInitScript(installListenerTracker);
}

/**
 * Counts the listeners the page's scripts put on `document` and `window`, by `<target> <type>` (`document click`,
 * `window resize capture`): those added minus those removed, from the start of each page (the tracker's global view).
 * Call it before the first `goto`, take a baseline once the page has done each kind of step once (Turbo adds some of
 * its listeners on the first click or submit), and compare after more Turbo visits, Streams or re-renders: a controller
 * that leaves a listener behind shows as a count above the baseline. `only` declares the scope: the keys the reader
 * returns, those of the component under test (lab.popover), so the comparison holds no other script's listeners and
 * needs no warm-up step for them. It counts explicit adds and removes only: not `{ once: true }` or `AbortSignal`
 * removals, element or media-query listeners, observers or timers.
 */
export async function trackGlobalListeners(page: Page, only?: readonly string[]): Promise<() => Promise<Record<string, number>>> {
    await trackListeners(page);

    return async () => {
        const counts = await page.evaluate(() => (window as any).__globalListeners() as Record<string, number>);

        return only ? Object.fromEntries(Object.entries(counts).filter(([name]) => only.includes(name))) : counts;
    };
}

/**
 * What changed between two readings of trackGlobalListeners(): each `<target> <type>` whose count differs, with the
 * difference (`{ 'document click capture': 1 }`: one more). `{}` when nothing changed.
 */
export function listenerChanges(before: Record<string, number>, after: Record<string, number>): Record<string, number> {
    return Object.fromEntries(
        [...new Set([...Object.keys(before), ...Object.keys(after)])]
            .map((name) => [name, (after[name] ?? 0) - (before[name] ?? 0)] as const)
            .filter(([, change]) => 0 !== change),
    );
}

/**
 * What an axe scan fails on: `impact` `serious` counts serious and critical violations (the suite's gate for whole
 * pages), `all` every violation (a component's own markup, scoped with `include`); `include` and `exclude` are CSS
 * selectors of the part scanned.
 */
export type A11yPolicy = { impact: 'serious' | 'all'; include?: string; exclude?: string };

/**
 * Scans the page as it is now with axe and fails on the violations the policy counts, each as
 * `<rule> (<impact>): <targets>`. The spec drives the state first (opened, focused, invalid, themed) and keeps its own
 * expectations of it; this owns only the scan, the policy and the report. Not a conformance claim: axe finds what
 * automated rules can find.
 */
export async function expectA11y(page: Page, policy: A11yPolicy, label?: string): Promise<void> {
    const context = {
        include: policy.include ? [policy.include] : [],
        exclude: policy.exclude ? [policy.exclude] : [],
    };
    type AxeViolation = { id: string; impact?: string | null; nodes: { target: string[] }[] };
    type ScanOutcome = { ready: false } | { ready: true; error: string | null; violations: AxeViolation[] };

    const runInPage = async (skipAnimationWait: boolean): Promise<ScanOutcome> =>
        page.evaluate(
            async ({ context, skipAnimationWait }) => {
                if (!skipAnimationWait) {
                    // the state the spec drove, settled: a color transition it started (a tab's fill on selection) is finished, or axe
                    // can read its colors half-way. Endless (a spinner) and paused animations (a hovered toast's timer) are not awaited
                    await Promise.all(
                        document
                            .getAnimations()
                            .filter((animation) => 'running' === animation.playState && Number.isFinite(animation.effect?.getComputedTiming().endTime ?? Infinity))
                            .map((animation) => animation.finished.catch(() => undefined)),
                    );
                }
                const axeCore = (window as any).axe;
                if ('function' !== typeof axeCore?.run) {
                    return { ready: false as const };
                }
                try {
                    const results = await axeCore.run(context, {});
                    return {
                        ready: true as const,
                        error: null,
                        violations: results.violations.map((violation: any) => ({
                            id: violation.id,
                            impact: violation.impact,
                            nodes: violation.nodes.map((node: any) => ({ target: node.target })),
                        })),
                    };
                } catch (error) {
                    return { ready: true as const, error: error instanceof Error ? error.message : String(error), violations: [] };
                }
            },
            { context, skipAnimationWait },
        );

    // axe.run in the page itself (same legacy mode as @axe-core/playwright's setLegacyMode()), injecting axe-core at
    // most once per frame instead of twice per call and reusing the already-loaded instance across Turbo visits.
    // Safe because every frame of the test host has its origin (docs/TESTING.md, *Accessibility*).
    const frames = page.frames();
    let outcome: ScanOutcome | null = null;
    if (1 === frames.length) {
        outcome = await runInPage(false);
        if (!outcome.ready) {
            await page.mainFrame().evaluate(getAxeScript());
            outcome = await runInPage(true);
        }
    } else {
        const script = getAxeScript();
        for (const frame of frames) {
            const isMain = frame === page.mainFrame();
            const injectFrame = async () => {
                const loaded = await frame.evaluate(() => 'function' === typeof (window as any).axe?.run);
                if (!loaded) {
                    await frame.evaluate(script);
                }
            };
            if (isMain) {
                await injectFrame();
            } else {
                const race = new Promise<void>((_, reject) => setTimeout(() => reject(new Error('Script Timeout')), 1000));
                try {
                    await Promise.race([injectFrame(), race]);
                } catch {
                    // match @axe-core/playwright's legacy inject(): ignore child frames that cannot run scripts
                }
            }
        }
        outcome = await runInPage(false);
    }

    if (!outcome.ready) {
        throw new Error('expectA11y: axe-core did not initialize in page');
    }
    if (outcome.error) {
        throw new Error(outcome.error);
    }
    const counted = outcome.violations
        .filter((violation) => 'all' === policy.impact || 'serious' === violation.impact || 'critical' === violation.impact)
        .map((violation) => `${violation.id} (${violation.impact}): ${violation.nodes.map((node) => node.target.join(' ')).join(', ')}`);
    const scope = [policy.include && `in ${policy.include}`, policy.exclude && `without ${policy.exclude}`].filter(Boolean).join(' ');
    expect(counted, [label, `${'all' === policy.impact ? 'any' : 'serious/critical'} axe violations`, scope].filter(Boolean).join(': ')).toEqual([]);
}

/**
 * Installs an in-memory `navigator.clipboard` mock for both current and subsequent documents on `page`, returning a
 * reader for the last written string. Works whether called before `page.goto()` or after `gotoExample()`.
 */
export async function installMockClipboard(page: Page): Promise<() => Promise<string>> {
    const patch = () => {
        let copied = '';
        Object.defineProperty(navigator, 'clipboard', {
            configurable: true,
            value: {
                writeText: async (text: string) => {
                    copied = text;
                    (window as unknown as { __uxorCopied?: string }).__uxorCopied = text;
                },
                readText: async () => copied,
            },
        });
    };
    await page.addInitScript(patch);
    if ('about:blank' !== page.url()) {
        await page.evaluate(patch);
    }
    return () => page.evaluate(() => (window as unknown as { __uxorCopied?: string }).__uxorCopied ?? '');
}
