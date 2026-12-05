<p align="center">
  <img src="icon.svg" width="72" height="72" alt="UXor">
</p>

<h1 align="center">UXor</h1>

<p align="center">
  <strong>Own your Symfony UI.</strong><br>
  64 production-tested Twig components, layouts, forms, and Stimulus controllers built for Tailwind CSS v4, Turbo, Live Components, and strict CSP — paired with a Composer dev package for coding agents and browser diagnostics.
</p>

<p align="center">
  <a href="https://xormania.github.io/uxor/"><strong>Docs &amp; Recipe Gallery</strong></a> ·
  <a href="https://xormania.github.io/uxor-demo-app/"><strong>Live Demo App</strong></a> ·
  <a href="packages/uxor/README.md"><strong>Composer Quickstart</strong></a> ·
  <a href="INSTALL.md"><strong>Direct Toolkit Setup</strong></a> ·
  <a href="https://github.com/xormania/uxor/releases"><strong>Releases</strong></a>
</p>

<p align="center">
  <a href="https://xormania.github.io/uxor-demo-app/">
    <img src="docs/images/demo-dashboard.png" width="900" alt="UXor dark-mode demo application on desktop and mobile, showing sidebar navigation, interactive charts, pill tabs, calendar, alerts, and stat cards">
  </a>
</p>

---

## Why UXor?

