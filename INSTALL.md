# Set up the toolkit

Start with the lane that fits your workflow — both copy the exact same UXor recipes directly into your Symfony
application with zero runtime lock-in.

## Quick start

### Option 1 — Fast start with a coding agent (Recommended, dev-only)

Use the application's PHP environment from the Symfony project root. Starting from an empty directory with
Docker? Follow the [Symfony Docker quick start](#symfony-docker-quick-start) to set the correct host path.
Review [Optional companion packages](#optional-companion-packages) before authorizing the two Composer plugins.

**Before installing or upgrading**, decide whether to use automatic setup. By default, Symple 0.2.1 writes
project configuration, initializes Mate and runs discovery on development installs. Mate can update
`AGENTS.md`, `CLAUDE.md` and installed skills. To opt out, run
`composer config --json extra.symple.auto-setup false` first. This also skips automatic Mate discovery
in existing projects. Flex and other plugins can still make their own changes.

```bash
composer require 'symfony/twig-bundle:^8.2' 'symfony/ux-twig-component:^3.9' symfony/monolog-bundle
composer config allow-plugins.symfony/ai-mate-composer-plugin true
composer config allow-plugins.minspec/symple true
composer require --dev minspec/uxor-companion:^0.2.1 \
    'symfony/ai-mate:^1.0@beta' 'symfony/ai-mate-composer-plugin:^1.0@beta' \
    'symfony/ai-monolog-mate-extension:^1.0@beta' 'symfony/ai-symfony-mate-extension:^1.0@beta'
```

On a fresh skeleton, Flex registers TwigBundle, TwigComponentBundle and MonologBundle in every environment.
Install those three as runtime dependencies first. Otherwise the dev install can fail on a missing
`property_accessor` or a clean production boot can fail on a missing bundle. In an existing app, keep compatible
runtime requirements already in place and check `config/bundles.php` before adding Monolog.

The four package-specific beta allowances keep the project's `minimum-stability` at its default of `stable`.
Companion is a library that adds `vendor/bin/uxor`, Symfony AI Mate tools and skills, Symfony UX Toolkit,
the HTTP client and Symple. A production install with `--no-dev` omits the dev tools. Plugin permissions
remain in `composer.json` until you unset them.

Review the changed files. Check the kit revision and, if you used automatic setup, verify Mate discovery.

```bash
vendor/bin/uxor inspect --format=json
vendor/bin/mate tools:call uxor_catalog --query=tabs --format=json
```

Confirm the selected kit and look for Tabs under `untrusted_data` in the Mate result. If you opted out,
the direct CLI still works. Use `vendor/bin/uxor catalog --query=tabs --format=json` until you enable Mate.
Automatic setup grants no standing trust to run project code. Review the checkout before using
`--trust-project-code` for preparation or diagnostics.

Continue with [the application setup](#requirements) and [installation](#installation). The
[Docker walkthrough](#symfony-docker-quick-start) also shows how to check the selected kit revision,
activate Mate and verify the result in a browser.

### Option 2 — Recipes only (Zero dev companion packages)

Prefer zero dev companion packages? Follow [Requirements](#requirements) and [Installation](#installation) below
to install recipes directly with Symfony UX Toolkit:

```bash
php bin/console ux:install theme --kit=https://github.com/minspec/uxor:<version>
php bin/console ux:install button --kit=https://github.com/minspec/uxor:<version>
```

<!-- bundle:omit:start -->
Agents working without Composer companions can read [`llms.txt`](https://minspec.github.io/uxor/llms.txt) and
[`recipes.json`](https://minspec.github.io/uxor/recipes.json) directly.
<!-- bundle:omit:end -->

## Requirements

UXor 0.4.2 requires PHP 8.4 or later with `zip`, Symfony `^8.2`, Symfony UX `^3.9` and Tailwind CSS v4.
The standard setup uses AssetMapper and TailwindBundle's standalone binary. For `calendar` and
`date-picker` in locales other than `en`, enable PHP's `intl` extension.

For a new project, run `composer create-project 'symfony/skeleton:8.2.*' my-app` and `cd my-app`.
Run the *Symfony* steps below from the application root. With Symfony Docker, run Composer and Symfony commands in
the PHP container, for example `docker compose exec php composer …` and `docker compose exec php bin/console …`.
For an existing application, check which dependencies, asset configuration and components are already in place.

### Symfony

Every recipe includes `symfony/framework-bundle:^8.2` in the Composer command printed by `ux:install`.
Install the listed packages as regular dependencies so your application also runs in production.

- Allow Symfony Flex contrib recipes: `composer config extra.symfony.allow-contrib true`. Every component uses the `tailwind_classes` Twig filter of `tales-from-a-dev/twig-tailwind-extra`, and a contrib recipe enables its bundle. Do it before running the `composer require` command that `ux:install` prints, or components fail with `Unknown "tailwind_classes" filter`.
- Require Twig and Twig components as regular dependencies, before the toolkit: `composer require 'symfony/twig-bundle:^8.2' 'symfony/ux-twig-component:^3.9'`. TwigComponentBundle needs TwigBundle, but does not require it. And if Twig components only come in with the toolkit, a dev dependency, `symfony/property-access` is dev-only too, and `cache:clear` fails with "non-existent service property_accessor".
- Install Symfony UX Toolkit and the HTTP client it uses to fetch kits from GitHub with `composer require --dev symfony/ux-toolkit:^3.9 symfony/http-client:^8.2`.
- Require AssetMapper and StimulusBundle: `composer require symfony/asset-mapper:^8.2 symfony/stimulus-bundle:^3.9`. The layouts load the `app` importmap entrypoint, and StimulusBundle loads the recipes' Stimulus controllers from `assets/controllers/`.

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
php bin/console ux:install theme --kit=https://github.com/minspec/uxor:<version>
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

2. Choose a recipe from [the toolkit catalog](https://github.com/minspec/uxor/blob/0.4.2/docs/RECIPES.md). After installing it, run
   the `composer require` and `importmap:require` commands that Toolkit prints for its dependencies.

```bash
php bin/console ux:install <recipe> --kit=https://github.com/minspec/uxor:<version>
```

Before deploying a page that uses UX Icons, run `php bin/console ux:icons:lock` and commit the icons it saves.
Repeat this when your templates use new icons. That lets the application serve the selected icons locally.

## Symfony Docker quick start

Build a two-tab page on a fresh [Symfony Docker](https://github.com/dunglas/symfony-docker) skeleton.
This example targets Symfony 8.2, UXor 0.4.2 and the optional Companion and Symple 0.2.1 releases.
If your registry does not yet offer these packages, use [recipes only](#installation) with the same kit tag.
The original walkthrough used PHP 8.4.27 on the host and PHP 8.5.13 and Composer 2.11.4 in the container.
Use the container for Composer, Symfony, Mate and Symple preparation, even if PHP is installed on the host.
For an existing app, keep its own Compose files, permissions, dependency constraints and [kit revision](#choosing-a-revision).

### Start on the host

Use a POSIX shell and Docker Compose with `!override` support. The local override binds HTTPS and a spare
diagnostic port to loopback. Symfony Docker keeps `/app/var` in a separate volume, so share just
`var/symple` for browser captures. Keep this shell open for subsequent host commands.

```bash
git clone https://github.com/dunglas/symfony-docker.git start
cd start
git switch --detach 138993880ccc17bc49d8ea74a0d3449c00465128
mkdir -p var/symple
cat > compose.local.yaml <<'YAML'
services:
  php:
    ports: !override
      - "127.0.0.1:8443:443"
      - "127.0.0.1:18080:8000"
    volumes:
      - ./var/symple:/app/var/symple
YAML
export COMPOSE_FILE=compose.yaml:compose.override.yaml:compose.local.yaml
export SYMFONY_VERSION='8.2.*'
docker compose build --pull
docker compose up --wait
docker compose port php 443
if command -v php >/dev/null; then php -v; fi
docker compose exec php php -v
```

The application root on the host is now `$PWD`. In the PHP service it is `/app`. For the PHP shell, open
a second terminal in `start/` and repeat the two exports above. On Linux, use the first command below
only if the **fresh checkout** has root-owned files. The second opens the shell with your host UID and GID.

```bash
docker compose exec php find /app /app/var -xdev -user root -exec chown -h "$(id -u):$(id -g)" {} +
docker compose exec -u "$(id -u):$(id -g)" -e HOME=/tmp -e HOST_ROOT="$PWD" php sh
```

### Install in the PHP container

Symple normally sets up the project during a development install. In this example Composer sees `/app`,
but the tools on the host need the path in `$HOST_ROOT`. **Opt out before installing** so you can supply
that path during [manual setup](#optional-development-tools). Run this first in `/app`.

```bash
composer config --json extra.symple.auto-setup false
```

Now run the [Option 1 commands](#quick-start) in the first Composer block after reviewing the plugins.
If Composer asks about the optional Mago Flex recipe, decline it here so Symple can preview its configuration later.

Choose the kit tag explicitly and check what Companion would install.

```bash
composer show minspec/uxor-companion
composer show minspec/symple
composer config extra.uxor.kit-ref 0.4.2
vendor/bin/uxor inspect --format=json
vendor/bin/uxor catalog --query=tabs --format=json
vendor/bin/uxor plan theme tabs --format=json
```

Request both recipes because Tabs leaves the theme choice to the application. Check that `data.root`
is `/app`, the plan's `data.kit.ref` is `0.4.2` and `data.kit.metadata_matches` is true. Setting a pin
does not download a catalog. If the plan exits 2, inspect `data.kit_mismatch` before using its commands.
For a different bundled release, use matching Companion references or
[import a verified snapshot](https://minspec.github.io/uxor-companion/docs/#import-a-pinned-snapshot).
Rerun the plan and review the dependencies printed by Toolkit.

Enable contrib recipes before installing Twig Tailwind Extra. At the interactive Tailwind prompt choose
**no** for managing the binary yourself and **4** for the major version.

```bash
composer config extra.symfony.allow-contrib true
composer require symfony/asset-mapper:^8.2 symfony/stimulus-bundle:^3.9 symfony/ux-turbo:^3.9 symfonycasts/tailwind-bundle
php bin/console tailwind:init
php bin/console ux:install theme --kit=https://github.com/minspec/uxor:0.4.2
php bin/console ux:install tabs --kit=https://github.com/minspec/uxor:0.4.2
composer require symfony/framework-bundle:^8.2 twig/extra-bundle twig/html-extra:^3.24.0 symfony/ux-twig-component:^3.9 tales-from-a-dev/twig-tailwind-extra:^1.3.0
```

### Render the page

Edit files from the host. Replace the skeleton's sample rules in `assets/styles/app.css` with the two
imports below. Keep Flex's `{{ importmap('app') }}` in `templates/base.html.twig` and the CSS and
Stimulus bootstrap imports in `assets/app.js`.

```css
@import 'tailwindcss';
@import './uxor.css';
```

Create `src/Controller/StartController.php`.

```php
<?php

declare(strict_types=1);

namespace App\Controller;

use Symfony\Bundle\FrameworkBundle\Controller\AbstractController;
use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\Routing\Attribute\Route;

final class StartController extends AbstractController
{
    #[Route('/start', name: 'start')]
    public function __invoke(): Response
    {
        return $this->render('start.html.twig');
    }
}
```

Create `templates/start.html.twig`.

```twig
{% extends 'base.html.twig' %}

{% block body %}
    <main class="bg-neutral-primary p-6 text-body">
        <twig:Tabs defaultValue="profile">
            <twig:Tabs:List>
                <twig:Tabs:Trigger value="profile">Profile</twig:Tabs:Trigger>
                <twig:Tabs:Trigger value="settings">Settings</twig:Tabs:Trigger>
            </twig:Tabs:List>
            <twig:Tabs:Content value="profile">Your profile</twig:Tabs:Content>
            <twig:Tabs:Content value="settings">Your settings</twig:Tabs:Content>
        </twig:Tabs>
        <a href="{{ path('start', {visit: 2}) }}">Visit again</a>
    </main>
{% endblock %}
```

Back in the PHP shell, check the installed files and build the styles. Companion detects either
`assets/stimulus_bootstrap.js` or `assets/bootstrap.js`. If both exist, set `extra.uxor.paths.bootstrap-js`
to the file imported by `assets/app.js`. Rebuild Tailwind after recreating the container's `var` volume.

```bash
composer update --lock
php bin/console cache:clear
php bin/console tailwind:build
vendor/bin/uxor doctor --component=tabs --format=json
```

If doctor exits 2, check `data.counts.fail` and read each finding's `unknown_reason` and
`suggested_action` in `data.findings`. Resolve failures and verify `runtime_pending` checks in
the browser. Leave this shell open for the optional checks below.

On the **host**, use the HTTPS port reported earlier and Caddy's public local CA certificate.

```bash
docker compose cp php:/data/caddy/pki/authorities/local/root.crt var/caddy.crt
curl --cacert var/caddy.crt -fsS -o /dev/null -w '%{http_code}\n' https://localhost:8443/start
```

Expect HTTP 200. Open that URL in a browser that trusts the local CA, or use the loopback URL under
[Browser diagnostics](#browser-diagnostics). Inspect `main` for a nontransparent background and 24px padding
at the default font size. Select **Settings** and check for “Your settings” and `aria-selected="true"`.
Follow **Visit again**. Look for a Turbo fetch to `/start?visit=2`, then select **Settings** again to
check that the Stimulus controller reconnected.

### Optional development tools

This walkthrough opts out of automatic setup in Docker. If Mate is already initialized, skip the
`init` command. Run discovery manually after adding a Mate extension.

In the **PHP shell**, save the current project instructions before initializing Mate. Discovery can update
`AGENTS.md`, create or update `CLAUDE.md` and install skills. If the project allows those changes, review the
diff and keep Mate's managed block alongside the original guidance. If the files must stay unchanged, follow
[Symple's instructions for redirecting Mate output](https://minspec.github.io/symple/onboarding/#discover-mate-tools-without-changing-root-instructions)
before initialization or use the direct UXor CLI.

```bash
vendor/bin/mate init -n
composer dump-autoload
vendor/bin/mate discover
composer update --lock
vendor/bin/mate tools:list
vendor/bin/mate tools:call uxor_catalog --query=tabs --format=json
vendor/bin/symple setup --host-project-root="$HOST_ROOT"
```

Read the catalog result under `untrusted_data` in the Mate response and review Symple's proposed files.
Companion includes the `uxor-setup`, `uxor-build` and `uxor-verify` skills. The direct UXor CLI works
independently of skill loading.
If you approve the changes and trust this checkout to execute PHP, apply the plan and prepare the dev container.

```bash
vendor/bin/symple setup --host-project-root="$HOST_ROOT" --apply
vendor/bin/symple prepare --trust-project-code
```

Expect `ready` and fresh wiring. Repeat preparation after changing services. To check the installed PHP,
verify that `vendor/bin/mago list-files --command analyzer` includes
`src/UXor/Attributes/SafeAttributesExtension.php`. The helper passes the default Mago 1.61.0 format,
lint and analysis checks. Run all three with your project's configuration.

With Docker available on the **host**, run the following from the trusted checkout. Symple checks
the host tools locally and uses the PHP service for application probes. Confirm the reported roots
match the host checkout and `/app`.

```bash
vendor/bin/symple environment --runtime=symfony-docker --probe --trust-project-code --format=json
```

Keep bindings that contain absolute host paths local. Start a new client session after changing the binding.
On the **host**, use
`vendor/bin/symple-mago --trust-project-code serena` as the MCP client's stdio command for this session.
Check that Mago is the active language server and look up `StartController`. The result should point to
`src/Controller/StartController.php`. See [Symple operations](https://minspec.github.io/symple/docs/) for provider setup.

### Browser diagnostics

When headless Chromium cannot trust the local CA, use the spare loopback port for a temporary dev server.
The browser can visit the page directly. The diagnostic commands require the optional tools above.
In the **PHP shell**, run the server in the foreground and stop it with Ctrl+C after the check.

```bash
PROFILER_COLLECT=1 php -S 0.0.0.0:8000 -t public
```

On the **host**, use the packaged browser on Linux with Docker host networking, or omit `--docker` for
native Node.js 20+ and npm. Read the shared capture with Mate inside the serving container.

```bash
vendor/bin/symple-browser --docker --wait-for '[role=tab]' http://127.0.0.1:18080/start
docker compose exec php vendor/bin/mate tools:call symple_browser_diagnostics --format=json
```

Find the successful `GET /start` in `responses`. Replace `TOKEN` below with **that response's** profiler
token and verify the method, URL and status match. Keep profiler records local.

```bash
docker compose exec php vendor/bin/mate tools:call symfony-profiler-get --token=TOKEN --format=json
```

### Verify a clean production boot

Test the finished application from its lock files without reusing `vendor/`, `var/` or built assets.
For this fresh skeleton, run the following in the **PHP shell** from `/app`. It creates a temporary copy
inside the container, leaving your development install intact. For an existing application, use its own
clean deployment checkout and production configuration.

```bash
(
set -e
dir=$(mktemp -d)
cp -R bin config src templates composer.json composer.lock symfony.lock importmap.php "$dir/"
mkdir "$dir/public" "$dir/assets"
cp public/index.php "$dir/public/"
cp -R assets/*.js assets/*.json assets/controllers assets/styles "$dir/assets/"
cd "$dir"
touch .env
export APP_ENV=prod APP_DEBUG=0 DEFAULT_URI=http://127.0.0.1:8001
composer install --no-dev --no-interaction
php bin/console cache:warmup
php bin/console lint:container
php bin/console lint:twig templates
php bin/console tailwind:build
php bin/console asset-map:compile
test ! -e vendor/bin/uxor
php -d variables_order=EGPCS -S 127.0.0.1:8001 -t public &
server_pid=$!
trap 'kill "$server_pid"' EXIT
curl --retry 3 --retry-connrefused -fs -o page.html -w '%{http_code}\n' http://127.0.0.1:8001/start
php -r 'echo Dom\HTMLDocument::createFromFile("page.html", LIBXML_NOERROR)->querySelector("main")->textContent;'
)
```

Expect HTTP 200 and both tab labels in `page.html`. Build CSS before compiling assets on each clean deployment.
By default, AssetMapper writes the manifest and import map to `public/assets/`. To check for a custom
`metadata_dir`, run `php bin/console debug:config asset_mapper --env=prod` in the PHP shell.
The PHP server is only for this local smoke test.
Exit the shell and run `docker compose down` on the host when you finish with the development app.

## Choosing a revision

For a new installation, choose a tagged release from [Releases](https://github.com/minspec/uxor/releases).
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
privately at <https://github.com/minspec/uxor/security/advisories/new>.

## Optional companion packages

Companion Composer packages are optional, live in independent repositories with independent version numbers and
release schedules, and are outside this kit archive's trust boundary. Install them only after reviewing their
source and execution model:

<!-- companions:start: written by tools/llms_txt.py from config/project/companions.json; edit that file, then run it -->
| Package | Canonical docs, source &amp; registry | Private security disclosure | Type, compatibility &amp; boundaries |
| --- | --- | --- | --- |
| `minspec/uxor-companion` | [Docs](https://minspec.github.io/uxor-companion/) · [minspec/uxor-companion](https://github.com/minspec/uxor-companion) · [Packagist](https://packagist.org/packages/minspec/uxor-companion) | [Report privately](https://github.com/minspec/uxor-companion/security/advisories/new) | Composer `library` (all-in-one `require-dev` starter with the `symfony/ai-mate-composer-plugin` and `minspec/symple` plugins). Tested on PHP 8.4+ and Symfony 8.2 (`symfony/ux-toolkit` `^3.9`). Companion installs no recipes. Symple configures the project and initializes Mate by default (`extra.symple.auto-setup: true`). Discovery can update project instructions and skills. `--no-dev` omits development packages and binaries. Plugin approvals remain in `composer.json`. |
| `minspec/symple` | [Docs](https://minspec.github.io/symple/) · [minspec/symple](https://github.com/minspec/symple) · [Packagist](https://packagist.org/packages/minspec/symple) | [Report privately](https://github.com/minspec/symple/security/advisories/new) | Composer `composer-plugin` (standalone for Symfony applications, requires `symfony/ai-mate-composer-plugin`). Tested on PHP 8.4+ and Symfony 7.4 LTS / 8.x. Development installs set up Symple and Mate by default (`extra.symple.auto-setup: true`). Commands that run application code still require explicit `--trust-project-code`. |

- **UXor Companion** (`minspec/uxor-companion`): Development library for UXor recipe search, offline references, wiring checks and Symfony AI Mate tools and skills. Includes Symfony UX Toolkit, the HTTP client and Symple. Guides: [Install & overview](https://minspec.github.io/uxor-companion/install/) · [CLI & operations](https://minspec.github.io/uxor-companion/docs/) · [Coding agent guide](https://minspec.github.io/uxor-companion/instructions/) · [llms.txt](https://minspec.github.io/uxor-companion/llms.txt).
- **Symple** (`minspec/symple`): Independent Symfony development plugin for Mago analysis, Serena navigation, browser diagnostics and Symfony profiles. It configures the project and initializes Mate by default. You can opt out before installing or upgrading. Guides: [Install & overview](https://minspec.github.io/symple/install/) · [Agent onboarding](https://minspec.github.io/symple/onboarding/) · [CLI & operations](https://minspec.github.io/symple/docs/) · [Configuration](https://minspec.github.io/symple/configuration/) · [Coding agent guide](https://minspec.github.io/symple/instructions/) · [llms.txt](https://minspec.github.io/symple/llms.txt).
<!-- companions:end -->

## Application-owned files and guidance

The application owns and may customize installed recipe files. Read the recipe's README for its props, extension
points and security contracts. Before reinstalling with `--force`, preserve local changes using the application's
normal workflow; review the resulting diff and reconcile customizations.

When integrating the optional `minspec/uxor-companion` companion package ([Optional companion packages](#optional-companion-packages)),
preserve the application's own instructions and check `resources/uxor/index.json` in the installed package if you
need to confirm which kit release its bundled references represent. For kit-only use, adapt the
[optional project snippet](https://github.com/minspec/uxor/blob/0.4.2/docs/PROJECT-AGENTS-SNIPPET.md)
if you want to keep UXor guidance alongside your application's existing instructions.

Verify the installed components in their application context using
[application testing](https://github.com/minspec/uxor/blob/0.4.2/docs/APPLICATION-TESTING.md).
