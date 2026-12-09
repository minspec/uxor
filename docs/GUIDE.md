# Use and update recipes

Once you've [installed Toolkit](../INSTALL.md),
you can add recipes, customize their files and update them when you choose. Run the commands below in your
Symfony application's PHP environment.

## Installing recipes

`ux:install` also installs the recipes a recipe depends on. Run the printed `composer require` and
`importmap:require` commands for the recipe's packages, such as the editor's Tiptap modules.
`ux:install dashboard-home` brings the layouts and every component the dashboard uses.
Install the `theme` during setup and use the dashboard recipe's README for the controller and template.

## Updating

Recipes are copies you own, so an update is a change you review like any other. Preserve local changes using
the application's normal workflow, then reinstall the recipe from the newer version with `--force`:

```bash
php bin/console ux:install <recipe> --kit=https://github.com/xormania/uxor:<version> --force
```

`--force` replaces every file of the recipe and of every recipe it depends on: `ux:install dashboard-home --force`
also replaces the layouts and every component the dashboard uses. Without it, the command asks about each existing
file of those recipes, but a "yes" replaces only files older than the kit's commit: a file you edited, or any file
of a fresh clone, is kept even though the command lists it as installed. Review the result with `git diff` and
bring back your own changes where you need them (`git checkout -p`). For the `theme` recipe, keep
`assets/styles/uxor.css` unmodified and place your brand (`--uxor-brand`), font, or token overrides in a separate
stylesheet (such as `assets/styles/theme.css`) imported after `uxor.css` so `ux:install theme --force` stays a clean
upgrade. Pinning a version installs the same files on every machine.

## Turbo and Live Components

How the recipes behave with Turbo and Live Components, and what your own pages and controllers must do:

- **Stimulus only.** A controller connects to new markup (Turbo visits, Turbo Frames, Live re-renders,
  Turbo Streams) and cleans up everything in `disconnect()`: a dropdown stays open through a Live re-render,
  a `<dialog>` (`modal`, `drawer`, `command-palette`, `confirm-dialog`) stays modal, tooltips and dropdowns keep
  working in re-sorted Live rows.
- **`data-turbo-permanent` keeps the node, not its scroll.** The sidebar restores its scroll position and
  collapsed state itself; the app layout scrolls the document, which Turbo restores on Back/Forward.
- **Live Components work inside a `data-turbo-permanent` element**: they keep their state and stay live.
- **Toasts go through Turbo Streams — do not read `app.flashes` under `layouts/*`.** The toast region
  (`<twig:ToastRegion>`, `id="toasts"`) is `data-turbo-permanent`: on a Turbo visit, Turbo keeps the region already on
  screen and drops the new page's copy, with any toast written inside it. Render each toast with `<twig:Toast:Stream>`
  instead, in the page or in a Turbo Stream response. The `layouts` recipe drains `app.flashes` into toasts in
  `templates/layouts/base.html.twig` before the page body renders, so child templates extending `layouts/*` should not
  read `app.flashes` (it is already empty) and applications must never place secrets or one-time tokens in flashes.
- **Ephemeral one-time elements use `uxor-ephemeral`, not `data-turbo-temporary`.** Turbo 8 removes
  `[data-turbo-temporary]` from the live page during a promoted frame visit (`data-turbo-action="advance"`) while
  keeping the earlier snapshot intact, and browsers can restore `Cache-Control: no-store` documents from native
  back/forward cache (bfcache) on full-document navigations. Mark one-time content with
  `data-controller="uxor-ephemeral"` (installed with [`turbo`](../turbo/README.md)): it removes the node on full
  Drive `turbo:before-cache`, leaves it visible during promoted frame visits, removes any cached copy on `connect()`,
  and cleans up on `pagehide` and persisted `pageshow` (`event.persisted`) for native bfcache.
- **Styled confirmation prompts with Turbo.** Mount one `<twig:ConfirmDialog id="app-confirm" :turbo="true" />` in your
  base layout to replace `window.confirm()` for forms carrying `data-turbo-confirm` via `Turbo.config.forms.confirm`
  ([`confirm-dialog`](../confirm-dialog/README.md)).
- **Scoped pending status and single-record change cues.** `data-table`, `data-table-live`, and `markdown-editor` use
  `uxor-pending.js` and `.uxor-pending-status` (delayed by `--uxor-loading-delay`, mirroring revealed status text into a
  single polite `role="status"` live region on `document.body` outside `aria-busy="true"` subtrees). For emphasizing
  one meaningful record update in a Live Component or Turbo Stream without flashing unchanged refreshes or cached
  copies, attach `data-controller="uxor-change-cue"` (`turbo` recipe) with a stable `key` and non-empty `revision`
  (plus `highlight="true"` on newly streamed nodes).
