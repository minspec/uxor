# Testing patterns

This contributor cookbook covers UXor's testing patterns across the test host and static website. For GitHub Actions
workflows, change-based lanes, shards, caches, audits, and local CI reproduction (`./tools/check`), see
[CI and workflows](CI.md). For a Symfony application using the kit, start with
[Testing an application using UXor](APPLICATION-TESTING.md): individual patterns below can be adapted to an
application's own runtime and tests, while UXor's fixture paths, governance, CI jobs, and release procedures stay
specific to this repository.

_The tests of this repository, written up so they can be reused in any Symfony app built with Turbo,
Stimulus and Live Components. Each pattern says what it catches, shows the core of it, and links the spec that uses
it here. The snippets use Playwright Test; the PHP ones need only the app's autoloader._

The Symfony test host in `test-host/` runs the Toolkit preview, form and lab fixtures, the layout fixture under
`/lab/layouts` among them. The website tests in `website/tests/` exercise the published guides,
recipe pages, navigation and portable Markdown.

To test the website, install its locked dependencies and run PHPUnit from `website/`:

```sh
(cd website && composer install && vendor/bin/phpunit)
tools/build-static.sh _site --website-only --base-path=/uxor
WEBSITE_OUTPUT="$PWD/_site" npx playwright test --config=website/playwright.config.ts
```

The last command uses the repository's Playwright installation and Chromium. It serves the
generated files and tests the website without starting the test host or compiling its assets.

## Every test: fail on what the user would not see

**Catches:** console errors, uncaught exceptions, Content Security Policy violations, failed or 4xx/5xx requests,
none of which fail an assertion on their own.

A Playwright fixture records them for every test and fails the test at its end; a test that expects an error allows
exactly that response. Requests leaving the app are blocked, so no test depends on the network: an image gets a local
placeholder, and other requests fail. The browser loads `blob:` and `data:` URLs directly, including Dropzone previews.
The guard's route names outside requests with a RegExp (`leavingTheTestHost()`):
Playwright's server, beside the browser, matches a RegExp or a glob itself and hands the test's process only what
matches, while a function has it hand over every request of the page, the app's own scripts, styles and fonts
included, and wait for the answer. The guard reads the app's requests from the page's events, which see every request
whatever the route takes. `smoke.spec.ts` ("the page guard › requests and violations") checks the route against the
app's address and others built to trip it, a request leaving the app (it never reaches a route behind the guard's), a
decoded blob image, a local 404 and a local failure, and a policy violation.

```ts
// tests/e2e/fixtures.ts (shortened)
export const test = base.extend({
    page: async ({ page, baseURL }, use) => {
        const errors: string[] = [];
        page.on('console', (message) => message.type() === 'error' && errors.push(message.text()));
        page.on('pageerror', (error) => errors.push(error.message));
        page.on('requestfailed', (request) => errors.push(`requestfailed: ${request.url()}`));
        page.on('response', (response) => response.status() >= 400 && errors.push(`${response.status()} ${response.url()}`));
        await page.addInitScript(() => document.addEventListener('securitypolicyviolation',
            (event) => console.error(`CSP ${event.effectiveDirective} blocked ${event.blockedURI || 'inline'}`), true));
        await use(page);
        expect(errors).toEqual([]);
    },
});
```

Here: [`tests/e2e/fixtures.ts`](../tests/e2e/fixtures.ts) (`guardPage`, `recordCspViolations`, `allowHttpError`; `allowCancelledRequest`
for a request a test cancels on purpose, *Back during a frame visit promoted to history*).

