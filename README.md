<h1 align="center">UXor</h1>

<p align="center">
  <strong>Own your Symfony UI.</strong><br>
  89 production-tested Twig components, layouts, forms, and Stimulus controllers built for Tailwind CSS v4, Turbo, Live Components, and strict CSP.
</p>

<p align="center">
  <a href="https://minspec.github.io/uxor/"><strong>Catalog &amp; Recipes</strong></a> ·
  <a href="https://minspec.github.io/uxor-demo-app/"><strong>Live Demo App</strong></a> ·
  <a href="INSTALL.md"><strong>Install Guide</strong></a> ·
  <a href="https://minspec.github.io/uxor/docs/"><strong>Usage Guide</strong></a> ·
  <a href="https://minspec.github.io/uxor/changelog/"><strong>Changelog</strong></a> ·
  <a href="https://github.com/minspec/uxor/releases"><strong>Releases</strong></a>
</p>

<p align="center">
  <a href="https://minspec.github.io/uxor/">
    <img src="https://github.com/minspec/uxor/blob/0.4.2/docs/images/demo-dashboard.png?raw=1" width="900" alt="UXor dark-mode demo application on desktop and mobile, showing sidebar navigation, interactive charts, pill tabs, calendar, alerts, and stat cards">
  </a>
</p>

---

## Quick start

Choose the lane that fits your workflow — both install the exact same UXor recipes into your Symfony app with zero runtime lock-in:

### Option 1 — Fast start with a coding agent (Recommended, dev-only)

