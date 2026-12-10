<h1 align="center">UXor</h1>

<p align="center">
  <strong>Own your Symfony UI.</strong><br>
  89 production-tested Twig components, layouts, forms, and Stimulus controllers built for Tailwind CSS v4, Turbo, Live Components, and strict CSP.
</p>

<p align="center">
  <a href="https://xormania.github.io/uxor/"><strong>Catalog &amp; Recipes</strong></a> ·
  <a href="https://xormania.github.io/uxor-demo-app/"><strong>Live Demo App</strong></a> ·
  <a href="INSTALL.md"><strong>Install Guide</strong></a> ·
  <a href="https://xormania.github.io/uxor/docs/"><strong>Usage Guide</strong></a> ·
  <a href="https://xormania.github.io/uxor/changelog/"><strong>Changelog</strong></a> ·
  <a href="https://github.com/xormania/uxor/releases"><strong>Releases</strong></a>
</p>

<p align="center">
  <a href="https://xormania.github.io/uxor/">
    <img src="https://github.com/xormania/uxor/blob/0.3.9/docs/images/demo-dashboard.png?raw=1" width="900" alt="UXor dark-mode demo application on desktop and mobile, showing sidebar navigation, interactive charts, pill tabs, calendar, alerts, and stat cards">
  </a>
</p>

---

## Why UXor?