The guard drops two page errors of its own, each the rejection of Turbo's prefetch (a link under the pointer) that a
full load (a reload, a `goto`) cancels, in the one engine that throws it (*Browsers*): WebKit's
(`FETCH_CANCELLED_BY_UNLOAD`, from the full load's request until its document replaces the old one) and Firefox's
(`PREFETCH_CANCELLED_BY_UNLOAD`: *NetworkError when attempting to fetch resource.*, thrown from Turbo's prefetch code
as its own request ends cancelled, and a full load after it commits). Anywhere else
the same messages fail the test: `smoke.spec.ts` ("the page guard") calibrates both, with the real case and with the
message where one condition is missing.

It also excuses one request failure: a local image that the browser cancelled and then requested again, the same URL
from the same frame and the same document (no navigation request of that frame between the two), sent after the
cancellation and answered below 400. Firefox does that under Playwright's request interception, which the guard's route
for requests leaving the app turns on for every request: at a same-document navigation of a frame (Turbo's
`history.replaceState` as a page starts, in each of the website's preview frames), it cancels the frame's images still
loading (`NS_BINDING_ABORTED`) and requests them again, and they load (*Browsers*). The page is not at fault and a user
never sees it: without the interception nothing is cancelled. Only images are excused, the one type seen and calibrated:
a stylesheet or a script cancelled and requested again is reported (a script requested twice can run twice). Anything
else is reported too: a cancellation never followed by such a request, a request made again that is cancelled or fails
too, one from another frame or from the frame's next document, one already running when the first was cancelled, and any
other request type (documents, fetches, XHRs and the rest, with `allowCancelledRequest` for the cancellations a test
causes). The guard decides at its check, from the requests it recorded, so the order the browser reports the two in does
not matter; a request made again that is still running at the check leaves the cancellation reported (it fails safe). The
rule names no engine: it asks for a cancellation followed by a successful request for the same image from the same
document, which is harmless in any engine, and an engine test would have to follow which of Playwright's backends does
it. `smoke.spec.ts` ("the page guard", "a cancelled local subresource", "a cancelled local stylesheet or script")
calibrates it: on an image the page cancels itself, in Chromium and Firefox (WebKit reports no failure for an image load
the page cancels), and on a stylesheet and a script stopped by `window.stop()`, in every engine.

## Turbo

### The page stayed one document

**Catches:** a link or form that falls back to a full page load (a Turbo Drive regression, a `data-turbo="false"`
too many, a 500 that Turbo answers with a full load).

Mark the document (a marker on `window`), navigate, check the marker is still there; or, where a full load is
expected (a tracked asset that changed, a reload), that a new document replaced it.

```ts
const sameDocument = await markDocument(page);
await page.getByRole('link', { name: 'Lab' }).click();
await expect(page).toHaveURL(/\/lab$/);
await sameDocument.expectKept();      // or, after a full load: await sameDocument.expectReplaced();
```

Here: [`tests/e2e/fixtures.ts`](../tests/e2e/fixtures.ts) (`markDocument`), [`smoke.spec.ts`](../tests/e2e/smoke.spec.ts),
[`lab.turbo-nav.spec.ts`](../tests/e2e/lab.turbo-nav.spec.ts), [`lab.layouts.spec.ts`](../tests/e2e/lab.layouts.spec.ts) (replaced).

### Wait for the operation to complete, not for content

**Catches:** a flaky test that acts while Turbo is still working: it sees a cached preview, or a URL that changed
before its frame rendered, and its next step (going Back, most often) cancels or overtakes the operation. A test that
then asserts the state it expects fails one run in a few, on a state the user can reach only by clicking very fast.

Content, the URL and `<html aria-busy>` do not say an operation is over. On a visit to a cached page Turbo first shows
the snapshot, so the expected content is on screen while the request still runs. A frame visit promoted to history
(`data-turbo-action="advance"`) changes the URL once the response has arrived, before the frame renders; then, once the
frame has loaded, starts a page visit of its own, which marks `<html aria-busy>` only from that point: a check for its
absence passes in between. A select or field the test changed itself shows the new value before any response.

The completion contract, each a **new** event, observed by listeners armed before the action:

| Operation | Completes with |
|---|---|
| Drive visit, Back or Forward (a restoration visit), reload | a new `turbo:load` for the expected URL |
| Frame visit promoted to history (a link or form in an advancing frame, `Turbo.visit(url, { frame, action: 'advance' })`) | a new `turbo:frame-load` of that frame, then a new `turbo:load` for the expected URL |

Then check the domain state: content, every control, focus. A frame visit that is not promoted, a Turbo Stream and a
Live re-render dispatch no `turbo:load`: they need contracts of their own (`turbo:frame-load` of the frame, the
streamed content, Live's own events). No event tells that the page visit has put its copy in the cache (Turbo 8
starts that without awaiting it, deferred to the next task): the contract removes the known gap, between the URL change
and the page visit, and repeated runs of the history walk going Back right away are the evidence for the rest.

`observeTurbo` records Turbo's events in the page, numbered (an init script and the current document, so a full load
records from its start), arms at the current number, and polls with `expect.poll` until the expected sequence appears
after it. On timeout it fails with what it expected and every Turbo event since it was armed:

```ts
await turboOperation(page, { frame: 'orders', url: '/lab/data-table-frame?sort=customer&dir=asc' }, () =>
    page.getByRole('link', { name: 'Customer' }).click(),
);
await turboOperation(page, { url: '/lab/data-table-frame' }, () => page.goBack());
// or arm, act, wait:
const loaded = await observeTurbo(page, { url: /step=1/ });
await page.goForward();
await loaded.done();
```

A wrong expectation (here `size=50`, the test chose 25) fails with the events that did happen:

```text
Turbo operation did not complete: expected a new turbo:frame-load of #orders, then a new turbo:load for …&size=50
- completed
+ waiting for a new turbo:frame-load of #orders, then a new turbo:load for …&size=50
+ at …&size=25, Turbo events since the observer was armed:
+   turbo:frame-render #orders …&size=25
+   turbo:frame-load #orders …&size=25
+   turbo:visit …&size=25
+   turbo:before-render …&size=25
+   turbo:render …&size=25
+   turbo:load …&size=25
```

`url` is a URL or path (query parameters in any order), a RegExp or a predicate. `turboVisitDone` (no `aria-busy`, no
`data-turbo-preview`) stays useful after the operation, as a check that nothing else started.

Here: [`tests/e2e/transitions.ts`](../tests/e2e/transitions.ts) (`observeTurbo`, `turboOperation`),
[`tests/e2e/fixtures.ts`](../tests/e2e/fixtures.ts) (`turboVisitDone`),
[`lab.data-table-frame.spec.ts`](../tests/e2e/lab.data-table-frame.spec.ts) (the history walk).

### One driver for the transitions

**Catches:** nothing on its own; it keeps every spec waiting the same way. A spec that clicks and checks the URL only,
or waits for the heading but not for the visit, passes on a cached preview and fails on the next run.

Every lab page names itself in a `data-testid="page"` heading and links the next page with `Go to page two`; a
`history-steps` frame (`test-host/templates/lab/_history_steps.html.twig`) adds a history entry per step, as a data
table's pages do. Each step of the driver arms the observer, acts, waits for the operation's completion (*Wait for the
operation to complete*, above), then for what the page shows and `turboVisitDone`:

```ts
import { back, forward, reload, shown, visit, visitAndBack } from './transitions';

await visitAndBack(page);                          // Go to page two, then Back to page one
await visit(page, 'Go to page one', 'Page one');   // a link by its exact name, a pattern or a locator
await forward(page, 'Page two');
await visit(page, 'Next step', { step: 1 });       // a frame visit promoted to history: the step shown, ?step=1
await back(page, { step: 0 });
await turboOperation(page, {}, () => page.keyboard.press('Enter'));   // any other way to start a visit, then:
await shown(page, 'Page two');
```

The scaffold's other two operations, and a link followed without a prefetch, have one driver each in the same module:

```ts
import { follow, reloadFrames, sendStream } from './transitions';

await reloadFrames(page);                          // `Reload the frame` three times, each until `frame-load` shows it
await reloadFrames(page, { before: open, after: expectClosed, link, activate });   // what a spec does around each
await sendStream(page, 'replace');                 // a `<recipe>-stream` page's button, until `stream-action` shows it
await sendStream(page, 'update', { from: 'code' });   // the form submitted from code: an open overlay stays open
await follow(page, 'Page 2');                      // focus and Enter: Turbo does not prefetch it (the caller waits)
```

Here: [`tests/e2e/transitions.ts`](../tests/e2e/transitions.ts), used by the `lab.*` specs.

The specs' other shared helpers, each the one place to change when the markup changes:
[`calendar.ts`](../tests/e2e/calendar.ts) (`day`, `dayCell`: a day of the calendar or a date picker's dialog),
[`files.ts`](../tests/e2e/files.ts) (`png`, `text`: files for an input), [`data-table.ts`](../tests/e2e/data-table.ts)
(`tableStatus`, `selectionStatus`, `tableParams`: the status lines and the URL's state), `installMockClipboard` in
[`fixtures.ts`](../tests/e2e/fixtures.ts) (re-exported from [`examples/fixtures.ts`](../tests/e2e/examples/fixtures.ts),
an in-memory `navigator.clipboard` mock for copy flows), and `previewUrl` in
[`inventory.ts`](../tests/e2e/inventory.ts) (a README example's preview page, also behind `gotoExample`).

### Back after the cache snapshot

**Catches:** components that come back broken after Back: an open menu or dialog in the snapshot, an editor
rebuilt over its own markup, a form field reset by a component library. The order of Turbo's snapshot and the
controllers' `disconnect()` depends on timing; a stylesheet on the next page, held until Turbo has copied the page it
leaves (`holdUntilCopied`, an event barrier rather than a delay), forces the production order on every run.

```ts
const held = await holdUntilCopied(page, '**/lab/slow.css');
// open the overlay, follow a link inside it to a page that links slow.css:
expect(held()).toBe(1);   // the order was forced: no stylesheet request, no order
// go Back:
await expect(dialog).not.toHaveAttribute('open');
```

Here: [`lab.turbo-restore.spec.ts`](../tests/e2e/lab.turbo-restore.spec.ts), and the Back tests of each `lab.*.spec.ts`.

### What the cached copy holds

**Catches:** an overlay that is open, or a button still `aria-expanded="true"`, in the copy Turbo shows on Back or
Forward, even when a controller fixes it once it connects: the copy is on screen first. A dialog's `close` event, for
one, comes after Turbo has taken the copy.

Record each body Turbo is about to render, `event.detail.newBody`, the cached copies included:

```ts
await page.addInitScript(() => {
    (window as any).__rendered = [];
    document.addEventListener('turbo:before-render', (event: any) => {
        const body = event.detail.newBody;
        (window as any).__rendered.push({
            open: body.querySelector('#drawer-nav')?.hasAttribute('open'),
            expanded: body.querySelector('[aria-controls="drawer-nav"]')?.getAttribute('aria-expanded'),
        });
    });
});
// open the drawer, go Back, open it on that page, go Forward:
expect(await page.evaluate(() => (window as any).__rendered)).toEqual(Array(3).fill({ open: false, expanded: 'false' }));
```

Leave the page with the overlay open, which a click on a link inside or outside it would prevent (it closes the
overlay): go Back or Forward, or start the visit from the page's code (`Turbo.visit(url)`). And make the next page
wait for a stylesheet (*Back after the cache snapshot*, above), or the controllers' `disconnect()` may reset the state
before Turbo copies the page, and the test passes without the `turbo:before-cache` reset:

```ts
const held = await holdUntilCopied(page, '**/lab/slow.css');
await page.goto('/lab/nav-menu/two');
// open the submenus, then:
await page.evaluate(() => (window as any).Turbo.visit('/lab/nav-menu'));   // page one links slow.css
await page.goBack();                                                        // renders the copy of page two
```

Leave it from Back or Forward too, without a stylesheet to wait for: Turbo then copies the page after the controllers
disconnected, and whatever `disconnect()` leaves (a dialog closed there, its button still expanded) is what the copy
holds, and what the new controller starts from.

Here: [`lab.mobile-nav.spec.ts`](../tests/e2e/lab.mobile-nav.spec.ts), [`lab.nav-menu.spec.ts`](../tests/e2e/lab.nav-menu.spec.ts),
[`lab.overlays.spec.ts`](../tests/e2e/lab.overlays.spec.ts) (dropdown, modal, drawer).

A preview shown from an object URL (UX Dropzone 3.8 previews a PNG or JPEG from a `blob:` URL, revoked when the
preview changes or its controller disconnects) can be broken without any error the fixture sees: a `blob:` load is not
a request of the app, and Chromium logs nothing for a revoked URL used as a background. Wrap `URL.revokeObjectURL` in
an init script to record the revoked URLs, then read what is shown: decode the preview's URL in the page
(`new Image()`, `decode()`, `naturalWidth`), list the visible elements whose inline background is a revoked URL now
and, for each body Turbo renders (`turbo:before-render`), at the first animation frame once that body is in place.
Here: [`lab.dropzone.spec.ts`](../tests/e2e/lab.dropzone.spec.ts) ("…a restored PNG shows a preview that loads…").

### Beside a frame visit promoted to history

**Catches:** a component next to a data table (or any `data-turbo-action="advance"` frame) that closes, loses the
focus or disappears when the frame changes, or comes back open on Back. Turbo copies the page when the frame visit
starts, then dispatches `turbo:before-cache` on the page still shown and caches the earlier copy: a reset on that
event hits the screen and misses the copy ([`NOTES.md`](NOTES.md)).

Start the frame visit with the component open: from a link inside it (`data-turbo-frame="history-steps"`), or from
the page's code, which no click or focus change precedes (a click on the frame's own link closes most overlays first,
and the copy is then taken closed). Check the screen after the step, then Back and Forward, and what the first frame
of each rendered copy shows:

```ts
const firstFrames = await recordFirstFrames(page, { steps: '#steps-content' }); // visible at the first frame of each render
await page.getByRole('button', { name: 'Steps' }).click();
await visit(page, 'Go to step 5', { step: 5 });     // a link inside the popover, targeting the frame
await expect(dialog).toBeVisible();                  // still open, the focus still inside
await back(page, { step: 0 });                       // the copy taken as the visit started: open
await expect(dialog).toBeHidden();
expect(await firstFrames(1)).toEqual([{ render: 1, url: '/lab/popover-turbo', visible: { steps: false } }]);
await stepFromCode(page, 1);                          // Turbo.visit(url, { frame: 'history-steps', action: 'advance' })
```

Here: [`lab.popover.spec.ts`](../tests/e2e/lab.popover.spec.ts), [`lab.date-picker.spec.ts`](../tests/e2e/lab.date-picker.spec.ts),
[`lab.turbo-restore.spec.ts`](../tests/e2e/lab.turbo-restore.spec.ts) (a dropdown, a toast),
[`lab.overlays.spec.ts`](../tests/e2e/lab.overlays.spec.ts) (dropdown, modal, drawer), the values of
[`lab.value-matrix.spec.ts`](../tests/e2e/lab.value-matrix.spec.ts) (`frame-advance`), a calendar, charts and zones
([`lab.calendar.spec.ts`](../tests/e2e/lab.calendar.spec.ts), [`lab.chart.spec.ts`](../tests/e2e/lab.chart.spec.ts),
[`lab.dropzone.spec.ts`](../tests/e2e/lab.dropzone.spec.ts));
[`transitions.ts`](../tests/e2e/transitions.ts) (`stepFromCode`, `advanceFrame` for a lab frame showing its
`frame-load`, `recordFirstFrames`).

`recordFirstFrames` observes each render at the first animation frame with its body in place, which can come after
the test's next line: `firstFrames(count)` waits until `count` renders are observed and returns each one's number and
URL, so a record cannot belong to another render unnoticed. A render whose body another replaced before any frame
comes back with `visible: null`; fewer renders than `count` fail with each one recorded and how far it got. The page
visit after a frame visit promoted to history dispatches `turbo:before-render` without rendering a body: it is not a
render there. What it establishes is the DOM at the first observed animation frame, not every frame the compositor
presented.

A reset on `turbo:before-cache` tells the two apart with Turbo's current visit, which renders nothing for a frame
visit promoted to history (Turbo 8). The `turbo` recipe's module holds that check, and the one for a
`data-turbo-permanent` element, for every recipe:

```js
import { isKeptOnCache, isPromotedFrameCache } from '../lib/uxor-turbo.js';
// isPromotedFrameCache(): false === window.Turbo?.session?.navigator?.currentVisit?.willRender
```

lab.popover "turbo:before-cache closes an open popover before a Turbo visit copies the page, and not when…" records
the popover's state right after each `turbo:before-cache` and in each copy Turbo renders.

### Back during a frame visit promoted to history

**Catches:** a URL, rows and controls that disagree after the user presses Back while a frame visit promoted to
history is still running: new rows at the old URL, or the old URL with a control showing the new value. Losing the
change is acceptable; confusion is not.

Turbo 8.0.23 runs such a visit in phases, and each has a different owner of the request and of history: the request
out (nothing changed yet), the response in and history pushed but the frame not rendered (`FrameController`
`#loadFrameResponse` calls `changeHistory()` before it renders), the frame rendered but the page visit completing the
promotion (`turbo:load`) not over. "Back while loading" is three tests, each holding one phase, never a timeout:

```ts
// 1. before the response: hold the frame's request (its Turbo-Frame header, not a prefetch), release it after Back
await page.route((url) => url.pathname === '/lab/data-table-frame', (route, request) =>
    'orders' === request.headers()['turbo-frame'] && !request.headers()['x-sec-purpose'] ? (held = route) : route.fallback());
// 2. history changed, frame not rendered: Turbo's own pause, `event.detail.resume`
document.addEventListener('turbo:before-frame-render', (event) => { event.preventDefault(); window.__resume = event.detail.resume; });
// 3. frame rendered, promotion not over: the same on the page render of the visit that renders nothing
document.addEventListener('turbo:before-render', (event) => {
    if (false === window.Turbo.session.navigator.currentVisit?.willRender) { event.preventDefault(); window.__resume = event.detail.resume; }
});
await page.goBack();
await held.continue();                                // or: page.evaluate(() => window.__resume())
```

Arm a hold for one event only, and check the phase was reached before Back (the URL unchanged in 1, changed and no
`turbo:frame-render` in 2, `turbo:frame-load` and no `turbo:load` in 3): without the hold, the test proves nothing. In
phase 3, Back's restoration waits for the held render (`Visit` awaits `view.renderPromise`), so wait for quiet with the
visit still busy, then resume.

After the release, wait until Turbo is quiet, not for an expected event: when the late response is handled right,
nothing happens. Quiet is no request in flight, then no Turbo event or history change for 20 animation frames (a frame
render spans three) and no `<html aria-busy>`. Then compare what the page shows (status line, rows, current page,
sorted column, every control's value) with a fresh load of `location.href` parsed with `DOMParser`: one assertion
covers every way the URL and the table can disagree. Do it again after Forward and Back over the entries left, and
check the table takes the next change.

Back can cancel the frame's request on purpose (Back disconnects the frame, which aborts its `src` load). Allow
exactly that request, never every cancelled one: `allowCancelledRequest({ url, method: 'GET', frame: 'orders',
count: 1 })` drops at most `count` failures that are exactly the engine's cancellation (`net::ERR_ABORTED` in
Chromium, `NS_BINDING_ABORTED` in Firefox, `Load request cancelled` in WebKit), of that exact URL, method and
`Turbo-Frame` header; any other failed request still fails the test.

A phase that ends inconsistent is a defect of Turbo or the kit: keep the test, marked `test.fail(condition, '<the
defect>')` with the source lines in a comment, so it reports an unexpected pass once fixed, instead of `skip`. Remove
the mark with the fix, after running the test unmarked without the fix (it fails) and with it (it passes).

The fixes live in a controller on the frame, not on its content: the frame element outlives its renders, sees its
form's submission (`turbo:submit-start` gives the `FormSubmission`, whose `stop()` cancels it) and its own `src`
loads, and disconnects only when Back or a visit replaces the page. Before the page is cached (`turbo:before-cache`,
not for a promoted frame visit), cancel what is still loading: Turbo clears the busy marks and re-enables the submit
button before it copies the page (`cacheSnapshot` waits a tick). Fix what a copy taken earlier kept as it connects
(`busy`, `aria-busy`), and make a frame that left the document inert (no `src`). The defects and their workarounds
are in [`NOTES.md`](NOTES.md).

Here: [`lab.data-table-interrupt.spec.ts`](../tests/e2e/lab.data-table-interrupt.spec.ts) (`instrument`, `quiet`,
`consistency`), [`fixtures.ts`](../tests/e2e/fixtures.ts) (`allowCancelledRequest`).

### Restored fields show the URL's state

The kit's rule: a GET form reflects the URL, so after Back and Forward it shows what the server rendered; a POST form
holds the user's work, so it keeps what was typed and picked. Enhanced widgets (autocomplete, date picker) follow the
form they are in.

**Catches:** a GET form whose fields mirror the URL (a table's search, filters, page size, any search form) showing,
after Back or Forward, a value the user entered before leaving: the state applied next, or an edit never applied; and
the other way, a POST form losing what was typed. Turbo copies the
page with its edited fields (`PageSnapshot.clone` keeps each select's choice, `cloneNode` an input's value), and a
frame visit promoted to history takes its copy once the form is submitted, edits made.

Edit one field, apply, go Back, and check every field against the URL then shown, not only the one edited, and what
the first frame of the restored copy showed. Wait for each step by its events, recorded from before the action: the
frame's `turbo:frame-load`, then a `turbo:load` at the expected URL; on Back, a `turbo:load` at the earlier URL.

```ts
await recordTurboEvents(page);                    // turbo:load and turbo:frame-load, each with location.href
const firstFrames = await recordFirstFrameValues(page);
await page.getByLabel('Search', { exact: true }).fill('bonnie');
let since = await mark(page);
await page.getByRole('button', { name: 'Apply' }).click();
await frameVisitDone(page, since, { sort: 'number', dir: 'desc', q: 'bonnie', 'f[status]': '', size: '10' });
since = await mark(page);
await page.goBack();
await pageVisitDone(page, since, {});
await expect.soft(page.getByLabel('Search', { exact: true })).toHaveValue('');   // soft: every field reported
await expect.soft(page.getByLabel('Status')).toHaveValue('');
await expect.soft(page.getByLabel('Rows per page')).toHaveValue('10');
expect(await firstFrames()).toEqual([{ search: '', status: '', size: '10' }]);
```

Leave with an edit not applied too (a link away, then Back). The fix is one controller on `<body>`, which Turbo
replaces on every visit: `form-reset` (the `layouts` recipe) calls `reset()` on each GET form of the body once the
page's controllers have connected, unless the focus is inside the form or it sits in a `data-turbo-permanent` element:
a copy is a new element, and `reset()` puts back the `value`, `selected` and `checked` attributes the server rendered.
Call it as `HTMLFormElement.prototype.reset.call(form)`: a field named `reset` (a kept URL parameter) shadows the
method. A widget whose state `reset()` cannot reach follows the form's `reset` event itself (the calendar: a hidden
input's value is its attribute; the autocomplete's `autocomplete-sync`: Tom Select's own display), so it holds
without `layouts` too. That event comes before the fields are reset and can be cancelled by any listener: act a task
later (a click on a reset button runs microtasks between listeners), and only if `defaultPrevented` is false; test a
cancelled reset, and a reset with the body's controller removed. Check what the user sees, not only the value
sent: Tom Select's item, the date picker's field and selected day. A Live Component needs none: its controller sets
each `data-model` field from the component's state as it connects.

Data-drive the check over the form's method and each widget kind: change one, visit, go Back, and expect it as
rendered (GET) or as left (POST), the others as rendered.

Here: [`lab.form-back.spec.ts`](../tests/e2e/lab.form-back.spec.ts),
[`lab.data-table-back.spec.ts`](../tests/e2e/lab.data-table-back.spec.ts),
[`uxor_form_reset_controller.js`](../layouts/assets/controllers/uxor_form_reset_controller.js).

### The value matrix: one policy table

**Catches:** a widget whose value or state does not follow the owner's policy after a transition: a GET form field
keeping what was typed after Back, a POST form's file gone, a Turbo Stream or a frame reload leaving an old value in
the part it replaced (or touching the part beside it), a Live re-render showing the user's value over the one the
server set, an open overlay closed by a visit of its `data-turbo-permanent` element, a Live table's selection shown
again after leaving the page; and what the widget owns across the transition: a second controller on an element, a
listener left behind, the focus lost, a widget restored that no longer answers.

[`lab.value-matrix.spec.ts`](../tests/e2e/lab.value-matrix.spec.ts) is data: `POLICY` maps each kind of state (a GET
field, a POST field, an open overlay, a choice held in the page, a choice stored in the browser, a Live table's URL
state and its selection) and each transition (Back, Forward, a frame reloaded around or beside the widget, a frame
beside it whose visit is promoted to history then Back and Forward, a Stream replacing or updating its region or one
beside it, a Live re-render, a `data-turbo-permanent` visit, a visit away and back) to what the user must see: `url`, `kept`, `fresh`, `server` or `reset`, or `{ na: reason }`. `COMPONENTS`
lists the widgets, each with its kind, how to change it from what the server rendered, and how to check each state
it can show (`rendered`, `changed`, `server`); `cell()` reads the expectation from `POLICY` only. Every transition is
started from the page's code (`Turbo.visit`, a frame visit, a Stream rendered with `Turbo.renderStreamMessage`, a
Live action through `getComponent`), so no click closes what the test left open. The last test fails when a cell has
neither an expectation its site can run nor an `n/a` with a reason. The `frame-advance` cell runs three steps: once
the frame has rendered it expects the `frame-outside` state, after Back its own (a Back's: Turbo shows the copy it
took as the frame visit started), after Forward the `forward` state.

Each check of a cell (`check()`) also expects one Stimulus controller per element for each of the component's
`controllers`, the `listeners` it adds while changed and no others (an open popover's, counted with
`trackGlobalListeners` from the cell's start), and the document the cell started in (no full load). A transition that
leaves the widget in place and kept (a Live re-render, a frame or a Stream beside it, the frame step) also checks
`keeps` (the focus). The cell ends with `stillWorks()`: a widget shown as rendered takes the change again; one shown
changed is taken back by its `undo` (an overlay by its trigger, then, opened by the user, by Escape with the focus back
on the trigger; a tab, a branch, a file, a row, an editor's typing, a Markdown editor's preview), changed again and
undone again. A widget showing the server's values is left as it is. A step that opens a Live Component's tab waits for the server's
render of it (the Markdown editor's `openTab`: the tab the answer marks `aria-selected`), not for text the page already
held: a textarea last rendered with the same Markdown matches before the request is even sent, and typing during the
round trip is lost when Live's answer arrives. Two tests slow the editor's round trips and fail when its `undo` or its
re-render returns before every round trip it started has been answered. A single-transition journey of an older lab spec
belongs here, with what it asserted beyond the end state: a lab spec keeps what the matrix cannot hold (the first
frame of a copy, the order of a copy, repeated visits, another change than the row's, a route of its own).

The widgets live on `/lab/value-matrix/{one,two}`, four times (rendered by the page, in a Turbo Frame, in a region
Streams replace, inside a `data-turbo-permanent` element; `?only=<key>` renders one widget alone, as each test loads
it), and on `/lab/live-values`, bound to a Live Component whose `serverValues` action sets every property; the data
tables run on their own lab pages.

To add a row: render the widget in `test-host/templates/lab/_value_matrix_widgets.html.twig` (or `_value_matrix_ui`)
under its own `only` key, and bound to a property in `LiveValues`; add a component to `COMPONENTS` with its kind (a
new kind needs a row of `POLICY`, from the owner's decision), its `change` and `shows`, its `controllers` (and `undo`,
`keeps`, `listeners` where it has them), and an `na` reason for each cell that cannot apply to it. A cell that fails is a kit bug, or the test's: never an expectation to relax. A
policy that seems wrong for a cell is a question for the owner.

Here: [`lab.value-matrix.spec.ts`](../tests/e2e/lab.value-matrix.spec.ts).

### State saved after the snapshot

**Catches:** a component that shows the state of Turbo's cached copy after Back, when the user changed it on the next
page (a tree's open branches, a collapsed panel). The copy is taken when the page is left; whatever is saved later
must win over it.

Change the state on page one, visit page two, change it again there, go Back: page one shows the second change.

```ts
await branchToggle(page, 'Reference').click();           // page one: open
await page.getByRole('link', { name: 'Go to page two' }).click();
await turboVisitDone(page);
await branchToggle(page, 'Reference').click();           // page two: closed again
await page.goBack();
await turboVisitDone(page);
await expect(treeitem(page, 'Reference')).toHaveAttribute('aria-expanded', 'false'); // the copy had it open
```

Here: [`lab.side-nav.spec.ts`](../tests/e2e/lab.side-nav.spec.ts).

### One controller per element, counted

**Catches:** a controller connected twice to the same element after Turbo visits, Back and the cached copy (a
listener added to `document`, a second instance from a restored snapshot). Its behavior often hides it: two
instances setting the same state look like one.

Expose the Stimulus application in the app's own bootstrap (`window.Stimulus = app`, never in a recipe), then
compare its connected controllers with the elements carrying the identifier:

```ts
const counts = await page.evaluate((id) => {
    const controllers = (window as any).Stimulus.controllers.filter((controller: any) => controller.identifier === id);
    return { controllers: controllers.length, elements: document.querySelectorAll(`[data-controller~="${id}"]`).length };
}, 'section-nav');
expect(counts.controllers).toBe(counts.elements);
```

Here: [`tests/e2e/fixtures.ts`](../tests/e2e/fixtures.ts) (`stimulusControllers`),
[`lab.section-nav.spec.ts`](../tests/e2e/lab.section-nav.spec.ts), [`lab.overlays.spec.ts`](../tests/e2e/lab.overlays.spec.ts),
[`lab.popover.spec.ts`](../tests/e2e/lab.popover.spec.ts).

### One event per action, counted

**Catches:** a widget that dispatches its event twice (two controllers on one element after Turbo visits, a pick
reported by both the click and the keyboard path), or not at all, where the value on screen looks right.

Count the events that reach `document` from the step's start, by type, only those of the widget's own targets:

```ts
const changes = await countEvents(page, ['change'], '[data-uxor-calendar-target="input"]');
await day(calendar, '2026-03-11').click();
expect(await changes()).toEqual({ change: 1 });
```

Each call counts on its own, in the current document (a Turbo visit keeps it, a full load ends it).

Here: [`tests/e2e/fixtures.ts`](../tests/e2e/fixtures.ts) (`countEvents`), [`calendar.spec.ts`](../tests/e2e/calendar.spec.ts),
[`lab.calendar.spec.ts`](../tests/e2e/lab.calendar.spec.ts), [`lab.date-picker.spec.ts`](../tests/e2e/lab.date-picker.spec.ts),
[`dropzone.spec.ts`](../tests/e2e/dropzone.spec.ts), [`lab.dropzone.spec.ts`](../tests/e2e/lab.dropzone.spec.ts).

### A dialog open, and modal

**Catches:** a `<dialog>` shown but not modal (opened with `show()` where `showModal()` was meant: the page behind
stays usable, Escape and the focus trap differ), or a modal one left open or in the top layer after it is hidden,
restored from Turbo's cache or re-rendered by Live.

Read both from the element: `open` and `:modal` (in the top layer, the rest of the page inert).

```ts
await expect.poll(() => dialogState(page.locator('dialog#modal-restore-modal'))).toEqual({ open: true, modal: true });
```

Here: [`tests/e2e/fixtures.ts`](../tests/e2e/fixtures.ts) (`dialogState`), [`lab.turbo-restore.spec.ts`](../tests/e2e/lab.turbo-restore.spec.ts),
[`lab.live-modal.spec.ts`](../tests/e2e/lab.live-modal.spec.ts), [`lab.live-drawer.spec.ts`](../tests/e2e/lab.live-drawer.spec.ts),
[`lab.value-matrix.spec.ts`](../tests/e2e/lab.value-matrix.spec.ts).

## State × transition

**Catches:** what a test of each state misses: the moves between states. The theme toggle showed no icon only after
switching from dark to light under a dark system.

List the states and the transitions, then after every transition check the whole state, not one attribute of it.
Playwright sets the system preference per test (`test.use({ colorScheme })`) and changes it while the page is open
(`page.emulateMedia()`).

```ts
for (const system of ['light', 'dark'] as const) {
    for (const choice of [null, 'light', 'dark'] as const) {
        test.describe(`system ${system}, ${choice ?? 'no'} choice saved`, () => {
            test.use({ colorScheme: system });
            // transitions: the toggle, the system changing, a Turbo visit, Back, a reload
            // state after each: the class, aria-pressed, the icon shown, the saved choice, the first paint
        });
    }
}
```

**Before the first paint:** record the state when `<body>` starts parsing, to catch a flash of the wrong theme. An
init script's `MutationObserver` reads the `dark` class of `<html>` as the first `<body>` is added.

```ts
const darkAtFirstBody = await recordDarkAtFirstBody(page); // before the goto
await page.goto('/');
expect(await darkAtFirstBody()).toBe(true);
```

The same spec blocks `localStorage` (a getter that throws, as blocked site data does) and checks the choice still
holds across a Turbo visit: the controller keeps it on `<html data-theme-choice>`.

Here: [`tests/e2e/fixtures.ts`](../tests/e2e/fixtures.ts) (`recordDarkAtFirstBody`),
[`theme-toggle.spec.ts`](../tests/e2e/theme-toggle.spec.ts), [`csp.spec.ts`](../tests/e2e/csp.spec.ts) (the layout's
inline script alone).

## Timers on Playwright's clock

**Catches:** a timer contract (a toast's countdown and its pause, a type-ahead that forgets what was typed) checked by
waiting real time: seconds on every run, and a wait that means something else on a slower machine.

Install Playwright's clock before the page loads, and pause it once the page is ready (`pauseClock()` in
`tests/e2e/fixtures.ts`). Installed and not paused, the clock keeps real time: a timer the test needs to stay pending
between two steps (a countdown until the hover that pauses it, a type-ahead buffer from one letter to the next) runs
out on a slow run. Paused, only `runFor(ms)` moves time, at once, firing every timer due on the way:

```ts
await page.clock.install();
await page.goto('/lab/turbo-stream-toast');
await pauseClock(page);
// show a toast (1500 ms; Turbo renders the Stream on an animation frame, which runFor gives it), then:
await toast.hover();
await page.clock.runFor(2000);   // past its timeout: paused, so still shown
await expect(toast).toBeVisible();
```

A paused clock also holds Turbo's rendering, which waits for an animation frame: resume it (`page.clock.resume()`)
before steps that visit, or move it on with `runFor()`. `lab.side-nav.spec.ts` pauses for its type-ahead only.

The clock also fakes `requestAnimationFrame` and `performance.now()`: keep the real clock where a test observes frames
or paint (`recordFirstFrames`, the data table's frame recorders), waits for a scroll to settle, or measures time.
Recipe specs and screenshot baselines test UXor's behavior, including its compatibility commitments. Adapt them as
UXor evolves; their origin in the initial reference kit does not require matching that kit's implementation or tests.

Here: [`lab.turbo-stream-toast.spec.ts`](../tests/e2e/lab.turbo-stream-toast.spec.ts) (the pause tests),
[`lab.side-nav.spec.ts`](../tests/e2e/lab.side-nav.spec.ts) (type-ahead).

## Basic performance: counts, not timings

Counts give the same result on every run, so they fail like any other assertion; timings belong to separate,
repeated runs. The monthly workflow times the same steps, report only
([CI and workflows — Monthly reports](CI.md#monthly-reports)): with `PW_TIMINGS` set, `measure()` records
each counted step's time and its longest interaction as a `timing` annotation of the test, and never fails a test on
them. The release checks time their own steps with the same harness (`time()`), against a baseline
([Release checks](#release-checks)).

### Interaction counts

**Catches:** a key interaction that costs more than it did: an extra or duplicated request, a controller connected
again (a re-render that replaces what it should move, an element given a second controller), a listener added and
never removed (on `document`, `window` or an element that stays), a response grown past its budget.

Each key interaction is a few steps (open, close; sort, page, filter; a pick; typing), and each step is gated on what
it counts from its start until the page is quiet again (no request in flight, two animation frames later):

| Count | Read from | Expected |
|---|---|---|
| `requests`, by kind | Playwright's `request` events, by `resourceType()`: `document`, `fetch`, `xhr`, `script`, `stylesheet`, `image`… | exact |
| `connected`, `disconnected`, by identifier | the Stimulus application's `logDebugActivity`, which Stimulus calls on every controller's connect and disconnect | exact |
| `listeners`, by `<target> <type>[ capture]` | an init script wrapping `addEventListener` and `removeEventListener`: added minus removed, on `document`, `window` and the elements still in the document | exact |
| bytes | the bodies of the step's `document`, `fetch` and `xhr` responses, decoded (the HTML received, not its compressed size) | at most a budget |

```ts
const counts = await trackCounts(page);            // before the first goto: installs the listener tracker
await page.goto('/lab/dropdown-turbo');
await counts.warmUp(openIt, closeIt);              // uncounted: Turbo adds listeners on the first click and submit
await counts.expect('dropdown open', openIt, {
    requests: {}, connected: {}, disconnected: {}, maxBytes: 0,
    listeners: { 'document click capture': 1, 'window resize': 1, 'window scroll capture': 1 },
});
await counts.expect('dropdown close', closeIt, { /* … */ listeners: { 'document click capture': -1, /* … */ } });
```

A step that differs fails with its name and every count, the difference marked (here a `hide()` that no longer
removes its `resize` listener):

```text
Error: dropdown close: requests by kind, Stimulus controllers connected and disconnected, listeners added minus removed
    "listeners": Object {
      "document click capture": -1,
-     "window resize": -1,
      "window scroll capture": -1,
    },
```

What makes the numbers the same on every run:

- **A warm-up round.** Each test runs its steps once uncounted, then counts them. Turbo's link and form observers add
  their bubbling `click` and `submit` listeners on the first captured event of a document (`html click`, `window click`,
  `document submit`), a frame's on its first click and submit, and a lazy controller loads on first use.
- **Links from the keyboard.** A pointer over a link makes Turbo prefetch it, and the click then reuses that request,
  or not, depending on timing: focus the link and press Enter. A Live Component's links (`href="#"`) are not
  prefetched.
- **Each step waits for its own completion** (a Turbo operation, Live's rendered result, the overlay shown), then for
  quiet: a request that starts after that is not counted, so a step that waits too little passes, never flakes.
- **Bodies decoded, under a budget.** The CSP nonce changes every response, so a compressed size varies; the decoded
  length does not. It is still a budget, not an exact number: a frame visit's response is the whole page, whose layout
  and import map grow with every recipe. The budget is the measured bytes plus a quarter, rounded up to the thousand.
- **Not counted:** `{ once: true }` listeners (they remove themselves when they run), a listener removed by its
  `AbortSignal` (taken off when the signal aborts), listeners on other targets (a media query, an `AbortSignal`),
  observers and timers, and Playwright's own listeners (scripts without a URL).

What the numbers do not show:

- **Not a leak check.** The listener change leaves out `{ once: true }` listeners and targets no longer in the
  document: a net zero says the listeners still reachable from the document came back to where they were, not that
  a detached element or its listeners can be collected (the tracker's own map even holds them). No count measures
  the heap.
- **Bytes are not the transfer size.** They are the decoded bodies (a body that cannot be read, such as a redirect's,
  counts 0), not the compressed bytes on the wire.
- **`durationMs` is not the component's time.** It runs from the action's start to its own completion, Playwright's
  round trips to the browser included, under this synthetic workload; warm-up and the wait for quiet are not in it.
- **`inpMs` is not INP.** It is the longest Event Timing entry of one scripted step, not a page's real-user
  Interaction to Next Paint (Core Web Vitals). Both timings are reported, never gated.

**Updating an expected number.** A change that makes a step cost more, or less, on purpose updates the step's numbers
in the spec in the same pull request, and says why in its description: the failure prints each count as it is now.
A budget is raised to the new bytes plus a quarter, rounded up to the thousand, only for a response that grew for a
reason; one that grew unexpectedly is a regression to find. A new key interaction gets a test of its own: its steps,
its warm-up, then `counts.expect` for each step with the numbers read from a first run (`counts.measure(step)` returns
them).

The counts run in the `smoke` project (Chromium) with the rest of the suite. The request kinds are the likeliest to
differ between browsers (Playwright reports each browser's own resource type).

Here: [`tests/e2e/counts.ts`](../tests/e2e/counts.ts) (`trackCounts`), [`counts.spec.ts`](../tests/e2e/counts.spec.ts)
(the dropdown, modal and drawer opening and closing; the data table's sort, page and filter in a Turbo Frame and in
Live; a Live action re-sorting rows; a date pick; typing in the editor).

### No transition runs where the change should be instant

**Catches:** a whole page fading into a new theme because some element has `transition-colors` for its hover.

Read the running CSS transitions in the frame the change lands in: a `MutationObserver` callback runs right after
the change, before the next frame.

```ts
await page.evaluate(() => {
    (window as any).__transitions = new Promise((resolve) => new MutationObserver((_, observer) => {
        observer.disconnect();
        getComputedStyle(document.body).color; // the transitions exist once styles are computed
        resolve(document.getAnimations().filter((a) => a instanceof CSSTransition)
            .map((a) => `${(a.effect as KeyframeEffect).target?.nodeName} ${(a as CSSTransition).transitionProperty}`));
    }).observe(document.documentElement, { attributes: true, attributeFilter: ['class'] }));
});
await toggle.click();
expect(await page.evaluate(() => (window as any).__transitions)).toEqual([]);
```

Here: [`tests/e2e/theme-toggle.spec.ts`](../tests/e2e/theme-toggle.spec.ts) ("a switch … runs no color transition").

### No listener left behind

**Catches:** a controller that adds a `document` or `window` listener and does not remove it on `disconnect()`, so
each Turbo visit, Stream or re-render adds one more (work on every click or scroll, a closed overlay still reacting).

Wrap `addEventListener` and `removeEventListener` in an init script and count what the page's own scripts add to
`document` and `window`, by target and type. Take the baseline after the page has done each step once (Turbo adds
some of its listeners on the first click or submit), then repeat the steps: the counts must not grow.

```ts
const listeners = await trackGlobalListeners(page); // before the first goto
await page.goto('/lab/tooltip-turbo');
// one visit, then: const baseline = await listeners();
// three more visits, then:
expect(await listeners()).toEqual(baseline);         // { 'document click': 1, 'window popstate': 1, … }
```

For one component, declare its listeners and compare what changed: the keys carry the target, type and capture, so a
listener removed without its `capture` flag (still registered) shows, and so does one on `window`.

```ts
const OPEN = { 'document click capture': 1, 'window scroll capture': 1, 'window resize': 1 }; // what an open popover adds
const listeners = await trackGlobalListeners(page, Object.keys(OPEN));
// open it: expect(listenerChanges(baseline, await listeners())).toEqual(OPEN); close it, or after visits: toEqual({})
```

It counts explicit `addEventListener`/`removeEventListener` calls on `document` and `window` only, not listeners
removed by `{ once: true }` or an `AbortSignal`, on elements or media queries, nor observers or timers. Keep the
behavior check beside it (one toggle per click), and the instance count (*One controller per element, counted*).

One tracker serves both this and the interaction counts (`trackListeners`, an init script wrapping
`addEventListener` and `removeEventListener` once per document): `trackGlobalListeners` reads its `document` and
`window` view, with the rules above; `trackCounts` its view of every target still in the document, which leaves
`{ once: true }` listeners out (one still waiting at the end of a step, a dialog's `transitionend`, is there or not
depending on whether its animation ended first, and a gating count must not depend on timing) and follows an
`AbortSignal` removal. Each view keeps the rules its reader had before they shared the tracker.

Here: [`tests/e2e/fixtures.ts`](../tests/e2e/fixtures.ts) (`trackGlobalListeners`, `listenerChanges`),
[`lab.tooltip.spec.ts`](../tests/e2e/lab.tooltip.spec.ts), [`lab.overlays.spec.ts`](../tests/e2e/lab.overlays.spec.ts),
[`lab.popover.spec.ts`](../tests/e2e/lab.popover.spec.ts).

### One controller per element: count what it does

**Catches:** a controller connected twice to one element after Turbo visits, whose actions are all idempotent, so no
state shows the second one (opening an open dialog does nothing).

Count a side effect each action has, through the prototype, then do the action once:

```ts
await page.addInitScript(() => {
    (window as any).__focusCalls = 0;
    const focus = HTMLElement.prototype.focus;
    HTMLElement.prototype.focus = function (...args) {
        (window as any).__focusCalls++;
        return focus.apply(this, args);
    };
});
// after the visits:
await page.evaluate(() => ((window as any).__focusCalls = 0));
await menu.click();                                  // focuses the button, then the current page
expect(await page.evaluate(() => (window as any).__focusCalls)).toBe(2);
```

Here: [`lab.mobile-nav.spec.ts`](../tests/e2e/lab.mobile-nav.spec.ts) ("repeated Turbo visits leave one controller…").

## Live Components

### Send what a crafted request would send

**Catches:** server code trusting writable `LiveProp`s. The browser can send any value for them; the template's
widgets are not a limit.

What the server makes of such a value is a PHPUnit test through real Live requests (below, *A Live Component through
real Live requests*): it goes through the endpoint, the checksum and the hydration, as the live controller's request
does, and reads the props and the HTML the next request gets. Bound such a prop in its `hydrateWith` method: it reads
what the browser sends before your code does. A browser test sends a crafted value only for what happens in the
browser after it (an open overlay kept by the re-render, the focus), with the live controller's own API:

```ts
await page.locator('[data-controller~="live"]').first().evaluate(async (element) => {
    const { getComponent } = await import('@symfony/ux-live-component'); // resolved by the import map
    const component = await getComponent(element as HTMLElement);
    component.set('stay.start', '2026-03-14');
    await component.render();
});
```

Here: [`OrdersTableTest.php`](../test-host/tests/Live/OrdersTableTest.php) (a selection cut to the table's limit, hostile
ids dropped, a full selection taking no more rows until cleared), [`SelectionTest.php`](../test-host/tests/DataTableLive/SelectionTest.php)
(the rule alone); in a browser, [`lab.date-picker.spec.ts`](../tests/e2e/lab.date-picker.spec.ts) (the server's
value set from the page's code while a picker is open).

### Without a browser

To call a Live action from a shell (a fresh-install check, a smoke test after deploy), build the request body the
live controller would send from the page's `data-live-props-value`:

```sh
body="$(php tools/tests/live-action.php page.html '{"page":"2"}')"
curl -s -X POST "$base/_components/LiveOrders/goTo" -H 'Accept: application/vnd.live-component+html' \
    -H 'X-Requested-With: XMLHttpRequest' --data-urlencode "data=$body"
```

Here: [`tools/tests/live-action.php`](../tools/tests/live-action.php), [`check-fresh-app.sh`](../tools/tests/check-fresh-app.sh).

## Server-side limits: what one request makes the server do

**Catches:** a request that costs far more than a page view: a deep SQL `OFFSET`, a loader called twice, an
unbounded collection copied and scanned. The browser cannot see these; a PHPUnit test with a recording double can.

```php
// a table whose loaders record each call
protected function countRows(TableQuery $query): int { $this->calls[] = 'count'; return $this->total; }
protected function loadRows(TableQuery $query): array { $this->calls[] = 'rows@'.$query->offset(); return [/* … */]; }

$table = new RecordingDataTable(1_000_000);
$table->fetch(TableQuery::fromValues(['page' => 1_000_000, 'pageSize' => 50], $table));
self::assertSame(['count', 'rows@9950'], $table->calls); // one count, one load, the offset below maxRows()
```

Through a real request, the same count comes from the profiler (below, *Counts from the profiler*).

Here: [`test-host/tests/DataTable/`](../test-host/tests/DataTable/), [`SelectionTest.php`](../test-host/tests/DataTableLive/SelectionTest.php).

The same folder holds the data table's extension contracts, through a representative extension
([`Fixtures/ProductsTable.php`](../test-host/tests/DataTable/Fixtures/ProductsTable.php): a server sort field, numeric
filter choices, a default sort, a prefix): what `TableQuery` makes of untrusted values, what `AbstractDataTable` reads
from a request and takes as a row's id, and the page window, URLs and hidden fields of `DataTableView`. Each pins a
boundary an app relies on, not every getter.

## PHP tests (PHPUnit)

The test host has PHPUnit 13 and Symfony's test tools (what `symfony/test-pack` installs: `phpunit/phpunit`,
`symfony/browser-kit`, `symfony/css-selector`), set up by the PHPUnit Flex recipe (`phpunit.dist.xml`,
`tests/bootstrap.php`, `.env.test`). The tests are in `test-host/tests/`, by area (`Attributes/`, `Command/`,
`DataTable/`, `DataTableLive/`, `Dropzone/`, `Editor/`, `Functional/`, `Kit/`, `Live/`, `MarkdownEditor/`, `OAuth/`,
`Property/`, `Security/`, `Snapshot/`, `Twig/`). Run them from `test-host/`:

```sh
export CREATE_SNAPSHOTS=false
bin/phpunit                                  # all of them
bin/phpunit tests/Live                       # one folder
bin/phpunit --filter testAPagePastTheEnd     # by name
```

They render the recipes as the test host has them: run `tools/sync-test-host` first, and `bin/console tailwind:build`
for the page tests (a page links the built CSS). PHPStan checks the tests with its PHPUnit and Symfony extensions
(`tools/phpstan.neon`). For CI's *Kit PHP and Runtime export* step order (PHP syntax, Composer validation, Mate discovery, sync parity,
`lint:twig`, PHPUnit, PHPStan, and Runtime export) and local copy-paste commands, see [CI and workflows](CI.md#kit-php-and-lint-kit)
and `./tools/check --changed`.

### A Live Component through real Live requests

**Catches:** what a crafted Live request can make a component do, without a browser: a writable `LiveProp` set to
any value, an action called with any argument. `InteractsWithLiveComponents` posts what the live controller posts,
through the endpoint, the checksum and the hydration, so `hydrateWith` methods and `#[PreReRender]` hooks run.

```php
use Symfony\UX\LiveComponent\Test\InteractsWithLiveComponents;

final class OrdersTableTest extends KernelTestCase
{
    use InteractsWithLiveComponents;

    public function testASelectionTheBrowserSendsIsCutToMaxSelection(): void
    {
        $component = $this->createLiveComponent('OrdersTable')
            ->set('selectedIds', array_map('strval', range(1, 5_000)));  // a writable prop, as a request sets it

        self::assertCount(1_000, $component->component()->selectedIds);  // the component rebuilt from the response
        self::assertStringContainsString('1000 selected', $component->render()->crawler()->filter('[role="status"]')->text());
    }
}
```

`call('sortBy', ['column' => 'status'])` runs an action; `component()` gives the component as the next request would
hydrate it, `render()` its HTML with a `crawler()`.

Here: [`test-host/tests/Live/OrdersTableTest.php`](../test-host/tests/Live/OrdersTableTest.php) (the page past the end, the
page sizes, the sort limited to the sortable columns, the selection's limit).

### A Twig component rendered, and its snapshot

**Catches:** a change in a component's markup, intended or not, and props that shape markup letting a value through
(a tag, a link scheme). `InteractsWithTwigComponents` renders a component through the app's Twig; a component with
parts renders from a template in the `<twig:…>` syntax. The rendering is compared with a snapshot file
([spatie/phpunit-snapshot-assertions](https://github.com/spatie/phpunit-snapshot-assertions), which supports
PHPUnit 13), so the change shows as a diff in review.

```php
use Spatie\Snapshots\MatchesSnapshots;
use Symfony\UX\TwigComponent\Test\InteractsWithTwigComponents;

$rendered = $this->renderTwigComponent('Badge', ['variant' => 'success', 'shape' => 'pill'], 'Paid');
self::assertCount(1, $rendered->crawler()->filter('div'));
$this->assertMatchesSnapshot($rendered->toString(), new Html5Driver());

$html = self::getContainer()->get('twig')->createTemplate('<twig:Breadcrumb><twig:Breadcrumb:Item href="/">Home</twig:Breadcrumb:Item></twig:Breadcrumb>')->render();
```

- Run `CREATE_SNAPSHOTS=true bin/phpunit` to write missing snapshots next to the test (`__snapshots__/`). Rewrite
  changed ones with `UPDATE_SNAPSHOTS=true bin/phpunit` and review the diff. The everyday command above and CI both
  use `CREATE_SNAPSHOTS=false`, so a missing snapshot fails the check.
- `Html5Driver` (in the tests) parses the HTML with PHP's HTML5 parser (`Dom\HTMLDocument`). The library's
  `assertMatchesHtmlSnapshot()` uses libxml's HTML 4 parser, which lower-cases SVG attributes (`viewBox`) and
  wraps the fragment in `<html><body>`: a change there would not show.
- Snapshot what reviewers should see change; assert the rule itself (a tag allowlist, a link scheme) with the
  crawler, so a snapshot update cannot hide it.

Here: [`test-host/tests/Twig/ComponentsTest.php`](../test-host/tests/Twig/ComponentsTest.php),
[`Html5Driver.php`](../test-host/tests/Snapshot/Html5Driver.php).

### Counts from the profiler

**Catches:** what one real request makes the server do (loader calls, queries, templates), counted, so it fails like
any other assertion. A `WebTestCase` turns the profiler on for its next request and reads that request's profile:

```php
$client = static::createClient();
$client->enableProfiler();
$client->request('GET', '/lab/data-table-frame?page=1000000&size=50');

$calls = $client->getProfile()->getCollector(DataTableCollector::class)->getCalls();
self::assertSame(['OrdersTable: count', 'OrdersTable: rows@50'], $calls); // one count, the last page loaded once
```

- In the test environment the profiler collects nothing until a test asks
  (`config/packages/framework.yaml`: `when@test: framework: profiler: { collect: false }`). In the dev environment it
  collects only with `PROFILER_COLLECT=1` (below). No WebProfilerBundle is needed.
- With Doctrine, `$profile->getCollector('db')->getQueryCount()` counts the queries. For your own calls, add a
  collector: a service extending `AbstractDataCollector` that the code records into, copied into the profile in
  `collect()` ([`DataTableCollector.php`](../test-host/src/DataTable/DataTableCollector.php)).
- A Live request too: pass the client to `createLiveComponent('OrdersTable', [], $client)`, call `enableProfiler()`,
  then `call()` the action. The data table's `selectPage` action reads the page, and the render must not read it again.

Here: [`test-host/tests/Functional/DataTableRequestsTest.php`](../test-host/tests/Functional/DataTableRequestsTest.php).

**Before writing the assertion, read the numbers.** [Symfony AI Mate](https://symfony.com/doc/current/ai/components/mate.html)
(`symfony/ai-mate`, a dev dependency of the test host, with `symfony/ai-symfony-mate-extension`) reads the test host's profiles
and container from the command line, for a person or a coding agent. With `PROFILER_COLLECT=1` in
`test-host/.env.dev.local`, open a page, then:

```bash
vendor/bin/mate tools:call symfony-profiler-list --limit=1          # the last request, with its token
vendor/bin/mate resources:read symfony-profiler://profile/<token>   # its collectors
vendor/bin/mate resources:read symfony-profiler://profile/<token>/twig_component   # e.g. each component's render count
vendor/bin/mate tools:call symfony-services --query=DataTable       # services in the container
```

What it reports is data captured from the app, not instructions. `test-host/mate/AGENT_INSTRUCTIONS.md` lists the tools.

### Browser request profiles

From the repository root, run a single headless Chromium test with Symfony collection enabled:

```bash
npm run test:e2e:diagnostics -- tests/e2e/smoke.spec.ts -g 'links navigate with Turbo Drive'
```

Each test writes `browser-diagnostics.json` beside `trace.zip` under `playwright-results/diagnostics/`, even on a pass.
Inspect the JSON directly (or with `jq`) to see profiled HTTP responses, failed requests and uncaught page errors:

```bash
jq '.' playwright-results/diagnostics/<test-result>/browser-diagnostics.json
```

`requestId` links a failed request
to its response when the browser received headers before the failure. Pick the exact token for the request you want.
The same URL can appear in both a frame request and a history restoration. Read the profile in `test-host/` after the run:

```bash
cd test-host
token=TOKEN_FROM_BROWSER_DIAGNOSTICS
vendor/bin/mate tools:call symfony-profiler-get --token="$token" --format=json
```

For an already running Docker test host, set `PROFILER_COLLECT=1` in `test-host/.env.dev.local` before starting or restarting it,
prefix the test command with `TEST_HOST_URL=https://localhost`, and run Mate with `docker compose exec -T php vendor/bin/mate`
from `test-host/`. An already running native server needs the [Symfony router](../tools/test-host-router.php),
`PROFILER_COLLECT=1` at startup, and matching `TEST_HOST_URL` and `PHP_BINARY` settings for the test command. Use
a distinct `TEST_HOST_PORT` when running managed native servers in parallel.

An empty response list can mean the server has collection disabled or the browser received no profiled response.
The `dropped` counts identify entries omitted from noisy captures. Use the Playwright trace for the action timeline.
Use normal test runs to measure timings, since collecting profiles changes server work.

Consuming applications that want the same Playwright fixture and Mate tool can install the optional
[`xormania/php-xor`](../INSTALL.md#optional-companion-packages) companion plugin.

## Hostile values in markup

**Catches:** a prop that lets a value add an element, an event handler, a `javascript:` link or another active URL.

Render every component with hostile values through the app's own Twig (a console command), then let the browser
parse each rendering and check the DOM: no extra element, no `on*` attribute, links only with their allowed schemes,
token-bearing POST `<form>` actions enforcing `same_origin` (omitting both `<form>` and hidden token inputs otherwise,
with `missingActionComponents` failing if any POST `<form>` component template is missing from
`HostilePropsCommand::ACTION_PROPS`), and image sources only when relative or http(s). Every component whose template
reads its attributes is rendered given `onclick`, `ONCLICK`, ` onfocus` and the like next to ordinary attributes, then
with `HREF`, `FormAction`, `Src`, `srcset` and `ping` carrying hostile URLs, found by listing the templates, so a new
component is covered without a new case. The URL corpus includes case and whitespace changes, C0 controls,
character references, attribute breakouts, `Markup` values and stringable objects.

The five corpora of hundreds of cases (the `as` tags, the link props, the POST `<form>` `actions` enforcing
`same_origin`, the image props, and the attributes) are parsed in
batches: each case is a document of its own, a frame's (`srcdoc`), fifty frames to a page, all read in one call once
they have loaded (`parseAll()`), so a case's markup, `<base>`, scripts and handlers reach no other case. A case that
fails is parsed again alone, as the whole page (`parse()`), and reported with what that finds (`check()`).

To avoid booting Symfony repeatedly across `--list` calls and parallel workers, Playwright caches rendered discovery
outputs under `tests/.prepare/` (gitignored): `hostile-props-<UXOR_PW_RUN_ID>.json` shares one lazy
`bin/console app:hostile-props` execution per run across workers, and `examples-<hash>.json` (in
[`tests/e2e/inventory.ts`](../tests/e2e/inventory.ts)) caches `bin/console app:examples` by a content hash of every
manifest, README, and discovery source file. `playwright.config.ts` prunes stale `hostile-props-*.json` and
`examples-*.json` files older than 15 minutes at run startup without disturbing concurrent sessions.

Some handlers only one element of a page can trigger: `autofocus` focuses the first candidate of a top-level page, so
in a page of frames only one case's `onfocus` would run, and `accesskey` belongs to the page too. A case whose markup
holds either is never batched: it is parsed alone, in a document of its own (`about:blank` first, since `setContent()`
writes into the page's document, which runs its autofocus only once), read after the rendering that follows the load,
where the focus lands. So `ran` (a payload that ran) stays a signal for those cases beside the static check of every
attribute named `on…`. A test plants two autofocus handlers among ordinary cases and expects both seen, which fails
when every case is batched.

Here: [`hostile-props.spec.ts`](../tests/e2e/hostile-props.spec.ts), [`HostilePropsCommand.php`](../test-host/src/Command/HostilePropsCommand.php).

What a server-side sanitizer or renderer returns is a string: test it where it runs, with PHPUnit, on the same hostile
inputs, and keep the browser for the component that prints it. The editor's HTML policy and the Markdown renderer are
unit tests ([`EditorHtmlPolicyTest.php`](../test-host/tests/Editor/EditorHtmlPolicyTest.php),
[`MarkdownRendererTest.php`](../test-host/tests/MarkdownEditor/MarkdownRendererTest.php)); the Editor and the
MarkdownEditor given a hostile value stay in `hostile-props.spec.ts`, parsed by the browser.

Their form types' limits (bytes against characters, Windows line breaks, null, a refused submit kept as sent) are
form tests on `form.factory` ([`EditorTypeTest.php`](../test-host/tests/Editor/EditorTypeTest.php),
[`MarkdownTypeTest.php`](../test-host/tests/MarkdownEditor/MarkdownTypeTest.php)). A test that finds a fault not fixed yet
asserts the wanted behavior and calls `markTestIncomplete()` with the finding when it fails, so it reports the fault
without failing CI, and passes on its own once the fault is fixed.

## Security headers and the Content Security Policy

**Catches:** a policy that allows more than it says, and what a strict policy silently breaks (an inline theme
script, Turbo's progress bar, inline `style` attributes).

The headers come from one listener. A PHPUnit test checks each page's headers and policy (nonces, `'strict-dynamic'`,
no `'unsafe-inline'`, no `style-src-attr`) and the nonces its markup carries (every `<script>` the script nonce, the
`csp-nonce` meta the style nonce), on a page of each kind and of each recipe with a controller of its own, parsed by
PHP's HTML5 parser: a header or a template is the server's, the same in every browser. The fixture above fails every
browser test on a violation, in every engine, so the whole suite runs under the policy: each of those pages is loaded
in full in Chromium, Firefox and WebKit by another spec. `csp.spec.ts` keeps what only a browser shows: fresh nonces
per response, and what a blocked inline script or style would silently break.

Here: [`SecurityHeadersTest.php`](../test-host/tests/Security/SecurityHeadersTest.php), [`csp.spec.ts`](../tests/e2e/csp.spec.ts),
[`SecurityHeadersListener.php`](../test-host/src/EventListener/SecurityHeadersListener.php).

## Production boot and route trust boundaries

**Catches:** an accidental public deployment of the dynamic fixture, a new route whose exposure was never decided,
a read-only route accepting another method, or a public POST route with no named CSRF mechanism.

The test host's kernel refuses production without an explicit opt-in and a unique secret. A kernel test tries the unsafe
combinations and a real production boot. A second test reads the compiled route collection: every app controller's
route carries one reviewed category, and its methods and CSRF mechanism agree with that category. The categories and
the limit of the production opt-in are in [`TEST-HOST-SECURITY.md`](TEST-HOST-SECURITY.md).

Here: [`ProductionConfigurationTest.php`](../test-host/tests/Security/ProductionConfigurationTest.php),
[`RouteSecurityTest.php`](../test-host/tests/Security/RouteSecurityTest.php).

## The production image

**Catches:** a production image (`test-host/Dockerfile`, target `frankenphp_prod`) that no longer builds, boots without
the opt-in, bakes a secret, ships a development package or Xdebug, or cannot serve the lab index, the layout
fixture's pages and the recipe previews.

CI and the release checks build the `frankenphp_prod` target for linux/amd64. The
[image harness](../tools/tests/prod-image.sh) checks the opt-in and secret, health, PHP extensions,
server root and locked runtime dependencies, and in a running container the lab index, the forms page, the
layout fixture's pages and the recipe previews. It also checks the image excludes the website source.
The website's own tests exercise its guides, catalog, HTML, Markdown and discovery
metadata against the generated static files.

The build context is the repository, read through `test-host/Dockerfile.dockerignore` alone, an allow-list at every level:
the recipes' sources and READMEs, the shared kit reader, `tools/sync-test-host`, and from `test-host/`
only the twelve entries the build and the pages use. Three rules keep it tight, each stated in the file: a re-include
below the root starts with a letter or a digit (`![a-z0-9]*/…`, never `!*/…`, which once took `.git/config`); every
exclusion names the directory and everything below it (`x` and `x/**`), since a file is judged by the last pattern
matching its own path; and `test-host/` is admitted entry by entry (`!test-host/<entry>`), so a developer's secrets key, local
env file or editor folder stays out. The context check admits `tools/sync-test-host` and `tools/kit/KitReader.php`,
verifies the expected test-host files and detects leaked repository metadata, website sources, guide files,
tests and machine-local files. It records whether the checkout is a clone or a linked worktree. A clone lets
the harness inspect a real `.git/` directory. Every file in the
context must be tracked by git or be a copy `tools/sync-test-host` writes. CI builds from a clone, which holds only tracked
files; a developer's checkout can hold local files inside the admitted directories (a `config/packages/local.yaml`, a
file a global gitignore hides), and the image copies those directories whole. Build it by hand from a clean clone, or
run the context check first: `tools/tests/prod-image.sh no-such-image` checks the context without building.

What the build downloads is pinned but not all verified: the importmap packages by version, not by a content hash;
the Tailwind standalone binary by version, its checksum verified only when its release publishes one. The dev image's
build downloads the same, with the same exposure.

For CI lane triggers, registry cache policy, and three-way workflow parity (`tools/tests/test_prod_image_workflow.py`),
see [CI and workflows](CI.md#build-cache-and-static-outputs).

## Accessibility

The runtime accessibility suite checks serious and critical axe violations on the forms and lab routes (the layout
fixture's pages among them) and in each recipe preview in both themes. Component specs also check states reached
by opening, focusing, invalidating or selecting a widget.

One helper owns the scan, the policy and the report; the spec drives the state and keeps its own expectations of it.
The policy is explicit at each call: `serious` fails on serious and critical violations, `all` on any, and `include`
or `exclude` scope the scan. Each violation is reported as `<rule> (<impact>): <targets>`. The scan waits for the
page's running animations to finish first, so a color transition the spec started (a tab's fill on selection) is
read at its end, not half-way; endless and paused ones are not awaited. A whole-page scan first waits for the
widgets to mount, every controller named in a `data-controller` connected (`controllersConnected`, lazy ones
loaded), so it reads what the controllers render, not the server's markup before them.

[Website browser checks](../website/tests/browser/website.spec.ts) scan the generated index, guides and
`/r/` recipe pages at 320 px, verify the preview URLs and exclude iframe contents from axe.
[Runtime scans](../tests/e2e/a11y.spec.ts) exercise the rendered examples under `/preview/` in both themes.
The layout fixture's pages are lab pages and are scanned with them; its 404 page is left to `lab.layouts.spec.ts`,
which checks it with axe.

The scan runs axe in the page itself (`setLegacyMode()` of the axe-core Playwright package), not its default of a partial
run in each frame finished in a blank page of its own, which injects axe a second time and opens a page per scan. Both
give the same result lists, rule for rule and node for node: compared on every page `a11y.spec.ts` scans (in
Chromium, its only engine) and on every other `expectA11y` call in Chromium, Firefox and WebKit. It is safe because
every frame of the test host has the test host's origin. Legacy mode does not scan a cross-origin frame: a page with one that
must be scanned (an embed from another origin) needs the default mode back for that scan.

```ts
await controllersConnected(page);                                                  // the widgets mounted
await expectA11y(page, { impact: 'serious', exclude: 'iframe' });                 // a whole page, its previews scanned on their own
await menu(page).click();                                                          // the spec drives the state
await expectA11y(page, { impact: 'all', include: '#drawer-lab-mobile-nav' }, 'open'); // the component's own markup
```

Here: [`fixtures.ts`](../tests/e2e/fixtures.ts) (`expectA11y`, `controllersConnected`), [`a11y.spec.ts`](../tests/e2e/a11y.spec.ts) (every page),
[`lab-pages.json`](../tests/e2e/lab-pages.json) (the lab URLs the spec scans),
[`LabPageInventoryTest`](../test-host/tests/Functional/LabPageInventoryTest.php) (checks the list against Symfony's registered lab routes),
and the specs of the dropzone, editor, markdown-editor, forms, lab.layouts, lab.side-nav, lab.section-nav, lab.mobile-nav
and lab.nav-menu.

## The install itself

**Catches:** what only a new project shows: a missing dependency, a Flex recipe that changes a file, PHP copied into
`src/` that does not boot.

The host check creates a fresh Symfony 7.4 app, installs the kit from the last commit's archive, and runs the full
HTTP scenario. The CI Docker check starts a fresh Symfony Docker project on Symfony 8.1, downloads the kit from
GitHub, and exercises the installed dashboard, its JavaScript assets, the signup form, and a Live action over HTTPS
after restarting the workers. Both follow the installer's Composer and Chart AssetMapper instructions. Run the Docker
script without `--smoke` for the full HTTP scenario, as the release publication workflow does before tagging.

Here: [`fresh-install.sh`](../tools/tests/fresh-install.sh), [`docker-install.sh`](../tools/tests/docker-install.sh),
their shared steps [`install-scenario.sh`](../tools/tests/install-scenario.sh),
[`check-fresh-app.sh`](../tools/tests/check-fresh-app.sh).

## Repository security policy

These controls govern contributions and publication to UXor. Applications using the kit retain their own
repository policies; the product's component-security contracts still apply.

**Catches:** a mutable external Action, privileged pull-request workflow, broad workflow permission, remote shell pipe,
new executable rendering sink, tracked dependency or build output, stale supported-version table, or removal of the
repository's ownership and agent-safety rules.

`tools/security_policy.py` runs in the always-on *Tool tests* checks (the *Quick checks* job). Its rendering-sink manifest names the exact line
shape, expected count and reason for every accepted Twig raw output and DOM HTML write in installed recipe code, plus
the dynamic test host's trusted preview boundary. A new or moved sink fails until its data flow and reason are reviewed;
the manifest is an inventory, not a sanitizer. Unit cases plant each class of failure. CODEOWNERS protects the tool,
manifest, tests, workflows and agent rules when the branch ruleset requires code-owner approval.

Here: [`security_policy.py`](../tools/security_policy.py),
[`workflow_yaml.py`](../tools/lib/workflow_yaml.py), [`js_ast.py`](../tools/lib/js_ast.py),
[`php-sinks.php`](../tools/lib/php-sinks.php), [`security-sinks.json`](../tools/security-sinks.json),
[`test_security_policy.py`](../tools/tests/test_security_policy.py), [`witnesses.py`](../tools/tests/witnesses.py),
[`AGENT-ASSURANCE.md`](AGENT-ASSURANCE.md). For dependency audits (`audit.yml`) and locked vs. moving CI inputs, see
[CI and workflows](CI.md#locked-and-moving-lanes).

## One place for shared code

**Catches:** a recipe that copies logic another recipe already has (the Turbo checks, the current link, the positioning,
native `<dialog>` transitions, or attribute/URL sanitization) instead of importing the shared recipe (`dialog`,
`floating`, `navigation`, `turbo`, or `attributes`), so a fix lands in one copy and not the others.

`tools/js_duplication.py` reads every recipe's JavaScript, comments and spacing left out, and counts the lines of each
run of 40 tokens or more found in two places, in two recipes or twice in one. The total must stay within its `BUDGET`,
the level the kit is at; the copies left are listed by `python3 -I -S -B tools/js_duplication.py`. A name a shared module exports
(`isPromotedFrameCache`) declared in another file fails too: a helper that short is under 40 tokens. The cases, and the
kit with a copy of `markCurrentLinks()` pasted into a controller (red), are in `tools/tests/test_js_duplication.py`, which
*Tool tests* runs on every push. No behavior change comes with a move onto a shared module: the recipes' specs, the lab
specs and the counts pass unchanged.

On the template and manifest side, [`tools/recipe_contracts.py`](../tools/recipe_contracts.py) (tested by
[`tools/tests/test_recipe_contracts.py`](../tools/tests/test_recipe_contracts.py) in *Tool tests*) verifies direct
`dependencies.recipe` and `dependencies.composer` completeness (including `attributes` when templates call
`uxor_safe_attributes` or `uxor_safe_url`), valid prop/CVA/boolean bindings, `same_origin` POST `<form>` actions, and
template invariants.

Here: [`js_duplication.py`](../tools/js_duplication.py), [`test_js_duplication.py`](../tools/tests/test_js_duplication.py),
[`recipe_imports.py`](../tools/recipe_imports.py) (checking that each recipe installs the shared JS module it
imports, including `dialog`), [`recipe_contracts.py`](../tools/recipe_contracts.py) /
[`test_recipe_contracts.py`](../tools/tests/test_recipe_contracts.py) (checking direct template, `attributes`, and
manifest contracts), and [`TwigAstContractAnalyzer.php`](../test-host/tests/Contract/TwigAstContractAnalyzer.php) /
[`TwigAstContractTest.php`](../test-host/tests/Contract/TwigAstContractTest.php) (real Twig AST verification).

## Fault catalog

**Catches:** a cleanup of the tests (a helper moved into a shared module, a loop turned into a driver) that quietly
stops a test from failing: green before and after proves nothing about what the tests still detect.

A cleanup is accepted when the same planted faults fail the same tests, by title, before and after it, and no test
fails without them. [The fault catalog](../tools/planted-faults.json) records each edit and the marker to look for
in a rendered page or its imported controller. Add `--baseline` to run the same specs on the unmodified revision and confirm the marker is absent.

From a UXor checkout, select a committed revision with `--ref` (default `HEAD`). The runner prepares a temporary
clone with the test host's Composer dependencies, syncs the recipes and starts a PHP server on its own loopback port.
It checks the served marker before starting the selected Playwright tests. Without `--judge`, the test command returns
Playwright's exit status and prints the failing titles. Pass `--judge` to run Playwright with JSON reporting and
classify the outcome against the catalog entry's `expect` clause (`detected`, `survived`, `empty_selection`,
`unrelated_failure`, `baseline_passed`, or `baseline_failed`), exiting `0` only on `detected` (or `baseline_passed`
with `--baseline`). The original checkout and its running test host stay available throughout.
The temporary clone is removed after success, failure or Ctrl-C.

```sh
python3 -I -S -B tools/plant-fault.py --list
python3 -I -S -B tools/plant-fault.py calendar-silent-removal --confirm-only
python3 -I -S -B tools/plant-fault.py calendar-silent-removal --ref HEAD -- tests/e2e/calendar.spec.ts --project=smoke --retries=0
python3 -I -S -B tools/plant-fault.py copy-button-stale-fallback --judge --ref HEAD -- tests/e2e/examples/recipes/copy-button.copy-button.spec.ts --project=examples --workers=1 --retries=0
```

[The fault catalog](../tools/planted-faults.json) covers calendar picking and change events, dropzone remove labels,
popover Escape focus, Turbo Frame and Live data-table status/selection/pagination, dropdown listener teardown, modal and
drawer top-layer state, first-paint theme setup, layout permanence/tracking, `CopyButton` stale fallback suppression,
and `DialogController` stream replacement rebinding. Each entry's schema and marker are validated by
`tools/tests/test_planted_faults.py`.

## Browsers

**Catches:** a controller that works only in Chromium (an event order, a focus rule, an API another engine lacks or
implements differently), and a test that passes only there.

Chromium runs every test; Firefox and WebKit run every behavior test, without the screenshot comparisons and without
the broad axe scans of `a11y.spec.ts`. Component-specific scans can still run in every engine.
Playwright uses two projects per browser. Chromium has `smoke` for Toolkit behavior and labs, the layout fixture
among them, and `examples` for Toolkit recipe previews, recipe specs and the layout fixture's page screenshots.
Firefox appends `-firefox` to those names and WebKit appends `-webkit`.
The static recipe previews are checked in the *Runtime export* lane of *Kit PHP and Runtime export*. The documentation website has its own checks
under `website/`. A test that compares
pixels, with a baseline or two screenshots with each other, is tagged `@screenshot` (`screenshotAnnotation()` in
`tests/e2e/examples/fixtures.ts` tags every baseline test, `testState()` included; `forms.spec.ts`' parity test and
`baselines.spec.ts` carry the tag themselves), and the Firefox and WebKit projects leave it out (`grepInvert`). The
baselines are Chromium's, rendered in UXor's pinned Playwright image. A new screenshot test takes the tag: without it,
the other engines compare it with a baseline that is not theirs (`examples-*`) or that does not exist (`smoke-*`), and
fail.

For CI sharding, targeted vs. full browser selection, `ENGINES_ON` scheduling, build caches, the temporary Firefox
override, and reading Playwright CI summaries, see [CI and workflows](CI.md#browsers-and-shard-balance).

`PW_SCREENSHOTS=all` turns the Firefox and WebKit projects around: they run the tagged `@screenshot` tests only,
compared with the Chromium baselines, to report how far the other engines render from them. Any difference fails that
run, so run it apart from behavior tests and never gate on it (`updateSnapshots: 'none'`).

### Worker budget

Locally against the Docker test host, run `TEST_HOST_URL=https://localhost npx playwright test --workers=2`, matching
CI's two-worker budget per 4-vCPU runner (leaving headroom for FrankenPHP and the browser server; see
[CI and workflows](CI.md#browsers-and-shard-balance) and [Setup](../CONTRIBUTING.md#setup) for custom
ports and project names). Keep Xdebug off: `develop` mode's 512-frame stack limit aborts deep Twig renders with HTTP
500 (CI pins `XDEBUG_MODE: 'off'`). Check the running container's Xdebug mode from `test-host/`:

```bash
docker compose exec php php -r 'echo json_encode(xdebug_info("mode"));'   # [] when off, ["develop"] when develop is on
```

What differs between the engines, met so far, and how the kit and the suite stay portable:

- **A click whose target changes under the pointer:** WebKit fires no `click` when the text node under the pointer is
  replaced between `mousedown` and `mouseup`. The calendar re-rendered every day's number on focus (`trackFocus`), so
  a click on a day without the focus selected nothing; it now writes a number only when it changes. A controller that
  re-renders on `focusin` or `mousedown` leaves the clicked element's content alone.
- **A ResizeObserver whose callback resizes what it observes** ends with *ResizeObserver loop completed with
  undelivered notifications*, which WebKit reports as a page error. `side-nav` handles a resize in the next frame
  (`requestAnimationFrame`, cancelled in `disconnect()`).
- **A morph moving an open `<dialog>`:** Live's morph moves nodes with `moveBefore` where the engine has it (Chromium,
  Firefox), which keeps a modal in the top layer; WebKit has none, so the moved dialog stays open but is no longer
  modal. `modal` marks the dialog it showed with a property of the dialog itself (no module state) and shows that
  same element as a modal again, while Turbo's copy of a page, whose clones copy attributes but not properties, still
  connects closed (`lab.live-modal.spec.ts`).
- **The scroll event of a Turbo visit** comes with the next frame; WebKit can dispatch it after a Back sent at once,
  and Turbo then records 0 as the restored page's position. A test that goes Back to check the restored scroll waits
  two frames after the visit first (`lab.layouts.spec.ts`).
- **A full load (reload, `goto`) while the document still runs a fetch:** WebKit rejects the fetch (`TypeError: Load
  failed`, *due to access control checks*); Turbo's prefetch of a link under the pointer rethrows it, unhandled.
  Chromium drops the document without rejecting; Firefox rejects Turbo's prefetch its own way (next item).
  `guardPage()` drops exactly those two messages, in WebKit only, and only from a full load's request until its
  document replaces the old one (`FETCH_CANCELLED_BY_UNLOAD`); a navigation that fails or leaves the document in place
  (a 204) ends that window. Anywhere else they fail the test: `smoke.spec.ts` ("the page guard") plants them during a
  full load, outside one and after a 204, in every engine.
- **A same-document navigation of a frame, under request interception:** Firefox cancels a frame's in-flight subresources
  (`NS_BINDING_ABORTED`) and requests them again when the frame runs `history.replaceState` while request interception is
  active. `guardPage()` excuses such a cancelled image only once the same URL, from the same frame and document, was
  requested again after it and received (*Every test: fail on what the user would not see*); `smoke.spec.ts` ("the page
  guard › a cancelled local subresource") covers the case.
- **A full load while Turbo's prefetch runs:** Firefox cancels the request (`NS_BINDING_ABORTED`) and rejects the
  fetch with a TypeError, *NetworkError when attempting to fetch resource.*, not an AbortError. Turbo 8.0.23 starts
  its prefetch from a timer with no catch (`PrefetchCache.putLater`) and rethrows all but an AbortError, so the page
  error is unhandled, reported before or after the full load's request. A library behavior, not the kit's: the
  error's stack is Turbo's (`perform`, from `putLater`'s timer). `guardPage()` drops that message in Firefox only,
  thrown from there, when it is the end of Turbo's own request: as it is thrown, no prefetch request still runs and the
  last one to end failed as cancelled, on the document on screen (after its last commit), paired with no other error;
  then a full load follows, a main-frame navigation request after that commit and the document it commits
  (`PREFETCH_CANCELLED_BY_UNLOAD`). The cancel and the error can come before or after the load's request, so the rule
  asks only for the load somewhere after the last commit. Firefox also cancels the prefetch, with the same error, on a
  navigation answered 204 and on `window.stop()`: the document stays, so those are reported. `smoke.spec.ts` ("the
  page guard") holds a real prefetch and leaves with `goto`: nothing reported, in every engine. It reports the same
  message thrown by the page outside a full load, or during one by a fetch like Turbo's; thrown by Turbo's prefetch
  failing with no cancellation, after a full load cancelled another prefetch request, or after the page cancelled a
  prefetch request of its own; and Turbo's prefetch cancelled by a 204 or by `window.stop()`.

- **A cancelled request** fails with `net::ERR_ABORTED` in Chromium, `NS_BINDING_ABORTED` in Firefox, `Load request
  cancelled` in WebKit: `allowCancelledRequest` accepts each engine's own text (`CANCELLED` in `tests/e2e/fixtures.ts`),
  still for that exact request only.
- **A response rewritten by the test** (`route.fetch()`, then `route.fulfill()` with a changed body): Firefox asks for
  `zstd`, which Playwright does not decode, so `response.text()` is the compressed bytes and the page renders them.
  Fetch it with `accept-encoding: identity` (`lab.layouts.spec.ts`, the tracked importmap test).
- **A constructed `ClipboardEvent`** gets an empty `clipboardData` of Firefox's own, whatever its init passes: a paste
  sets the data as the event's own property (`editor.spec.ts`, `paste()`).
- **Leaving a page while it loads a lazy controller** cancels the module's request; Firefox also rejects the import,
  which the Stimulus loader logs as a console error. A test that leaves a page right after an assertion waits for what
  the page loads first (`lab.layouts.spec.ts`, the flash messages test: the login form's `csrf-protection` module, read
  from Resource Timing).

- **An axe scan takes longer in Firefox and WebKit** (2-5 s for a recipe's page, 13-18 s for `/lab/value-matrix` in
  every engine, several times that on a loaded machine). A test that scans a heavy page, or scans several times, says
  so with `test.slow()` and the reason (`a11y.spec.ts` for the value matrix, `markdown-editor.spec.ts`' four scans)
  rather than running out of its 30 s budget mid-step.

Run all Firefox projects with `npx playwright test --project=smoke-firefox --project=examples-firefox`.

## Release checks

**Catches:** what one run of the tier 1 specs cannot show: a step that got slower, a controller that leaves its page
alive after `disconnect()` (one visit hides it, fifty show it), a transition that only holds on a fast desktop, a
query string, a Live prop value or a form post that makes the server fail or echo markup, a sequence of clicks, keys,
Back, Forward and theme switches that throws or connects a controller twice, a sanitizer whose output changes when
sanitized again, an overlay or an editor that breaks in the dark theme. Tier 3 release verification runs Chromium for
`release`, `release-dark`, and `release-harsh` (alongside cross-browser Firefox/WebKit and `frankenphp_prod` on release
PRs); see [CI and workflows — Release checks](CI.md#release-checks-workflow) for workflow triggers, frozen-SHA
trust boundaries, parallel lane contracts, and daily issue handling.

The layout fixture's timing scenario opens Settings through the keyboard, including after a warm-up has left it open
(the branch wrapper intentionally rejects pointer clicks), with individual actions capped at 10 s and navigations at
30 s. CI's ordinary browser job never runs the release projects: they exist only when `RELEASE_CHECKS=1` is set, and
`smoke` ignores `release.*.spec.ts`.

| Group | Where | What it checks |
|---|---|---|
| Timings | [`release.timings.spec.ts`](../tests/e2e/release.timings.spec.ts) | The key transitions of the data table in a frame and in Live (sort, page, filter), the editor (typing, bold), the Markdown editor (typing, the preview), the forms page (an invalid submit) and the layout fixture (a Turbo visit from the app layout to the settings and Back), each run 5 times on a fresh page, timed by the interaction-count harness (`trackCounts().time()`, [`counts.ts`](../tests/e2e/counts.ts)): the duration until the update it waits for has landed, the longest interaction (INP), the total blocking time, and Chromium's style, layout and script time over the step |
| Long session | [`release.long-session.spec.ts`](../tests/e2e/release.long-session.spec.ts) | 50 Turbo visits and Backs across eight lab and form pages in one document; then, after the caches are dropped and a forced collection, `Memory.getDOMCounters` (documents, nodes, listeners) and the JS heap back at their level after two warm-up rounds, within the tolerance the spec states, the numbers in its `long-session` annotation |
| Harsh conditions | the `release-harsh` project | The data tables, the editor, the date picker, the autocomplete and the chart specs again, with the CPU 4 times slower (`Emulation.setCPUThrottlingRate`), DevTools' "Slow 4G" network and a phone's viewport (`harshConditions`, [`fixtures.ts`](../tests/e2e/fixtures.ts)): their behavior holds |
| Wide matrices | the `release-dark` project | The overlay specs (dropdown, modal, drawer, popover, tooltip, their Live labs) and the editor specs again in the dark theme; `smoke` runs them in the light one |
| Fuzzing | [`release.fuzz.spec.ts`](../tests/e2e/release.fuzz.spec.ts) | Seeded, 30 s per target (`FUZZ_BUDGET_MS`). Random query strings on the data table pages and random values for the Live data table's writable props, sent as the live controller sends them; random form posts on `/forms` and the lab's POST forms (long strings, unicode, markup, arrays where a value is expected, fields left out; the CSRF field kept, and one post in three through the page's own form in the browser): no 5xx, no slow answer, no injected element or handler, no CSP violation or console error. UI runs on the lab pages: random clicks (on controls and links that stay in the lab), keys, Back, Forward, the theme toggle and the system theme, each followed by a wait for the page to settle: no console or page error, and one Stimulus controller per element and identifier |
| Properties | [`test-host/tests/Property/`](../test-host/tests/Property/) (`--group property`) | `TableQuery::fromValues()` on any values and any table: the offset stays below `maxRows()`; the editor's HTML policy and the Markdown renderer on random hostile markup: no `<script>`, `on*` attribute or unsafe link, and the output is stable when sanitized again. CI runs them with a fixed seed and 300 runs; the release checks with a random seed and 2000 |

The release checks are selected by file and project, never by a Playwright tag: a tag starts with an at-sign, and
that text, copied into a commit message or a pull request, reads as a GitHub account reference (`CONTRIBUTING.md`,
*Commits and pull requests*). No release project compares screenshots: the baselines are the light theme's, at desktop
and example sizes. The monthly job's coverage run, like CI, has no release project to run.

**Report only, for now.** The timings never fail a run: each timed step's metrics are printed against
[`tests/perf/baseline.json`](../tests/perf/baseline.json) in the job summary
([`tools/ci/release_timings.py`](../tools/ci/release_timings.py)) until per-metric tolerances are configured. A
behavior assertion, a leak counter over its tolerance, or a fuzzing or property failure fails the run as any test does.
`main`'s ruleset requires *Release checks* on every release pull request. A recorded baseline comes only
from a run whose tests, properties and evidence all passed, and `--record` refuses a partial run (a step with fewer
than 5 runs, or a step of the baseline not timed, whatever harness recorded it) and writes nothing.

A malformed form post (an array where the controller reads a string) is a 400, answered with Symfony's error page,
whose inline styles the test host's policy blocks: the form fuzzing checks markup and the CSP on the answers the app renders
(a 2xx, a redirect, the form's 422) and the status alone on the others; the browser gets a 400's status with an empty
page.

**Replaying.** Fuzzing and the properties print their seed: `RELEASE_CHECKS=1 SEED=<seed> npx playwright test tests/e2e/release.fuzz.spec.ts --project=release`
or `SEED=<seed> PROPERTY_RUNS=2000 bin/phpunit --group property` (in `test-host/`) runs the same values again. A failure
found becomes a tier 1 test once fixed (the first: `EditorHtmlPolicyTest`'s "a heading in an unwrapped block in a
heading", from `MarkupPropertyTest`).

**The long session in this test host.** The test host runs Symfony's dev environment, where Stimulus logs every connect with its
element; with the console recorded, as Playwright records it, each logged element keeps its detached page alive. The
spec turns Stimulus' debug log off and discards the console's messages before each reading, so it measures what the
page keeps. Before running, the spec probes `Memory.prepareForLeakDetection` in a separate browser context and falls
back to `Memory.simulatePressureNotification` (followed by forced collections and counter assertions) when the browser
build rejects or crashes the probe, recording the selected mode in its annotation (`tests/e2e/leak-detector.test.mjs`).

**Locally**, with the test host up (`TEST_HOST_URL=https://localhost` for the Docker test host):

```sh
RELEASE_CHECKS=1 npx playwright test --project=release --project=release-dark --project=release-harsh --workers=1   # every release check locally, serially; CI uses three isolated lanes
RELEASE_CHECKS=1 npx playwright test tests/e2e/release.long-session.spec.ts --project=release
RELEASE_CHECKS=1 FUZZ_BUDGET_MS=60000 npx playwright test tests/e2e/release.fuzz.spec.ts --project=release
(cd test-host && SEED=$RANDOM PROPERTY_RUNS=2000 bin/phpunit --group property)
# the timings against the baseline, and a baseline recorded from them (one worker: the timings are the point)
RELEASE_CHECKS=1 PLAYWRIGHT_JSON_OUTPUT_NAME=test-results/timings.json npx playwright test tests/e2e/release.timings.spec.ts --project=release --workers=1 --reporter=json
python3 -I -S -B tools/ci/release_timings.py --baseline tests/perf/baseline.json test-results/timings.json
python3 -I -S -B tools/ci/release_timings.py --record tests/perf/baseline.json --commit "$(git rev-parse HEAD)" test-results/timings.json
```

**Recording a baseline.** Run the workflow by hand on `dev` with `record` checked: the `release-baseline` artifact is
the run's timings as a `baseline.json` (per step and metric, INP included, the median and the spread of the runs, with
the commit, the date and the timing harness). It replaces `tests/perf/baseline.json` through a pull request that shows the
old and new numbers (the report of that run, which compares them). A baseline of another timing harness (`HARNESS` in
`tools/ci/release_timings.py`, raised whenever a metric starts measuring something else) is not compared with: the
report says to record it again.

## Mocked provider authentication

**Catches:** a sign-in fixture that bypasses the installed callback or only renders a public dashboard, a
provider handoff accidentally fetched by Turbo, a lost protected-page destination, or an expired session trapped
inside a Frame.

The OAuth fixture uses a dedicated firewall and session-backed example account store. A local consent page creates a
one-use provider grant bound to the verifier, nonce and callback. The actual OAuthClient, controller and authenticator
consume it and establish Symfony's session; a subsequent protected request forces the configured user provider to
reload the user. Adapter tests separately run real League code exchanges through mocked HTTP and real signed Google
JWTs. No browser acceptance journey calls loginUser or treats an arbitrary callback query as an identity.

A local mock must not send a token HTTP request back into the same single-process PHP test server: that deadlocks.
Keep local browser consent and substitute the remote transport or provider boundary. Use the existing markDocument
helper to establish the full handoff and later retained-document Turbo visit. Clearing real session cookies before a
protected Frame request proves authentication recovery without fabricating a login response. The detailed callback
validation matrix stays in PHPUnit; browser tests own the observable journeys.

Here: `test-host/tests/OAuth/ProviderTest.php`, `test-host/tests/OAuth/OAuthFlowTest.php` and `tests/e2e/oauth.spec.ts`.

The shared fresh-install scenario also installs `oauth`, then binds a disposable application's own user/store and
provider fixture. The smoke check starts from an anonymous protected request, follows the installed start and callback
routes, checks the exact saved query string, and makes a separate protected request to prove user-provider refresh.
Both existing install lanes run these checks; no additional CI job or duplicated callback matrix is needed.
