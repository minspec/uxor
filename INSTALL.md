# Set up the toolkit

Start with the lane that fits your workflow — both copy the exact same UXor recipes directly into your Symfony
application with zero runtime lock-in.

## Quick start

### Option 1 — Fast start with a coding agent (Recommended, dev-only)

Review the optional companion repositories linked under [Optional companion packages](#optional-companion-packages)
before approving their Composer plugins, then run these commands from your Symfony application root:

```bash
composer config minimum-stability beta
composer config prefer-stable true
composer config allow-plugins.symfony/ai-mate-composer-plugin true
composer config allow-plugins.xormania/php-xor true
composer require --dev xormania/uxor
```

`minimum-stability: beta` (paired with `prefer-stable: true` so stable packages still win) is currently required
because `symfony/ai-mate` and `symfony/ai-mate-composer-plugin` are in `1.0.0-BETA1`. One `require-dev` install
brings in UXor Companion (`vendor/bin/uxor` plus Symfony AI Mate tools and skills), `symfony/ux-toolkit`,
`symfony/http-client`, and `xormania/php-xor` (Mago static analysis, Serena PHP LSP/MCP, and headless browser
diagnostics with Symfony Profiler correlation; `auto-setup: false` by default). Production installs with `--no-dev`
omit these dev packages and binaries; the `allow-plugins` entries (and any `minimum-stability` / `prefer-stable`
settings) stay in `composer.json` — remove them with `composer config --unset` if you later drop the companions.

Then tell your coding agent: *"Set up UXor in this Symfony app and build [your screen]."* The bundled skills
(`uxor-setup`, `uxor-build`, `uxor-verify`) handle prerequisites, recipe planning and installation, wiring checks,
and live verification.

See [Optional companion packages](#optional-companion-packages) for repository links, compatibility, plugin controls
(including how to disable or replace `xormania/php-xor`), and private vulnerability reporting.

### Option 2 — Recipes only (Zero dev companion packages)

Prefer zero dev companion packages? Follow [Requirements](#requirements) and [Installation](#installation) below
to install recipes directly with Symfony UX Toolkit:

```bash
php bin/console ux:install theme --kit=https://github.com/xormania/uxor:<version>
php bin/console ux:install button --kit=https://github.com/xormania/uxor:<version>
```

<!-- bundle:omit:start -->
Agents working without Composer companions can read [`llms.txt`](https://xormania.github.io/uxor/llms.txt) and
[`recipes.json`](https://xormania.github.io/uxor/recipes.json) directly.
<!-- bundle:omit:end -->

## Requirements

The kit needs PHP 8.4 or later with the `zip` extension and Tailwind CSS v4.
The standard setup uses AssetMapper and TailwindBundle's standalone binary. UXor tests the kit on Symfony 7.4
LTS and 8.x. For `calendar` and `date-picker` in locales other than `en`, enable PHP's `intl` extension.

For a new Symfony application, create a project (for example `composer create-project symfony/skeleton`),
then run the *Symfony* steps below from its root. With Symfony Docker, run Composer and Symfony commands in
the PHP container, for example `docker compose exec php composer …` and `docker compose exec php bin/console …`.
For an existing application, check which dependencies, asset configuration and components are already in place.

### Symfony

- Allow Symfony Flex contrib recipes: `composer config extra.symfony.allow-contrib true`. Every component uses the `tailwind_classes` Twig filter of `tales-from-a-dev/twig-tailwind-extra`, and a contrib recipe enables its bundle. Do it before running the `composer require` command that `ux:install` prints, or components fail with `Unknown "tailwind_classes" filter`.
- Require Twig and Twig components as regular dependencies, before the toolkit: `composer require symfony/twig-bundle symfony/ux-twig-component`. TwigComponentBundle needs TwigBundle, but does not require it. And if Twig components only come in with the toolkit, a dev dependency, `symfony/property-access` is dev-only too, and `cache:clear` fails with "non-existent service property_accessor".
- Require Symfony UX Toolkit and the HTTP client it uses to fetch kits from GitHub: `composer require --dev symfony/ux-toolkit:^3.8 symfony/http-client`.
- Require AssetMapper and StimulusBundle: `composer require symfony/asset-mapper symfony/stimulus-bundle`. The layouts load the `app` importmap entrypoint, and StimulusBundle loads the recipes' Stimulus controllers from `assets/controllers/`.

### Tailwind CSS

Install [TailwindBundle](https://symfony.com/bundles/TailwindBundle/current/index.html), which downloads the
standalone Tailwind CSS binary. Keep major version `4` when `tailwind:init` prompts you.

```bash
composer require symfonycasts/tailwind-bundle
php bin/console tailwind:init
```

Keep `php bin/console tailwind:build --watch` running while you work.

## Installation

1. Install the `theme` recipe. It copies `assets/styles/uxor.css`: UXor's light and dark color roles, motion tokens,
   and base form-control styles. Use color roles through utilities such as `bg-brand`, `text-heading` and
   `border-default`. Then make `assets/styles/app.css` import Tailwind and `uxor.css`:

```bash
php bin/console ux:install theme --kit=https://github.com/xormania/uxor:<version>
```

`<version>` is the application's chosen tagged release (`X.Y.Z`) by default, the same for its recipes.
See [Choosing a revision](#choosing-a-revision) for a new installation, an update or an explicitly requested unreleased test.

```css
@import 'tailwindcss';

/* UXor's color roles (light and dark), motion tokens, and base form styles from the `theme` recipe */
@import './uxor.css';

/* Optional: keep your project's own brand, font and radius overrides in a separate file */
/* @import './theme.css'; */
```

2. Choose a recipe from [the toolkit catalog](https://github.com/xormania/uxor/blob/0.4.0/docs/RECIPES.md). After installing it, run
   the `composer require` and `importmap:require` commands that Toolkit prints for its dependencies.

```bash
php bin/console ux:install <recipe> --kit=https://github.com/xormania/uxor:<version>
```

Before deploying a page that uses UX Icons, run `php bin/console ux:icons:lock` and commit the icons it saves.
Repeat this when your templates use new icons. That lets the application serve the selected icons locally.

## Choosing a revision

For a new installation, choose a tagged release from [Releases](https://github.com/xormania/uxor/releases).
For an existing application, keep its chosen release unless the task includes an update. Use the explicit revision
in every `--kit` argument; omitting it selects the repository's moving default branch.

Establish an existing recipe's origin from the application's installation or update records. Copied files may
have been customized, and the optional companion package's version does not prove their origin. If the revision is
unknown, report it as unknown; choosing a revision for new work does not establish the history of existing files.

For explicitly authorized testing of unreleased UXor work, replace `<version>` with the full 40-character commit
SHA and record that revision with the test results and relevant local adaptations. Use the same pinned revision
throughout that test so another person can reproduce it.

## Security and trusted input

Component recipes emit no inline scripts, inline styles, or inline event handlers. Declared props enforce tag
allowlists (`as`) and safe URL schemes (`href`, `src`, `formaction`), validate CSRF-bearing POST form actions
with `|uxor_safe_url('same_origin', null)` (omitting the `<form>` and hidden token when an action is absent or
not a relative same-origin path), and block `on…`, `srcset`, and `ping` attributes. The
[`layouts`](layouts/README.md#content-security-policy) base template supports strict CSP via per-request
`csp_script_nonce` and `csp_style_nonce` values for its theme bootstrap and `importmap()` scripts.

Wire sign-out through a CSRF-protected POST form to `path('app_logout')` rather than `logout_path()` or
`logout_url()`, which embed the logout CSRF token in the URL query string. Reserve
[`CopyButton`](copy-button/README.md)'s `value` prop for non-secret text (**public URLs only**, CLI commands, public
IDs — it stays in the DOM and Turbo snapshots); for credentials, one-time secrets, or capability-bearing URLs (invite,
reset, signed download links), render them inside a non-live `data-controller="uxor-ephemeral"` container (never inside
`role="status"`, `role="alert"`, or `aria-live`) on a `<meta name="turbo-cache-control" content="no-cache">` /
`Cache-Control: no-store` response and copy via a unique `target="#..."` selector. Both `uxor-ephemeral` and
[`PasswordInput`](password-input/README.md) clear or re-mask sensitive content before Turbo caches snapshots and on
`pagehide` / persisted `pageshow` for native browser back/forward cache (bfcache).

`as`, `variant`, `size`, and attribute names passed to component templates remain trusted developer input —
never pass unchecked request parameters into them. When rendering user-supplied rich text or Markdown, use the
sanitizing Twig filters and form types documented in the corresponding recipe README. Report kit vulnerabilities
privately at <https://github.com/xormania/uxor/security/advisories/new>.

## Optional companion packages

Companion Composer packages are optional, live in independent repositories with independent version numbers and
release schedules, and are outside this kit archive's trust boundary. Install them only after reviewing their
source and execution model:

<!-- companions:start: written by tools/llms_txt.py from tools/companions.json; edit that file, then run it -->
| Package | Canonical docs, source &amp; registry | Private security disclosure | Type, compatibility &amp; boundaries |
| --- | --- | --- | --- |
| `xormania/uxor` | [Docs](https://xormania.github.io/uxor-companion/) · [xormania/uxor-companion](https://github.com/xormania/uxor-companion) · [Packagist](https://packagist.org/packages/xormania/uxor) | [Report privately](https://github.com/xormania/uxor-companion/security/advisories/new) | Composer `library` (all-in-one `require-dev` starter; installs no recipes; requires `symfony/ai-mate-composer-plugin`; pulls in `xormania/php-xor` with `auto-setup: false` by default). Tested on PHP 8.4+ and Symfony 7.4 LTS / 8.x (`symfony/ux-toolkit` `^3.8`). Pulls in `symfony/ux-toolkit`, `symfony/http-client`, `xormania/php-xor`, and offline UXor references, wiring checks, and Mate tools & skills; disable or replace `xormania/php-xor` if you do not want it. `--no-dev` omits the dev packages and binaries from production installs (`allow-plugins` and stability config stay in `composer.json` until unset). |
| `xormania/php-xor` | [Docs](https://xormania.github.io/php-xor/) · [xormania/php-xor](https://github.com/xormania/php-xor) · [Packagist](https://packagist.org/packages/xormania/php-xor) | [Report privately](https://github.com/xormania/php-xor/security/advisories/new) | Composer `composer-plugin` (standalone for any Symfony app; `extra.php-xor.auto-setup: false` by default; requires the `symfony/ai-mate-composer-plugin` Composer plugin). Tested on PHP 8.4+ and Symfony 7.4 LTS / 8.x. Provides optional Mago/Serena static analysis and headless browser diagnostics with Symfony Profiler correlation; commands that execute project code require explicit `--trust-project-code`. |

- **UXor Companion** (`xormania/uxor`): Recommended all-in-one dev starter (require-dev; packages and binaries omitted by --no-dev) bundling UXor recipe search, offline documentation references, static wiring checks, and Symfony AI Mate tools and skills — pulling in symfony/ux-toolkit, symfony/http-client, and xormania/php-xor. Guides: [Install & overview](https://xormania.github.io/uxor-companion/install/) · [CLI & operations](https://xormania.github.io/uxor-companion/docs/) · [Coding agent guide](https://xormania.github.io/uxor-companion/instructions/) · [llms.txt](https://xormania.github.io/uxor-companion/llms.txt).
- **php-xor** (`xormania/php-xor`): Independent dev-only Symfony Composer plugin providing Mago static analysis, Serena PHP LSP/MCP navigation, headless browser diagnostics with Symfony profiler correlation, and Mate workflows for any Symfony application. Guides: [Install & overview](https://xormania.github.io/php-xor/install/) · [Agent onboarding](https://xormania.github.io/php-xor/onboarding/) · [CLI & operations](https://xormania.github.io/php-xor/docs/) · [Configuration](https://xormania.github.io/php-xor/configuration/) · [Coding agent guide](https://xormania.github.io/php-xor/instructions/) · [llms.txt](https://xormania.github.io/php-xor/llms.txt).
<!-- companions:end -->

## Application-owned files and guidance

The application owns and may customize installed recipe files. Read the recipe's README for its props, extension
points and security contracts. Before reinstalling with `--force`, preserve local changes using the application's
normal workflow; review the resulting diff and reconcile customizations.

When integrating the optional `xormania/uxor` companion package ([Optional companion packages](#optional-companion-packages)),
preserve the application's own instructions and check `resources/uxor/index.json` in the installed package if you
need to confirm which kit release its bundled references represent. For kit-only use, adapt the
[optional project snippet](https://github.com/xormania/uxor/blob/0.4.0/docs/PROJECT-AGENTS-SNIPPET.md)
if you want to keep UXor guidance alongside your application's existing instructions.

Verify the installed components in their application context using
[application testing](https://github.com/xormania/uxor/blob/0.4.0/docs/APPLICATION-TESTING.md).
