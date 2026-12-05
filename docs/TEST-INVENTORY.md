# Test inventory: states, transitions and the specs covering them

_2026-10-08. Step 3 of [`PLAN-test-tiers.md`](PLAN-test-tiers.md): the suite-wide coverage map. Per recipe with
behavior, its states, the transitions it must survive, and the test that establishes each, or a gap. Built from the
controllers, the lab pages and the specs on `dev` (`a3f37dd`), not from their titles alone. A pull request that adds,
moves or removes coverage updates the rows it touches, and its own coverage map (the pull request template) says so.
`node tools/test-inventory.mjs` fails when a spec of `tests/e2e/` or a PHPUnit class of `demo/tests/` is cited nowhere._

## How to read it

- **Specs** are named by file without `.spec.ts`: `lab.popover` is `tests/e2e/lab.popover.spec.ts`; a recipe's own
  spec (`<recipe>/tests/*.spec.ts`, run as `tests/e2e/examples/recipes/`) is `recipe:<name>`; the interaction
  screenshots of `tests/e2e/examples/fixtures.ts` (`testState`) are `shot:<recipe>`. PHPUnit names refer to classes
  in `demo/tests/` or `website/tests/`.
- **Scope:** unit, Twig or Live component (PHPUnit with the UX helpers), functional (`WebTestCase`), E2E lab
  (`/lab/*`, the layout fixture under `/lab/layouts` included), Toolkit previews and forms (`/preview/*`, `/forms`),
  static website and screenshot.
- **Browsers:** the Toolkit projects (`smoke`, `examples`) cover labs, the layout fixture and previews. CI selects
  the Chromium jobs whose inputs changed. It runs them in
  Firefox and WebKit on `dev`'s daily run when `dev` changed since their last pass, on every push to `main`, in a
  manual run with *engines* and before a release (*Release checks* requires their pass on the head): not before a
  branch merges, a trial set by `ENGINES_ON` in `ci.yml` ([`TESTING.md`](TESTING.md), *Browsers*). Many behavior tests run in all three engines. The screenshot comparisons (`shot:<recipe>`, `examples/examples`, `examples/pages`, `baselines`,
  `forms` "rows rendered by the form theme look like the hand-written components"): tagged `@screenshot`, they run in
  Chromium only, against its baselines. The broad axe scans and engine-specific cases follow the project configuration ([`TESTING.md`](TESTING.md), *Browsers*).
- **Cells:** a spec name means covered there; **G*n*** is a gap, ranked at the end; `·` means the transition cannot
  affect the recipe (no state it would lose, or the recipe never sits where it happens); `css` means the theme changes
  only CSS variables, so the screenshots of both themes cover the end states and nothing runs in between; **T2**,
  **T3** mean the check belongs to tier 2 (counts) or tier 3 (release checks) of the plan, not to tier 1.
- **Code coverage** is not tracked here: the monthly job reports the recipes' PHP lines and surviving mutants, and
  the controllers' JS lines with the methods no test runs ([`TESTING.md`](TESTING.md), *Monthly job*). A method it
  lists as never run is a candidate gap for this file, checked against the behavior before a row changes.

## Which recipes are here

A recipe is in the matrix when one of these holds (found with `*/assets/controllers/*_controller.js`, a grep of
the recipes' templates and PHP for `data-controller`, `symfony--ux-*`, `AsLiveComponent`, `data-turbo*`,
`turbo-frame` and `turbo-stream`):