- **Code you own, not a black-box bundle.** [Symfony UX Toolkit](https://symfony.com/bundles/ux-toolkit/current/index.html) copies every Twig component, Stimulus controller, and PHP class into your repository. Edit markup directly, tailor behavior to your domain, and ship with zero runtime lock-in.
- **Zero Node.js in your Symfony app.** Built on Symfony AssetMapper, StimulusBundle, and TailwindBundle's standalone Tailwind CSS v4 compiler. No npm build step, no third-party UI CSS overriding Tailwind utilities.
- **One-line light &amp; dark re-theming.** Semantic color roles in [`theme`](theme/README.md) (`uxor.css`) pass 82 automated WCAG AA contrast checks across light and dark modes. Override `--uxor-brand` once in your own stylesheet (`theme.css`) to re-theme buttons, hovers, badges, focus rings, checkboxes, radios, sliders, and Turbo progress bars — while keeping `uxor.css` untouched for clean upgrades.
- **Built for Turbo &amp; Live Components from day one.** Every interactive recipe — modals, drawers, dropdowns, popovers, tooltips, tabs, sidebars, data tables, calendars, rich-text editors, dropzones, and toasts — connects and cleans up properly across Turbo Drive visits, Frames, Streams, Back/Forward cache, and Live re-renders.
- **Strict CSP &amp; defense-in-depth hardening.** Component recipes emit no inline scripts, inline styles, or inline event handlers, enforce tag allowlists (`as`) and safe URL schemes (`href`, `src`, `formaction`) on declared props, and block `on…`, `srcset`, and `ping` attributes. The [`layouts`](layouts/README.md#content-security-policy) base template supports strict CSP via per-request `csp_script_nonce` and `csp_style_nonce` values for its theme bootstrap and `importmap()` scripts; `as` and attribute names remain [trusted input](packages/uxor/resources/uxor/docs/FOR-AGENTS.md#working-well) (never pass unchecked request data).
- **Agent-ready developer tooling.** The optional `xormania/uxor` Composer dev package equips you and your coding agent with an offline searchable recipe catalog (`uxor_catalog`), Mate tools and skills, wiring diagnostics (`uxor doctor`), Mago/Serena integration, and headless Chromium checks (`uxor-browser`).

---

## What's inside (64 recipes)

Install only the recipes your application needs — dependencies are pulled automatically.

| Area | Count | Highlights |
| --- | :---: | --- |
| **Theme &amp; Dark Mode** | 2 | [`theme`](theme/README.md) (`uxor.css`, `--uxor-brand`, base form styles, motion tokens, chart roles), [`theme-toggle`](theme-toggle/README.md) |
| **Core UI Components** | 22 | [`alert`](alert/README.md), [`avatar`](avatar/README.md), [`badge`](badge/README.md), [`button`](button/README.md), [`button-group`](button-group/README.md), [`card`](card/README.md), [`checkbox`](checkbox/README.md), [`dropdown`](dropdown/README.md), [`indicator`](indicator/README.md), [`input`](input/README.md), [`kbd`](kbd/README.md), [`label`](label/README.md), [`modal`](modal/README.md), [`pagination`](pagination/README.md), [`radio`](radio/README.md), [`select`](select/README.md), [`skeleton`](skeleton/README.md), [`spinner`](spinner/README.md), [`table`](table/README.md), [`tabs`](tabs/README.md), [`textarea`](textarea/README.md), [`toggle`](toggle/README.md) |
| **App, Data &amp; Navigation** | 21 | [`data-table`](data-table/README.md) (Turbo Frame), [`data-table-live`](data-table-live/README.md) (Live Component), [`calendar`](calendar/README.md), [`date-picker`](date-picker/README.md), [`chart`](chart/README.md) (UX Chart.js), [`drawer`](drawer/README.md), [`navbar`](navbar/README.md), [`nav-menu`](nav-menu/README.md), [`sidebar`](sidebar/README.md), [`side-nav`](side-nav/README.md), [`section-nav`](section-nav/README.md), [`mobile-nav`](mobile-nav/README.md), [`popover`](popover/README.md), [`tooltip`](tooltip/README.md), [`toast`](toast/README.md), [`stat-card`](stat-card/README.md), [`page-header`](page-header/README.md), [`empty-state`](empty-state/README.md), [`breadcrumb`](breadcrumb/README.md), [`progress`](progress/README.md), [`oauth-provider-button`](oauth-provider-button/README.md) |
| **Forms &amp; Rich Input** | 6 | [`form-theme`](form-theme/README.md), [`form-field`](form-field/README.md), [`autocomplete`](autocomplete/README.md) (Tom Select), [`dropzone`](dropzone/README.md), [`editor`](editor/README.md) (Tiptap + Symfony HTML Sanitizer), [`markdown-editor`](markdown-editor/README.md) |
| **Auth, Layouts &amp; Blocks** | 10 | [`oauth`](oauth/README.md), [`layouts`](layouts/README.md) (`app`, `auth`, `settings`, `error`, `blank`), [`dashboard-home`](dashboard-home/README.md), [`login`](login/README.md), [`social-login`](social-login/README.md), [`signup`](signup/README.md), [`forgot-password`](forgot-password/README.md), [`settings-profile`](settings-profile/README.md), [`connected-accounts`](connected-accounts/README.md), [`not-found`](not-found/README.md) |
| **Shared JS Modules** | 3 | [`floating`](floating/README.md), [`navigation`](navigation/README.md), [`turbo`](turbo/README.md) |

Browse the full catalog in [RECIPES.md](packages/uxor/resources/uxor/docs/docs/RECIPES.md) or try every component in light and dark mode in the [live recipe gallery](https://xormania.github.io/uxor/#recipes).

---

## Quick start

### 1. Start a new local Symfony Docker app (Fast Track)

Fast Track creates a local Symfony development app with UXor and Mate preconfigured. Run it on a machine you
control, in a private workspace. The command runs the script delivered by UXor’s GitHub release over HTTPS with
your account’s Docker access. The download URL becomes available when release `0.3.7` publishes its installer
and website archive ([UXor releases](https://github.com/xormania/uxor/releases)).

```bash
set -o pipefail
curl -fsSL https://github.com/xormania/uxor/releases/download/0.3.7/install.sh | bash -s -- my-app
```

For an editable four-page website starter, pass `--template website` (shown with separate ports so it can run alongside the blank project):

```bash
set -o pipefail
curl -fsSL https://github.com/xormania/uxor/releases/download/0.3.7/install.sh | HTTP_PORT=8081 HTTPS_PORT=8444 bash -s -- my-site --template website
```

### 2. Add UXor to an existing Symfony app (Composer Dev Package)

Follow **[Set up UXor with Composer](packages/uxor/README.md)** to install `xormania/uxor` as a dev dependency, enable the Mate recipe catalog and agent skills, and render your first component. Use the guide for your [published release](https://github.com/xormania/uxor/releases) when installing.

Prefer a kit-only install without the Composer helper? Follow the **[Direct Toolkit Setup](INSTALL.md)**.

### 3. Install a recipe and customize your brand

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
- **Symfony 7.4 LTS or 8.1+** with Twig, Twig Components, StimulusBundle, AssetMapper, and TailwindBundle (Tailwind CSS v4 standalone compiler — no Node.js required)

See [INSTALL.md](INSTALL.md#requirements) for full version constraints and setup steps.

---

## Documentation

| What you want to do | Read |
| --- | --- |
| Explore live components &amp; pages | [UXor Site &amp; Gallery](https://xormania.github.io/uxor/) · [Live Demo App](https://xormania.github.io/uxor-demo-app/) |
| Set up `xormania/uxor` with Composer &amp; Mate | [Composer Dev Package Guide](packages/uxor/README.md) · [Operations &amp; Advanced Setup](packages/uxor/OPERATIONS.md) |
| Install recipes directly with UX Toolkit | [Direct Toolkit Setup](INSTALL.md) · [Using &amp; Updating Recipes](packages/uxor/resources/uxor/docs/docs/GUIDE.md) |
| Browse all 64 recipes | [Recipe Directory](packages/uxor/resources/uxor/docs/docs/RECIPES.md) |
| Onboard a coding agent &amp; verify changes | [For Agents](packages/uxor/resources/uxor/docs/FOR-AGENTS.md) · [Agent Onboarding](packages/uxor/resources/uxor/docs/docs/AGENT-ONBOARDING.md) · [Application Testing](packages/uxor/resources/uxor/docs/docs/APPLICATION-TESTING.md) · [Composer Configuration](packages/uxor/resources/uxor/docs/docs/COMPOSER-CONFIGURATION.md) |
| Contribute to UXor | [Contributor Guide](https://github.com/xormania/uxor/blob/HEAD/CONTRIBUTING.md) · [Changelog](https://github.com/xormania/uxor/blob/HEAD/CHANGELOG.md) · [Security Policy](https://github.com/xormania/uxor/blob/HEAD/SECURITY.md) |

<!-- bundle:omit:start -->
Published site machine-readable indexes (latest release): [`llms.txt`](https://xormania.github.io/uxor/llms.txt) · [`llms-full.txt`](https://xormania.github.io/uxor/llms-full.txt) · [`recipes.json`](https://xormania.github.io/uxor/recipes.json). Installed Composer projects should read the version-matched bundled references via `uxor://reference/` and `uxor_catalog`.
<!-- bundle:omit:end -->

---

UXor is independently maintained and released under the [MIT License](LICENSE). See [NOTICE](NOTICE) for third-party attribution.