- **Your form controllers answer 303 or 422.** Turbo Drive rejects a 200 after a form submit. On success,
  redirect with `$this->redirectToRoute('…', [], Response::HTTP_SEE_OTHER)` (the default is 302). On errors,
  render the form with `$this->render(…, ['form' => $form])`, which answers 422 when the submitted form is invalid.
- **Charts are drawn and destroyed by their controllers** on every Turbo visit, Frame or Stream; inside a Live
  Component, new data updates a chart in place.
- **Files are never restored.** After a 422, a Turbo Stream or a Live re-render that replaces a file field, the
  user picks the files again (`dropzone` says so in the box). In a Live Component, upload through a `files` action
  first ([`dropzone`](../dropzone/README.md#in-a-live-component)).
- **Editors come back with their content.** Before Turbo caches a page, an `editor` saves its content and selection
  in the markup; Back builds a new editor from them (not its undo history), also after a frame visit promoted to
  history. In a Live Component it sits in `data-live-ignore`: re-renders never overwrite typing, and its `reset` prop
  replaces the content from the server. A `markdown-editor` keeps what was typed across Back too, and its preview
  renders it.
- **Navigation trees keep their open branches.** A `side-nav` saves which branches are open in `sessionStorage` and
  restores them after every Turbo visit, Back and Forward, over the copy Turbo cached; the branch of the current page
  opens.
- **Tabs and sections show the page shown.** A `tabs` list keeps its selected tab in an attribute, so Back shows the
  tab selected when the page was left; a visit or a reload starts from `defaultValue`. A `section-nav` marks the
  section of the page shown, also inside a `data-turbo-permanent` element.
- **The mobile nav closes before Turbo caches the page.** A `mobile-nav` drawer closes when a link inside it is
  followed and before every snapshot, so Back and Forward never show it open; its `side-nav` keeps its branches.
- **Navbar menus close before Turbo caches the page.** A `nav-menu` closes its submenus when a link inside is
  followed and before every snapshot, and marks the current page after every visit, in a `data-turbo-permanent`
  navbar too.
- **Back shows a GET form as the URL says, a POST form as the user left it.** A GET form reflects the URL, so after
  Back and Forward it shows the values the server rendered; a POST form keeps what was typed and picked. Autocomplete
  and date picker fields follow their form. The `uxor-form-reset` controller on the layouts' `<body>` does it: with a layout
  of your own, add `data-controller="uxor-form-reset"` to its `<body>` ([`layouts`](../layouts/README.md#back-and-forms)).
- **Overlays come back closed.** A dropdown, modal, drawer, command palette or confirm dialog left open by a link
  inside it shows closed after Back, and opens again as before (a dialog as a modal).
- **Stable ids in re-rendered markup.** Inside a Live Component or a Turbo Frame, give components and blocks that
  generate random default IDs an explicit `id` (`Tooltip`, `Popover`, `DatePicker`, `Chart`, `Dropzone`,
  `CommandPalette`, `ConfirmDialog`, `PasswordInput`, `DangerZone`, `NotificationCenter`, `UserMenu`, for example
  `id="stock-{{ row.id }}"`) or `idPrefix` (`Accordion`, `FaqSection`, `ApiTokens`, `SettingsNotifications`,
  `TeamMembers`, `VerifyEmail`): generated ids would otherwise change on every re-render.

## Security

Twig escapes what the components print, but escaping checks neither a tag name nor a URL. Props and attributes are
template input: give them values your code chose (constants, `path()`, `url()`), never request or stored user data
unchecked. On top of escaping, the components check what shapes their markup:

- **Tags.** An `as` prop renders only the tags its component lists: `Button` `button`, `a`; `Badge` `div`, `span`,
  `a`; `Avatar:GroupCount` `div`, `a`, `button`; `Card:Title` `span`, `div`, `p`, `h1`–`h6`; `Dropdown:Item` and
  `CommandPalette:Item` `a`, `button`; `FormField` `div`, `fieldset`. Any other value renders the default tag, without an error:
  `<twig:Button as="label">` is a `button`.
- **Link props.** The links of this kit's own recipes (`Button`, `Badge`, `Breadcrumb:Item`, `CommandPalette:Item`,
  `Dropdown:Item`, `Pagination:Link`, `Sidebar:Item`, `SideNav:Item`, `SectionNav:Item`, `Stepper:Step` and
  `NavMenu:Link` `href`, `ResourceIndex` `createHref` and `emptyActionHref`, `ResourceDetail` `editHref`,
  `FormPage` `cancelHref`, `NotificationCenter` `viewAllHref` and `items[].href`, `UserMenu` `items[].href`,
  `FaqSection` `contactHref`, `OnboardingChecklist` `steps[].href`, `PricingTable` `plans[].ctaHref`,
  `BillingOverview` `manageHref`, `upgradeHref` and `invoices[].downloadHref`, `LoginForm` `forgotPasswordHref` and
  `signupHref`, `ForgotPasswordForm`, `ResetPasswordForm` and `SignupForm` `loginHref`, `ResetPasswordForm`
  `requestAgainHref`, `VerifyEmail` `changeEmailHref`, and `NotFound` `homeHref`)
  keep a relative, `http(s)`, `mailto` or `tel` URL, read as browsers read it (in any case, after leading spaces and
  control characters, with tabs and newlines inside); `OAuthProviderButton` `href` and `SocialLogin` `alternativeHref`
  keep only a relative or `http(s)` URL. Any other scheme, `javascript:` and `data:` but also `sms:` or
  an app's `slack://`, silently renders `#`, and a sidebar, side nav or section nav item linking to `#` is never marked as the current page.
  The value is printed as text, even a `Markup` one (`|raw`).
- **Same-origin POST actions and sign-out.** CSRF-bearing blocks (`DangerZone`, `UserMenu`, `NotificationCenter`,
  `VerifyEmail`, `SettingsNotifications`, `TeamMembers`, `ApiTokens`, `ConnectedAccounts`, `OnboardingChecklist`)
  validate every POST form `action` with `|uxor_safe_url('same_origin', null)`, accepting relative same-origin paths
  only (such as Symfony's `path('...')`) and rejecting schemes, scheme-relative `//…` URLs, and backslash paths. When
  the action is absent or rejected, the block omits both the `<form>` and its hidden CSRF token. Always wire sign-out
  through a CSRF-protected POST form to `path('app_logout')` rather than `logout_path()` or `logout_url()`, which leak
  the logout CSRF token in the URL query string.
- **One-time secrets, `CopyButton` and `PasswordInput`.** `CopyButton`'s `value` prop is rendered in a `data-*`
  attribute and retained in DOM and Turbo snapshots, so use it only for non-secret text (**public URLs only**, CLI
  commands, public IDs). Treat credentials, API tokens, and capability-bearing URLs (invite, password-reset, and
  signed download URLs) as secrets: render them inside a non-live `data-controller="uxor-ephemeral"` container (never
  inside `role="status"`, `role="alert"`, or `aria-live`) on a response with
  `<meta name="turbo-cache-control" content="no-cache">` and `Cache-Control: no-store`, and point `CopyButton` at them
  with a unique `target="#..."` selector (which fails closed unless exactly one element matches). Both `uxor-ephemeral`
  and `PasswordInput` clear or re-mask revealed values across Turbo snapshots (`turbo:before-cache`, cached-copy
  `connect()`) and native browser bfcache (`pagehide`, persisted `pageshow`).
- **Image props.** `Avatar:Image` keeps a relative or `http(s)` `src`; another scheme renders no `src`, so the
  fallback stays shown.
- **Attributes.** Attributes given to a component, and `FormField`'s `labelAttr` and `helpAttr`, render with escaped
  names and values: a name cannot add another attribute. An inline event handler, any name starting with `on` (in
  any case, after leading spaces and control characters), silently renders nothing: behavior goes in a Stimulus
  controller, wired with `data-action`. A component's attributes are also read as a browser reads their names, in
  any case: `href` and `formaction` (`HREF`, `FormAction`…) keep a relative, `http(s)`, `mailto` or `tel` URL, any
  other rendering `#`; `src` keeps a relative or `http(s)` URL, any other rendering no `src`; `srcset` and `ping`
  render nothing, and a nested name such as `xlink:href` is never printed. Other attributes render as given: check
  another URL attribute (`action`, `data`, `poster`…) yourself.
- **Content Security Policy.** The components print no inline script, style or event handler, so they work under a
  strict policy (nonces and `'strict-dynamic'`, no `'unsafe-inline'`). The layouts print their inline script and the
  importmap with your nonces: see *Content Security Policy* in [`layouts/README.md`](../layouts/README.md).

Report a vulnerability privately: see [`SECURITY.md`](../SECURITY.md).

## Verification

Check the application's actual integration and changed user journey with
[Testing an application using UXor](APPLICATION-TESTING.md). Verify components against your own
application's routes, asset pipeline and browser environment.

## Versioning

Use a tagged release (`X.Y.Z`) of the kit for new work. Keep the version your application already uses until
you choose to update it. [Choosing a revision](../INSTALL.md#choosing-a-revision) explains how to pin a release
or a commit when testing unreleased work. UXor is in `0.x` development. Read the [changelog](../CHANGELOG.md)
for compatibility changes and migration steps before an update.