- **Code you own, not a black-box bundle.** [Symfony UX Toolkit](https://symfony.com/bundles/ux-toolkit/current/index.html) copies every Twig component, Stimulus controller, and PHP class into your repository. Edit markup directly, tailor behavior to your domain, and ship with zero runtime lock-in.
- **Zero Node.js in your Symfony app.** Built on Symfony AssetMapper, StimulusBundle, and TailwindBundle's standalone Tailwind CSS v4 compiler. No npm build step, no third-party UI CSS overriding Tailwind utilities.
- **One-line light &amp; dark re-theming.** Semantic color roles in [`theme`](theme/README.md) (`uxor.css`) pass 82 automated WCAG AA contrast checks across light and dark modes. Override `--uxor-brand` once in your own stylesheet (`theme.css`) to re-theme buttons, hovers, badges, focus rings, checkboxes, radios, sliders, and Turbo progress bars — while keeping `uxor.css` untouched for clean upgrades.
- **Built for Turbo &amp; Live Components from day one.** Every interactive recipe — modals, drawers, dropdowns, popovers, tooltips, tabs, sidebars, data tables, calendars, rich-text editors, dropzones, and toasts — connects and cleans up properly across Turbo Drive visits, Frames, Streams, Back/Forward cache, and Live re-renders.
- **Strict CSP &amp; defense-in-depth hardening.** Component recipes emit no inline scripts, inline styles, or inline event handlers, enforce tag allowlists (`as`), safe URL schemes (`href`, `src`, `formaction`), and `same_origin` POST form action validation on CSRF-bearing blocks, block `on…`, `srcset`, and `ping` attributes, and clear ephemeral secrets across Turbo snapshots and native browser bfcache (`uxor-ephemeral`, `password-input`). The [`layouts`](layouts/README.md#content-security-policy) base template supports strict CSP via per-request `csp_script_nonce` and `csp_style_nonce` values for its theme bootstrap and `importmap()` scripts; `as` and attribute names remain [trusted input](INSTALL.md#security-and-trusted-input) (never pass unchecked request data).
- **Optional Composer companions.** Independently released companion packages provide offline recipe search and wiring checks ([`xormania/uxor`](https://github.com/xormania/uxor-companion)) and Mago/Serena static analysis plus headless browser diagnostics ([`xormania/php-xor`](https://github.com/xormania/php-xor)). Review their source, compatibility, provenance, and security boundaries in [Optional companion packages](INSTALL.md#optional-companion-packages).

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

Browse the full catalog in [RECIPES.md](https://github.com/xormania/uxor/blob/0.3.9/docs/RECIPES.md) or try every component in light and dark mode in the [live recipe catalog](https://xormania.github.io/uxor/#recipes).

---

## Quick start

### 1. Prepare your Symfony application

Follow **[Set up Symfony UX Toolkit](INSTALL.md)** to enable Tailwind CSS v4, AssetMapper, StimulusBundle, and `symfony/ux-toolkit` in your Symfony app.

Want offline recipe search, Mate tools and skills, and static wiring checks, or Mago/Serena and headless browser diagnostics? Review [Optional companion packages](INSTALL.md#optional-companion-packages) for the independent `xormania/uxor` and `xormania/php-xor` repositories, Packagist packages, provenance, and security routes.

### 2. Install a recipe and customize your brand

```bash
php bin/console ux:install theme --kit=https://github.com/xormania/uxor:<version>
php bin/console ux:install button --kit=https://github.com/xormania/uxor:<version>
```

Render components with standard Twig syntax:

```twig
<twig:Button variant="brand">Save changes</twig:Button>
<twig:Button variant="outline">Cancel</twig:Button>
```

Import `uxor.css` after Tailwind in `assets/styles/app.css`, and put your project's overrides in your own `assets/styles/theme.css`:

```css
/* assets/styles/theme.css */
:root {
    --uxor-brand: #0f766e;
}
```

Changing `--uxor-brand` automatically derives all light and dark brand fills, hover states, soft badges, borders, focus rings, checkboxes, radios, sliders, and Turbo progress bar colors via CSS `color-mix(in oklch, ...)`.

---

## Requirements

- **PHP 8.4+** (with `zip`; `intl` for non-English `calendar` / `date-picker` locales)
- **Symfony 7.4 LTS or 8.x** with Twig, Twig Components, StimulusBundle, AssetMapper, and TailwindBundle (Tailwind CSS v4 standalone compiler — no Node.js required)

See [INSTALL.md](INSTALL.md#requirements) for full version constraints and setup steps.

---

## Documentation

| What you want to do | Read |
| --- | --- |
| Explore live components &amp; pages | [UXor Docs](https://xormania.github.io/uxor/) · [Live Demo App](https://xormania.github.io/uxor-demo-app/) |
| Install recipes with UX Toolkit | [Toolkit Setup](INSTALL.md) · [Using &amp; Updating Recipes](https://github.com/xormania/uxor/blob/0.3.9/docs/GUIDE.md) |
| Browse all 89 recipes | [Recipe Directory](https://github.com/xormania/uxor/blob/0.3.9/docs/RECIPES.md) |
| Work with coding agents &amp; test an app | [For Agents](https://github.com/xormania/uxor/blob/0.3.9/FOR-AGENTS.md) · [Application Testing](https://github.com/xormania/uxor/blob/0.3.9/docs/APPLICATION-TESTING.md) · [Optional Project Snippet](https://github.com/xormania/uxor/blob/0.3.9/docs/PROJECT-AGENTS-SNIPPET.md) |
| Contribute to UXor | [Contributor Guide](https://github.com/xormania/uxor/blob/0.3.9/CONTRIBUTING.md) · [Changelog](https://github.com/xormania/uxor/blob/0.3.9/CHANGELOG.md) · [Security Policy](https://github.com/xormania/uxor/blob/0.3.9/SECURITY.md) |

<!-- bundle:omit:start -->
Published site machine-readable indexes (latest release): [`llms.txt`](https://xormania.github.io/uxor/llms.txt) · [`llms-full.txt`](https://xormania.github.io/uxor/llms-full.txt) · [`recipes.json`](https://xormania.github.io/uxor/recipes.json). Projects using the independent [`xormania/uxor`](https://github.com/xormania/uxor-companion) companion can read its bundled references via `uxor://reference/` and `uxor_catalog` and verify the synced kit tag and digest in `resources/uxor/index.json` ([Optional companion packages](INSTALL.md#optional-companion-packages)).
<!-- bundle:omit:end -->

---

UXor is independently maintained and released under the [MIT License](LICENSE). See [NOTICE](NOTICE) for third-party attribution.