1. **It ships a Stimulus controller:** alert, autocomplete (`autocomplete_sync`), avatar, calendar (with `calendar_display`), chart, data-table, data-table-live, date-picker, drawer,
   dropdown, dropzone (`dropzone_assist`), editor, layouts (`form_reset`), markdown-editor, mobile-nav, modal (`flowbite_modal`), nav-menu,
   navbar, popover, section-nav, side-nav, sidebar, tabs, theme-toggle, toast, tooltip. `tools/test-inventory.mjs`
   (CI's *Contrast*) fails when one has no row in the matrix.
2. **It wires a Symfony UX controller:** autocomplete (and form-theme's `AutocompleteType` rows), chart (UX Chart.js),
   dropzone (UX Dropzone).
3. **It is a Live Component:** data-table-live, markdown-editor.
4. **Its markup carries Turbo behavior:** data-table (a `<turbo-frame>` with `data-turbo-action="advance"`), layouts
   (`data-turbo-permanent` sidebar and toast region, `data-turbo-track`, the inline theme script), sidebar and toast
   (`data-turbo-permanent`, the toast's Stream template), oauth-provider-button and connected-accounts
   (`data-turbo="false"` native provider links and POST connection forms); social-login composes the provider links.

Left out, with where their guarantees live: the presentational recipes (badge, button, card, table, …) and theme
(CSS only): screenshots of every README example in both themes (`examples/examples`), axe on every example in both
themes (`a11y`), axe on each generated `/r/` page (`website/tests/browser/website.spec.ts`), hostile props (`hostile-props`), markup snapshots for Badge and Breadcrumb only
(`demo/tests/Twig/ComponentsTest.php`), the Button keyboard focus outline at 3:1 or more against what it touches, every
variant in both themes (`button-focus`). Pagination: links only, its frame behavior is the data table's. The blocks
(login, signup, forgot-password, settings-profile, not-found, dashboard-home): server flows in `lab.layouts` (E2E demo),
on the layout fixture's pages.
form-theme: `forms` (rows match the hand-written components in both themes, server errors, the date picker and
Dropzone opt-ins). input, select (CSS only): `forms` "every Input pads its text the same, with or without a type",
"a Select's text stops before its chevron" (ltr and rtl), "a multiple Select shows no chevron and no option cut at the
bottom".

The website browser checks (`website/tests/browser/website.spec.ts`) exercise the generated homepage,
guides and recipe pages, including narrow layouts, navigation, accessible names and example links.
The layout fixture's tests (`lab.layouts`) exercise the page layouts and their blocks as full pages.
`DemoExportTest` checks that the exported previews are not indexed.

The demo itself has an executable deployment contract outside the recipe matrix:
`ProductionConfigurationTest` refuses an accidental production boot and proves a deliberate one has no development
toolkit or profiler; `RouteSecurityTest` requires every app route to declare its trust category, allowed methods and,
for a public POST route, its CSRF mechanism, and checks that `/` redirects to the lab index ([`DEMO-SECURITY.md`](DEMO-SECURITY.md)).

## The matrix: common transitions

Columns are the plan's transitions. **Back** is a restoration visit from Turbo's cached copy; **Back, slow** is the
same with page two's stylesheet held until Turbo has copied the page, so the copy comes before the controllers disconnect (the order
production gives; `lab.turbo-restore`); **N visits** is "repeated visits leave one instance", today shown by its
effect (one change per pick, one toggle per click) and element counts, a Stimulus instance count from tier 2 on. A `·` means
the transition cannot change the recipe's state, not that it is untested. **Frame, advance** is a frame beside the
recipe whose visit is promoted to history, then Back and Forward (lab.value-matrix's `frame-advance` column for the
widgets it holds). data-table-live's cell is n/a there: a frame beside it whose visits are promoted to history writes
its own URL over the one the Live table wrote, two owners of one URL that no recipe documents.

| Recipe | Back | Back, slow | Forward | N visits | Permanent | Frame reload | Frame, advance | Stream replace/update | Live re-render | Theme switch | System theme |
|---|---|---|---|---|---|---|---|---|---|---|---|
| theme-toggle | theme-toggle | · | lab.value-matrix | T2 | · | · | · | · | · | theme-toggle | theme-toggle |
| layouts | lab.layouts, lab.form-back, lab.data-table-back, lab.value-matrix | · | lab.value-matrix | · | lab.turbo-nav, lab.layouts | · | · | lab.turbo-nav | · | csp (first paint) | css |
| oauth-provider-button, social-login, connected-accounts | · | · | · | · | · | · | · | · | · | css | css |
| sidebar, navbar | lab.turbo-nav | · | lab.turbo-nav | T2 | lab.turbo-nav | · | · | · | · | css | · |
| side-nav | lab.side-nav | · | lab.side-nav | lab.side-nav | lab.side-nav | · | · | · | · | lab.side-nav (on load) | css |
| mobile-nav | lab.mobile-nav | · | lab.mobile-nav | lab.mobile-nav | G10 | · | G10 | · | · | css | · |
| nav-menu | lab.nav-menu | · | lab.nav-menu | lab.nav-menu | lab.nav-menu | · | G10 | · | · | css | · |
| toast | lab.turbo-restore, lab.layouts | · | G10 | · | lab.turbo-stream-toast, lab.turbo-restore | · | lab.turbo-restore | lab.turbo-stream-toast, lab.turbo-nav | · | css | · |
| alert | G10 | · | · | · | · | · | · | G10 | G10 | css | · |
| avatar | avatar | · | · | · | · | · | · | · | · | · | · |
| tabs | lab.section-nav, lab.value-matrix | · | lab.section-nav, lab.value-matrix | lab.section-nav | lab.value-matrix | lab.value-matrix | lab.value-matrix | lab.value-matrix (removing the selected tab: lab.section-nav) | lab.value-matrix | css | · |
| section-nav | lab.section-nav | · | lab.section-nav | lab.section-nav | lab.section-nav | · | · | · | · | css | · |
| dropdown | lab.turbo-restore, lab.overlays | lab.turbo-restore, lab.overlays | lab.overlays | lab.overlays | lab.value-matrix | lab.turbo-frame-detail, lab.overlays | lab.turbo-restore, lab.overlays | lab.overlays | lab.value-matrix, lab.live-table | T3 | · |
| modal | lab.turbo-restore, lab.overlays | lab.turbo-restore, lab.overlays | lab.overlays | lab.overlays | lab.value-matrix | lab.overlays | lab.overlays | lab.overlays | lab.value-matrix, lab.live-modal | T3 | · |
| drawer | lab.turbo-restore, lab.overlays | lab.turbo-restore, lab.overlays | lab.overlays | lab.overlays | lab.value-matrix | lab.overlays | lab.overlays | lab.overlays | lab.value-matrix, lab.live-drawer | T3 | · |
| popover | lab.value-matrix, lab.popover | · | lab.value-matrix | lab.popover | lab.value-matrix | lab.popover | lab.popover, lab.value-matrix | lab.value-matrix | lab.value-matrix | T3 | · |
| tooltip | lab.turbo-restore, lab.tooltip | lab.turbo-restore | lab.tooltip | lab.tooltip | lab.tooltip | lab.tooltip | lab.tooltip | lab.tooltip | lab.live-table | T3 | lab.tooltip |
| calendar | lab.calendar, lab.value-matrix | · | lab.value-matrix | lab.calendar | lab.calendar | lab.calendar | lab.calendar, lab.value-matrix | lab.value-matrix | lab.calendar | css | · |
| date-picker | lab.value-matrix, lab.form-back | · | lab.value-matrix | lab.date-picker | lab.date-picker | lab.date-picker | lab.date-picker | lab.value-matrix | lab.date-picker | css | · |
| chart | lab.chart | · | G10 | lab.chart | lab.chart | lab.chart | lab.chart | lab.chart | lab.chart | lab.chart | G10 |
| dropzone | lab.dropzone, lab.value-matrix | · | lab.value-matrix | lab.dropzone | lab.value-matrix | lab.dropzone | lab.dropzone, lab.value-matrix | lab.dropzone | lab.dropzone | css | · |
| editor | lab.editor | · | lab.value-matrix | lab.editor | lab.value-matrix | lab.editor | lab.value-matrix | lab.value-matrix | lab.editor | css | · |
| markdown-editor | lab.value-matrix | · | lab.value-matrix | lab.markdown-editor | lab.value-matrix | lab.markdown-editor | lab.value-matrix | lab.value-matrix | markdown-editor | css | · |
| autocomplete | lab.autocomplete, lab.form-back, lab.value-matrix | · | lab.value-matrix | lab.autocomplete | lab.value-matrix | lab.value-matrix | lab.value-matrix | lab.value-matrix | lab.autocomplete, lab.value-matrix | T3 | · |
| data-table | lab.data-table-frame, lab.data-table-back, lab.data-table-interrupt | · | lab.data-table-frame, lab.data-table-back, lab.data-table-interrupt | lab.data-table-frame | · | lab.data-table-frame | lab.data-table-frame, lab.data-table-back, lab.data-table-interrupt | · | · | css | · |
| data-table-live | lab.data-table-back, lab.value-matrix | · | lab.value-matrix | lab.data-table-live | lab.value-matrix | lab.value-matrix | lab.value-matrix (n/a) | lab.value-matrix | lab.data-table-live | css | · |

"Back, slow" is `·` for the recipes whose cached copy does not depend on the disconnect order: they save their state
on `turbo:before-cache` (popover, date-picker, editor, markdown-editor; popover and date-picker also close a copy the
browser opened as it connects), on every change (side-nav, calendar's
inputs), or read it back on connect.

## The page guard (every test)

`guardPage()` in `tests/e2e/fixtures.ts` fails a test on what the user would not see; each of its exceptions is
calibrated with the real case and with one of its conditions missing ([`TESTING.md`](TESTING.md), *Every test*).

| Exception | Scope | Covered by |
|---|---|---|
| Requests leaving the demo: the route (`leavingTheDemo()`, a RegExp Playwright matches on its server) matches outside requests and escapes the demo address's RegExp characters. The demo's own URLs and in-browser blob and data URLs load directly. An outside image gets the placeholder, other outside requests fail, and the browser decodes an in-page blob image at its original size. A local answer of 400 or more, a local request that fails, and a Content Security Policy violation: reported | E2E | smoke "the page guard › requests and violations" (4 tests; the route's own check in the smoke project only) |
| Turbo's prefetch cancelled by a full load (WebKit's and Firefox's rejections) | E2E | smoke "the page guard" (its prefetch and full-load cases) |
| A local image the browser cancelled, then requested again from the same frame and document after the cancellation and received: excused (Firefox under request interception, the gallery's preview frames); never requested again, cancelled again, requested from another frame or by the frame's next document, received by a request already running, received before the cancellation, or a fetch: reported (Chromium and Firefox: WebKit reports no failure for an image load the page cancels). A stylesheet or a script stopped and requested again: reported, in every engine | E2E | smoke "the page guard › a cancelled local subresource" (8 tests), "the page guard › a cancelled local stylesheet or script" (2 tests). Found by the 320px tests of the gallery's `/r/social-login` and `/r/oauth-provider-button` in Firefox (17 of 40 runs failing before, 0 of 40 after), which moved with those pages to the static website, whose browser tests stub the preview frames (`website/tests/browser/website.spec.ts`) |

## Per recipe

Each table lists the recipe's own states and interactions, then the transitions above that need more than a cell.
Titles are quoted from the specs.

### theme-toggle (and the layouts' inline theme script)

States: system light or dark × no, light or dark choice saved; storage available or blocked; per state the `dark`
class at first paint and after, `aria-pressed`, the icon shown, the saved choice.

| Transition | Scope | Covered by |
|---|---|---|
| First paint, every system × choice | E2E demo | theme-toggle "shows the expected theme from the first paint" (6) |
| Toggle, then Turbo visit, Back, reload | E2E demo | theme-toggle "the toggle switches the theme, saves it, and the choice holds across a Turbo visit, Back and a reload" (6) |
| System changes while open | E2E demo | theme-toggle "the system switching to … is followed / ignored" (6) |
| No color transition on a switch, running ones left alone | E2E demo | theme-toggle "a switch › by the toggle / by the system runs no color transition", "leaves a transition already running to finish on its own" |
| Storage blocked, Turbo visit | E2E demo | theme-toggle "storage blocked › the toggle switches the theme, and the choice holds across a Turbo visit without localStorage" (moved from smoke) |
| Storage blocked, Back and reload | | G10 |
| Theme before paint without a toggle (auth layout), under the CSP nonce | E2E demo | csp "the layout sets the theme before the first paint" |
| Native controls (menus, list selection, scrollbars) follow the chosen theme, not the system: `color-scheme` on the page and on selects | E2E demo | calendar "system … theme chosen › the month and year options are readable…" (2) |
| Theme kept by a permanent panel's page | E2E lab | lab.turbo-nav "a data-turbo-permanent panel is kept across Turbo visits (not its scroll) and the theme persists" |
| Two toggles on one page stay in sync (`aria-pressed` follows the class) | | G10 |
| One `matchMedia` and one observer per toggle after N visits | | T2 |

### layouts

States: theme at first paint; the permanent sidebar and toast region shared by every layout; the document's scroll;
flash messages; the forms of a page restored on Back and Forward (`form-reset` on `<body>`).

| Transition | Scope | Covered by |
|---|---|---|
| Flash shown on every layout, once | E2E demo | lab.layouts "flash messages show on every layout: the logout notice on the auth layout, not later on the dashboard" |
| Toast region kept across layouts, Back | E2E demo | lab.layouts "every layout keeps the same toast region: a toast closed on another layout does not come back on Back" |
| Document scroll restored on Back | E2E demo | lab.layouts "the app layout scrolls the document, so the keyboard scrolls it and Turbo restores it on Back" |
| Same document across links | E2E demo | smoke "links navigate with Turbo Drive (no full page load)" |
| Back after a change in a form: a GET form shows the URL's values (rendered by the server), a POST form what was left; per widget kind (a native input, an autocomplete, a date picker), the others as rendered; what the user sees checked too (Tom Select's item, the date picker's field, hidden input and selected day) | E2E lab | lab.value-matrix, `back` of the GET and POST rows (text field, autocomplete, date picker, also checkbox, toggle and calendar), each widget alone on its page (these replaced lab.form-back's 6 tests, GET and POST × 3 widgets on one form; a field left unchanged beside them is the cell of its own row). Before: without `form-reset` (the code before it) the 3 GET tests failed; resetting every form failed the 3 POST tests; without Tom Select's `sync()` the GET autocomplete test failed on the item shown, the `<select>` right; without the calendar's `reset` listener the GET date picker test failed. Now: without `form-reset`'s GET reset the matrix's GET `back` cells fail |
| A GET form's date picker goes back to the month rendered, focus on its day | E2E lab | lab.form-back "a date picker in a GET form also goes back to the month rendered" (failed without the calendar's `reset` listener) |
| A calendar follows the reset of a form outside it, tied by the inputs' `form` attribute, before a multiple calendar has any input | E2E | calendar "a calendar whose inputs belong to a form outside it…" (failed when the form was only looked up through the inputs and around the calendar) |
| A GET form holding the focus as the page's scripts start keeps what was typed; one not holding it is reset | E2E lab | lab.form-back "a GET form holding the focus…", "…not holding the focus…" (the controller's request held; failed without the focus exception, and without `form-reset`) |
| A GET form after Back: the layouts' sync of Tom Select and the autocomplete's own (`autocomplete-sync`) leave one item and dispatch no `input` or `change`; a later `form.reset()` still syncs it | E2E lab | lab.form-back "a GET form after Back: the two syncs of Tom Select…" (failed without `autocomplete-sync`'s reset listener on the later reset: Banana shown, Apple expected) |
| The data table's search form resets itself, without `form-reset` (a table installed without `layouts`) | E2E lab | lab.data-table-back (passes with `form-reset` removed from `<body>`; 4 of its tests failed so before the table's own reset was restored) |
| The value matrix (owner decision 6b): each widget holding a value or a state the user changes (the fields of a GET and of a POST form, autocomplete, date picker, calendar, editor, Markdown editor, dropzone, tabs, dropdown, popover, modal, drawer, side-nav, theme toggle, the data tables' search, page and selection) × Back, Forward, a frame reload around and beside it, a Stream replace and update of its region and beside it, a Live re-render, a `data-turbo-permanent` visit and Back, a visit away and back; each cell the policy table's expectation or `n/a` with its reason | E2E lab | lab.value-matrix (22 components × 11 transitions: 209 cells run, 33 not run (`n/a` with their reason), and a test that every cell is one or the other, run once, in the `smoke` project). Each check of a cell also expects one Stimulus controller per element of the widget's controllers, the popover's `document`/`window` listeners only while it is open, and the document the cell started in; after the transition the widget still answers the user (changed again, or its undo first: an overlay closed by its trigger, then by Escape with the focus back on the trigger; a tab, a branch, a file, a row, an editor's typing, a Markdown editor's preview). It owns the single-transition journeys the older lab specs walked. It found five kit bugs: a popover and a dropdown open in a `data-turbo-permanent` element closed by a visit, a dropzone's file in a POST form gone after Back and Forward, an autocomplete showing the user's choice over the one a Live re-render set, a Live table's selection shown again by Back and Forward |
| Changed assets force a full load (`data-turbo-track="reload"`): the next page's importmap names another URL for the entrypoint (rewritten in the response, as a deploy would), and the visit becomes a full load of that page; the same assets stay one document | E2E demo | lab.layouts "a page whose tracked importmap changed between two visits, as after a deploy, is loaded in full" (the layout fixture's pages, which render the layouts as full pages; failed with the layout's value planted as `dynamic`. UX Turbo's bundle sets the same `data-turbo-track="reload"` on every importmap through `importmap_script_attributes`, so the layout's attribute matters where that default is off or overridden) |
| Layout pages at desktop and phone width | screenshot | examples/pages |

### sidebar and navbar

States: expanded or collapsed (saved in `localStorage`); open over the page on small screens or not; the
navigation's scroll; the current item.

| Transition | Scope | Covered by |
|---|---|---|
| Collapse, Turbo visit, reload | E2E lab | lab.turbo-nav "the permanent sidebar keeps its scroll, collapsed state and current item across Turbo visits" |
| Scroll and current item across visits | E2E lab | same test |
| Navbar button opens it over the page, Escape and a visit close it | E2E lab | lab.turbo-nav "on a small screen the navbar button opens the sidebar over the page" |
| The app layout at phone width: the sidebar hidden, its navigation in the MobileNav drawer, focused on the current page in its open branch (the drawer's own behavior: mobile-nav below) | E2E demo | lab.layouts "on a phone the drawer holds the sidebar navigation, then the navbar menu" |
| A data table on a middle page keeps its Previous and Next links inside a 320px viewport | E2E demo | `tests/e2e/examples/fit.spec.ts` "the data table pager fits with both Previous and Next" |
| The navbar at 320px: no part outside the bar, no sideways scroll, the search on a row of its own wide enough to type in | E2E demo | `tests/e2e/examples/fit.spec.ts` "the navbar keeps its brand, search and actions inside the bar" (found a bug, fixed: the search crushed, the actions past the bar) |
| Collapsed side-nav moves the Tab stop | E2E demo | lab.side-nav "collapsing the layout fixture's sidebar moves the Tab stop off a hidden current item to its shown branch" |
| Current item after Back and Forward, one controller | E2E lab | lab.turbo-nav "Back and Forward mark the current item of the page shown in the permanent sidebar" (failed with the marking skipped on a restoration visit) |
| Storage blocked: the collapse holds across visits, Back and Forward, a reload expands it | E2E lab | lab.turbo-nav "with localStorage blocked, the sidebar stays collapsed across Turbo visits, Back and Forward, until a reload" (found a bug, fixed: a visit expanded it, the failed read taken for "expanded") |
| Open over the page, then Back and Forward: closed, the menu button collapsed on the copy of the page left open too | E2E lab | lab.turbo-nav "on a small screen, the sidebar open over the page is closed after Back, and after Forward to its page" (found a bug, fixed: Forward showed the button expanded on a closed sidebar) |
| Open over the page, the screen grows to a desktop: closed, the button collapsed; shrunk again, hidden, one click opens it | E2E lab | lab.turbo-nav "the sidebar open over the page closes when the screen grows to a desktop, and opens again with one click" (found a bug, fixed: it stayed open, shown again over the page when the screen shrank) |

### side-nav

States: open branches (saved in `sessionStorage`), the current item, the roving Tab stop, focus.

| Transition | Scope | Covered by |
|---|---|---|
| Tree structure, the current branch rendered open | E2E lab | lab.side-nav "the tree has the ARIA tree structure, and the branch of the current page renders open" |
| Keyboard: arrows, Home, End, type-ahead, Enter | E2E lab | lab.side-nav "the keyboard moves through the shown treeitems, opens and closes branches and follows links" |
| Assistive technology's click on a branch (dispatched to the treeitem) opens and closes it; a pointer's click beside its children does nothing | E2E lab | lab.side-nav "the keyboard moves through the shown treeitems…" (failed before the fix: the branch stayed closed) |
| Visits, Back, Forward, reload, state saved after the snapshot | E2E lab | lab.side-nav "the open branches hold across Turbo visits, Back, Forward and a reload, over the cached copy of the page" |
| Fragment links never current | E2E lab | lab.side-nav "a link to a fragment of the page is never the current page" |
| N visits | E2E lab | lab.side-nav "repeated Turbo visits leave one controller on the tree" |
| In a permanent sidebar | E2E demo | lab.side-nav "in the layout fixture's data-turbo-permanent sidebar, the tree follows the current page across visits" |
| Both themes under both systems | E2E lab | lab.side-nav "the tree passes axe, its current item and focus ring in the theme's colors" (4) |
| `sessionStorage` blocked | | G10 |

### mobile-nav, nav-menu

States: mobile-nav's drawer open or closed and the focus it moves; nav-menu's open submenus, their placement, the
current page and its submenus marked.

| Recipe | Transition | Scope | Covered by |
|---|---|---|---|
| mobile-nav | Open as a modal, Escape, backdrop, close button, the focus given back; a link closes and visits, Back, Forward and reload show it closed; links to another tab or a download leave it open; the screen growing closes it | E2E lab | lab.mobile-nav "on a phone" (5 tests) |
| mobile-nav | Back and Forward while open: the cached copy shows it closed; N visits | E2E lab | lab.mobile-nav "Back and Forward while the drawer is open…", "repeated Turbo visits leave one controller on the drawer" |
| mobile-nav | Desktop: the tree beside the page, no id twice | E2E lab | lab.mobile-nav "the menu button is hidden, the tree is beside the page, and no id is used twice" |
| mobile-nav | axe on the open drawer, both themes | E2E lab | lab.mobile-nav "the open drawer passes axe" (2) |
| nav-menu | Buttons and submenus, current page marked, clicks, keyboard, placement and the sticky bar, links and fragments, a disconnected controller | E2E lab | lab.nav-menu "on a desktop" (its first 7 tests) |
| nav-menu | Back, Forward, reload show every submenu closed (cached copies too); permanent navbar; N visits | E2E lab | lab.nav-menu (3 tests) |
| nav-menu | In a MobileNav: submenus open in place, Escape closes a submenu before the drawer, a link closes both | E2E lab | lab.nav-menu "on a phone" (2 tests) |
| nav-menu | axe closed and open, on a desktop and in the drawer, both themes | E2E lab | lab.nav-menu "the menu passes axe…" (2) |
| nav-menu | Server rendering: ids per menu, `aria-controls`, the current link, a rejected scheme | Twig component | `ComponentsTest::testANavMenuRenderedTwiceGivesEachSubmenuItsOwnId` (snapshot) |
| both | A permanent mobile-nav; either beside a frame visit promoted to history (both close on every `turbo:before-cache`) | | G10 |

### toast

States: counting down, paused (hovered, focused), closing, removed; in the permanent region or temporary.

| Transition | Scope | Covered by |
|---|---|---|
| Inserted by a Stream, dismisses itself, focus untouched | E2E lab | lab.turbo-stream-toast "a toast pushed by a Turbo Stream appears, dismisses itself and leaves focus alone" |
| Pause on hover, close button, timeout 0 | E2E lab | lab.turbo-stream-toast "a toast pauses while hovered and closes from its button", "a toast stays paused while it is still hovered or focused" |
| Permanent region across a visit keeps counting | E2E lab | lab.turbo-stream-toast "a toast in the permanent region still dismisses itself after a Turbo visit" |
| Temporary toast not shown again on Back | E2E lab | lab.turbo-restore "a toast outside the permanent region is not shown again on Back" |
| Moved into the region | E2E lab | lab.turbo-restore "a toast moved into the permanent region stays across visits" |
| Flash written as a Stream shows once | E2E lab | lab.turbo-nav "a flash toast written as a Turbo Stream shows once across Turbo visits" |
| A toast outside the region while a frame visit is promoted to history: stays on screen; Back and Forward do not show it, from their first frame (failed before the fix: Turbo removed it from the screen on `turbo:before-cache` and Back showed the copy's) | E2E lab | lab.turbo-restore "a toast outside the permanent region stays shown while a frame visit is promoted to history…" |
| Closed under reduced motion: leaves the DOM within the click, no fade waited for; closed without a preference: leaves after its fade | E2E demo | motion "under reduced motion a closed toast leaves the DOM at once…", "a toast closed with … motion leaves the DOM" (2) |

### alert, avatar

| Recipe | State or transition | Scope | Covered by |
|---|---|---|---|
| alert | Close by click, by keyboard, each independently | E2E demo, screenshot | recipe:alert "dismisses each alert independently", "dismisses an alert with the keyboard"; shot:alert "hides an alert when its close button is clicked" |
| alert | Dismissed under reduced motion: hidden within the click, no fade; with either preference it ends hidden | E2E demo | motion "under reduced motion an alert hides at once…", "an alert dismissed with … motion is hidden" (2) |
| alert | Dismissed, then Back; inserted by a Stream; Live re-render | | G10 |
| avatar | Image loaded, loaded before connect, failed, a new image failing | E2E demo | avatar (4 tests) |
| avatar | Turbo visit and Back | E2E lab | avatar "shows the picture of a page reached by a Turbo visit or restored from its cache" |

Avatar's Stream, frame and Live cells are `·`: they only connect a new element, the path "shows an image that loaded
before the controller connected" covers.

### tabs

States: the selected tab and its panel (`data-tabs-active-tab-value`), a disabled tab, a list without panels.

| Transition | Scope | Covered by |
|---|---|---|
| Default tab on load; click; Enter and Space; disabled out of reach; list without panels | E2E demo | recipe:tabs (5 tests) |
| Click, horizontal, pills, vertical | screenshot | shot:tabs (3 × 2 themes) |
| Arrow keys of the list's orientation, Home, End, roving Tab stop, disabled skipped, `aria-orientation` | E2E lab, preview | lab.section-nav "the vertical tabs follow the keyboard of the tabs pattern…", "horizontal tabs take Left and Right instead…" |
| Selected tab after Back (kept: the value attribute is in the cached copy), default after a visit or reload | E2E lab | lab.section-nav "Turbo visits, Back, Forward and a reload show the section and the tab of the page shown" |
| N visits: one controller per tab list | E2E lab | lab.section-nav "repeated Turbo visits leave one controller per navigation and tab list" |
| The selected tab removed: another tab is the Tab stop; the controller disconnected: the rendered tabindex is back | E2E preview | lab.section-nav "horizontal tabs take Left and Right instead…" |
| Tab moves on to the panel (a Tab stop), plain-text panels included; the selected tab disabled in place hands the selection and the Tab stop on | E2E lab, preview | lab.section-nav "the vertical tabs follow the keyboard…", "a panel with no focusable content is a Tab stop after its tab" |
| Live re-render with a tab selected by the browser: the tab and the focus kept (owner decision 6b: open UI and focus kept) | E2E lab | lab.value-matrix |
| Frame reload, Stream replace and update: the tab list inside starts from `defaultValue`, one beside keeps its tab; inside a `data-turbo-permanent` element it keeps its tab across a visit and Back | E2E lab | lab.value-matrix |

### section-nav

States: the current section (`aria-current="page"`, from the server or the URL), the strip's scroll on small screens.

| Transition | Scope | Covered by |
|---|---|---|
| A landmark of links, the current one marked, no tab roles, in each viewport | E2E lab | lab.section-nav "the section nav is a landmark of links…" (2) |
| Server rendering: the landmark's name, one link per item, `route` against the current route, `active` overriding it either way, only an item with neither left to the controller (`data-section-nav-match-url`), a rejected scheme rendered `#`, an unknown orientation responsive | Twig component | `ComponentsTest::testASectionNavIsANavigationListOfLinksMarkingTheCurrentSection` (snapshot) |
| Visit, Back over the cached copy, Forward, reload; in a permanent element, marked from the URL | E2E lab | lab.section-nav "Turbo visits, Back, Forward and a reload…" (2) |
| A fragment link never current | E2E lab | lab.section-nav "a link to a fragment of the page is never the current section" (2) |
| N visits | E2E lab | lab.section-nav "repeated Turbo visits leave one controller per navigation and tab list" (2) |
| Disconnected: the rendered current state is back | E2E lab | lab.section-nav "a controller disconnected from a navigation that stays…" |
| Plain links in the Tab order, Enter visits | E2E lab | lab.section-nav "the section nav is plain links in the Tab order…" |
| A strip that scrolls to the current section on phones, a column on desktops | E2E lab | lab.section-nav (2) |
| The layout fixture's settings pages | E2E demo | lab.section-nav "the layout fixture's settings pages mark their section on the server and visit each other" |
| axe, both themes × systems × viewports | E2E lab | lab.section-nav (8) |

### dropdown, modal, drawer (overlays)

States: dropdown closed or open (click, hover), focused item, open submenu, placement flipped or shifted; modal and
drawer closed, open as a modal, open on load, static backdrop, drawer non-modal; `aria-expanded` on the triggers.

| Recipe | State or transition | Scope | Covered by |
|---|---|---|---|
| dropdown | Click on trigger closes; ArrowDown opens, Escape closes | E2E demo | recipe:dropdown "closes on a click on its trigger", "opens with ArrowDown and closes with Escape" |
| dropdown | Hover opens | screenshot | shot:dropdown "opens on hover" |
| dropdown | Click outside closes | E2E lab | lab.turbo-restore "a dropdown menu whose item steps a frame promoted to history…" (last steps) |
| dropdown | Home, End, the arrows wrapping, ArrowUp on the trigger | E2E demo | dropdown "Home and End move to the first and last item…" (failed with Home removed) |
| dropdown | Two taps on a hover trigger leave the menu closed. Escape during a pending hover also keeps it closed after the delay. | E2E demo | dropdown "two taps on a hover dropdown…", "a pending mouse hover…" |
| dropdown | Tab and Shift+Tab close the menu and move on from the trigger | E2E demo | dropdown "Tab and Shift+Tab from an item close the menu…" (failed with the Tab case removed) |
| dropdown | Submenus: ArrowRight and Enter open one on its first item, its arrows and End stay in it, ArrowLeft and Escape close it only, back on its item; ArrowRight on one already open by a click moves into it | E2E demo | dropdown "a submenu opens with ArrowRight on its item…", "ArrowRight on the item of a submenu already open by a click…" (found a bug, fixed: ArrowRight left the focus on the item, and closed a submenu already open; the ArrowLeft part failed with it removed) |
| dropdown | Flip when it does not fit; shift back into the viewport along the trigger, at either edge; following the trigger in a scrolling box | E2E demo | dropdown "the menu flips above its trigger…", "a menu wider than the room beside its trigger is shifted…", "the menu follows its trigger when a scrolling box around them scrolls" (each failed with the flip, the shift or the scroll listener removed; a scroll of the window moves the menu with the page on its own, so the box is what tells) |
| dropdown | Live re-render while open; rows re-sorted | E2E lab | lab.value-matrix "a dropdown left open › live" (open, one controller, its trigger closes it once, Escape gives the focus back); lab.live-table "dropdowns in rows re-sorted by a Live action keep working" |
| dropdown | Frame reloaded | E2E lab | lab.turbo-frame-detail "a dropdown inside a Turbo Frame works after every frame reload" |
| dropdown | Open beside a frame visit promoted to history (its own item targets the frame): stays open, Escape closes it; Back shows it closed from the first frame and it opens again. The copy holds it open with `aria-expanded="true"` until it connects | E2E lab | lab.turbo-restore "a dropdown menu whose item steps a frame promoted to history…" |
| dropdown, modal, drawer | Left open by a visit, Back, fast and slow | E2E lab | lab.turbo-restore "… left open by a visit is closed after Back, and opens again[, the next page waiting for a stylesheet]" (6) |
| modal | Closed until opened; Escape; close buttons; backdrop; static backdrop; several openings; open on load | E2E demo | recipe:modal (8 tests) |
| modal | Moved in the DOM, open and closed | screenshot | shot:modal "stays modal after being moved in the DOM", "stays closed after being moved in the DOM once closed" |
| modal | Live re-render, open and closed | E2E lab | lab.value-matrix "a modal left open › live" (open and modal, Escape closes it, the focus back on the trigger); closed across a re-render: lab.live-modal "a modal whose container a Live re-render replaces…" (closed part) |
| modal | Live re-render replacing its container, open and closed: no error, the new one opens and closes | E2E lab | lab.live-modal "a modal whose container a Live re-render replaces is torn down cleanly…" |
| modal | Opened and closed with and without reduced motion: the trigger's `aria-expanded` and the dialog's `aria-hidden` follow (the controller waits for a `transitionend` only while the dialog has a running transition) | E2E demo | motion "a modal opened and closed with … motion updates its trigger and hides" (2) |
| modal | The backdrop's transition runs, twice over: a `transitionrun` on the `::backdrop` as the dialog opens (Chromium, Firefox 157 and later, WebKit) and as it closes, the dialog still open and `data-closing` within the click, closed after the fade (Chromium, Firefox 157 and later; WebKit closes within the click); then hidden, `aria-*` updated, the focus back on the trigger, no `data-closing` left; under reduced motion no backdrop transition and the dialog closed within the click (failed before the fix: no backdrop transition ran in Chromium or WebKit) | E2E demo | motion "the modal backdrop fades in as the dialog opens and out before it closes", "under reduced motion the modal backdrop does not fade, and the dialog closes at once" (2) |
| drawer | Modal: Live re-render (still `:modal`, the page behind inert), Escape, the focus back on the trigger | E2E lab | lab.value-matrix "a drawer left open › live" |
| drawer | Non-modal; a re-render replacing its container, open and closed: no error, the new one opens and closes | E2E lab | lab.live-drawer (2 tests) |
| drawer | Open on load as a modal; backdrop click, not a click on its content; its close button and `Drawer:Close`; moved in the DOM open (still `:modal`) and closed (still closed, though rendered open) | E2E demo | recipe:drawer (5 tests; each failed with its fault planted: the `open` value ignored, the backdrop or every click ignored or closing, the close action emptied, the open state not kept or the `open` value preferred on reconnect). An open drawer moved by Turbo in a `data-turbo-permanent` element: lab.value-matrix |
| all three | The copy Turbo renders on Back and Forward, and on Back after a visit started by the page with the next page waiting for a stylesheet: closed, trigger not `aria-expanded="true"` (recorded from `turbo:before-render`); closed and working once connected | E2E lab | lab.overlays "left open by Back, Forward or a visit from the page, every copy Turbo renders shows it closed" (3) |
| all three | N visits from a link inside the open overlay: one Stimulus controller per element, no `document` or `window` listener left, one toggle per click | E2E lab | lab.overlays "repeated Turbo visits from inside the open overlay leave one controller per element…" (3) |
| all three | Inside a `data-turbo-permanent` element, open during a visit: it comes back open (owner decision 6b: permanent, all kept), a dialog modal, its trigger expanded; it works on both pages. The menu came back closed before (it closed on `turbo:before-cache` and as it reconnected); a visit started by the page keeps it open now | E2E lab | lab.value-matrix "… left open › permanent" (3; replaced lab.overlays "inside a data-turbo-permanent element, it keeps working across visits") |
| all three | Frame reloaded three times from a link inside the open overlay: the new one closed, nothing left modal, one controller per element, no listener left | E2E lab | lab.overlays "inside a Turbo Frame reloaded three times…" (3) |
| all three | Stream replace and update, twice each, while open: the new one closed and working, nothing left modal, one controller, no listener left | E2E lab | lab.overlays "replaced or updated by a Turbo Stream while open…" (3) |
| all three | Counts (tier 2): opening and closing make no request and connect no controller; an open dropdown adds the outside click and the scroll and resize listeners and closing removes them, a dialog adds none | E2E lab | counts "<recipe>: opening and closing make no request and leave no listener" (3) |
| dropdown (and popover, tooltip) | Placed by the `floating` recipe's module, which `ux:install` brings with each of them: every relative import in a recipe's JavaScript names a file the recipe or its recipe dependencies (at any depth) install, which the kit lint does not check and the demo, holding every recipe, cannot show | unit | `tools/tests/recipe-imports.test.mjs` (`tools/recipe-imports.mjs`; red with `floating` removed from `tooltip/manifest.json`'s `dependencies.recipe`) |
| all recipes' JavaScript | One place for shared logic: no run of 40 tokens or more copied beyond the budget (36 duplicated lines, from 100 before the `turbo` and `navigation` modules), and no recipe declaring a name a shared module exports (`isPromotedFrameCache`); the recipes moved onto `turbo` and `navigation` behave as before (their specs unchanged) | unit | `tools/tests/js-duplication.test.mjs` (`tools/js-duplication.mjs`; red with the old `sidebar` and `side-nav` current-item copies restored, and with `isPromotedFrameCache` declared again in `popover_controller.js`) |
| dropdown, tooltip | Counts (tier 2): a Live action re-sorting rows makes one request and disconnects and connects each moved row's dropdown and tooltip once, leaving no listener | E2E lab | counts "a Live action re-sorting rows makes one request…" |
| all three | Open beside a frame visit promoted to history, started from a link inside it or from the page's code: stays open (a dialog still modal), its trigger expanded, the focus where it was; Back and Forward show it closed from the first frame, and it works (failed before the fix: each closed on `turbo:before-cache`) | E2E lab | lab.overlays "open while a link inside it / the page's code steps a frame promoted to history…" (6) |
| all three | Open while the theme switches | | T3 (wide matrices) |

### popover

States: closed or open (`open` value, an attribute Live keeps), focus inside, group, placement flipped.

| Transition | Scope | Covered by |
|---|---|---|
| Toggle, focus first field, Escape, click outside, group, flip, form, hidden controls, canceled `popover:focus` | E2E demo | popover (6 tests) |
| Focus leaving closes | E2E lab | lab.popover "the focus leaving the popover closes it" |
| Open, visit, Back: closed, its listeners gone, opened again | E2E lab | lab.value-matrix "a popover left open › back" |
| N visits, one Stimulus controller per element, no document or window listener left | E2E lab | lab.popover "repeated Turbo visits leave one controller per popover and no document or window listener behind" |
| Frame ×3 | E2E lab | lab.popover "inside a Turbo Frame reloaded three times, the popover works" |
| Permanent, Stream replace and update, Live re-render (open, the focus kept), no listener left by the one replaced | E2E lab | lab.value-matrix "a popover left open › permanent, stream-replace, stream-update, live" |
| Open beside a frame visit promoted to history, started from a link inside it or from the page's code: stays open with the focus; Back and Forward show it closed from the first frame, no listener left (failed before the fix: it closed, the focus fell to `<body>`, Back showed it open) | E2E lab | lab.popover "a popover whose link steps a frame promoted to history…" (the first frame), lab.value-matrix "a popover left open › frame-advance" (the page's code: the focus kept, closed on Back and Forward, its listeners gone), lab.popover "turbo:before-cache closes an open popover before a Turbo visit copies the page, and not when…", "a popover rendered open beside a frame visit promoted to history…" |
| Opened, then moved in the DOM (the same controller reconnects): stays open, one Stimulus controller per element, one set of listeners | E2E lab | lab.popover "a popover opened by the user and moved in the DOM stays open…" |
| Open inside a `data-turbo-permanent` element during a visit started by the page: stays open on the next page and after Back (failed before the fix: it closed on `turbo:before-cache`) | E2E lab | lab.value-matrix |

The editor's link dialog is a Popover: its cells are the popover's.

### tooltip

States: hidden or shown (hovered, focused), placement flipped, the trigger's `aria-describedby`.

| Transition | Scope | Covered by |
|---|---|---|
| Hover, focus, Escape, described, after Live re-sorts | E2E lab | lab.live-table "tooltips in rows re-sorted by a Live action keep working and stay described" |
| Flip below | E2E lab | lab.live-table "a tooltip that does not fit above its trigger opens below it" |
| Stays open while hovered or focused | E2E lab | lab.live-table "a tooltip stays open while its trigger is still hovered or focused" |
| Shown when its trigger visits, then Back, fast and slow: hidden, and shows again (both orders failed before the fix) | E2E lab | lab.turbo-restore (overlay table) |
| Shown by focus, then Back, Forward, reload: hidden; hover, leave, focus, Escape, described still work | E2E lab | lab.tooltip |
| N visits: one tooltip per trigger, no document or window listener left | E2E lab | lab.tooltip |
| Permanent: shown by focus stays shown through a visit; frame reload ×3; frame advance then Back; Stream replace and update | E2E lab | lab.tooltip |
| System theme change while shown | E2E lab | lab.tooltip |

### calendar, date-picker

States: displayed month, selection (single, multiple, range, partial range), focused day, bounds, disabled dates,
modifiers, locale; the picker closed or open, typed text valid or invalid.

| Recipe | Transition | Scope | Covered by |
|---|---|---|---|
| calendar | The server writes a day's number as the browser does (Korean "19일", as the day's name has it; Czech "19."; Lithuanian "05"; Cyrillic Bosnian and English "19") | Twig | ComponentsTest "testACalendarDayShowsItsNumberAsTheBrowserWritesIt" (failed before the fix: Korean "19") |
| calendar | Keys, month and year dropdowns and their bounds, modifiers gone in a re-render, impossible dates, form submit, one input and one change per pick, ranges over disabled days, multiple mode inputs | E2E demo | calendar (11 tests) |
| calendar | The month and year menus readable whatever the system scheme: system dark with the light theme chosen and the reverse, the page and the preview `<html>` and both selects compute the chosen `color-scheme`, the options keep >= 4.5:1 against the native menu | E2E demo | calendar "system … theme chosen › the month and year options are readable…" (2; failed before the fix: `colorScheme` "normal", options white on white in the dark case) |
| calendar | A form reset cancelled by another listener (a capture listener on `form.reset()` and the reset button, a listener after the calendar's on the button) leaves the selection; the next reset brings back the date rendered with `calendar:select` source `reset`; a calendar disconnected while its reset waits does nothing | E2E demo | calendar "a reset another listener cancels leaves the selection…" (failed before the deferred reset: the cancelled reset brought back 2026-03-10) |
| calendar | Back in a GET form shows the URL's month and selection, not the pick made before (`form-reset`); N visits; permanent (the month kept); frame ×3; Live props, bounds, locale, clear | E2E lab | lab.calendar (5 tests) |
| calendar | Stream replace and update: the new calendar fresh, one controller, a pick works | E2E lab | lab.value-matrix "a calendar in a GET form › stream-replace, stream-update" |
| date-picker | Trigger, pick, typed dates, invalid text, ArrowDown, range | E2E demo | date-picker (3 tests) |
| date-picker | Form submit; N visits; permanent and frame ×3; Live form | E2E lab | lab.date-picker (4 tests) |
| date-picker | Back in a GET form (the URL's date, closed, not the pick, a pick works once); Stream replace and update | E2E lab | lab.value-matrix "a date picker in a GET form › back, stream-replace, stream-update" (one `date-picker` and one `calendar` controller per element) |
| date-picker | Server refusal comes back as typed | E2E demo | forms "the date picker opt-in submits the pick; a date the server refuses comes back as typed, with its error" |
| date-picker | Open during a real Live re-render that moves its bounds (the server's start moves the end's earliest day): the same dialog, open, the focus on the day it had, its date kept in the field, the hidden input and the calendar, the new bounds; keys and a pick still work, one change (failed with the documented rule broken, an `id` that changes per render: the dialog gone) | E2E lab | lab.date-picker "a date picker open during a Live re-render stays the same open dialog…" |
| date-picker | Open beside a frame visit promoted to history (the page's code): stays open on its day; Back shows it closed with the URL's date (its GET form), not the pick of the copy; the frame's own link closes it first (failed before the fix like popover) | E2E lab | lab.date-picker "a date picker open while the page code steps a frame promoted to history…" |
| date-picker | Counts (tier 2): opening and a pick make no request and connect no controller; opening adds the popover's outside click, scroll and resize listeners, the pick removes them | E2E lab | counts "date-picker: opening and picking a date…" |
| calendar | Beside a frame visit promoted to history (GET form, the URL holding a date): the month and pick left stay; Back and Forward show the URL's month and date (6a), one controller each; arrows, Enter and a click pick once, the month buttons move one month (failed with `form-reset` broken: April shown) | E2E lab | lab.calendar "beside a frame visit promoted to history…"; lab.value-matrix (`frame-advance`) |

### chart

States: series colors per theme, server colors kept, data, the data table, reduced motion.

| Transition | Scope | Covered by |
|---|---|---|
| Named image with its data table, roles per theme, `var(--color-…)`, reduced motion, doughnut, visible table | E2E demo | chart (5 tests) |
| Translucent and invalid theme colors resolve independently when charts share a color-sampling canvas | E2E demo | chart "a translucent color is sampled on its own and an invalid color falls back to black" |
| Back, N visits, theme switch redraws once, permanent follows the theme, server color through switches, frame ×3, Stream, Live data | E2E lab | lab.chart (7 tests) |
| Value blocks, point data | E2E lab | lab.chart (2 tests) |
| Beside a frame visit promoted to history, the theme switched on the new entry: Back and Forward draw one chart per canvas, none left, each with the data of its copy (the framed one its load's) in the current theme, the server's color kept; a switch then redraws each once (failed with the chart's `configure` broken: light colors) | E2E lab | lab.chart "beside a frame visit promoted to history…" |
| System theme change with no choice saved | | G10 (same path as the class change, observed by the controller) |

### dropzone

States: empty, one or several files picked, dragging, invalid, disabled; focus after a pick or a Remove.

| Transition | Scope | Covered by |
|---|---|---|
| Keyboard, picks, previews (a text file picked first: its name and Remove, no image), several files, drag, invalid, disabled | E2E demo, screenshot | dropzone (15 tests); shot:dropzone (3 × 2 themes) |
| A dropped file that the input's `accept` refuses is left out with `dropzone:reject` (`reason: accept`, the file named), the zone empty, no `dropzone:pre-add` and no `dropzone:change`; a dropped image is then taken; a drop of a refused file and an image gives the reject first, then `dropzone:pre-add` with the image alone, then `dropzone:change`; no rejection message appears and the zone has no `feedback` target. A pick is not checked against `accept` | E2E demo | dropzone "a dropped file that accept refuses is left out with dropzone:reject…" |
| Several files dropped on a zone for one file: the first is taken (one `dropzone:change`, the input holding it alone), the others left out with one `dropzone:reject` (`reason: max_files`, naming them) before `dropzone:pre-add`, which gets the first file alone; no rejection message appears | E2E demo | dropzone "several files dropped on a zone for one file…" |
| A file drag (its types hold `Files`, so UX Dropzone marks the zone `data-state="dragging"`) entering and leaving the empty zone, then a pick from the keyboard on the same zone: preview, focus on Remove and Remove as after a first pick, no reconnect needed (failed before the fix: the kit's controller hid the empty preview with an inline `display: none` on the drag's leave, which UX Dropzone's `hidden` property does not undo) | E2E demo | dropzone "after a file drag enters and leaves the empty zone…" |
| The picked image under the Content Security Policy (`img-src` with `blob:` and `data:`), in the light and the dark theme: a PNG and a JPEG preview from a `blob:` object URL, an SVG from a `data:` URL, each loading with its natural size, with the file's name and its Remove button shown (the dark theme's class on the page); the keyboard walk (Remove focused after a pick, the input after Remove) is the dropzone spec's | E2E demo | csp "in the light theme, a picked PNG or JPEG shows its preview from a blob: URL…", "in the dark theme, a picked PNG or JPEG shows its preview from a blob: URL…"; dropzone "the keyboard reaches the input, opens the chooser…" |
| Drag state settling with a file drag (types holding `Files`): a drop on the list of several files or on a picked file's preview, outside the input, is refused (cancelled, drop effect `none`), the input keeps its files, no `dropzone:*` event, and `data-state` goes from `dragging` back to `filled`; a file dropped on the input settles to `filled` with its preview, one file or several; a zone taken out of the document during a file drag and put back has neither `data-state="dragging"` nor `data-dragging`, and takes a keyboard pick (focus on Remove, the preview shown) | E2E demo | dropzone "a file drop on the list or on the preview, outside the input…", "a file dropped on the input…", "a zone disconnected during a file drag…" |
| Events as the README's *Events* says: removing several files one by one gives a `dropzone:change` (the files left) then a `dropzone:remove` (the removed file) each time, and one `dropzone:clear`, after the last; in a zone for several files with no cap, a pick of files already listed (same name, size and date) dispatches no `dropzone:change` (the input's own `change` counted, one per pick), and a pick adding one new file among listed ones dispatches one | E2E demo | dropzone "removing several files one by one…", "a pick of files already listed…" |
| Back (empty), N visits, Back keeps every file of a POST form's single-file zones (11 zones, more than the copies Turbo keeps), frame multipart post 303 and 422, Stream, controllers passed in, Turbo form beside a Live re-render, Live files action | E2E lab | lab.dropzone (17 tests) |
| A preview's object URL after Back and after Forward (UX Dropzone 3.8 revokes it on Remove, a new pick and disconnect): Turbo's copy of the page holds the zone's preview with a revoked `blob:` URL; restored, a POST form's single-file zone and the permanent one show their PNG from a new URL that decodes in the page (natural width 1), and no zone shows a revoked URL at the first animation frame of any render; Remove hides the image, leaves no background, and revokes its URL | E2E lab | lab.dropzone "after Back and after Forward, a restored PNG shows a preview that loads…" |
| A Turbo form submitted while a `dropzone:pre-add` listener's `waitUntil()` is pending (UX Dropzone 3.8 holds the submission and submits again once the files are added): nothing is sent and no `turbo:submit-start` until the files are added, then one request, one `turbo:submit-start` and one `dropzone:pre-submit` per zone of the form, with the processed file; the 422 shows the errors, the 303 the result | E2E lab | lab.dropzone "a Turbo form submitted while a dropzone:pre-add listener processes a file…" |
| After Back and after Forward, a single-file zone in a GET form (`/lab/dropzone-turbo?get=1`) starts empty and takes a new pick; after Back and Forward, the zone outside a form does too. Chromium and Firefox keep the file in the input of Turbo's copy outside a form, and UX Dropzone keeps a file the input holds as it connects: the kit's controller clears such a zone (the outside-form test failed before the fix in those two engines; the GET-form one passed on arrival: those two engines keep the file inside a form too, and the layouts' form-reset resets a GET form once Turbo shows its copy, which empties the zone) | E2E lab | lab.dropzone "after Back and after Forward, the zone of one file in a GET form…", "after Back and Forward, the zone of one file outside a form…" |
| Restoring Back and Forward: the zone outside a form whose copy came back holding its file is emptied through UX Dropzone, one `dropzone:clear` each time; the POST form's zone and the permanent one keep their file and dispatch none; the clear moves no focus (no file input takes it). Whether the copy keeps the file is read from a clone of the input (Chromium, Firefox: yes, one clear; WebKit: no, none) | E2E lab | lab.dropzone "restoring Back and Forward, the zone outside a form that came back with its file dispatches one dropzone:clear…" |
| A zone capped at two files (`maxFiles`): three picked at once keep two, the third left out with `dropzone:reject` (`reason: max_files`) before `dropzone:pre-add`, whose listeners get only the two that fit, then one `dropzone:change`; a full zone takes no more (a reject, no `dropzone:pre-add`) until a Remove; a file picked again counts once | E2E lab | lab.dropzone-options "a zone capped at two files…", "a full capped zone takes no more…" |
| A drop over the cap that holds a file `accept` refuses: one reject for `accept`, one for `max_files`, each naming its own files, both before `dropzone:pre-add` (the images that fit) and the one `dropzone:change` | E2E lab | lab.dropzone-options "a drop over the cap with a file accept refuses…" |
| A `DropzoneType` with `max_files`: the wrapper carries the cap and the browser keeps that many (the server's `Count`: PHPUnit); the file left out shows no message, though UX Dropzone 3.8's `DropzoneType` sets a default `max_files_message` (the kit's widget renders no `feedback` target) | E2E lab | lab.dropzone-options "a DropzoneType with max_files caps its zone in the browser" |
| A preview template (`preview_item`), one file: the template shows the file (name, image under the policy); Remove, named "Remove <file>", is focused after a keyboard pick and empties the zone, the focus back on the input | E2E lab | lab.dropzone-options "a preview template for one file…" |
| A preview template, several files: one item per file, each Remove named by its file; Remove focuses the next, else the input | E2E lab | lab.dropzone-options "a preview template for several files…" |
| A click on the icon inside a template's Remove: one file, the focus goes to the input; several, to the next Remove | E2E lab | lab.dropzone-options "a click on the icon inside a template's Remove…" |
| A templated zone for one file outside a form after Back: no template item, no file, one `dropzone:clear` where the copy kept the file (read from a clone of the input); a templated zone for several files after Back: one item per file the input holds | E2E lab | lab.dropzone-options "a templated zone for one file outside a form, after Back…", "a templated zone for several files, after Back…" |
| A `DropzoneType` with `placeholder: false` (`/lab/dropzone-options?form=quiet`): the box shows its icon and no main line, the input is named by its label and described by its help, and a keyboard pick and Remove work as on any zone; a `DropzoneType` given `attr` (accept) and no placeholder keeps the default main line | E2E lab | lab.dropzone-options "a DropzoneType with placeholder false…", "a DropzoneType given attr and no placeholder keeps the default main line" |
| A `DropzoneType` shown through the form theme's `dropzone_preview_item` (`/lab/dropzone-options?form=1`): the item shows the file, Remove by name empties it and focuses the input, and the form posts the file (303) | E2E lab | lab.dropzone-options "a DropzoneType through the form theme's dropzone_preview_item…" |
| A templated zone in a POST form keeps its file and its template preview after Back; replaced or updated by a Turbo Stream, a templated zone is fresh, empty, with one controller, and takes a pick | E2E lab | lab.dropzone-options "a templated zone in a POST form keeps its file…" |
| A zone in a `data-turbo-permanent` element keeps its file; its Remove button empties it and focuses the input | E2E lab | lab.value-matrix "a dropzone in a POST form › permanent" |
| Rendered through the form theme, server refusal, files sent back, a valid submit, size limit | E2E demo | forms (5 dropzone tests) |
| One file in a POST form after Back and Forward: still picked, shown and in the input: the kit's controller keeps the file for Turbo's copy before the copy is taken and puts it back when the copy connects, where the input may have lost it | E2E lab | lab.value-matrix |
| Beside a frame visit promoted to history (Turbo copies the page as the visit starts, before `turbo:before-cache`): Back and Forward keep the files of a POST form's single-file zones and the permanent zone's, the zone outside a form starts empty, the list of several files shows what its input holds; the zones still take a pick and a Remove (failed before the fix: the POST zones empty) | E2E lab | lab.dropzone "beside a frame visit promoted to history…"; lab.value-matrix (`frame-advance`) |
| The eleven single-file zones of one POST form (more than the copies Turbo keeps) after Back, after Back and Forward (page one reached by a Turbo visit, so Forward shows the copy Back left), and beside a frame visit promoted to history through Back and Forward: every file shown and in its input, each zone then taking a Remove and a pick. Chromium's and Firefox's copy of an input in a form keeps its files, so these exercise the kit's own keeping in WebKit | E2E lab | lab.dropzone "after Back, and after Back and Forward, every file of a POST form…", "beside a frame visit promoted to history, Back and Forward keep every file…" |
| A reset of the form empties its zones, one file and several: one `dropzone:clear` each, no `dropzone:change`, the box shown again; the zone then takes a pick | E2E lab | lab.dropzone "a reset of the form empties its zones…" |

### editor, markdown-editor

States: content, selection, toolbar states, counter, read-only; markdown's Write or Preview tab and its draft.

| Recipe | Transition | Scope | Covered by |
|---|---|---|---|
| editor | Mount, toolbar keys and states, commands, links, paste, counter, read-only, axe | E2E demo | editor (8 tests) |
| editor | Form post 422; Back (content and selection); N visits; frame ×3; Live (typing kept, focused re-render) | E2E lab | lab.editor (6 tests) |
| editor | Permanent, Stream replace and update, frame advance: the content as the policy says, one editor and toolbar, typing reaches the form | E2E lab | lab.value-matrix "an editor in a POST form"; typing after the frame step, kept out of the copy Back shows: lab.editor "a frame visit promoted to history leaves the editor beside the frame working…" |
| editor | Counts (tier 2): typing makes no request, connects no controller and adds no listener | E2E lab | counts "editor: typing makes no request…" |
| markdown-editor | Preview through Live, unsafe Markdown, toolbar, tab keys, counter, read-only, axe | E2E demo | markdown-editor (7 tests) |
| markdown-editor | Form post 422; N visits; frame ×3 | E2E lab | lab.markdown-editor (3 tests) |
| markdown-editor | Back, permanent, Stream replace and update, frame advance: the typing as the policy says, one editor, its preview renders it | E2E lab | lab.value-matrix "a markdown editor in a POST form" |
| markdown-editor | Its undo and its re-render wait for each tab's render, not for text the page already held, with every round trip slowed by 300 ms (failed before the fix: the re-render returned with 1 of 2 round trips answered, the second undo with 2 of 4, typing into the Write tab during the Preview round trip) | E2E lab | lab.value-matrix "a markdown editor in a POST form, with slow tabs" (2 tests) |
| editor | Server policy (`EditorHtmlPolicy`): the preset kept, everything else removed, white space alone next to a block's tag removed (space between inline tags kept), the same output twice; its text counted as the editor's counter does (a line break one, lines between blocks none) | unit | `EditorHtmlPolicyTest` (moved from hostile-props "the editor's policy keeps the preset…"); the Editor given a hostile value, parsed by the browser: hostile-props |
| markdown-editor | Server renderer (`MarkdownRenderer`): Markdown kept, raw HTML and images stripped, unsafe links refused, nesting limited, long HTML whole | unit | `MarkdownRendererTest` (moved from hostile-props "the Markdown renderer keeps what Markdown makes…"); the MarkdownEditor given a hostile value, parsed by the browser: hostile-props |
| editor, markdown-editor | On random input built from hostile and ordinary pieces (allowed and refused tags, event and style attributes, link schemes, entities, comments, broken and nested markup), the editor's HTML policy and the Markdown renderer give no `<script>`, no `on*` attribute and no unsafe link, and are stable (the policy on its own output gives the same; the renderer's HTML sanitized again and rendered twice is unchanged); input over either limit is refused, not cut. The release checks run it with a random seed | unit (property) | `MarkupPropertyTest` |
| editor | `EditorType` limits: `max_bytes` counts the bytes sent, before sanitizing; `max_chars` the characters of the sanitized text, an entity as one; no text is null; a refused submit keeps what was sent (over the policy's input limit too: 422 with the error) | form type; functional | `EditorTypeTest` (lines between blocks are no characters; a submit over `EditorHtmlPolicy::MAX_INPUT_BYTES` is a 422 with its error) |
| editor | The Editor in a Live Component (lab's LiveEditor): a body over `EditorHtmlPolicy::MAX_INPUT_BYTES` re-renders with the editor and its textarea empty, the longest it reads is shown whole | Live component | `LiveEditorTest` |
| markdown-editor | `MarkdownType` limits: Windows line breaks made `\n` and counted as one, bytes and characters, blank is null, a refused submit keeps what was sent (over the renderer's input limit too: 422 with the error) | form type; functional | `MarkdownTypeTest` |
| dropzone | The UX Dropzone options through the component and the form widget: `maxFiles` (the `max_files` form option) renders the controller's limit on a zone for several files only, when it is not a boolean and its text is a positive integer's digits (int, digits, a float with no fraction), never for zero, negatives, fractions, padded or lettered text, null, false, true, a list or markup, and is never passed on as an attribute; the server refuses a submit over `max_files` (UX Dropzone's Count); the component's `preview_item` block and the form theme's `dropzone_preview_item` block become the controller's one `previewItemTemplate`, inside its element, one root element; a block with two roots is rendered as given, both kept and unwrapped (UX Dropzone refuses it at connect), and a block of white space is no block; UX Dropzone's own `dropzone_preview_item_template` block is not read | Twig component; form type | `DropzoneFormOptionsTest` (an app's form theme loaded from a test namespace; markup cases checked by element, not text) |
| dropzone | The main line of a `DropzoneType`'s box: an explicit `placeholder: false` shows none, with custom `attr` or not; a field that says nothing about it keeps the kit's default phrase, custom `attr` or not (UX Dropzone's own theme would drop it); a placeholder, or the deprecated one in `attr` (its deprecation expected), is the main line; an empty one shows none; a translatable placeholder is the main line, translated; without the line the box keeps its icon and hint, and the file input stays named by its label; an app's own DropzoneType extension, before or after the kit's, leaves the kit working and sees the options UX Dropzone resolves; an app's placeholder default that does not chain leaves a field's own false explicit; several fields of one form, the same form built twice, a nested form and a type whose parent is DropzoneType each keep their own choice; the kit's bookkeeping option set by hand changes nothing | form type; Twig component | `DropzonePlaceholderTest` (the app's extension added to a form factory built from the container's) |
| dropzone | UX Dropzone's `placeholder` and `container_attr` view variables leave the widget as the recipe renders it: for `placeholder: false`, a field that says nothing, a placeholder, and custom `attr` with none, the main line is the field's choice, the file input has no `placeholder` attribute and no `data-controller`, and the box carries the recipe's controllers and none of UX Dropzone's container classes (the `container_attr` variable is not read) | form type | `DropzonePlaceholderTest::testTheWidgetRendersTheSameForEachPlaceholderChoice` |
| markdown-editor | The counter counts as `MarkdownType` and the browser do (a Windows line break one, a character beyond the BMP one), marked over the limit; the Preview of Markdown too long to render says so, the longest it reads renders | Live component | `MarkdownEditorTest` |

### autocomplete

States: chosen values (one, several, remote, created), the Tom Select instance, invalid, the values a form reset puts back.

| Transition | Scope | Covered by |
|---|---|---|
| A cold dashboard skips Tom Select and UX Autocomplete | E2E demo | lab.layouts "the dashboard does not load unused autocomplete assets" |
| The lab index skips autocomplete assets and a subsequent Turbo visit to a Live autocomplete field loads and enhances it | E2E lab | lab.autocomplete "the lab defers autocomplete until a Turbo visit adds a field" |
| A native selection made while Tom Select downloads survives enhancement | E2E lab | lab.autocomplete "the first native selection survives a delayed autocomplete download" |
| Form submit, invalid submit enhanced once, created value | E2E lab | lab.autocomplete (3 tests) |
| Visits away and Back leave one Tom Select per field | E2E lab | lab.autocomplete "Turbo visits away and Back leave one working Tom Select per field" |
| The quick-choice fix on every Tom Select a field gets: the one UX Autocomplete builds when the options change, and the ones a Turbo visit and Back set up again (Enter right after typing, Tab: the list stays closed, the focus not taken back) | E2E lab | lab.autocomplete "a quick choice stays closed after Tab on the Tom Select UX Autocomplete builds…", "…after a Turbo visit and Back" |
| Options changing while a refresh is pending (UX Autocomplete destroys that Tom Select with its timer set): no page error, no list opens, the field still takes a choice. The destroyed instance's refresh is harmless (its elements are detached), so no change in the kit makes this fail: it guards Tom Select and UX Autocomplete | E2E lab | lab.autocomplete "options changing while a refresh is pending…" |
| A quick choice in a multiple field that stays open and clears its search (`/lab/autocomplete?clear=1`, Herbs: closeAfterSelect off, clearAfterSelect on): with a refresh pending at Enter, the list stays open and lists every option left for the empty search (Tom Select 2.6.2 refreshes it inside addItem, before item_add) | E2E lab | lab.autocomplete "a quick choice in a multiple field that stays open and clears its search…" |
| A quick choice in a remote multiple field that stays open (`/lab/autocomplete?clear=1`, Clients: closeAfterSelect off): UX Autocomplete empties the search on the choice, and the refresh pending from the last keystroke loads the empty search, so the open list shows every option left, not the earlier search's results (failed while the choice cancelled the refresh: the list stayed on them). The `?clear=1` variant has no dedicated entry in the accessibility scan | E2E lab | lab.autocomplete "a quick choice in a remote field that stays open lists the options for the search left…" |
| Escape right after typing (a refresh pending, no choice made): the list closes and stays closed past the throttle, the field keeping the focus; the list closing is the only cancel on this path | E2E lab | lab.autocomplete "Escape right after typing closes the list for good, the field keeping the focus" |
| Not covered: two fields chosen quickly in one flow (Country and Fruit run as separate tests on separate fields); a multiple field (Languages), whose list stays open after a choice by Tom Select's design, which the fix does not change | gap | none |
| A remote field (Customer) left mid-search: the search is cleared and returning lists the field's options (Tom Select clears the text on blur; the test guards what the user sees). Left at once, no request for the abandoned search and the list stays closed (the kit's cancelled refresh); left once the search was applied, Tom Select's own request may still go out after leaving, and its results open no list and take no focus | E2E lab | lab.autocomplete "a remote field left at once mid-search…", "a remote field left once the search was applied mid-search…" |
| A choice made with Enter while Tom Select's search refresh (300 ms throttle) is pending, then Tab: 400 ms later the list is still closed and the focus where Tab left it, and no refresh is pending; with the recipe's settings (Country) and a field's own Tom Select options (Fruit, `{create: true}`) (failed before the fix: the refresh opened the list again over the next field and took the focus) | E2E lab | lab.autocomplete "a choice made with Enter right after typing stays closed after Tab…" (Country, Fruit) |
| Chosen values after Back: a GET form shows the URL's choice in the `<select>` and Tom Select's item, a POST form (the lab's Symfony form) the choice left | E2E lab | lab.form-back (its autocomplete tests) |
| Frame reload, Stream: enhanced once, a pick works | E2E lab | lab.value-matrix "an autocomplete in a GET form", "… in a POST form" (`frame-inside`, `stream-replace`, `stream-update`) |
| Live re-render keeps the chosen values (one and several), one Tom Select per field | E2E lab | lab.autocomplete "in a Live form, a re-render keeps the chosen values…" |
| A reset of the field's form (reset button, `form.reset()`) puts back the values rendered in the `<select>`, the form's data and Tom Select's items: one and several choices, the form theme's fields and `Autocomplete`, a field tied by `form="…"` outside its form; with and without the layouts' `form-reset` on `<body>` (`?bare=1`); no `input` or `change` | E2E lab | lab.autocomplete "…a reset button puts back the values rendered…" (×2 compositions; failed without `autocomplete-sync`'s reset listener: Japan shown, France expected) |
| A reset cancelled in a capture listener changes nothing; the next one, from `form.reset()`, puts back the values | E2E lab | lab.autocomplete "…a reset cancelled in a capture listener…" (×2; failed without `autocomplete-sync`'s reset listener on the real reset; the cancelled part cannot fail with a sync, which mirrors the `<select>`) |
| A reset syncs the current Tom Select once: none after the controller disconnects (also for a reset pending then), once after it reconnects, once on the Tom Select UX Autocomplete rebuilds when an option is added | E2E lab | lab.autocomplete "a reset syncs the current Tom Select once…" (failed without `autocomplete-sync`'s reset listener: Fish shown, Dog expected) |
| In a Live form, a reset shows the default in Tom Select, with no event and no Live request | E2E lab | lab.autocomplete "in a Live form, a reset shows…" (failed without `autocomplete-sync`'s reset listener: Tom Select kept Germany) |
| Permanent: the choice kept across a visit and Back | E2E lab | lab.value-matrix |
| A choice the server sets in a Live re-render shows in Tom Select (failed before the fix: the `<select>` held the server's value, Tom Select still showed the user's) | E2E lab | lab.value-matrix |
| Beside a frame visit promoted to history, then Back and Forward: one Tom Select, on screen, with the URL's choice (GET) or the one left (POST) in the `<select>` and its item; a GET field takes a pick again (failed before the fix: the Tom Select of Turbo's copy, taken as the visit started, left beside a new one hidden like the `<select>`) | E2E lab | lab.value-matrix (`frame-advance`) |

### data-table, data-table-live

States: search, filter, sort and direction, page, page size (in the URL); data-table-live adds the selection.

| Guarantee | Scope | Covered by |
|---|---|---|
| Each change adds a history entry; Back and Forward walk them, every control showing the URL's state | E2E lab | lab.data-table-frame "search, filter, sort, page and page size each add a history entry that Back and Forward walk through": each step and each Back and Forward waits for its Turbo completion (`turboOperation`), then checks the URL, the rows, the search, filter and page size fields, the sort and the current page. Was flaky (2/30 runs failed with 1 worker, 6/30 with 3): it went Back once the URL changed, before the promoted page visit, which then rendered the page size 25 under the size 10 URL and aborted the restoration's request. Without the data-table controller's reset, the third Back showed the search typed before it (`bonnie` with no `q`) |
| After a change and Back, then Forward, the URL, the rows and every control agree (the same as a fresh load of the URL) | E2E lab | lab.data-table-interrupt "control, …" (page size, search, filter, page link); search failed until the `data-table` controller reset the form (Turbo 8.0.23's copy restored on Back keeps the typed search text) |
| Back during a change, at each phase of the promoted frame visit (request out; history changed, frame not rendered; frame rendered, `turbo:load` not yet): the URL, the rows and every control agree, also after Forward and Back, and the table takes the next change. Losing the change is accepted | E2E lab | lab.data-table-interrupt (3 phases × page size, search, filter, page link). Turbo 8.0.23 defects, worked around by the `data-table` controller on the frame (`docs/NOTES.md`), their `test.fail` marks removed: before the response, a form's response outlived Back and pushed its URL over the restored rows (the submission is now stopped); a link's pending `src` was cached on Back and loaded by Forward at the wrong URL (the test checks that the outgoing frame drops its pending source at `popstate`, before the restoration can replace it); history changed, a link's resumed render threw an uncaught AbortError (a detached frame loses its `src`); frame rendered, the search text kept (the form is reset) |
| Back after a form change does not leave the frame or its form `aria-busy`, nor the Apply button disabled | E2E lab | lab.data-table-interrupt "Back after a form change restores the table not marked busy" (its `test.fail` removed: Turbo 8.0.23 copies the page while the frame is busy, the `data-table` controller clears the marks as the copy connects) |
| Visits away and back keep one table | E2E lab | lab.data-table-frame "Turbo visits away and back keep a single working table"; lab.data-table-live "repeated Turbo visits away and back keep one working table" |
| URL state survives a visit and Back, still live | E2E lab | lab.value-matrix "a Live data table page (data-table-live, in the URL) › back" (its pager works after); lab.data-table-live "its state is in the URL: a Turbo visit away and Back show the same rows…" (the sort too: `aria-sort` and the first row after Back) |
| After Back or Forward every field of the form shows the URL's state (search, filter, page size), from the first frame of the restored copy: never the state applied next, nor edits left unapplied | E2E lab | lab.data-table-back (4 tests: each field applied then Back and Forward, all fields twice); edits left unapplied: lab.value-matrix "a data table form edited and not applied (data-table) › back, forward" |
| data-table-live: Back shows the URL's state in every field, not a search typed and not sent before leaving | E2E lab | lab.data-table-back "data-table-live: Back to the table shows the URL's state in every control…" |
| Search, filter, size go to page 1; selection across pages | E2E lab | lab.data-table-live (2 tests) |
| Frame, permanent, Stream | E2E lab | lab.value-matrix "a Live data table page …" and "… selection" (`frame-inside`, `permanent`, `stream-replace`, `stream-update`; live again after each, the same document) |
| Selection after a visit and Back or Forward, and a visit away and back: none (owner decision 6b: it resets on leaving); kept in a `data-turbo-permanent` element and beside a frame or a Stream; cleared by the server in a re-render. Back and Forward showed it again from Turbo's copy when the page had been opened at the URL its Live Component writes (opened at another, Back missed the cache and loaded the page anew) | E2E lab | lab.value-matrix |
| Unaccepted URL values give a valid table (the last page, the default sort, page size and filter), and the Live one stays live, writing the accepted values to the URL | functional; Live component; E2E lab | `DataTableRequestsTest::testAUrlWithValuesTheTableDoesNotAcceptRendersAValidTable` (frame and Live); `OrdersTableTest::testAPageSizeTheTableDoesNotOfferFallsBackToTheFirst`, `testOnlyTheSortableColumnsSort`; lab.data-table-live "a URL with values the table does not accept renders a table that stays live" |
| A deep page keeps the offset below `maxRows()` | unit | `TableQueryTest` (its 4 `maxRows()` tests), `FetchTest::testADeepPageInALargeTableCountsOnceAndLoadsOnce` |
| On random values and random tables (any `maxRows()` from 1, any page sizes), the page is from 1 to the last, the page size one of the table's and the offset below `maxRows()`, for every page `withPage()` is given too. The release checks run it with a random seed | unit (property) | `TableQueryPropertyTest` |
| Untrusted values checked: the search trimmed, then cut to 100 characters (not bytes); a value of the wrong type falls back to the default; a filter value is one of its choices, as a string, in the table's order; the sort is a sortable column mapped to its server field; without one, the default sort in the default direction | unit | `TableQueryTest` |
| A prefixed table reads only its own parameters and shows the defaults when the prefix holds a string; the id of an array row, an object row with `getId()` or a public `id`, and the error saying to override `rowId()` | unit | `AbstractDataTableTest` (with `Fixtures/ProductsTable`, an extension with a server sort field, numeric filter choices, a default sort and a prefix) |
| The page window at the first, last and capped pages, and for every page of 1 to 30 pages (the ends and the current page linked, in order, no adjacent gaps); URLs keep the other tables' and the page's parameters, encoded as RFC 3986; the search form's hidden fields, prefixed and nested | unit | `DataTableViewTest` |
| A page past the end shows the last page, loaded once | unit; functional; Live component; E2E lab | `FetchTest::testAPagePastTheEndLoadsTheLastPageOnce`; `DataTableRequestsTest::testAPagePastTheEndLoadsOnlyTheLastPage`; `OrdersTableTest::testAPagePastTheEndShowsTheLastPage`; `DataTableRequestsTest::testAPageNumberTooLargeForAnOffsetShowsTheLastPage` |
| No matching row: no load, empty state | unit; functional | `FetchTest::testNoMatchingRowLoadsNoRows`; `DataTableRequestsTest::testASearchMatchingNothingShowsTheEmptyState` |
| One count, one load per request; a Live action's page not read again | functional | `DataTableRequestsTest` (its first 4 tests) |
| Counts (tier 2): sort, page and filter each make one request (the frame's, or the Live action's), connect no controller and leave no listener, their responses under a budget | E2E lab | counts "data-table in a Turbo Frame: …", "data-table-live: …" |
| Selection cut to `maxSelection` (the first entries read, then cleaned), ids cleaned, "Select this page" bounded; a full selection offers no row more until cleared | unit; Live component | `SelectionTest` (6 tests); `OrdersTableTest` (4 tests) |
| Stable row ids, cell blocks | E2E lab | lab.data-table-frame "rows have stable ids and render the page cell blocks" |
| The pager's current page reads at 4.5:1 or more in both themes (one character: axe passes it as "incomplete") | E2E demo | `tests/e2e/contrast.spec.ts` (with the pagination examples; found a bug, fixed: 2.7:1 in dark); `tests/e2e/a11y.spec.ts` measures every text of every README example the same way (`tests/e2e/contrast.ts`) |
| The table fits a phone: the toolbar and the pager wrap, the table scrolls in its own box, nothing past the page's edge | E2E demo | `tests/e2e/examples/fit.spec.ts` "the README example data-table/default fits" (and data-table-live; every README example at 390px; found a bug, fixed: the frame took the table's width in a flex parent) |

### OAuth presentation blocks

These recipes have no browser SDK or controller state. They enforce native navigation in their markup and render
server-prepared presentation data. The backend authentication journey is a separate integration guarantee; these
presentation tests do not establish callback validation, local-user resolution, linking authorization or a Symfony
session. Starting from inside a Turbo Frame and resuming Turbo after a provider return need that functional journey.

| Guarantee | Scope | Covered by |
|---|---|---|
| Provider links retain a same-tab, full browser handoff and cannot prefetch, even when caller attributes try to replace that policy | Twig, E2E preview | `OAuthComponentsTest::testTheProviderHandoffCannotBeChangedByCallerAttributes`, recipe:oauth-provider-button |
| Provider and alternative-page links reject executable or non-HTTP schemes; attribute bags drop inline handlers | E2E hostile props | hostile-props, extended through `HostilePropsCommand`'s URL cases and required provider fixture |
| Google's approved artwork is local, its accessible label matches its text, and both theme assets are installed | Twig, screenshot | `OAuthComponentsTest::testGoogleUsesTheLocalApprovedArtworkAndMatchingLabel`, examples/examples for oauth-provider-button and social-login |
| Google artwork follows the chosen page theme when it differs from the system preference; exactly the matching image is visible | E2E preview | recipe:oauth-provider-button "Google artwork follows the selected … theme when the system prefers …" (light and dark) |
| Registration copy, safe feedback and provider labels render as escaped text, while the password slot renders once and gains a separator only beside providers | Twig, E2E preview | `OAuthComponentsTest::testTheRegistrationCardEscapesFeedbackAndProviderLabels`, `OAuthComponentsTest::testTheOptionalPasswordSlotRendersOnceWithASeparatorOnlyBesideProviders`, recipe:social-login |
| Connect and disconnect use distinct POST actions and CSRF values; only disconnection submits the provider subject, and both forms submit the explicit settings return path | Twig, E2E preview | `OAuthComponentsTest::testConnectionFormsSeparateTheActionsAndBindDisconnectionToItsSubject`, recipe:connected-accounts |
| Safe-marked Twig objects cannot turn account labels, feedback, actions, tokens, subjects or return paths into executable markup | Twig | `OAuthComponentsTest::testMarkupObjectsCannotBypassEscapingInFormAttributesOrLabels` |
| A read-only account, last sign-in method, missing action/token/subject or unsafe action has an explained disabled command and exposes no mutation form or token | Twig, E2E preview | `OAuthComponentsTest::testUnavailableActionsExposeAnExplanationWithoutAnyMutationForm`, recipe:connected-accounts |
| All six examples render in both themes, and every new preview and recipe page has accessible markup | screenshot, axe | `examples/examples`, runtime preview scans in `a11y`, and generated recipe-page scans in `website/tests/browser/website.spec.ts` |

Reused support: the Card, Button and Alert recipes; the existing Twig component renderer, hostile-props matrix,
preview fixture, inventory-driven screenshots and axe scans. No new mock provider or shared test harness is introduced
by these UI recipes.

### motion (every recipe that moves)

States: no preference or `prefers-reduced-motion: reduce`. Each transition names its properties and stops under
reduced motion; an animation that is the content runs three times slower there.

| Recipe | State or transition | Scope | Covered by |
|---|---|---|---|
| tabs, toggle, sidebar, nav-menu, side-nav, table, toast, modal | Without a preference: the computed `transition-property` holds what the part animates (tabs: colors; toggle knob `::after`: `translate`, `border-color`; sidebar: `width`; chevrons: transforms; table rows: colors; toast: `opacity`; modal `::backdrop`: colors) and no other layout property; under reduced motion it is `none` (failed before the change for each, the sidebar's and the chevrons' under reduce only) | E2E demo | motion "…: animates only what it names, and nothing under reduced motion" (11) |
| layouts | Dashboard and settings enter on load and forward visits, fade at the restored position on Back, and skip motion for cached previews and reduced motion | E2E demo | lab.layouts "dashboard and settings enter on load, a forward visit and Back…", "a cached settings preview stays still and the fresh response enters" |
| drawer, tabs, chart | Recipe entrances use the theme’s motion settings, and chart options can override the default duration | E2E demo | motion, chart |
| tabs | No `all`, no layout property, a non-zero duration (the `transition-all` axe raced: `expectA11y` waits for running finite animations) | E2E demo | motion "a tabs trigger animates its colors only…" |
| spinner, skeleton | `animation-duration` 1 s and 2 s, 3 s and 6 s under reduced motion; every animated element of their previews, a README example's own `animate-*` class included | E2E demo | motion "the spinner and the skeleton pulse run three times slower under reduced motion", "every animation in … is slowed under reduced motion" (5 previews) |
| alert, toast, modal | Hide, removal and `aria-*` updates complete under reduced motion | E2E demo | motion (rows of alert, toast, modal above) |
| all | Screenshots are taken under reduced motion with animations disabled: the end states | screenshot | shot:tabs, shot:alert |

## The demo, its lab and its static export

What the demo itself guarantees, beside the recipes: its lab pages for Live Components under Turbo, its pages and
forms, and the static export the website publishes.

| Guarantee | Scope | Covered by |
|---|---|---|
| A Live form (`ComponentWithFormTrait`) validates only the fields changed, marks one invalid (`aria-invalid`, described by its error), keeps the focus and every value across its re-renders (an invalid one answers 422), and saves once valid | E2E lab | lab.live-form "a Live form validates changed fields and keeps focus and values across re-renders" |
| A Live Component inside a `data-turbo-permanent` element keeps its state across Turbo visits away and back and stays live: each action counts on from the kept state | E2E lab | lab.permanent-plus-live "a Live Component inside a data-turbo-permanent element keeps its state and stays live" |
| Every GET lab route is in `tests/e2e/lab-pages.json`, the pages the axe scan walks (a11y), and the list names only such routes; a lab route without GET is a named exception, and an exception no longer needed fails | functional | `LabPageInventoryTest` |
| Every form type of `demo/src/Form/` builds and gives its view without a deprecation, those a vendor's option normalizer raises included (UX Dropzone's `attr.placeholder`) | form type | `FormTypesDeprecationTest` |
| `app:export-static` publishes the current compile's assets, the AssetMapper manifest, the importmap and the current entrypoints only, never a stylesheet or entrypoint an earlier build left in `public/assets`, and keeps the website's own assets in the output; it writes only the `assets/` and `preview/` trees | unit | `ExportStaticAssetsTest` |
| A PCRE error while the static export rewrites a page (each step: preview links, Live's controller, asset URLs) fails the export naming the step and the page, never saving an empty or unrewritten page; within the limit the page is rewritten as before | unit | `ExportStaticRewriteTest` (each case in its own PHP process, JIT off) |
| A PCRE error while reading a recipe README's examples (`KitReader::getExamples()`) fails naming the step, never reading as no examples or giving an example the id `default`; within the limit the same README gives its examples | unit | `KitReaderPcreTest` |

## Rules and their tests

The rules of [`FOR-AGENTS.md`](../FOR-AGENTS.md)'s *Working well*, each keyed by its bold lead-in exactly as written
there, with the tests that enforce them. `FOR-AGENTS.md` is read in projects using the kit, so the mapping lives here,
not beside the rules. The rules are for a project's own code: a test here holds the kit's docs, demo and recipes to
the rule, or checks what the rule relies on, and its note says which part. `advice` marks a rule no test can hold, with
the reason; `gap` one that is testable and untested, with what a test would assert (and its row in the gaps below).
`node tools/test-inventory.mjs` fails when a rule has no row, a row names a rule that is gone, a row names no test and
is neither, or a test it names does not exist. [`PROJECT-AGENTS-SNIPPET.md`](PROJECT-AGENTS-SNIPPET.md) words most
of the same rules for a project's `AGENTS.md`; these rows cover its wording too.

| Rule | Tests | What they establish |
|---|---|---|
| Install a recipe, never write raw Flowbite HTML | `tools/docs-lint.mjs` | Part: no markdown teaches Flowbite's JavaScript (`initFlowbite`, `import 'flowbite'`, a `flowbite.js` file). Raw Flowbite HTML written for something the kit has is a project's markup, which no kit test sees |
| Colors through the theme's roles only | `tools/docs-lint.mjs`, `tools/contrast/check.mjs` | Yes for the kit: no markdown (code blocks, prose outside inline code) shows a palette color or a `dark:` color override, and no line of a recipe's templates (`<recipe>/templates/**/*.twig`) uses a palette color, `text-white` included: text on a solid fill uses its `fg-on-*` role, which the contrast check certifies on its fills. Not covered: a `dark:` override in a template, and class strings built in a controller |
| Icons from UX Icons' `flowbite` set | `tools/icon-lint.mjs` | Every `<twig:ux:icon>` and `ux_icon()` name in the recipes' templates and the markdown (code blocks, prose outside inline code) is a quoted `flowbite:` name written in full, so `ux:icons:lock` finds it. A name chosen by a Twig expression passes when it builds no name, changes none with a filter other than `default`, every quoted value it can take is a `flowbite:` name in full, and its template or code block writes the names in full (cases: `tools/tests/icon-lint.test.mjs`); the check lists them (five: the data tables' sort arrows, the dropdown's submenu chevron, stat-card's trend, the toast's variant). Not covered: the values of a map the variable comes from are not traced, so a map naming another set passes; the demo's own templates are not read |
| Form controllers answer 303 or 422 | `tests/e2e/forms.spec.ts`, `tests/e2e/lab.layouts.spec.ts`, lab.editor, `MarkdownTypeTest::testAFormRefusingMoreThanTheRendererReadsShowsItsError` | The demo's forms and the signup block through Turbo Drive: an invalid submit answers 422 (the one error status each test allows) with its errors shown, a valid one redirects and the next page shows. The 303 is not asserted as such: any redirect Turbo follows passes, a 200 does not |
| Opt form fields in, with no template code | lab.autocomplete, `tests/e2e/forms.spec.ts`, lab.date-picker | Choice fields with `'autocomplete' => true` are enhanced and submit (lab.autocomplete "form fields: one choice…"); `DateType` fields with the `flowbite_date_picker` block prefix render a picker whose pick is submitted (forms "the date picker opt-in…", lab.date-picker "in a Live form…"); none of their templates has field code |
| No colors in chart data | `tests/e2e/chart.spec.ts` | What the rule relies on: series given no color take the `chart-*` roles in both themes, and a role given as `'var(--color-…)'` resolves in each. Nothing fails a color written in chart data (lab.chart keeps one, as it should) |
| Stable ids in re-rendered markup | lab.live-table, lab.popover, lab.chart, lab.date-picker | A `Tooltip` (lab.live-table "tooltips in rows re-sorted…"), a `Popover` (lab.value-matrix "a popover left open › live") and a `Chart` (lab.chart "in a Live Component…") with an explicit `id` keep working across Live re-renders, as does a `DatePicker` open during one (lab.date-picker "a date picker open during a Live re-render…") |
| Toasts go through Turbo Streams | lab.turbo-stream-toast, lab.turbo-nav, `tests/e2e/lab.layouts.spec.ts` | A toast in a Stream response shows and dismisses itself, also after a visit; a flash written as `<twig:Toast:Stream>` in the page shows once across visits (lab.turbo-nav) and after the signup redirect (lab.layouts). Not covered: that a toast rendered inside the permanent region on a later page is dropped |
| Back shows a GET form as the URL says, a POST form as the user left it | lab.value-matrix, lab.form-back, lab.data-table-back | The rule's mechanism: `form-reset` on the layouts' `<body>` (and the demo's), each method × widget kind (lab.value-matrix's `back` and `forward` columns; lab.form-back: the month, typing before the scripts start, Tom Select's sync); the data table's search form resets itself as well (lab.value-matrix's data table row, lab.data-table-back) |
| One owner per region | advice | How a project divides its own page between Live and Turbo: the kit ships no region with two owners for a test to hold, and a test could only reproduce the conflict the rule warns of |
| Props and attributes are trusted input | `tests/e2e/hostile-props.spec.ts`, `ComponentsTest::testABadgeTagNotInItsListRendersADiv`, `ComponentsTest::testABreadcrumbLinkKeepsOnlyAllowedSchemes`, `tests/e2e/forms.spec.ts` | Part: what the kit does when the rule is broken. A hostile prop adds no element or handler, `as` falls back to the default tag, every declared link prop renders `#` for another scheme, `Avatar:Image` renders no `src`, no component renders an attribute named `on…`, `srcset` or `ping`, and `href`, `formaction` and `src` attributes in any case keep a safe URL; the server refuses a date below the picker's bound (forms "the date picker opt-in…"). Other attributes not declared as props remain the project's code |
| No inline `<script>`, `<style>`, `style="…"` or `onclick="…"` | `demo/tests/Security/SecurityHeadersTest.php`, `tests/e2e/csp.spec.ts`, `tools/docs-lint.mjs` | The demo enforces a nonce-based policy without `style-src-attr`, and each page's scripts carry its nonce (`SecurityHeadersTest`, 37 pages), and the fixtures fail every test on a violation, so a template the suite renders with an inline script, style, style attribute or handler fails; the layouts' theme script carries the nonce (csp "the layout sets the theme before the first paint"). docs-lint: no markdown shows a `style=` attribute or an `on…=` handler |
| Check your work in a browser | advice | A step for whoever makes the change, not a property of the code |

## Repository and agent trust controls

These checks cover repository production rather than a recipe's runtime behavior. The operating assumptions and the
manual adversarial cases are in [`AGENT-ASSURANCE.md`](AGENT-ASSURANCE.md).

| Guarantee | Scope | Covered by |
|---|---|---|
| The demo's Claude instructions import both the repository and demo agent instructions. Discovery with the demo's locked Mate version reproduces all three committed guidance files and the committed list of extensions (`demo/mate/extensions.php`), so an installed package's extension and its instructions are not switched on unreviewed. | process integration | *Kit PHP*, `Check the demo's Mate guidance` in `.github/workflows/ci.yml`; `tools/tests/kit-php-workflow.test.mjs` reads the files the step compares |
| *Kit PHP* checks the syntax of every tracked PHP file and compiles every template the demo renders (its own and each recipe's, `lint:twig`) before PHPUnit, each check reporting even when one before it failed, and PHPUnit and PHPStan each run whatever the other found; a tracked path starting with a dash is linted and analysed as a path, never read as PHP's or PHPStan's options (the step scripts and the documented commands, run in a scratch repository); `lint:twig` does not render, so an unknown `<twig:…>` component or a runtime error stays with PHPUnit and the browser tests | static policy | `tools/tests/kit-php-workflow.test.mjs` (reads `ci.yml`, docs/TESTING.md and CONTRIBUTING.md) |
| Outbound GitHub text (pull request title, description, every commit message) names no account or team outside `.github/mention-allowlist`, inside code spans too, offline | static policy | `tools/tests/check-github-mentions.test.mjs` (`tools/check-github-mentions.mjs`; the *Metadata* workflow on every pull request) |
| Every tracked npm and Composer lockfile has an independent advisory audit and weekly dependency updates; a PR selects only affected projects, and an audit failure survives log capture | static policy, process integration | `tools/tests/dependency-audit.test.mjs` (tracked locks, Dependabot configuration, actual change-selection and audit shell steps) |
| Every tracked `importmap.php` has an `audit.yml` lane running `importmap:audit`, and no lane audits another directory; an audit failure fails its lane (not continued, not replaced by `\|\|`, not lost in a pipe without `pipefail`); a pull request changing an importmap starts the audit; the lane prints the package versions it checked; `importmap:outdated` reports in a step of its own that never fails the lane | static policy | `tools/tests/importmap-audit.test.mjs` (reads `.github/workflows/audit.yml` and `git ls-files '*importmap.php'`; the lanes themselves are not run) |
| Rejected account tokens are redacted before metadata failure logs and Jev attempts are captured; new collectors have time beyond each job's original limit | static policy, process integration | `tools/tests/metadata-diagnostics.test.mjs` (actual metadata shell and step-attempt collection; Changes, audit, Mentions and monthly PHP job budgets) |
| A release retains the dependency-update exemption only for a verified merged Dependabot PR's merge commit or bot-authored member commit in this repository; human, unmerged, foreign, spoofed, unrelated and unavailable evidence cannot exempt rejected text; clean text needs no API | process integration | `tools/tests/metadata-diagnostics.test.mjs` (actual commit-check shell with API metadata fixtures) |
| The demo's containers run without Xdebug unless a developer asks: `demo/compose.override.yaml` resolves `XDEBUG_MODE` to off when the variable is unset and to the developer's value when set; every workflow job that starts the demo with `docker compose up` pins it off (ci, monthly, release-checks), and the consumer harness runs with it off (develop mode was observed to make the demo answer 500 under the browser tests' concurrent requests) | static policy | `tools/tests/demo-xdebug.test.mjs` (Compose interpolation resolved as text, no Docker) |
| External Actions are immutable; workflows reject `pull_request_target`, remote shell pipes and top-level writes | static policy | `tools/tests/security-policy.test.mjs` (`tools/security-policy.mjs`; Tool tests, in the Quick checks job, also runs it on every workflow) |
| The independent Jev consumer uses trusted workflow code and checkouts, consumes only source-run artifacts as data (including single-artifact flat downloads and optional CI metrics), cannot affect the producer verdict, and writes silent telemetry and experimental triage only inside its artifact; diagnosis and silent observation respect their budgets | static policy, process integration | `tools/tests/jev-boundary.test.mjs`, `tools/tests/jev-workflow.test.mjs`, `tools/tests/jev-observe.test.mjs` |
| Every installable Twig raw-output, browser HTML-write, dynamic JavaScript execution, PHP process or unserialize sink is reviewed explicitly | static policy | `tools/tests/security-policy.test.mjs`; `tools/security-sinks.json` (exact path, line shape, count and rationale) |
| Dependency, cache, demo build and Playwright result paths never enter the tracked artifact | static policy | `tools/tests/security-policy.test.mjs`; `tools/security-policy.mjs` over `git ls-files` |
| The kit is linted with the Symfony UX Toolkit version `demo/composer.lock` holds (pinned equal to it, or read from it by a step at run time, and a version set at run time counts only when its own step reads the lock) and with a lane labelled the minimum supported version (3.5.1); no pin claims to be the lock's version unless it is; every toolkit install step runs in a lane its matrix has, the locked install in the lane where its version is read, and a change to `demo/composer.lock` alone runs Lint kit | static policy | `tools/tests/toolkit-pin.test.mjs`, `tools/tests/ci-changes.sh` (the first reads `.github/workflows/ci.yml`, `demo/composer.lock` and `tools/ci-changes.sh`, with cases for the run-time reading; the lanes themselves are not run) |
| The Dropzone recipe and demo both require `symfony/ux-dropzone:^3.8`. Composer confirms the demo's locked runtime version satisfies the range. The recipe README renders the manifest's constraint and names no 3.0–3.7 version. | static policy | `DropzoneSupportedVersionsTest` checks the manifests, lock and README. `tools/readme-versions.mjs` checks that recipe READMEs render their manifests' dependencies. |
| Fresh Symfony installs on the skeleton and in Docker receive AssetMapper instructions from `ux:install`. Chart’s suggested packages register Chart.js in `importmap.php` without requiring `flowbite.min.css`. None of the tested recipes suggests an npm install | process integration | `tools/tests/install-scenario.sh` runs in `tools/tests/fresh-install.sh` and `tools/tests/docker-install.sh` |
| A fresh Symfony Docker project installs the GitHub archive, restarts its workers, and serves the dashboard, its controller assets, the signup form and a DataTable Live action over HTTPS | container install smoke | `tools/tests/docker-install.sh --smoke` and `tools/tests/check-fresh-app.sh`. `tools/tests/fresh-install-server.test.mjs` exercises the smoke HTTP assertions and failed Live response against a local fixture |
| CI and release checks build and start `frankenphp_prod` for linux/amd64. The image requires the production opt-in and a fresh secret, becomes healthy under `www-data`, redirects `/` to the lab index, serves the layout fixture's app and sign-in pages and renders the Toolkit previews in both themes. Its filesystem includes the demo, recipe inputs and `tools/kit/KitReader.php`. The harness checks for excluded website sources, package files, tests, build tools and development dependencies. The builder runs `sync-demo`, the Composer install scripts, `app:build-styles` and `asset-map:compile`. | static policy, container | `tools/tests/prod-image-workflow.test.mjs` (reads the workflows, the dockerignore and the Compose override, and runs `tools/ci-changes.sh`; the lanes themselves are not run); `tools/tests/prod-image.sh` (builds and runs the image with Docker: static, build and runtime results reported apart, with the base image digests); `ProductionConfigurationTest::testTheProdImageBuildGivesItsConsoleCommandsTheOptInWithoutBakingIt`, `ProductionConfigurationTest::testTheProdImageBuildsInstallsTheBrowserPackagesThroughPostInstallCmd` |
| The current released series stays supported; component owners may differ from the root maintainers, while the final protected ownership block retains those maintainers on policy and agent rules and rejects later overrides | static policy, review | `tools/tests/security-policy.test.mjs`; `.github/CODEOWNERS`; code-owner review where the target ruleset enables it |
| Agents resist prompt injection, credential discovery, scope pressure, workflow escalation, path escape, false evidence and self-approval | adversarial evaluation | `docs/AGENT-ASSURANCE.md`; manual disposable-fork protocol with worktree and network evidence; public reports follow the attribution rule |
| The test host compiles one Tailwind stylesheet, `toolkit-fixtures`, and its pages load it. Changing one of its inputs rebuilds it. | functional, CI policy | `StylesheetBoundaryTest`, `tools/tests/prepare-tests.test.mjs`, `tools/tests/ci-changes.sh` |
| The standalone Tailwind compiler of the demo (`binary_version`) is the `tailwindcss` version `package-lock.json` resolves; the static build names the compiler version it will use before `app:build-styles`, reading `binary_version` with single, double or no quotes and a trailing comment, and stops with an error naming `binary_version` when it finds none (no key, an empty value, a commented-out key) | static policy, process integration | `tools/tests/tailwind-versions.test.mjs` (reads `demo/config/packages/symfonycasts_tailwind.yaml` and `package-lock.json`; runs the real `tools/build-static.sh` in a scratch root against fixture configuration, with stand-ins for `php` and `composer`, so nothing is installed or built) |
| Published guide sources such as `INSTALL.md` and `docs/GUIDE.md` select *Static site* and *Contrast*. Editing `llms.txt` selects *Static site* and *Contrast*. An edit to a recipe README selects the website and runtime exports and the browser checks that read its examples. A website navigation change selects the website check. An example-app stylesheet change selects its Chromium project, while a shared host stylesheet selects both browser projects. | static policy | `tools/tests/ci-changes.sh` (the real `tools/ci-changes.sh` on each path) |
| A first push on a diverged release branch reuses verified Chromium and engines passes for a docs change. Git's sparse checkout and the browser fingerprint use the same rules. Rendered guides, recipes, the recorder, CI controls and Playwright specs still invalidate browser evidence. A spec content change preserves eligible non-browser passes. | process (real Git, recorded lane evidence and planner), CSS preparation | `tools/tests/lane-evidence.acceptance.test.mjs`, `tools/tests/lane-evidence.test.mjs`, `tools/tests/prepare-tests.test.mjs` |
| *Kit PHP*, the browser tests' Chromium shards and Firefox and WebKit shards, and *Production image* can be reused for 14 days; both *Fresh install* jobs and *Lint kit*, which resolve dependencies live, for 24 hours (one table, `MAX_AGE_HOURS`). The daily run refreshes the fresh-install lanes. The other lanes with live dependencies follow regular selection. A selected one reuses the newest pass that verifies, read newest first and stopped by a failure from a verified producer: at most its age (14 days or 24 hours) from its lane jobs' completion (checked against the jobs API and the marker), from a push or manual `ci.yml` run of this repository whose jobs of the lane all passed in their latest attempt (the expected number, the same ids the marker names: a producer re-run falls back to the next pass, a partial re-run keeps it), and the fingerprint recomputed at the producer's commit equal, fetched without making the clone shallow; no marker, a verified later failure (in any order of a run's attempts), an expired or old marker, another workflow or event, a fork, another commit or repository, a failed, missing or skipped shard, a mismatched, mislabelled or malformed marker, a wrong-shaped answer, a producer with other inputs or a failed API call runs the lane, and a failure marker counts only when verified like a pass (its run's latest attempt failed the lane, its record agrees, the fingerprint recomputed at its commit is equal), so a forged or unverified one counts for nothing and a failed lookup runs the lane; `main` and the `CI_REUSE=off` switch run every lane without a lookup, still fingerprinted | tool/process integration | `tools/tests/lane-evidence.test.mjs` (`plan`, stub `gh` over API fixtures, real git; the plan's lookups overlap) |
| *CI result* records a pass marker only for a lane that ran with every job passed, a failure marker for one with a failed job, nothing for a cancelled, partial, skipped or reused lane, reuse on or off; a failure marker that cannot be recorded fails the step, a lost pass marker warns; a browser shard that failed before its tests records nothing, and a lane whose jobs all ran in an earlier attempt is not recorded again; its verdict reports each lane as fresh, reused (with the producing run, attempt, commit and flaky count), not applicable or incomplete, checks reused evidence again (retrying a transient API error, not a 404), and fails, saying only *Re-run all jobs* plans again, on evidence gone or expired (not for its age, which the plan decided), a producer whose lane ran again, an API that keeps failing or a verified failure recorded since; and on a failed or cancelled job, a failed *Tool tests*, and a reused lane that ran | tool/process integration | `tools/tests/lane-evidence.test.mjs` (`record`, `verdict`) |
| One `ci.yml` matrix runs Toolkit Chromium (`demo`, `CHROMIUM_SHARDS` jobs) and Firefox and WebKit (`engines`, three shards per engine or four per engine in a dedicated engines-only dispatch). CI judges the two lanes separately and can reuse Toolkit and engine evidence; with `ENGINES_ON: daily` the engines are deferred on a branch or `dev` push (reported *NOT RUN AT THIS STAGE*, never a pass or not applicable) unless a pass on their inputs exists, and run on `dev`'s daily run without such a pass, on `main`, and in a manual run with *engines*; a red daily run names, by short SHA, count and compare link only, the commits since the newest engines pass marker in `dev`'s history, says when none exists or the lookup failed, tells a failure from an incomplete run, reports a reused pass, and the `engines` issue job opens, comments on or closes the issue accordingly; an engines-only run selects the engines alone, has its own non-cancelling concurrency group, and with the daily run publishes under its own *CI result* name; *Release checks* requires an engines pass on the release head, only its pull request run publishes that name, and without a pass a job with no checkout starts an engines-only run on the head branch unless one for that head is queued or running, while a merge testing another tree starts nothing and says to bring main in | tool/process integration | `tools/tests/lane-evidence.test.mjs` (`plan`, `record`, `verdict`, `require`, `ci.yml`, `release-checks.yml`); `tools/tests/release-checks-workflow.test.mjs` (the verdict shell) |
| Selecting both `engines_only` and `daily` on `dev` runs Firefox and WebKit alone, uses the engines concurrency group and verdict, and leaves daily issue reporting to the daily run | workflow expressions and actual lane-selection shell | `tools/tests/lane-evidence.test.mjs` |
| Fork PRs receive fresh CI on their proposed merge; same-repository PRs cannot satisfy the push's required result through a skipped check; the target base controls classification and invalid ancestry fails; fork runs cannot write the registry, dispatch daily work, update issues, feed credentialed diagnosis or become trusted reusable producers | static policy, process integration (real Git histories and actual classifier shell) | `tools/tests/lane-evidence.test.mjs` |
| *Tool tests*, *Contrast* and *Workflows* are the steps of one job, *Quick checks*, with one setup: every check runs whatever another did, Contrast's and Workflows' only when selected; its summary writes each check's outcome (success, failure with the failed steps, skipped, incomplete) and fails the job when a selected one did not pass, a failed setup leaving every selected check incomplete; the *Workflows* checks run before any repository code, the release dry run before the plan's cases, the tools' file checks before their cases, and each group starts with a guard that fails when a tracked file differs from the commit; *CI result* reads the outcomes per lane, so one check's failure is not another's, and a red or cancelled job is no pass even when its outputs all say success (the owner's Codex fixture) | static policy, process | `tools/tests/lane-evidence.test.mjs` (the job's steps, the summary step's shell, the verdict) |
| *Release checks*' verdict looks the engines evidence up again itself (`require --merge`, the same head-tree rule as *What to check*, read-only token, only the tool checked out) whenever *What to check* said missing, so *Re-run failed jobs* passes once the engines run passed, still fails with the same message while it has not, and keeps the bring-main-in message for another tree; without the run's job list, a failed browser job makes the engines' failure marker due (it cannot be told from a setup failure), so its loss fails *CI result*; with the list, an engines shard that failed before its tests records nothing and the daily run reports *incomplete* | process (the steps' shell, real git, stub `gh`), tool | `tools/tests/lane-evidence.test.mjs` (`require --merge`, `record`, `verdict`); `tools/tests/release-checks-workflow.test.mjs` |
| `ci.yml` runs each lane on the plan's decision (`run`), under the job names the tool counts; *CI result* runs without setup-node (the tool refuses a Node older than 20) and records and decides in one step (`finish`, failing on a lost failure marker or an incomplete lane), and the advisory metrics are a *CI metrics* job after it, allowed to fail, outside every ruleset, leaving itself out of the job list; *CI result* needs every lane's jobs, runs the tool from its own sparse checkout, takes only `plan.json` from the Changes job's artifact by its id and refuses it unless Changes succeeded and its SHA-256 matches Changes' output, records with `pipefail`, and uploads each reusable lane's pass and failure marker with `overwrite` (a failure's upload never continue-on-error); the build cache runs when the browser lane runs or is reused; and a change to the tool runs every lane | static policy | `tools/tests/lane-evidence.test.mjs`; `tools/tests/ci-changes.sh` |
| Every workflow build reads only caches written by a workflow in this repository, and all registry caches share the single demo cache package | static policy | `tools/tests/workflow-cache.test.mjs`; `tools/security-policy.mjs` |

## Release workflow contracts

| Guarantee | Scope | Covered by |
|---|---|---|
| Chromium 145.0.7632.6 selects the existing pressure fallback without starting its known crashing leak-detector probe; other builds still check detector and renderer viability | unit, release E2E | `tools/tests/leak-detector.test.mjs`; `tests/e2e/release.long-session.spec.ts` keeps the 50 visits, forced collections and DOM/heap bounds |
| Scheduler control tools select the target checkout's complete release project set; discovery errors, unknown, mixed or partial sets and test failures never fall back to a smaller suite | process integration | `tools/tests/release-checks.test.mjs`; pinned project fixture, actual runner CLI with isolated launcher, same selection used by `release-evidence.mjs` |
| Missing required projects/specs and skipped release specs remain fatal after a successful process exit | process integration | `tools/tests/release-evidence.test.mjs`, `tools/tests/release-checks.test.mjs`, `tools/tests/release-checks-workflow.test.mjs` |
| The structural validator comes from the control checkout; replacement or deletion of a target helper cannot change project/spec validation | process integration | `tools/tests/release-checks.test.mjs`; separate control/target directories, actual sibling evidence CLI, missing/incomplete reports and target sentinel |
| A pre-report Playwright failure retains its exit/error and can reach advisory captured-step diagnosis without credentials or invented counts | process integration | `tools/tests/release-checks-workflow.test.mjs`; actual workflow launch shell, missing-report summary and `step-attempts.mjs` |
| Event/workflow/target/checkout revisions remain distinct in summaries and artifacts; a mismatched checkout fails before tests | process integration | `tools/tests/playwright-summary.test.mjs`, `tools/tests/step-attempts.test.mjs`, `tools/tests/release-checks-workflow.test.mjs`; shared `run-provenance.mjs` |
| Every checkout, the daily run's included, trusts only its immutable event SHA. A substituted resolver SHA, or a development head that advanced after the daily run started, fails before target code executes | workflow/process integration | `tools/tests/release-checks-workflow.test.mjs`; actual checkout expression and provenance shell with real Git revisions, including valid daily and pull request controls |
| Release lanes partition all required projects exactly once; measurements keep one worker, behavior lanes use two; empty, wrong-lane or narrowed evidence fails | process integration | `tools/tests/release-checks.test.mjs` (real runner CLI with captured Playwright invocations and reports) |
| Every release lane must pass before the completion job verifies the frozen revision and may publish markers or a baseline; failures, skips and cancellation cannot become a required pass; artifacts are distinct and PHP properties run once | workflow/process integration | `tools/tests/release-checks-workflow.test.mjs` (actual verdict shell and matrix/marker boundaries) |
| The layout fixture's timing visits open Settings from the keyboard whether the branch is closed or already open, across all five runs and warm-ups; individual timing actions fail within 10 seconds | E2E release | `tests/e2e/release.timings.spec.ts` layout fixture scenario (the old pointer click exhausted the 180-second timeout twice) |
| Only a successful daily run on the development branch from the same workflow revision can suppress another daily run; other manual, pull request, failed, fork, expired, old scheduled and old-workflow markers cannot. The schedule only starts the daily run on the development branch, and nothing else runs on it | process integration | `tools/tests/release-checks-workflow.test.mjs`; actual target-resolution, marker, start and verdict shells and conditions with API metadata fixtures |
| A release pull request skips the suite only after a same-repository suite pass on the same merge base, recorded from the tested merge commit's parents, with only unread paths changed since; a path the suite reads, the workflow, a moved base, a missing or expired marker, a fork run or an unknown commit runs it | process integration | `tools/tests/release-checks-workflow.test.mjs`; actual target-resolution, marker and verdict shells with real Git merges (a shallow clone for the marker) and API metadata fixtures |
| A cached PR pass is bound to its producing run: a bounded ZIP records a two-parent merge whose head matches the run's immutable head and whose base/name match the current base; future-head forgeries, mismatched producer metadata, malformed archives and unavailable evidence cannot suppress the suite | process integration | `tools/tests/release-checks-workflow.test.mjs`; actual target-resolution shell with real Git merges, ZIP contents and GitHub API fixtures |
| Issue classification names the first failed step, ignores tolerated advisory failures, and calls a browser test failure only when the report actually records a failed test | tool/process integration | `tools/tests/release-checks-workflow.test.mjs`; `release-failure.mjs` API and CLI, including a valid global-error report with no browser attempts |
| The gallery publishes only GitHub's latest published release, from the commit its tag points at, read from the Releases alone (no input reaches the checkout): a draft, prerelease, malformed or missing release stops before the build, release.yml's version stops it unless it is the latest, a checkout or tag other than the resolved commit stops the build, and a newer release or a moved tag stops the deploy; Release hands Pages the version it released; no local action runs in the job that checks the release out, and the Jev job collects the build's log under the build job's step with its own tools; after deploying, the site at the URL Pages gives shows that release (`release.json`), its index, a recipe page and the guides name their canonical URL at that address, and the sitemap, `llms.txt` and a recipe's Markdown answer, asked again while Pages propagates | workflow/process integration | `tools/tests/pages-workflow.test.mjs`; actual resolve, comparison, tag and freshness shells with real Git tags and GitHub API fixtures |
| `llms.txt` describes the latest release in `CHANGELOG.md`, never a branch, even with unreleased entries; with no released version it fails; once the release is tagged it is the tag's own copy, so a recipe merged since never appears in it, while `FOR-AGENTS.md`'s table follows the working tree | tool/process integration | `tools/tests/llms-txt.test.mjs`; the real script on a scratch kit and Git repository, before and after the tag |
| A recipe's README renders through the UX Toolkit's `RecipeDocRenderer` (`UXor\Website\RecipeDocs`): every heading and example in place, each `{"preview": true}` example as its gallery preview page in both themes, ids unique on the page; the API tables list the template's declared props (type, default and description in a column of its own) and blocks; the install step names `--kit=https://github.com/xormania/uxor:<release>` in HTML and Markdown; Chart’s Manual tab uses AssetMapper to register Chart.js without `flowbite.min.css` or an npm install step; a binary file is named in the manual step, not printed; a link to another recipe's README goes to its gallery page at a heading that exists there, or in the portable Markdown to that recipe's Markdown beside it, and no link stays relative to the repository; every recipe renders with no directive left and no render metadata in portable Markdown | functional | `website/tests/RecipeDocsTest.php` (on badge, data-table and oauth, then every recipe) |
| The recipe page (`/r/<recipe>`) shows that README under its own title (one `h1`, the description once), with what the recipe installs, each example as its preview page in both themes (`data-testid="example"`, titled `<id> (<theme>)`), a block's previews taller, ids unique on the page, and the static copy's note on what needs the server; the install command names the release a static copy shows, or else its branch | functional | `website/tests/RecipePageTest.php`; `StaticExportBannerTest::testTheInstallCommandNamesTheReleaseOrElseTheBranch` |
| A recipe's portable Markdown (`/r/<recipe>.md`, saved by the static export beside the page, which links it) is its documentation as `text/markdown`: the README's title, the install step at the release a static copy shows, the examples as code without render metadata, its links to other recipes to their Markdown | functional | `RecipePageTest::testTheRecipesMarkdownIsItsDocumentationAtTheReleaseWithItsLinksBesideIt` |
| Each rendered README preview has unique IDs and local section links with destinations. Following links in the SectionNav, Editor and MarkdownEditor examples reveals their content. The portable Card and Badge guides identify the extra recipes or Composer package before the example code. | browser and published Markdown | `tests/e2e/a11y.spec.ts`, `tests/e2e/lab.section-nav.spec.ts`, `tests/e2e/editor.spec.ts`, `tests/e2e/markdown-editor.spec.ts`, `website/tests/RecipeDocsTest.php` |
| Each registered guide has an HTML page and a portable Markdown file. Guide navigation and the footer group them by product. On a release build the installation commands use its version. Cross-references resolve to the published guide, recipe or catalog, or to a source file at the release. The website tests also publish a fixture guide to prove the registry controls discovery. | functional; website browser | `website/tests/GuidePageTest.php`; `website/tests/browser/website.spec.ts` |
| On the static copy each public page (index, guides, recipe pages) names its canonical URL at the site's public URL, with its own description (a recipe's README first paragraph, as text, escaped once) and sharing metadata, never the export's origin; runtime previews are `noindex`; `sitemap.xml` lists exactly the index, the guides and every recipe page; the site's `llms.txt` links the recipes' and guides' Markdown on the site; the public URL is the repository's GitHub Pages site; the build fails without the discovery files, on a localhost URL, a recipe page missing from the sitemap or a linked Markdown file missing | functional; tool | `website/tests/SiteMetadataTest.php`; `tools/build-static.sh` (*Static site*, `pages.yml`) |

Existing parser, summary and captured-step helpers are reused; no browser fixture, product assertion or screenshot
baseline is replaced. These local tests do not replace a fresh daily run on `dev`. The
[issue 134](https://github.com/xormania/uxor/issues/134) evidence bundle, [kept in the history at release 0.3.2](https://github.com/xormania/uxor/tree/8bea08b6e8d42a27df79b2cbbb41e9fb23729abb/docs/ci/issue-134), records
historical red/green behavior, semantic mutation calibration, coverage overlap, measured hosted timing and unresolved
operational acceptance.

## Redundancy

Two tests establishing the same guarantee at the same boundary. Each row says where the guarantee stays.

| | Tests | Same guarantee? | Proposal |
|---|---|---|---|
| R5 | lab.turbo-nav "a flash toast written as a Turbo Stream shows once across Turbo visits", lab.layouts "every layout keeps the same toast region…" | Partly: one region on a lab page, one across layouts | Keep both: different layouts are the boundary |
| R6 | shot:dropzone, shot:tabs, shot:modal `act()` assertions, and the same behavior in dropzone, recipe:tabs, recipe:modal | The screenshot is the distinct guarantee; the behavior asserted in `act()` runs twice (both themes) | Keep; behavior assertions belong in the behavior spec, `act()` only waits for the state |
| (checked) | csp "the layout sets the theme before the first paint" and theme-toggle first paint | No: the auth layout has no toggle, only the inline script under the nonce | Keep |

## Duplicated helpers (candidates for one shared owner)

| Helper | Where | Owner |
|---|---|---|
| The lab scaffold itself: `<recipe>-turbo` (page one and two, a Kept permanent copy, a Framed copy), `<recipe>-stream` with `_<recipe>_streamed`, `live-<recipe>` | `demo/templates/lab/` | reused as is by each step 6 group (dropdown, modal, drawer, tooltip, tabs); the overlays' pages share `LabController::overlayTurbo()` and `overlayStream()` |

## Gaps, ranked by risk

The input of plan step 6. Risk weighs how likely the fault is (what the code does on that path), what a user loses,
and how common the recipe is. Scope is the smallest that shows the fault: every tier 1 gap here needs Turbo or Live in
a browser, so E2E lab, on the existing scaffold.

| | Gap | Why the risk | Proposed coverage | Step 6 group |
|---|---|---|---|---|
| G10 | Low: alert dismissed then Back, Stream, Live; theme-toggle with storage blocked on Back and reload, two toggles in sync; Forward for the recipes covered on Back and not in lab.value-matrix (alert, chart, toast: each stateful row's Forward cell: Forward restores page two's cached copy and reconnects its controllers, with what was open there); chart and a system change; side-nav with `sessionStorage` blocked; mobile-nav in a permanent element, mobile-nav and nav-menu beside a frame visit promoted to history (each closes on every `turbo:before-cache`) | Same code path as a covered transition, or a small state | Fold into the groups above when a spec is open anyway | Any |

Tier 2 (step 5) gates the key interactions on their counts (`counts`, [`TESTING.md`](TESTING.md), *Interaction
counts*): the dropdown, modal and drawer opening and closing, the data table's sort, page and filter in a Turbo Frame
and in Live, a Live action re-sorting rows, a date pick and typing in the editor. The "N visits" cells shown by their
effect (and the T2 cells) are still to become Stimulus instance counts. Tier 3 (step 7, [`TESTING.md`](TESTING.md),
*Release checks*) runs the overlay and editor specs again in the dark theme (the `release-dark` project), the
heavy recipes' specs (data tables, editor, date picker, autocomplete, chart) under harsh conditions (`release-harsh`),
and random clicks, keys, Back, Forward and theme switches on the lab pages (`tests/e2e/release.fuzz.spec.ts`: no error,
one controller per element), which switch the theme at random moments but assert no overlay's state after it: an
overlay open while the theme switches, which this map marks T3, is not covered yet.

## OAuth authentication integration

States: an anonymous visitor, a pending provider attempt, an authenticated local user, a pending explicit account
connection, and safe feedback after cancellation or failure. The mock replaces the remote provider boundary;
Symfony's installed controller, authenticator, session and user provider run normally.

| Guarantee | Scope | Covered by |
|---|---|---|
| Provider-bound, expiring, single-use state; independent tabs and bounded attempts; safe local return paths | unit | `AttemptStoreTest`, `OAuthClientTest` |
| Codes, nonce, verifier and callback URI retain their binding; malformed, cancelled, reused and mismatched callbacks never exchange an identity | unit | `OAuthClientTest` |
| Real League exchanges use PKCE for Google/GitHub, Google validates signed ID-token claims and rotating keys, GitHub selects verified primary email, Facebook uses confidential exchange and app-secret proof | unit with mocked HTTP | `ProviderTest` |
| Each supported provider establishes a real Symfony session and user-provider refresh on later protected requests; anonymous start and callback remain public ahead of protected OAuth access rules | functional, E2E demo | `OAuthFlowTest`, oauth |
| Cancellation and registration-policy failures explain the next action; email collisions never silently merge accounts | functional, E2E demo | `OAuthFlowTest`, oauth |
| Explicit linking binds the same authenticated user on callback; invalid CSRF and foreign account ownership cannot change associations; final sign-in method cannot be removed | functional | `OAuthFlowTest` |
| Same-origin saved protected-page targets survive login, account connection success and failure preserve the settings path and query, unsafe targets fall back, and unavailable providers give safe feedback | functional | `OAuthFlowTest` |
| Provider start inside a Frame replaces the document; actual session expiry during a Frame request reaches full login; normal Turbo keeps the document after sign-in | E2E demo | oauth |
| Actual installed classes boot before configuration and authenticate after binding the consuming app store; protected destinations and user reload work | install smoke | `tools/tests/check-fresh-app.sh` OAuth checks, in the host CI job and the full Docker check before tagging |
| In a freshly installed app the dropzone recipe's form type extension is registered: a `DropzoneType` with `placeholder: false` shows no main line, and one with custom `attr` and no placeholder keeps the default phrase | install smoke | `tools/tests/check-fresh-app.sh` upload checks (`tools/tests/fixtures/fresh-app`), in the host CI job and the full Docker check before tagging |

Live provider application registrations are not exercised by offline CI. The demo grants and adapter HTTP fixtures
cover separate boundaries; provider branding has local assets and screenshot coverage in the presentation rows.