Starting from scratch? The [Symfony Docker quick start](INSTALL.md#symfony-docker-quick-start) takes you through a working Tabs page and a clean production boot.

Run these commands in the Symfony project root using the application's PHP environment. Check your runtime
dependencies and review [Optional companion packages](INSTALL.md#optional-companion-packages) before approving the plugins.

Symple configures the project and initializes Mate by default. Discovery can update `AGENTS.md`, `CLAUDE.md`
and installed skills. **To opt out before installing or upgrading**, run
`composer config --json extra.symple.auto-setup false` first.

```bash
composer require 'symfony/twig-bundle:^8.2' 'symfony/ux-twig-component:^3.9' symfony/monolog-bundle
composer config allow-plugins.symfony/ai-mate-composer-plugin true
composer config allow-plugins.minspec/symple true
composer require --dev minspec/uxor-companion:^0.2.1 \
    'symfony/ai-mate:^1.0@beta' 'symfony/ai-mate-composer-plugin:^1.0@beta' \
    'symfony/ai-monolog-mate-extension:^1.0@beta' 'symfony/ai-symfony-mate-extension:^1.0@beta'
```

The first command keeps the bundles Flex enables in production available with `--no-dev`. The beta allowances
apply only to Mate packages. [Check the selected kit and verify Mate](INSTALL.md#quick-start) before using the bundled skills.

### Option 2 — Recipes only (Zero dev companion packages)

Follow **[Set up the toolkit](INSTALL.md#requirements)** to enable Tailwind CSS v4, AssetMapper, StimulusBundle, and `symfony/ux-toolkit`, then install recipes directly:

```bash
php bin/console ux:install theme --kit=https://github.com/minspec/uxor:<version>
php bin/console ux:install button --kit=https://github.com/minspec/uxor:<version>
```

Render components with standard Twig syntax and put your project's brand overrides in `assets/styles/theme.css` (imported after `uxor.css` in `assets/styles/app.css`):

```twig
<twig:Button variant="brand">Save changes</twig:Button>
<twig:Button variant="outline">Cancel</twig:Button>
```

```css
/* assets/styles/theme.css */
:root {
    --uxor-brand: #0f766e;
}
```

Changing `--uxor-brand` automatically derives all light and dark brand fills, hover states, soft badges, borders, focus rings, checkboxes, radios, sliders, and Turbo progress bar colors via CSS `color-mix(in oklch, ...)`.

<!-- bundle:omit:start -->
Agents working without Composer companions can read [`llms.txt`](https://minspec.github.io/uxor/llms.txt) and [`recipes.json`](https://minspec.github.io/uxor/recipes.json) directly.
<!-- bundle:omit:end -->

---

## Why UXor?

- **Code you own, not a black-box bundle.** [Symfony UX Toolkit](https://symfony.com/bundles/ux-toolkit/current/index.html) copies every Twig component, Stimulus controller, and PHP class into your repository. Edit markup directly, tailor behavior to your domain, and ship with zero runtime lock-in.
- **Zero Node.js in your Symfony app.** Built on Symfony AssetMapper, StimulusBundle, and TailwindBundle's standalone Tailwind CSS v4 compiler. No npm build step, no third-party UI CSS overriding Tailwind utilities.
- **One-line light &amp; dark re-theming.** Semantic color roles in [`theme`](theme/README.md) (`uxor.css`) pass 82 automated WCAG AA contrast checks across light and dark modes. Override `--uxor-brand` once in your own stylesheet (`theme.css`) to re-theme buttons, hovers, badges, focus rings, checkboxes, radios, sliders, and Turbo progress bars — while keeping `uxor.css` untouched for clean upgrades.
- **Built for Turbo &amp; Live Components from day one.** Every interactive recipe — modals, drawers, dropdowns, popovers, tooltips, tabs, sidebars, data tables, calendars, rich-text editors, dropzones, and toasts — connects and cleans up properly across Turbo Drive visits, Frames, Streams, Back/Forward cache, and Live re-renders.
- **Strict CSP &amp; defense-in-depth hardening.** Component recipes emit no inline scripts, inline styles, or inline event handlers, enforce tag allowlists (`as`), safe URL schemes (`href`, `src`, `formaction`), and `same_origin` POST form action validation on CSRF-bearing blocks, block `on…`, `srcset`, and `ping` attributes, and clear ephemeral secrets across Turbo snapshots and native browser bfcache (`uxor-ephemeral`, `password-input`). The [`layouts`](layouts/README.md#content-security-policy) base template supports strict CSP via per-request `csp_script_nonce` and `csp_style_nonce` values for its theme bootstrap and `importmap()` scripts; `as` and attribute names remain [trusted input](INSTALL.md#security-and-trusted-input) (never pass unchecked request data).
- **Optional Composer companions.** Independently released `require-dev` packages provide an all-in-one coding-agent starter ([`minspec/uxor-companion`](https://github.com/minspec/uxor-companion), pulling in `symfony/ux-toolkit`, `symfony/http-client`, and `minspec/symple`) and standalone Symfony Mago/Serena static analysis plus headless browser diagnostics ([`minspec/symple`](https://github.com/minspec/symple)). Review their source, compatibility, and security boundaries in [Optional companion packages](INSTALL.md#optional-companion-packages).

---

## What's inside (89 recipes)

Install only the recipes your application needs — dependencies are pulled automatically.

| Area | Count | Highlights |
| --- | :---: | --- |
| **Theme &amp; Dark Mode** | 2 | [`theme`](theme/README.md) (`uxor.css`, `--uxor-brand`, base form styles, motion tokens, chart roles), [`theme-toggle`](theme-toggle/README.md) |
| **Core UI Components** | 22 | [`alert`](alert/README.md), [`avatar`](avatar/README.md), [`badge`](badge/README.md), [`button`](button/README.md), [`button-group`](button-group/README.md), [`card`](card/README.md), [`checkbox`](checkbox/README.md), [`dropdown`](dropdown/README.md), [`indicator`](indicator/README.md), [`input`](input/README.md), [`kbd`](kbd/README.md), [`label`](label/README.md), [`modal`](modal/README.md), [`pagination`](pagination/README.md), [`radio`](radio/README.md), [`select`](select/README.md), [`skeleton`](skeleton/README.md), [`spinner`](spinner/README.md), [`table`](table/README.md), [`tabs`](tabs/README.md), [`textarea`](textarea/README.md), [`toggle`](toggle/README.md) |
| **App, Data &amp; Navigation** | 27 | [`accordion`](accordion/README.md), [`command-palette`](command-palette/README.md), [`confirm-dialog`](confirm-dialog/README.md), [`copy-button`](copy-button/README.md), [`segmented-control`](segmented-control/README.md), [`stepper`](stepper/README.md), [`data-table`](data-table/README.md) (Turbo Frame), [`data-table-live`](data-table-live/README.md) (Live Component), [`calendar`](calendar/README.md), [`date-picker`](date-picker/README.md), [`chart`](chart/README.md) (UX Chart.js), [`drawer`](drawer/README.md), [`navbar`](navbar/README.md), [`nav-menu`](nav-menu/README.md), [`sidebar`](sidebar/README.md), [`side-nav`](side-nav/README.md), [`section-nav`](section-nav/README.md), [`mobile-nav`](mobile-nav/README.md), [`popover`](popover/README.md), [`tooltip`](tooltip/README.md), [`toast`](toast/README.md), [`stat-card`](stat-card/README.md), [`page-header`](page-header/README.md), [`empty-state`](empty-state/README.md), [`breadcrumb`](breadcrumb/README.md), [`progress`](progress/README.md), [`oauth-provider-button`](oauth-provider-button/README.md) |
| **Forms &amp; Rich Input** | 7 | [`form-theme`](form-theme/README.md), [`form-field`](form-field/README.md), [`password-input`](password-input/README.md), [`autocomplete`](autocomplete/README.md) (Tom Select), [`dropzone`](dropzone/README.md), [`editor`](editor/README.md) (Tiptap + Symfony HTML Sanitizer), [`markdown-editor`](markdown-editor/README.md) |
| **Auth, Layouts &amp; Blocks** | 26 | [`oauth`](oauth/README.md), [`layouts`](layouts/README.md) (`app`, `auth`, `settings`, `error`, `blank`); **CRUD &amp; shell:** [`dashboard-home`](dashboard-home/README.md), [`resource-index`](resource-index/README.md), [`resource-detail`](resource-detail/README.md), [`form-page`](form-page/README.md), [`danger-zone`](danger-zone/README.md), [`user-menu`](user-menu/README.md), [`notification-center`](notification-center/README.md); **Auth:** [`login`](login/README.md), [`social-login`](social-login/README.md), [`signup`](signup/README.md), [`forgot-password`](forgot-password/README.md), [`reset-password`](reset-password/README.md), [`verify-email`](verify-email/README.md); **Settings:** [`settings-profile`](settings-profile/README.md), [`settings-password`](settings-password/README.md), [`settings-notifications`](settings-notifications/README.md), [`team-members`](team-members/README.md), [`settings-api-tokens`](settings-api-tokens/README.md), [`connected-accounts`](connected-accounts/README.md); **SaaS &amp; errors:** [`billing-overview`](billing-overview/README.md), [`pricing-table`](pricing-table/README.md), [`faq-section`](faq-section/README.md), [`onboarding-checklist`](onboarding-checklist/README.md), [`not-found`](not-found/README.md) |
| **Shared Code** | 5 | [`attributes`](attributes/README.md) (`|uxor_safe_attributes`, `|uxor_safe_url` including `same_origin`), [`dialog`](dialog/README.md) (`DialogController` and transitions), [`floating`](floating/README.md), [`navigation`](navigation/README.md), [`turbo`](turbo/README.md) (`uxor-turbo.js`, `uxor-pending.js`, `uxor-change-cue`, `uxor-ephemeral`) |

Browse the full catalog in [RECIPES.md](https://github.com/minspec/uxor/blob/0.4.2/docs/RECIPES.md) or try every component in light and dark mode in the [live recipe catalog](https://minspec.github.io/uxor/#recipes).

---

## Requirements

- **PHP 8.4+** (with `zip`; `intl` for non-English `calendar` / `date-picker` locales)
- **Symfony `^8.2`** with Twig and AssetMapper
- **Symfony UX `^3.9`** with Toolkit, Twig Components and StimulusBundle
- **Tailwind CSS v4** with TailwindBundle’s standalone compiler

See [INSTALL.md](INSTALL.md#requirements) for full version constraints and setup steps.

---

## Documentation

| What you want to do | Read |
| --- | --- |
| Explore live components &amp; pages | [UXor Docs](https://minspec.github.io/uxor/) · [Live Demo App](https://minspec.github.io/uxor-demo-app/) |
| Install recipes with UX Toolkit | [Toolkit Setup](INSTALL.md) · [Using &amp; Updating Recipes](https://github.com/minspec/uxor/blob/0.4.2/docs/GUIDE.md) |
| Browse all 89 recipes | [Recipe Directory](https://github.com/minspec/uxor/blob/0.4.2/docs/RECIPES.md) |
| Work with coding agents &amp; test an app | [For Agents](https://github.com/minspec/uxor/blob/0.4.2/FOR-AGENTS.md) · [Application Testing](https://github.com/minspec/uxor/blob/0.4.2/docs/APPLICATION-TESTING.md) · [Optional Project Snippet](https://github.com/minspec/uxor/blob/0.4.2/docs/PROJECT-AGENTS-SNIPPET.md) |
| Contribute to UXor | [Contributor Guide](https://github.com/minspec/uxor/blob/0.4.2/CONTRIBUTING.md) · [Changelog](https://github.com/minspec/uxor/blob/0.4.2/CHANGELOG.md) · [Security Policy](https://github.com/minspec/uxor/blob/0.4.2/SECURITY.md) |

<!-- bundle:omit:start -->
Published site machine-readable indexes (latest release): [`llms.txt`](https://minspec.github.io/uxor/llms.txt) · [`llms-full.txt`](https://minspec.github.io/uxor/llms-full.txt) · [`recipes.json`](https://minspec.github.io/uxor/recipes.json). Projects using the independent [`minspec/uxor-companion`](https://github.com/minspec/uxor-companion) companion can search recipes and read bundled references offline through its CLI and Symfony AI Mate tools ([Optional companion packages](INSTALL.md#optional-companion-packages)).
<!-- bundle:omit:end -->

---

UXor is independently maintained and released under the [MIT License](LICENSE). See [NOTICE](NOTICE) for third-party attribution.
