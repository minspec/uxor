# For agents

## Quick start

Choose the lane that fits the application — both install the exact same UXor recipes with zero runtime lock-in:

### Option 1 — Fast start with a coding agent (Recommended, dev-only)

Use the [Symfony Docker quick start](INSTALL.md#symfony-docker-quick-start) for a fresh project. Otherwise inspect the
app's runtime dependencies and Flex registrations first. Review [Optional companion packages](INSTALL.md#optional-companion-packages)
and confirm the app permits both plugins before running these commands in its PHP environment.

**Before installing or upgrading**, check whether the application allows Symple's default setup. It writes project
configuration, initializes Mate and runs discovery, which can update `AGENTS.md`, `CLAUDE.md` and skills.
To opt out, run `composer config --json extra.symple.auto-setup false` first. Use this option if you need
to redirect Mate output or supply a different host path for Docker.

```bash
composer require 'symfony/twig-bundle:^8.2' 'symfony/ux-twig-component:^3.9' symfony/monolog-bundle
composer config allow-plugins.symfony/ai-mate-composer-plugin true
composer config allow-plugins.minspec/symple true
composer require --dev minspec/uxor-companion:^0.2.1 \
    'symfony/ai-mate:^1.0@beta' 'symfony/ai-mate-composer-plugin:^1.0@beta' \
    'symfony/ai-monolog-mate-extension:^1.0@beta' 'symfony/ai-symfony-mate-extension:^1.0@beta'
```

Keep bundles registered for all environments in regular dependencies. The beta allowances apply only to Mate
packages. Companion supplies Toolkit, the HTTP client and Symple for development. Run `vendor/bin/uxor inspect --format=json`
and compare the bundled references (including `uxor://reference/FOR-AGENTS.md`) with the project's chosen release before following a catalog command or the
`uxor-setup`, `uxor-build` and `uxor-verify` skills. Review the installation diff and preserve project instructions.
Follow the [walkthrough](INSTALL.md#symfony-docker-quick-start) for manual setup, verification and a clean `--no-dev` boot.

### Option 2 — Recipes only (Zero dev companion packages)

For an application with zero dev companion packages, follow [Set up the toolkit](INSTALL.md#requirements) and install
recipes directly with Symfony UX Toolkit:

```bash
php bin/console ux:install theme --kit=https://github.com/minspec/uxor:<version>
php bin/console ux:install button --kit=https://github.com/minspec/uxor:<version>
```

Use [the documentation index](llms.txt) to find guides, recipes, props, and dependencies.

<!-- bundle:omit:start -->
Published latest-release site indexes are also available at [`llms.txt`](https://minspec.github.io/uxor/llms.txt) and
[`recipes.json`](https://minspec.github.io/uxor/recipes.json).
<!-- bundle:omit:end -->

## What you get

UXor is an independently maintained Symfony UI library, distributed as a
[Symfony UX Toolkit](https://symfony.com/bundles/ux-toolkit/current/index.html) kit: Twig
components, Stimulus controllers, a form theme, page layouts and blocks (ready-made parts of a page), styled with
Tailwind CSS v4 and UXor's semantic theme stylesheet (`uxor.css`). Each one is a recipe: `php bin/console ux:install <recipe>` copies its files into
the application, which owns and may customize them. The standalone Composer package `minspec/uxor-companion` is an optional
all-in-one dev starter that bundles these references, Mate tools and skills, static wiring diagnostics, Symfony UX
Toolkit, and `minspec/symple`; it installs no recipes.

Use UXor's documentation and the project's installed code as the source of truth for UXor behavior. Toolkit
installation support and the icon set (`lucide`) describe current integrations that can evolve with UXor's
requirements and compatibility commitments.

- Every interactive behavior is a `uxor-*` Stimulus controller, so components keep working through Turbo visits,
  Turbo Frames and Streams, and Live Component re-renders.
- Colors come from the theme's color roles, which switch with light and dark and pass contrast checks.
- The components print no inline script, style or event handler: they work under a strict Content Security Policy.
- Each recipe's README describes its props, examples, forms, Live Components and Turbo Frames. Read the relevant
  recipe documentation when the task needs it.

## Set up the application

Inspect the application's existing dependencies, asset pipeline and installed components. Follow
[Set up the toolkit](INSTALL.md) to configure Symfony UX Toolkit, AssetMapper, StimulusBundle and
Tailwind CSS v4. Keep the project's chosen recipe revision and customized templates.
[Choosing a revision](INSTALL.md#choosing-a-revision) covers a first install, an existing recipe and an
explicitly requested evaluation of unreleased work.

## Building with the recipes

1. Establish the installed recipe revision from the application's recorded installation or update history.
   If it is unknown, say so; the optional companion package's version and the current documentation do not establish the
   origin of copied or customized recipe files.
2. Install the recipes the task needs. `ux:install` brings the recipes a recipe depends on. Run the printed
   `composer require` and `importmap:require` commands for the recipe's packages.

   ```bash
   php bin/console ux:install <recipe> --kit=https://github.com/minspec/uxor:<version>
   ```

   Use the application's chosen tagged release (`X.Y.Z`) by default. Explicitly requested testing of unreleased
   work uses a full commit SHA, recorded with the results; [revision guidance](INSTALL.md#choosing-a-revision)
   explains how to choose and report it.

3. Read the recipe's README for the chosen revision before using it: `<recipe>/README.md` in UXor.
   Check the application's installed files for local adaptations.
4. **Start with blocks first.** Pages extend `layouts/app.html.twig` (`ux:install layouts`), or `auth`, `settings`,
   `error` or `blank`. Check the **Blocks** table (and the screen-to-block map in [`docs/RECIPES.md`](docs/RECIPES.md#screen-to-block-map))
   before hand-assembling primitives: blocks such as `resource-index`, `resource-detail`, `form-page`, `danger-zone`,
   `user-menu`, `notification-center`, `settings-*`, `team-members`, `billing-overview`, `pricing-table`, `faq-section`,
   `onboarding-checklist`, `login`, `reset-password`, and `verify-email` compose the kit's primitives, security checks,
   and responsive container queries for you.

## Optional Composer companion and application guidance

The independently released [`minspec/uxor-companion`](https://github.com/minspec/uxor-companion) Composer `library`
([Packagist](https://packagist.org/packages/minspec/uxor-companion),
[security advisories](https://github.com/minspec/uxor-companion/security/advisories/new)) is the recommended
all-in-one `require-dev` starter: it provides UXor Mate skills (`uxor-setup`, `uxor-build`, `uxor-verify`), Mate
tools, and `vendor/bin/uxor` to search recipes, read bundled references, and check project wiring — and pulls in
`symfony/ux-toolkit`, `symfony/http-client`, and [`minspec/symple`](https://github.com/minspec/symple).
Automatic setup grants no standing permission to run application code. Developers who want UXor Companion without `minspec/symple` can
disable or replace the `minspec/symple` plugin; [`minspec/symple`](https://github.com/minspec/symple)
([Packagist](https://packagist.org/packages/minspec/symple),
[security advisories](https://github.com/minspec/symple/security/advisories/new)) also works standalone in any
Symfony application for Mago/Serena static analysis and headless browser diagnostics. Review compatibility and
execution boundaries in [Optional companion packages](INSTALL.md#optional-companion-packages).
Recipe installation always uses Symfony UX Toolkit's `ux:install`.

For a kit-only application, the short [`PROJECT-AGENTS-SNIPPET.md`](docs/PROJECT-AGENTS-SNIPPET.md) is an optional
starting point when the application wants persistent UXor guidance. Adapt it to the installed components and merge
it with existing project-owned instructions; preserve the application's workflow and permissions.

## Which recipe

Every recipe, as [`docs/RECIPES.md`](docs/RECIPES.md) lists it:

<!-- recipes:start: written by tools/llms_txt.py from docs/RECIPES.md's tables; edit those, then run it -->

**Theme**

| Install | What it is |
|---|---|
| [`theme`](theme/README.md) | UXor's light and dark color roles (derived from `--uxor-brand`), on-fill text roles (`fg-on-*`), chart series, motion tokens, and low-specificity base form-control styles as one stylesheet (`uxor.css`) for Tailwind CSS v4. |
| [`theme-toggle`](theme-toggle/README.md) | A button switching between the light and dark themes, remembered in `localStorage` and following the system preference until the user chooses. |

**Shared code**

| Install | What it is |
|---|---|
| [`attributes`](attributes/README.md) | Shared Twig filters (`uxor_safe_attributes`, `uxor_safe_url`, including `same_origin` POST form action validation) enforcing UXor's HTML attribute and URL policy across all Twig component recipes. Copies PHP classes into `src/UXor/`. |
| [`dialog`](dialog/README.md) | Shared `DialogController` base class and native `<dialog>` entrance and exit transitions for `modal`, `drawer`, `command-palette`, and `confirm-dialog`, one JavaScript module using the Web Animations API and respecting `prefers-reduced-motion`. |
| [`floating`](floating/README.md) | The positioning shared by `dropdown`, `popover` (so `date-picker`) and `tooltip`, one JavaScript module: a floating element placed next to the element it belongs to, flipped to the other side when it does not fit, kept in the viewport and following it on scroll and resize. |
| [`navigation`](navigation/README.md) | What the navigation recipes (`nav-menu`, `sidebar`, `side-nav`, `section-nav`, `mobile-nav`) share, one JavaScript module: the current page's link marked `aria-current="page"`, whether a click on a link navigates this tab, a navigation opened over the page closed once the screen grows. |
| [`turbo`](turbo/README.md) | Two JavaScript modules (`uxor-turbo.js`, `uxor-pending.js`) and two Stimulus controllers (`uxor-change-cue`, `uxor-ephemeral`) for Turbo cache and promoted-frame detection, scoped pending cues, single-record change emphasis, and ephemeral secret cleanup across Turbo snapshots and native bfcache. |

**Basic components**

| Install | What it is |
|---|---|
| [`alert`](alert/README.md) | A message for information, success, a warning or an error, optionally dismissible. |
| [`avatar`](avatar/README.md) | A user's picture, with a fallback, in several sizes, round or with rounded corners. |
| [`badge`](badge/README.md) | A small label or count next to other content, such as a number of comments. |
| [`button`](button/README.md) | A button, or a link that looks like one, in several colors, sizes and styles. |
| [`button-group`](button-group/README.md) | Several buttons or links joined into one control. |
| [`card`](card/README.md) | A box grouping related content: text, images, a form. |
| [`checkbox`](checkbox/README.md) | A square box to select one or more options. |
| [`dropdown`](dropdown/README.md) | A menu that opens from a button and closes when the user clicks or focuses outside it. |
| [`indicator`](indicator/README.md) | A dot or number placed on another element: a status, a count, a loading label. |
| [`input`](input/README.md) | A single-line field for any input type: text, email, number, password, URL… |
| [`kbd`](kbd/README.md) | A keyboard key or shortcut shown in text. |
| [`label`](label/README.md) | A text element that identifies form controls and other content. |
| [`modal`](modal/README.md) | A dialog over the page, as a native `<dialog>`, with a close button. |
| [`pagination`](pagination/README.md) | Links to the pages of a long list. |
| [`radio`](radio/README.md) | A round button to choose one option among several. |
| [`select`](select/README.md) | A list to choose one or more options. |
| [`skeleton`](skeleton/README.md) | Placeholders shaped like the content that is loading. |
| [`spinner`](spinner/README.md) | A spinning indicator for a loading state. |
| [`table`](table/README.md) | Rows and columns of data. |
| [`tabs`](tabs/README.md) | Tabs that switch between panels in place, in a row or a column, with the arrow keys of the WAI-ARIA tabs pattern. |
| [`textarea`](textarea/README.md) | A multi-line text field, for a comment or a description. |
| [`toggle`](toggle/README.md) | A switch for an on/off setting. |

**More components**

| Install | What it is |
|---|---|
| [`accordion`](accordion/README.md) | Vertically stacked disclosure sections that expand and collapse in place, with single or multiple open modes and keyboard navigation. |
| [`breadcrumb`](breadcrumb/README.md) | A trail of links showing where the current page sits in the site hierarchy. |
| [`calendar`](calendar/README.md) | Pick a date, several dates or a range inline: keyboard navigation, disabled dates and bounds, several months, locales, right to left, hidden inputs for forms and a `model` prop for Live Components. |
| [`chart`](chart/README.md) | Charts with Symfony UX Chart.js in the theme's colors, light and dark, each with its data as a table; from arrays or `ChartBuilderInterface`, updated in place by Live Components. |
| [`command-palette`](command-palette/README.md) | A `Cmd+K` / `Ctrl+K` quick-search and command modal built on native `<dialog>`, with live client filtering and keyboard navigation. |
| [`confirm-dialog`](confirm-dialog/README.md) | A native `<dialog>` confirmation prompt with brand and danger variants and optional `Turbo.config.forms.confirm` integration. |
| [`copy-button`](copy-button/README.md) | A one-click clipboard button with check feedback, screen-reader live announcement, and Turbo cache cleanup. |
| [`data-table`](data-table/README.md) | A server-driven table: search, filters, sortable columns, page size and pages in a Turbo Frame, with Back and Forward through each state. Copies PHP classes into `src/UXor/`. |
| [`data-table-live`](data-table-live/README.md) | `data-table` as a Live Component: search while typing, filters, sorting, pages and row selection for bulk actions, its state in the URL. Copies PHP classes into `src/UXor/`. |
| [`date-picker`](date-picker/README.md) | A date or a range picked in a calendar that opens from a button or a typed field; a `DateType` opts in through the form theme. |
| [`drawer`](drawer/README.md) | A panel sliding over one side of the page, for navigation, filters or details, as a native `<dialog>`. |
| [`empty-state`](empty-state/README.md) | What a list or page shows when it has nothing yet, with a way forward. |
| [`mobile-nav`](mobile-nav/README.md) | The app's navigation on small screens: a menu button in the navbar opening a modal drawer that holds the side nav, closed by a link, Escape, the backdrop and every Turbo visit. |
| [`nav-menu`](nav-menu/README.md) | The navbar's menu: links and buttons opening submenus of links, nested at any depth, as a disclosure navigation; the current page and its submenus are marked, and the same menu opens in place in a mobile nav's drawer. |
| [`navbar`](navbar/README.md) | The bar on top of the app: brand, navigation menu, search, actions, and the menu button opening the sidebar or a mobile nav on small screens. |
| [`oauth-provider-button`](oauth-provider-button/README.md) | A Google, Facebook, GitHub or custom provider sign-in link with an enforced full browser handoff and no Turbo prefetch; Google uses its official local light and dark artwork. |
| [`page-header`](page-header/README.md) | The top of a page: its title, a short description and the page's actions. |
| [`popover`](popover/README.md) | Free content anchored to a button (text, links, a small form) in a non-modal dialog that closes on Escape, a click outside or when the focus leaves it. |
| [`progress`](progress/README.md) | A bar showing how far a task has come. |
| [`section-nav`](section-nav/README.md) | Vertical tabs that navigate: one link per page of a group of pages (settings), the current one marked, a column on large screens and a strip that scrolls sideways on small ones. |
| [`segmented-control`](segmented-control/README.md) | An exclusive pill switcher with roving-tabindex keyboard navigation, RTL support, optional hidden input binding, and change events. |
| [`side-nav`](side-nav/README.md) | A multi-level navigation tree: links in branches that open and close, at any depth, with the keyboard of an ARIA tree view; the open branches hold across Turbo visits, and the branch of the current page opens. |
| [`sidebar`](sidebar/README.md) | The app's main navigation: grouped links with icons and counts, collapsible to icons, opened over the page on small screens. |
| [`stat-card`](stat-card/README.md) | A key figure with its label and, optionally, how it changed over a period. |
| [`stepper`](stepper/README.md) | A multi-step progress indicator supporting horizontal and vertical layouts, linkable steps, and interactive client-side panels. |
| [`toast`](toast/README.md) | Short-lived notifications in a fixed region, added on page load or by Turbo Streams, dismissed after a timeout or by the user. |
| [`tooltip`](tooltip/README.md) | A short text shown while a control is hovered or focused, also announced as its description. |

**Forms**

| Install | What it is |
|---|---|
| [`form-theme`](form-theme/README.md) | A Symfony form theme that renders every row through `FormField` and every control through the kit's `Input`, `Select`, `Textarea`, `Checkbox`, `Radio`, `Label` and `Button` components. |
| [`form-field`](form-field/README.md) | A labelled form control with its help text and error message, wired by id (used by the form theme). |
| [`password-input`](password-input/README.md) | A password field with an accessible show/hide toggle, optional live strength meter, and automatic re-masking before Turbo caches the page. |
| [`autocomplete`](autocomplete/README.md) | Searchable selects with Symfony UX Autocomplete (Tom Select), styled with the theme: one choice, several, values typed by the user, options searched on the server. Works through the form theme (`'autocomplete' => true`) and as an `Autocomplete` component outside forms. |
| [`dropzone`](dropzone/README.md) | File uploads with Symfony UX Dropzone, styled with the theme: drag and drop or browse, a preview of the picked image, several files that add up across picks, keyboard focus kept after a pick or a removal; a `DropzoneType` renders as one through the form theme. |
| [`editor`](editor/README.md) | A rich text editor (Tiptap) that stores restricted HTML: paragraphs, bold, italic, strike, code, headings, lists, quotes, links; a keyboard-friendly toolbar, a link dialog, a counter. `EditorType` sanitizes every submit (symfony/html-sanitizer), and `uxor_editor_html` prints stored HTML. |
| [`markdown-editor`](markdown-editor/README.md) | A Markdown field: a native textarea with a small toolbar, and a Preview tab rendered on the server (a Live Component) exactly as the stored Markdown will print; raw HTML, images and unsafe links never reach the page. `MarkdownType` limits the source, and `uxor_markdown_html` prints it. |

**Authentication**

| Install | What it is |
|---|---|
| [`oauth`](oauth/README.md) | Symfony OAuth2/OIDC authentication, provider adapters, expiring attempts and explicit account connections, with an authentication layout. |

**Layouts**

| Install | What it is |
|---|---|
| [`layouts`](layouts/README.md) | Page layouts to extend: an app shell with sidebar, navbar with its menu, and mobile nav, a centered column for login, signup and password reset, settings, errors and a blank page. |

**Blocks**

| Install | What it is |
|---|---|
| [`dashboard-home`](dashboard-home/README.md) | A dashboard home: page header, key figures, two cards and a table of recent orders. |
| [`resource-index`](resource-index/README.md) | A collection index screen with breadcrumb, page header, optional KPI strip, toolbar, list area and built-in empty state. |
| [`resource-detail`](resource-detail/README.md) | A resource detail screen with breadcrumb, status badge, metadata card, main content area and responsive aside column. |
| [`form-page`](form-page/README.md) | A create or edit screen wrapping a Symfony form in a card with header, feedback alert, Save/Cancel footer and danger slot. |
| [`danger-zone`](danger-zone/README.md) | A danger-bordered destructive action card with confirmation dialog, CSRF POST form and explicit disabled-state explanations. |
| [`user-menu`](user-menu/README.md) | An application shell user menu with avatar trigger, identity header, links and CSRF-protected POST sign-out form. |
| [`notification-center`](notification-center/README.md) | A navbar notification bell with unread indicator, popover feed, mark-all-read POST action and automatic empty state. |
| [`login`](login/README.md) | A sign-in card rendering a Symfony login form through the form theme, with the last authentication error. |
| [`social-login`](social-login/README.md) | Provider login or registration choices, safe feedback and an optional password-form slot in one authentication card. |
| [`signup`](signup/README.md) | A registration card rendering a Symfony form through the form theme. |
| [`forgot-password`](forgot-password/README.md) | A card asking for an email address to send a password reset link, then confirming it was sent. |
| [`reset-password`](reset-password/README.md) | A password reset card rendering a Symfony form through the form theme, with an expired-token state. |
| [`verify-email`](verify-email/README.md) | An email verification prompt card with CSRF-protected resend POST form, cooldown feedback and sign-out option. |
| [`settings-profile`](settings-profile/README.md) | A profile settings card: avatar, name and a Symfony form rendered through the form theme. |
| [`settings-password`](settings-password/README.md) | A password-change settings card rendering a Symfony form through the form theme. |
| [`settings-notifications`](settings-notifications/README.md) | A grouped notification preferences card with `Toggle` switches, CSRF POST saving and read-only explanations. |
| [`team-members`](team-members/README.md) | A workspace team card with invite form, member roles, last-owner protection, `ConfirmDialog` removal and pending invitations. |
| [`settings-api-tokens`](settings-api-tokens/README.md) | An API token settings card with generation form, one-time secret `CopyButton` reveal, active token table and `ConfirmDialog` revocation. |
| [`connected-accounts`](connected-accounts/README.md) | Connected provider identities with distinct CSRF-protected POST connection and disconnection forms, and explanations for unavailable actions. |
| [`billing-overview`](billing-overview/README.md) | A billing settings screen combining current plan card, quota meters, portal actions and invoice history table. |
| [`pricing-table`](pricing-table/README.md) | A responsive multi-tier pricing section with featured plan emphasis, feature checklists, CTA links and billing header slot. |
| [`faq-section`](faq-section/README.md) | An expandable frequently asked questions section built on `Accordion` with an optional contact support prompt. |
| [`onboarding-checklist`](onboarding-checklist/README.md) | A workspace setup card with automatic completion `Progress` bar, ordered step items, action links and dismiss form. |
| [`not-found`](not-found/README.md) | The content of a 404 (or any error) page: status, title, explanation and a way back. |

<!-- recipes:end -->

Where two recipes are close:

- **Navigation.** The app's shell is [`layouts`](layouts/README.md) (sidebar, navbar, mobile nav, flash toasts).
  Links more than one level deep: [`side-nav`](side-nav/README.md), in the `Sidebar`. Pages of one area, each its own
  URL (settings): [`section-nav`](section-nav/README.md). Panels switched in place on one page:
  [`tabs`](tabs/README.md). Menus in the top bar: [`nav-menu`](nav-menu/README.md), in the `Navbar`'s `nav` block
  (`layouts`: `navbar_nav`).
- **Dialogs and overlays.** General dialog content or forms over the page: [`modal`](modal/README.md). Destructive or
  explicit yes/no confirmation (and optional `Turbo.config.forms.confirm` integration):
  [`confirm-dialog`](confirm-dialog/README.md). `Cmd+K` / `Ctrl+K` quick search and actions:
  [`command-palette`](command-palette/README.md). Side-sliding panel for navigation, filters or details:
  [`drawer`](drawer/README.md).
- **Switching views, disclosures and steps.** Switching panels on one page: [`tabs`](tabs/README.md). Compact
  exclusive option switcher (optionally bound to a hidden input): [`segmented-control`](segmented-control/README.md).
  Vertically stacked expandable sections: [`accordion`](accordion/README.md). Ordered multi-step progress or wizard
  panels: [`stepper`](stepper/README.md).
- **Lists of records.** [`data-table`](data-table/README.md) in a Turbo Frame; [`data-table-live`](data-table-live/README.md)
  as a Live Component for row selection, bulk actions or search while typing.
- **Next to a button.** A menu of actions: [`dropdown`](dropdown/README.md). Free content (text, links, a small
  form): [`popover`](popover/README.md). A hint on hover or focus: [`tooltip`](tooltip/README.md).
- **Text and password fields.** Standard single-line fields: [`input`](input/README.md). Password fields needing a
  show/hide toggle, live strength meter, and automatic Turbo/bfcache re-masking:
  [`password-input`](password-input/README.md). Rich text stored as HTML: [`editor`](editor/README.md). Markdown with
  a preview, for technical users: [`markdown-editor`](markdown-editor/README.md).

## Working well

- **Install a recipe rather than hand-coding component markup** for something the kit already provides.
- **Colors through the theme's roles only** (`bg-brand`, `text-heading`, `text-body`, `border-default`…), never
  palette colors such as `bg-blue-700` or `text-white`, and no `dark:` color overrides. Text on a solid fill uses that
  fill's on-fill role: `text-fg-on-brand` on `bg-brand`, and `fg-on-success`, `fg-on-danger`, `fg-on-warning`,
  `fg-on-dark` on theirs.
- **Icons from UX Icons' `lucide` set**, each name written in full (`lucide:circle-check`), then
  `php bin/console ux:icons:lock` and commit `assets/icons/`.
- **Form controllers answer 303 or 422**: redirect with `Response::HTTP_SEE_OTHER` on success, render the invalid
  form (422) on errors. Turbo Drive rejects a 200 after a submit.
- **Opt form fields in, with no template code**: `'autocomplete' => true` on a choice field;
  `'widget' => 'single_text', 'block_prefix' => 'uxor_date_picker'` on a `DateType`.
- **No colors in chart data**: the theme's chart roles apply; for a color of your own, write a role as
  `'var(--color-…)'`.
- **Stable ids in re-rendered markup**: inside a Live Component or a Turbo Frame, give components and blocks that
  generate random default IDs an explicit `id` (`Tooltip`, `Popover`, `DatePicker`, `Chart`, `Dropzone`,
  `CommandPalette`, `ConfirmDialog`, `PasswordInput`, `DangerZone`, `NotificationCenter`, `UserMenu`) or `idPrefix`
  (`Accordion`, `FaqSection`, `ApiTokens`, `SettingsNotifications`, `TeamMembers`, `VerifyEmail`).
- **Toasts go through Turbo Streams**: render `<twig:Toast:Stream>` in the page or in a Stream response, never
  inside the permanent toast region. `layouts/base.html.twig` drains `app.flashes` into toasts before the page body
  renders, so never read `app.flashes` in templates extending `layouts/*` or store secrets or one-time tokens in
  flashes.
- **Use `uxor-ephemeral` instead of `data-turbo-temporary`**: Turbo 8 removes `[data-turbo-temporary]` from the live
  page on promoted frame visits while caching the earlier snapshot intact, and browsers can restore `no-store` pages
  from native bfcache. Mark one-time content with `data-controller="uxor-ephemeral"` (from [`turbo`](turbo/README.md)),
  which handles full Drive cache snapshots, promoted frames, and `pagehide` / persisted `pageshow` bfcache cleanup.
- **Same-origin POST actions and POST sign-out**: pass relative same-origin routes (`path('...')`) to CSRF-bearing
  blocks (`|uxor_safe_url('same_origin', null)` rejects external, scheme-relative, and backslash URLs and omits both
  `<form>` and token). Never use `logout_path()` or `logout_url()` (they leak the CSRF token in the query string);
  always submit sign-out with a CSRF-protected POST form to `path('app_logout')`.
- **Keep secrets out of `CopyButton` `value` and ARIA live regions**: `CopyButton`'s `value` prop is rendered into a
  `data-*` attribute and kept in DOM and Turbo snapshots, so use it only for non-secret text (**public URLs only**, CLI
  commands, public IDs). Treat credentials, API tokens, and capability-bearing URLs (invite, reset, and signed URLs) as
  secrets: render them inside a non-live `data-controller="uxor-ephemeral"` container (never inside `role="status"`,
  `role="alert"`, or `aria-live`) on a `<meta name="turbo-cache-control" content="no-cache">` /
  `Cache-Control: no-store` response and point `CopyButton` at them with a unique `target="#..."` selector (`CopyButton`
  fails closed unless exactly one element matches).
- **Watch outer-prop shadowing in nested `<twig:Child>` blocks**: Symfony TwigComponent binds a child component's own
  `{% props %}` inside its block scope, silently shadowing an outer prop of the same name unless you pass `:prop`
  through or alias it (`{% set _prop = prop %}`) before opening the child tag.
- **Tune motion and pending feedback through theme tokens**: customize timing in your own stylesheet with
  `--uxor-motion-duration-subtle`, `--uxor-motion-duration-fast`, `--uxor-motion-duration-normal`,
  `--uxor-motion-ease-out`, `--uxor-loading-delay`, and `--uxor-change-cue-hold`, and use
  `data-controller="uxor-change-cue"` (with stable `key` and `revision`) to highlight meaningful record updates.
- **Inspect machine-readable metadata in `recipes.json`**: the published `recipes.json` catalog exposes each recipe's
  parsed `twigComponents` (props and blocks), copied `files`, Stimulus `controllers`, `capabilities`,
  `transitiveDependencies`, and `usedInBlocks`.
- **Back shows a GET form as the URL says, a POST form as the user left it**: the layouts' `<body>` carries
  `data-controller="uxor-form-reset"`; keep it in a layout of your own. Use GET for filters and searches, POST for edits.
- **One owner per region**: a Live Component or a Turbo Frame or Stream, not both.
- **Props and attributes are trusted input**: give `as` and attribute names values the code chose, never request or
  user data unchecked. The kit's declared link props keep relative, http(s), mailto and tel URLs, and
  `Avatar:Image src` keeps relative and http(s) URLs; check any other URL attribute yourself. An attribute named
  `on…`, `srcset` or `ping` renders nothing (wire behavior with `data-action`), and `href`, `formaction` and `src`
  attributes, in any case, follow the same URL rules. Validate dates and bounds on the server: the calendar's
  only guide the user.
- **No inline `<script>`, `<style>`, `style="…"` or `onclick="…"`** in templates: behavior goes in Stimulus
  controllers, styles in Tailwind classes.
- **Check your work in a browser** in light and dark: the recipes' READMEs show what each example should look like.

## Updating

Recipes are application-owned copies and may be customized. Before an update, preserve local changes using the
application's normal workflow and review which files the recipe will replace. Reinstall the selected revision with
`--force`, then review `git diff` and reconcile local adaptations:

```bash
php bin/console ux:install <recipe> --kit=https://github.com/minspec/uxor:<version> --force
```

Use a tagged release by default and keep the chosen revision explicit: without one, `ux:install` takes the
repository's default branch. Follow [the revision guidance](INSTALL.md#choosing-a-revision) for an authorized
unreleased test. Check the changed integration using [application testing](docs/APPLICATION-TESTING.md).

## Quick reference

| You need | Read |
|---|---|
| Every page, one line each | [`llms.txt`](llms.txt) |
| Optional application guidance for kit-only use | [`docs/PROJECT-AGENTS-SNIPPET.md`](docs/PROJECT-AGENTS-SNIPPET.md) |
| Every recipe, one line each | [`docs/RECIPES.md`](docs/RECIPES.md) |
| A recipe's props and examples | `<recipe>/README.md` |
| Each setup step explained | [`INSTALL.md`](INSTALL.md) |
| Turbo, Live Components, security | [`docs/GUIDE.md`](docs/GUIDE.md#turbo-and-live-components) |
| Every example rendered, light and dark | <https://minspec.github.io/uxor/> |
| Testing UXor in your application | [`docs/APPLICATION-TESTING.md`](docs/APPLICATION-TESTING.md) |
