# Contributing to UXor

This guide covers contributions to UXor's Symfony UX Toolkit kit, whose recipe sources live at the repository root
beside `manifest.json`. The optional companion Composer packages ([`minspec/uxor-companion`](https://github.com/minspec/uxor-companion)
and [`minspec/symple`](https://github.com/minspec/symple)) live in separate repositories
([Optional companion packages](INSTALL.md#optional-companion-packages)); to use the kit in a Symfony application, start
with [INSTALL.md](INSTALL.md).

UXor's requirements and compatibility commitments govern its design, APIs, documentation, and tests. Toolkit
installation support and the `lucide` icon set are current integration choices that can evolve as UXor's needs change.
Preserve legal attribution in `NOTICE` and assess changes to shipped interfaces for compatibility.

For a first contribution, fork the repository, create a descriptive branch from `dev`, and open a pull request back to
`dev`. A draft is welcome while you investigate or finish checks, and small fixes do not need a work order. You do not
need an AI assistant, a particular editor, or maintainer services to contribute.

## Quick start

Pick the lightest onboarding track that covers your change — you only need Docker and Node.js when working on
interactive browser behavior or E2E specs.

| Track | Prerequisites | Setup time | Typical changes |
|---|---|---|---|
| **Track 1: Docs & Website** | Python 3 + PHP 8.4 + Composer | ~30s | Guides, recipe READMEs, `website/`, static checks |
| **Track 2: Recipe & PHP** | + `test-host/vendor` | ~2m | Twig components, recipe PHP classes, PHPUnit, Mago/PHPStan |
| **Track 3: Interactive & E2E** | + Docker + Node/Playwright | ~5m | Stimulus controllers, Turbo/Live flows, layouts, Playwright specs |

### Track 1: Docs & Website (Python 3 + PHP 8.4 + Composer, ~30s)

```bash
./tools/doctor --for=docs
./tools/dev bootstrap --for=docs
./tools/check --changed --run
website/vendor/bin/phpunit -c website/phpunit.xml.dist
```

*(Preview the static site locally with `tools/build-static.sh _site/uxor --website-only --base-path=/uxor` and `python3 -m http.server 8001 --bind 127.0.0.1 --directory _site` -> `http://127.0.0.1:8001/uxor/`. Note: editing a recipe `README.md` activates additional CI lanes because recipe READMEs contain executable preview examples; for prose-only edits, Track 1 local checks + CI are enough.)*

### Track 2: Recipe & PHP (+ `test-host/vendor`, ~2m)

```bash
./tools/doctor --for=php
./tools/dev bootstrap --for=php
./tools/dev php
```

*(Direct commands when not using `./tools/dev`: `composer -d test-host install`, `php test-host/bin/console tailwind:build`, and `CREATE_SNAPSHOTS=false test-host/vendor/bin/phpunit -c test-host/phpunit.dist.xml` — recipes load directly from `<recipe>/` with no copy step. Use `--for=recipe` for Tailwind + `test-host` without PHPStan, or `--for=php` to include PHPStan level 8.)*

### Track 3: Interactive & E2E (+ Docker + Node/Playwright, ~5m)

```bash
./tools/doctor --for=e2e
./tools/dev bootstrap --for=e2e
./tools/dev up
TEST_HOST_URL=https://localhost npx playwright test --project=smoke --project=examples --workers=2
```

Use `./tools/check --changed --run` (or `--changed --json`) to map and execute the selected local static checks and Python tool tests for your diff. Optional local coding-agent MCP setup (Serena + revision-bound Symfony AI Mate launcher, gitignored) is available via `./tools/setup-agent --client=<claude|codex|agy|cursor|custom> --dry-run` (or `--print` for snippets; drop `--dry-run` to write files, and re-run with `--client=<client>` after `HEAD` changes to approve the new revision for Mate).

## Contributor resources

Use this index to find the canonical guide, local verification command, or task checklist for your contribution.

| Resource | Purpose |
|---|---|
| [`./tools/doctor`](tools/doctor) | Environment readiness probe by track (`--for=docs\|recipe\|php\|e2e\|all`, `--json`) |
| [`./tools/dev`](tools/dev) | Local workflow launcher (`bootstrap`, `up`, `down`, `check`, `php`, `phpstan`, `mago`, `mate`, `lint-kit`, `site`, `e2e`, `hooks`) |
| [`./tools/setup-agent`](tools/setup-agent) | Opt-in local Serena + Symfony AI Mate MCP setup (writes gitignored local configs only; `--client=<client> --dry-run` or `--print` to preview) |
| [`tools/scaffold-recipe.py`](tools/scaffold-recipe.py) | Starter recipe generator (`--type`, `--stimulus`, `--php`, `--dry-run`) creating manifest, Twig, controller, PHP, spec stub, and next-step checklist |
| [`./tools/check`](tools/check) | Single local entry point: runs all 18 fast static checks + isolated Python tool tests (19 total, zero Node.js), or `--changed` / `--changed --json` to map your full diff to CI lanes and local commands |
| [`.devcontainer/devcontainer.json`](.devcontainer/devcontainer.json) | Optional digest-pinned PHP 8.4 + Composer + Git devcontainer (no Docker socket forwarding, no automatic lifecycle hooks) |
| [`docs/CI.md`](docs/CI.md) | Unified CI and workflows reference: all 9 GitHub Actions workflows, change-based lane selection, targeted vs. full browser shards, caches, audits, release checks, and failure diagnosis |
| [`docs/TESTING.md`](docs/TESTING.md) | Testing patterns cookbook: Playwright, Turbo, Live Components, PHPUnit, Symfony profiler diagnostics, hostile props, CSP, accessibility, Tier 3 mechanics, and fault injection |
| [`docs/TEST-INVENTORY.md`](docs/TEST-INVENTORY.md) | Executable coverage matrix mapping recipes, transitions, browser specs, and PHPUnit classes (source: `config/tests/inventory.json`, generated and enforced by `tools/test_inventory.py`) |
| [`docs/AGENT-ASSURANCE.md`](docs/AGENT-ASSURANCE.md) | Repository trust boundaries, `tools/security_policy.py` review-aid gates, CODEOWNERS seam protection, and adversarial agent evaluation |
| [`docs/ONTOLOGY.md`](docs/ONTOLOGY.md) | Maintainer-ratified project ontology: durable architectural boundaries, canonical terms, and retired vocabulary (source: `config/project/ontology.json`) |
| [`docs/TEST-HOST-SECURITY.md`](docs/TEST-HOST-SECURITY.md) | Test host deployment boundary, production fail-closed guard, and route trust inventory |
| [`docs/NOTES.md`](docs/NOTES.md) | Toolkit, Turbo, and platform workarounds |
| [`.agents/skills/`](.agents/skills/) | Optional short task-order checklists mirrored in `.claude/skills/` |

## Project boundaries

This repository develops and ships UXor's Symfony UX Toolkit kit, its static documentation website, and its internal
Symfony test host. Companion Composer packages (`minspec/uxor-companion` and `minspec/symple`) keep independent repositories,
release cycles, and private security disclosure channels ([SECURITY.md](SECURITY.md#companion-packages)). This guide
governs UXor contributions only; consuming applications keep their own instructions, ownership, review, and release
decisions.

| Context | Source or application root | Guidance and runtime |
|---|---|---|
| Toolkit contribution | Root `manifest.json` and top-level recipe directories | This guide and [root agent guidance](AGENTS.md); edit recipe sources here |
| Project documentation website | `website/` | Builds guides, recipe pages, portable Markdown, and discovery files from kit sources ([Docs](#docs)) |
| Toolkit test host | `test-host/` | [Local Docker setup](#setup) and [test-host guidance](test-host/AGENTS.md); serves labs, layout fixtures, forms, OAuth fixtures, and `/preview/` exports (the public demo app is a separate project) |
| Application using UXor | The consuming application's root | [FOR-AGENTS.md](FOR-AGENTS.md) for kit usage; the application owner's governance and runtime |

The test host is an internal fixture host for this repository, not a template for consuming applications. Diagnose it
through the PHP runtime, dependencies, cache, and Mate installation that actually serve `test-host/`. Keep personal
preferences and local assignments in ignored files (`CLAUDE.local.md`, `.claude/settings.local.json`, or client
equivalents).

## Architecture (ports and adapters)

UXor separates the shipped kit from repository verification, the internal Symfony test host, and static documentation
publishing along four directory-level seams.

| Layer | Directories / root files | Architectural seam |
|---|---|---|
| **Shipped Kit** | `manifest.json`, `kit.css`, `kit.js`, `icon.svg`, `INSTALL.md`, `README.md`, `LICENSE`, `NOTICE`, `<recipe>/` (minus `<recipe>/tests/`) | Exported verbatim by `git archive HEAD` for `ux:install`; zero Composer or Node.js runtime lock-in; behavior lives only in Stimulus controllers and Tailwind CSS v4 roles |
| **Tooling & Verification** | `tools/`, `tests/e2e/`, `playwright.config.ts`, `.github/workflows/` | Pure Python 3 stdlib, PHP 8.4, and bash checkers (`./tools/check`); Node.js is confined strictly to Playwright E2E tests and their helper tests under `tests/e2e/` |
| **Test Host** | `test-host/` | Internal Symfony + FrankenPHP fixture host loading recipes directly from `<recipe>/` (`config/packages/uxor_recipes.php`); runs PHPUnit, PHPStan, Playwright labs, and static preview export (`/preview/`) |
| **Documentation** | `website/`, `docs/`, `CONTRIBUTING.md`, `FOR-AGENTS.md`, `llms.txt` | Single-source Markdown rendered identically for GitHub and GitHub Pages via `website/resources/guides.json` and `tools/build-static.sh` |

### Repository layout

`ux:install` downloads GitHub's archive of the repository (`git archive HEAD`), and `.gitattributes` `export-ignore`
keeps contributor and publishing infrastructure out of it (`test-host/`, `website/`, `tools/`, `tests/`, `docs/`,
`.github/`, `.agents/`, `.claude/`, and repository docs such as `CONTRIBUTING.md`, `AGENTS.md`, and `SECURITY.md`).
Add any new non-kit path to `.gitattributes` as `export-ignore`; `tools/check_kit_archive.py` enforces a fail-closed
archive allowlist.

| Path | Ships in `ux:install` | Role |
|---|---|---|
| `manifest.json`, `kit.css`, `kit.js`, `icon.svg`, `INSTALL.md`, `README.md`, `LICENSE`, `NOTICE` | yes | Kit identity, root assets, installation guide, and legal notices |
| `<recipe>/` (excluding `<recipe>/tests/`) | yes | Installable component, block, or shared recipe (`manifest.json`, `README.md`, `templates/`, `assets/`, `src/`, `config/`) |
| `<recipe>/tests/`, `tests/e2e/`, `playwright.config.ts` | no | Playwright browser tests, helper unit tests (`tests/e2e/*.test.mjs`), and Chromium screenshot baselines |
| `test-host/` | no | Internal Symfony fixture host, PHPUnit suite (`test-host/tests/`), and static preview exporter |
| `website/` | no | Standalone static documentation website generator, templates, PHPUnit suite, and `website/tests/browser/website.spec.ts` |
| `tools/` | no | Verification runner (`tools/check`), static linters/contract checks, CI lane/shard/release scripts (`tools/ci/`), monthly reports (`tools/monthly/`), shared kit reader (`tools/kit/`), and tool unit tests (`tools/tests/`) |
| `docs/`, `CONTRIBUTING.md`, `AGENTS.md`, `FOR-AGENTS.md`, `llms.txt` | no | Contributor references, agent references, and release-pinned `llms.txt` index |
| `.github/`, `.agents/`, `.claude/` | no | GitHub Actions workflows, CODEOWNERS, mention/AI-credit lists, PR template, Dependabot, and contributor skills |

### Parsing and configuration discipline

Structured formats and repository data must stay resilient to formatting and markup changes:

- **Never parse structured formats with ad-hoc regexes:** Use the real parser, AST, or DOM API instead of regex or line-scraping — `DOMParser` and Playwright locators for HTML/DOM, `tools/lib/workflow_yaml.py` for YAML, `tools/lib/js_ast.py` for JS, `TwigAstContractAnalyzer` for Twig, `PhpToken` (`tools/lib/php-sinks.php`) for PHP, and strict `json.loads` for JSON. Limit regexes to flat scalar tokens (recipe slugs, semver strings, commit SHAs).
- **Single source of truth in `config/`:** Define structured repository metadata once in canonical JSON under `config/` (registered in [`config/index.json`](config/index.json)) and generate Markdown views from it (such as `config/project/ontology.json` → `docs/ONTOLOGY.md` and `config/tests/inventory.json` → `docs/TEST-INVENTORY.md`) instead of parsing hand-edited Markdown tables.

## Setup

Docker is enough to run the Symfony test host locally ([Symfony Docker](https://github.com/dunglas/symfony-docker),
FrankenPHP worker mode, PHP 8.5, HTTPS), using AssetMapper for browser packages and TailwindBundle's standalone CLI for
CSS. One stylesheet entry ([`test-host/assets/styles/toolkit-fixtures.css`](test-host/assets/styles/toolkit-fixtures.css))
imports `kit.css` and scans installed recipes, labs, forms, OAuth fixtures, and README previews; add any new utility
source there and in [`tests/e2e/prepare-tests.mjs`](tests/e2e/prepare-tests.mjs).

```bash
(
    cd test-host
    docker compose up --wait
    docker compose exec php bin/console tailwind:build
)
```

The first startup builds the image and installs Composer packages; add `--watch` to `tailwind:build` while editing.
Open `https://localhost` for the lab index and accept Caddy's local certificate. FrankenPHP restarts its workers when
files change. Recipe templates, assets, Stimulus controllers, and PHP load directly from `<recipe>/` via
`test-host/config/packages/uxor_recipes.php` and `test-host/composer.json` — no copy/sync step is needed, only rebuild
CSS with `tailwind:build` when utility classes change. Stop the stack with `docker compose down`.

The test host starts with Xdebug off. Enable it on demand with `XDEBUG_MODE=debug docker compose up --wait` (or
`develop`), and keep `develop` off when running browser tests because its 512-frame stack limit aborts deep Twig
renders ([`docs/TESTING.md`](docs/TESTING.md#browsers)).

- **Docker build context:** `test-host/compose.override.yaml` builds from `context: ..` with
  `dockerfile: test-host/Dockerfile` (`target: frankenphp_dev`). Build manually from the root via
  `docker buildx build -f test-host/Dockerfile --target frankenphp_dev .`. The test host is development- and test-only
  and unconditionally refuses `APP_ENV=prod` ([`docs/TEST-HOST-SECURITY.md`](docs/TEST-HOST-SECURITY.md)); real
  production verification of shipped recipes runs through `tools/tests/fresh-install.sh` and
  `tools/tests/docker-install.sh`.
- **Without Docker (PHP 8.4+ and Composer):** run
  `(cd test-host && composer install && php bin/console tailwind:build && php bin/console asset-map:compile)`, and serve
  with `php -S 127.0.0.1:8000 -t test-host/public tools/test-host-router.php`. Recompile when using compiled assets.
- **Playwright (Node.js 26):** run `npm ci` at the repository root. Browser tests run in the digest-pinned
  `mcr.microsoft.com/playwright` Docker image (`config/ci/playwright-image.json`) so screenshots match committed baselines;
  after bumping `@playwright/test`, run `node tests/e2e/playwright-image.mjs --refresh` and commit the updated pin
  ([`docs/NOTES.md`](docs/NOTES.md)).
- **Mago and PHPStan.** PHPStan level 8 (`./tools/dev phpstan`) remains required. [Kit PHP](docs/CI.md#kit-php-and-lint-kit) also compares the tools on the same files and checks that each still catches known mistakes. Install [Mago](https://mago.carthage.software/guide/getting-started/installation) (`mago.toml` and `website/mago.toml` pin `1.61.0`) for local lint and analysis via `./tools/dev mago` (kit recipes + `test-host/` + `tools/kit/`) and `./tools/dev mago website` (`website/`).
- **Symfony AI Mate:** run `./tools/dev mate tools:list` from the repository root (auto-routes to the running `test-host` Docker container via `exec -T`, or falls back to native PHP). For request profiler inspection, set `PROFILER_COLLECT=1` in `test-host/.env.dev.local` and restart Docker if using Compose ([`docs/TESTING.md`](docs/TESTING.md#browser-request-profiles)). Coding agents read `test-host/AGENTS.md`.
- **Optional commit-msg hook:** run `./tools/dev hooks install` (or `status` / `uninstall`) to install a self-contained `.git/hooks/commit-msg` hook that checks commit title format, GitHub mentions, and AI attribution rules locally without mutating `core.hooksPath`.
- **Devcontainer:** an optional digest-pinned PHP 8.4 + Composer + Git container lives at [`.devcontainer/devcontainer.json`](.devcontainer/devcontainer.json) (manual setup only; run Docker and Playwright directly on the host).
- **Trust boundary:** the test host compiles every `{"preview":true}` README example as Twig and exposes development
  labs, so run it only on trusted checkouts ([`docs/TEST-HOST-SECURITY.md`](docs/TEST-HOST-SECURITY.md)).

### Publishing guides

Each entry in [`website/resources/guides.json`](website/resources/guides.json) maps one canonical repository Markdown
file to its public URL slug, section, `audience` (`consumer` or `contributor`), and meta description. Register a guide
once to publish HTML (`/<slug>/`), portable Markdown (`/<slug>.md`), Schema.org JSON-LD, sitemap entries, and
`recipes.json` metadata. Edit recipe groupings in [`docs/RECIPES.md`](docs/RECIPES.md), then run
`python3 -I -S -B tools/llms_txt.py` to refresh generated indexes and `python3 -I -S -B tools/llms_txt.py --check` to verify.

### Generating kit context

A release snapshot lets Companion inspect one kit version offline. With PHP 8.4, Git, Composer and the release
tag available locally, run this from a trusted UXor checkout. Supply the expected release commit independently
of the local tag. For example, to generate a snapshot for the 0.4.2 sources, run

```sh
composer install --working-dir=website
php website/bin/export-context 0.4.2 8083e2bae47d842d55961d11cad8d94faacc550e /tmp/uxor-0.4.2.json
```

The command checks the tag against the full commit ID and stages its tracked regular files in a private directory.
The generator, templates, schemas and locked dependencies come from the checkout running the command. Use the same
generator revision for byte-for-byte comparisons. It writes a new file and prints its SHA-256 digest. It never
publishes a release or updates a Companion installation.

- [Snapshot format 1](config/tools/kit-context-v1.schema.json) is UTF-8 JSON containing the commit and a map of
  text files. The only payloads are `index.json` and the indexed Markdown and attribution files under `docs/`.
  Keep the raw JSON within Companion's 16 MiB limit. Verify its complete SHA-256 against an independently trusted
  pin before consuming the contents.
- Decode `files["index.json"]` as JSON and validate it against [index version 3](config/tools/kit-context-index-v3.schema.json).
  Look up a recipe by directory name in `components`. Its `documentation` key selects a record in `documents`,
  whose `path` points back into `files`. A document's `sha256` covers the rendered text and `source_sha256` covers
  the original file. Recipe file hashes use repository paths and `files` on each recipe lists install destinations.
- The index separates installable Twig components from templates that require application registration. It
  distinguishes controllers supplied by a recipe from behavior supplied by its dependencies. Optional `examples`
  and `interaction.controller_docs` extend the existing index. Consumers can ignore unknown fields within a version.
- `source.inputs_sha256` covers the manifests, recipe category list, copied sources and source documents. Hash the
  concatenation of their SHA-256 checksums, two spaces, repository-relative path and LF, sorted by path. This
  identifies kit inputs. The complete file digest also covers the generated metadata, rendered text and commit.

## Checks

Run `./tools/check` for all fast static checks and Python tool unit tests, and `./tools/check --changed` to see the
lanes for your full diff and local commands for heavier PHP, static-site, Docker, and Playwright checks. On later
pushes to an open PR into `dev`, the *Changes* summary lists any checks CI skipped because their inputs stayed
unchanged since a verified run. Local checks work offline without that history. See
[`docs/CI.md`](docs/CI.md) for all nine GitHub Actions workflows, change-based lane selection, targeted (1-3 shard) vs.
full (8 shard) browser execution, build caches, locked vs. moving lanes, and image-pin refreshes.

```bash
./tools/check                       # all 18 fast static checks + isolated Python tool tests (zero Node.js)
./tools/check --fast                # 18 fast static checks only (skip Python unittest suite)
./tools/check --changed             # classify diff via tools/ci-changes.sh + print lane commands & Playwright scope
./tools/check --changed --run       # print commands and run selected static checks + tool tests
```

- **Kit lint & debug:** run `./tools/dev lint-kit` (commit first so `git archive HEAD` sees your edits) to run `tools/check_kit_archive.py`, `ux-toolkit-kit-lint` against the exported archive, and `ux-toolkit-kit-debug .`.
- **PHP tests, snapshots & static analysis:** run `./tools/dev php` (Composer validate, Tailwind build, PHP `-l`, Twig lint across all recipes, PHPUnit with `CREATE_SNAPSHOTS=false`, test cache warmup, and PHPStan level 8) or `./tools/dev phpstan` / `./tools/dev mago`. Use `CREATE_SNAPSHOTS=true` for intentionally added snapshots and `UPDATE_SNAPSHOTS=true` to review intentional markup diffs under `test-host/tests/Twig/__snapshots__/` ([`docs/TESTING.md`](docs/TESTING.md)).
- **Playwright browser tests & debugging a single recipe:** `npx playwright test` runs six projects (`smoke`, `examples`, and `-firefox` / `-webkit` variants; Firefox and WebKit skip `@screenshot` comparisons and broad `a11y.spec.ts` scans). Always pass `--project=smoke --project=examples` (and `--workers=2`) locally unless testing Firefox/WebKit; run `npx playwright test --list <spec>` first to confirm matched tests. Against the Docker test host, prefix commands with `TEST_HOST_URL=https://localhost` (`./tools/dev e2e` does not set it automatically; `tools/test-host-php` runs PHP inside the container). For an already running native server, set `TEST_HOST_URL` and `PHP_BINARY=php`.
  - **Single recipe:** Playwright executes prepared copies at `tests/e2e/examples/recipes/<recipe>.<file>.spec.ts` (passing `<recipe>/tests/<file>.spec.ts` directly matches 0 tests). To print the exact targeted commands for any recipe, run `python3 -I -S -B tools/ci/select_browser_tests.py scope --repo-root . --files <recipe>/README.md --timings config/ci/shard-timings.json --format local`.
  - **Diagnostics & traces:** capture traces and Symfony profiler tokens with `npm run test:e2e:diagnostics -- <spec> -g '<title>'` (works for both `smoke` and `examples` specs; when testing against Docker, set `PROFILER_COLLECT=1` in `test-host/.env.dev.local`, restart Docker, and prefix with `TEST_HOST_URL=https://localhost` so `./tools/dev mate` reads the same container profiler store). Inspect visual diffs under `test-results/` and open traces with `npx playwright show-trace <path/to/trace.zip>`.
- **Page guard & CSP:** every Playwright test blocks external requests and fails on console errors, uncaught page
  errors, local HTTP >= 400 responses, failed local requests, or Content Security Policy violations
  (`tests/e2e/fixtures.ts`, `test-host/src/EventListener/SecurityHeadersListener.php`).
- **Ports & asset prep:** when running multiple test hosts or custom ports (`docker compose -p <name>`), export
  `COMPOSE_PROJECT_NAME`, `HTTP_PORT`, `HTTPS_PORT`, and `HTTP3_PORT` for every command and pass
  `TEST_HOST_URL=https://localhost:<port>`. Local port overrides live in `playwright.config.ts` (`TEST_HOST_PORT`,
  `PW_BROWSER_PORT`), `website/playwright.config.ts` (`WEBSITE_PORT`), and Compose (`HTTP_PORT`, `HTTPS_PORT`,
  `HTTP3_PORT`); inspect listening ports with `ss -ltn` (Linux) or `lsof -nP -iTCP -sTCP:LISTEN` (macOS). Before tests
  run, `tests/e2e/prepare-tests.mjs` prepares runnable copies under `tests/e2e/examples/recipes/` and rebuilds CSS when
  sources change. Delete `test-host/public/assets/` after a runtime export or native compile so dev runs serve current
  sources.
- **Suites & previews:** `smoke` checks labs, layouts, forms, hostile props, CSP, a11y, and
  [interaction counts](docs/TESTING.md#interaction-counts); `examples` compares README and layout screenshots and runs
  `<recipe>/tests/*.spec.ts`; [`website/tests/browser/website.spec.ts`](website/tests/browser/website.spec.ts) checks
  the generated static site. Individual previews render at `/preview/<recipe>/<example>?theme=light|dark`, and new
  testing techniques belong in [`docs/TESTING.md`](docs/TESTING.md).

## Conventions

Recipes ship zero runtime dependencies outside Symfony UX and Tailwind CSS v4, keep all interactive behavior in
Stimulus controllers under strict CSP, and sanitize every markup-shaping prop.

- **Behavior in Stimulus only.** Name every kit controller `assets/controllers/uxor_<name>_controller.js`
  (`data-controller="uxor-<name>"`). `connect()` must work when called again on the same element across Turbo and Live
  reconnects, and `disconnect()` must undo everything `connect()` set up. No global state and no `DOMContentLoaded` or
  `turbo:load` listeners. A Stimulus action on `turbo:before-cache@document` is allowed for snapshot resets; import
  `isPromotedFrameCache()`, `isKeptOnCache(element)`, and `isCachedCopy(controller, mark)` from
  `turbo/assets/lib/uxor-turbo.js` so promoted frame visits stay open on screen while cached copies connect clean.
- **Shared code.** Logic two recipes need lives once in a shared recipe: `dialog` (`dialog/assets/lib/uxor-dialog.js`),
  `floating`, `navigation`, `turbo` (`uxor-turbo.js`, `uxor-pending.js`, `uxor-change-cue`, `uxor-ephemeral`), and
  `attributes` (`SafeAttributesExtension.php`). Import shared JS relatively (`../lib/uxor-turbo.js`), declare the
  recipe in `dependencies.recipe` (`tools/recipe_imports.py` and `tools/recipe_contracts.py` enforce both), register any
  new shared module in `docs/RECIPES.md`, and keep `tools/js_duplication.py` within its
  `BUDGET` (lowering `BUDGET` when removing copies).
- **No inline code.** Recipes never emit `<style>`, `style="…"`, or `on…="…"` attributes; inline `<script>` appears
  only in `layouts/` `<head>` with `csp_script_nonce`. Put behavior in controllers, styles in `theme/`, and computed
  dimensions in non-`style` attributes (`Progress` uses `<svg width>`).
- **Props that shape markup are checked** ([`docs/GUIDE.md`](docs/GUIDE.md)). Allowlist tag props (`as`) right after
  `{% props %}` (`{%- set as = as|lower in ['div', 'a'] ? as|lower : 'div' -%}`), escape dynamic attribute names with
  `|e('html_attr_relaxed')` and drop `on…`, filter printed attributes with
  `{%- set attributes = attributes|uxor_safe_attributes -%}` (`button/templates/components/Button.html.twig`), pass
  links through `|uxor_safe_url` (`breadcrumb/templates/components/Breadcrumb/Item.html.twig`), and pass every POST
  `<form>` action through `|uxor_safe_url('same_origin', null)` (enforced by `tools/recipe_contracts.py` alongside
  direct dependency, prop/CVA/boolean, `data-turbo-temporary`, `logout_path()`, secret-like `CopyButton`, duplicate
  `form_errors(form)`, `layouts/*` flash, and shadowed nested-prop checks). Register new tag, link, image, or POST
  action props in `test-host/src/Command/HostilePropsCommand.php`.
- **Recipe format** (`ux-toolkit-kit-lint`): `manifest.json` with `type` and `name`; `README.md` opening with `# Title`
  and a one-line summary; `## <type> <description>` above every prop in `{% props %}` and `{##- <description> -#}`
  above every `{% block %}`; root `attributes.defaults({...|tailwind_classes})` and `html_cva` variants; accurate
  `@target`, `@value`, and `@action` controller comment tags.
- **Naming:** recipe folders in `lower-kebab-case`, components in `PascalCase` (`Sidebar:Item`), controller files in
  `snake_case` (`uxor_theme_toggle_controller.js` -> `data-controller="uxor-theme-toggle"`). Treat shipped name changes
  as compatibility changes and document migration.
- **Colors & motion:** use only theme role utilities (`bg-brand`, `text-heading`, `text-fg-on-brand` on solid fills —
  never Tailwind palette colors or `dark:` color overrides). Name animated properties explicitly (`transition-colors`,
  never `transition-all`), respect `motion-reduce:transition-none` / `motion-reduce:animate-none`, never block on
  `transitionend` under reduced motion, and use theme tokens (`--uxor-motion-duration-subtle` 60ms, `-fast` 100ms,
  `-normal` 150ms, `--uxor-loading-delay` 200ms, `--uxor-change-cue-hold` 400ms), shared `.uxor-transition-*` classes,
  and `uxor-dialog.js` (`tests/e2e/motion.spec.ts`).
- **Twig & Turbo forms:** access outer template blocks inside component content via `block(outerBlocks.name)`.
  Submitted Turbo forms must answer `303` on success and `422` on validation errors (Turbo Drive rejects `200`).
- **PHP in recipes:** place PHP classes under `<recipe>/src/UXor/<Recipe>/` (`namespace App\UXor\<Recipe>`), add the
  `psr-4` line in `test-host/composer.json` so the test host autoloads from source, register services in
  `test-host/config/services.yaml` when defining Twig extensions, components, or DI services, add `<recipe>/src` to
  `mago.toml` (`[source].paths`), document the PHP contract manually in `<recipe>/README.md`, and keep PHPStan level 8
  clean (`./tools/dev phpstan`, `config/tools/phpstan.neon`).
- **Never commit** `_site/`, `vendor/`, `test-host/vendor/`, `website/vendor/`, `test-host/var/`,
  `test-host/public/assets/`, `test-host/assets/vendor/`, `node_modules/`, `coverage/`, or Playwright output
  (`test-results/`, `playwright-report/`, `playwright-results/`).

### CI and test names

Names read by branch rulesets, workflow triggers, evidence checks, and trend scripts are compatibility interfaces:
search for exact references and update consumers together when renaming.

- **Workflows & jobs:** short sentence-case names (*Release checks*, *Lint kit*). Give skippable jobs a literal display
  name and keep conditions at job level so skips allocate no runner (the deliberate exception is `ci.yml`'s `result`
  job, which stays active on `pull_request` with step-level skips on `ubuntu-24.04-arm` so GitHub evaluates its dynamic
  check name instead of displaying the raw expression).
- **Matrix variants:** append distinguishing inputs in parentheses — `(<suite> (<browser> <shard>/<total>))` for
  browser shards (for example *Browser checks (Toolkit browser verification (chromium 2/8))*) and target/lane for
  other matrices (*Release suite (dark)*, *composer audit (website)*).
- **Steps & IDs:** step names begin with an action verb (*Verify the published release tag*); job and step IDs use
  `lower-kebab-case` and stay stable when display names change.
- **Test titles:** present-tense expected behavior plus the condition that changes it (for example
  `the deploy stops when a newer release appears or the tag moves`), grouped by shared context.
- **Required verdicts & lanes:** reserve *CI result* for the required full verdict and give partial/skipped runs
  distinct names. Update a CI lane name across `tools/ci-changes.sh`, `tools/tests/ci-changes.sh`,
  `tools/ci/plan_lanes.py`, `.github/workflows/ci.yml`, `tools/check`, and
  [`docs/CI.md`](docs/CI.md#naming-standard-and-changing-ci-lanes-safely) (plus `monthly.yml` / `tools/monthly/trends.py`
  for browser lanes) in one change.

## Adding a recipe

Start with the recipe scaffolder to generate a compliant starter directory and exact next-step checklist:

```bash
python3 -I -S -B tools/scaffold-recipe.py <recipe> [--type=component|block|layout] [--stimulus] [--php] --dry-run
```

Drop `--dry-run` to write the files, then complete these seven steps to wire the recipe into previews, tests, contrast
checks, and discovery indexes:

1. **Refine `<recipe>/manifest.json`:** keep the pinned `$schema` (matching `stat-card/manifest.json`), `type`
   (`component` or `block`), `name`, `copy-files` (`templates/`, plus `assets/` and `src/` when present), direct
   `dependencies.recipe` (including `attributes` when calling `uxor_safe_attributes` or `uxor_safe_url`), and
   `dependencies.composer` (`tailwind_classes` needs `tales-from-a-dev/twig-tailwind-extra:^1.3.0`,
   `twig/html-extra:^3.24.0`, and `symfony/ux-twig-component:^3.9`; `html_cva` needs `twig/html-extra` and
   `twig/extra-bundle`. Icons need `symfony/ux-icons:^3.9`). The kit manifest supplies
   `symfony/framework-bundle:^8.2` for every recipe. Declare each additional Symfony component with
   `^8.2` and each Symfony UX package with `^3.9`. Use a single range because shells read `|` as a pipe.
2. **Add source files & optional PHP wiring:** `<recipe>/templates/components/<Name>.html.twig` (parts in
   `<Name>/<Part>.html.twig`), optional `<recipe>/assets/controllers/uxor_<snake>_controller.js`, and optional
   `<recipe>/src/UXor/<Recipe>/` (register PSR-4 autoloading in `test-host/composer.json`, service wiring in
   `test-host/config/services.yaml`, and `<recipe>/src` in `mago.toml`).
3. **Write `<recipe>/README.md`:** `# Title`, one-line summary, opening example, `## Installation` holding only
   `::: installation`, `## Usage` with ```` ```twig {"preview":true} ```` examples (plain ```` ```twig ```` shows code
   only), and `## API Reference` holding `::: api-reference`.
4. **Build and preview:** run
   `(cd test-host && php bin/console tailwind:build && php bin/console asset-map:compile)`. Import any new `lucide:`
   icon into `test-host/assets/icons/` (`php bin/console ux:icons:import lucide:<name>`), and add preview forms for form
   blocks in `test-host/src/Kit/PreviewForms.php`. Review `/preview/<recipe>/<example>?theme=dark` and the local
   [static site](#docs).
5. **Record screenshot baselines:** run `npx playwright test --project=examples --update-snapshots=missing`, inspect
   `<recipe>/tests/screenshots/*-{light,dark}.png`, and commit them with the recipe.
6. **Add browser & inventory coverage:** give any recipe with a controller a spec (`<recipe>/tests/*.spec.ts` or a `/lab`
   scenario in `test-host/src/Controller/LabController.php`, `test-host/templates/lab/`, `tests/e2e/lab.<scenario>.spec.ts`,
   and `config/tests/lab-pages.json` / `NON_PAGE_ROUTES` in `LabPageInventoryTest.php`), add both its `matrix` row
   and `recipe:<slug>` citation in `config/tests/inventory.json` and regenerate
   [`docs/TEST-INVENTORY.md`](docs/TEST-INVENTORY.md) (`python3 -I -S -B tools/test_inventory.py --write`),
   and add any new color pair to `config/tests/contrast-pairs.json` (4.5:1 text; 3:1 icons, bars, and focus rings).
7. **Register and verify:** add the recipe to [`docs/RECIPES.md`](docs/RECIPES.md) (mark `✦` if it ships a controller),
   run `python3 -I -S -B tools/llms_txt.py`, add a `CHANGELOG.md` entry under `## [Unreleased]`, commit, and run
   `./tools/check`, `./tools/dev lint-kit`, `./tools/dev php`, `./tools/dev mago`, and Playwright.

**A test-host route** updates four places together: its `uxor_security` category (and `uxor_csrf` for non-`/lab` POST
routes, checked by `RouteSecurityTest`; see [`docs/TEST-HOST-SECURITY.md`](docs/TEST-HOST-SECURITY.md)),
`config/tests/lab-pages.json` or `NON_PAGE_ROUTES`, path lists in `SecurityHeadersTest.php` and `tests/e2e/inventory.ts`,
and rows/baselines in `config/tests/inventory.json` (regenerating `docs/TEST-INVENTORY.md` with `python3 -I -S -B tools/test_inventory.py --write`).

## Docs

Documentation lives once in canonical repository Markdown and builds identically for GitHub and GitHub Pages via
[`tools/build-static.sh`](tools/build-static.sh).

```sh
# Website only (no test host required; _site/ is gitignored)
tools/build-static.sh _site/uxor --website-only --base-path=/uxor

# Combined website + exported recipe previews
tools/build-static.sh _site/uxor --base-path=/uxor
python3 -m http.server 8001 --bind 127.0.0.1 --directory _site
```

Open `http://127.0.0.1:8001/uxor/` to inspect pages with embedded previews (delete `test-host/public/assets/` afterwards
before resuming dev server work). All documentation checks below run inside `./tools/check` and CI's *Contrast* step:

- **Generated indexes (`tools/llms_txt.py`):** builds `website/resources/recipe-categories.json`, `FOR-AGENTS.md`'s
  recipe tables, companion sections in `INSTALL.md` and `SECURITY.md`, recipe README catalog notes, and `llms.txt` from
  `docs/RECIPES.md`, `config/project/companions.json`, and `website/resources/guides.json`. `llms.txt` always targets the latest
  `## [X.Y.Z]` release in `CHANGELOG.md` (locked to the git tag copy once tagged; fetch tags with `git fetch --tags` in
  shallow clones).
- **What docs teach (`tools/docs_lint.py`):** rejects Tailwind palette colors, `dark:` color overrides, inline `on…=`
  handlers, and `style=` attributes across Markdown (outside inline code) and recipe templates. Mark intentional
  anti-pattern examples with `do-not`:

````markdown
```twig do-not
<button onclick="openMenu()">Menu</button>
```
````

- **Icons (`tools/icon_lint.py`):** every `<twig:ux:icon>` and `ux_icon()` in templates and Markdown must use full
  `lucide:<name>` identifiers (or a static lookup map of full names).
- **Preview & discovery coverage (`tools/fence_coverage.py`):** validates every `{"preview":true}` fence and, with
  `--site`, verifies every recipe page, light/dark preview, `sitemap.xml`, `robots.txt`, `llms.txt`, `llms-full.txt`,
  and `recipes.json`.
- **README manifest parity (`tools/readme_versions.py`) & pairing (`tools/readme_pairing.py`):** every recipe README
  must contain `::: installation` and no manual Version table. Code changes to a recipe require updating its `README.md`
  or adding a commit trailer in the final paragraph:

```text
fix(alert): correct the variant class order

Docs-waiver: alert class order only, nothing the README shows changes
```

- **Renaming the kit:** `manifest.json` (`name`, `homepage`) is the single identity source; after updating it and
  renaming the GitHub repo, run `python3 -I -S -B tools/llms_txt.py` and `python3 -I -S -B tools/name_check.py` (historical
  `CHANGELOG.md` sections stay untouched).

## Screenshots

`<recipe>/tests/screenshots/*.png` are the Chromium baselines Playwright compares against; never update them as a side
effect. Put intentional visual changes in a dedicated commit:

1. Update only the affected recipe (`TEST_HOST_URL=https://localhost npx playwright test tests/e2e/examples/examples.spec.ts tests/e2e/examples/recipes/<recipe>.<file>.spec.ts --project=examples --grep '<recipe>/' --workers=2 --update-snapshots`), or all examples (`TEST_HOST_URL=https://localhost npx playwright test --project=examples --workers=2 --update-snapshots`).
2. Check `git status`, keep only intended baseline changes, and review every diff image (Playwright writes visual diffs under `test-results/`).

## Commits and pull requests

Use plain language, `type(scope): verb and outcome` titles (imperative verb, <= 72 chars, no trailing period), merge
commits (no squash or rebase), and target every ordinary contribution at `dev`.

- **Commit format:** `type` is `feat`, `fix`, `docs`, `test`, `ci`, `chore`, or `refactor`; `scope` is a recipe or area
  in `lower-kebab-case` (for example `feat(stat-card): show the trend as text`). Pull request titles follow the same
  format; keep each PR to one topic and use [the PR template](.github/pull_request_template.md) to explain affected
  guarantees, test inventory updates (`config/tests/inventory.json` -> `docs/TEST-INVENTORY.md`), and exact check results (passed, failed, or not run).
- **Branches:**
  - `main`: latest published release (only same-repository `dev` or `release/X.Y.Z` may target it; *Release checks*
    rejects ordinary PRs to `main`).
  - `dev`: next release and default PR target; create contribution branches as `type/short-topic` (`feat/*`, `fix/*`,
    `docs/*`, `test/*`, `ci/*`, `chore/*`, `refactor/*`), keeping agent, provider, and harness names out of branch
    prefixes and topics.
  - `work/<initiative>` (slices `work/<initiative>--<slice>`): optional long-running multi-release integration branches
    covered by the `work` ruleset (excluding `work/*--*`); track progress in a draft PR to `dev`.
  - `release/X.Y.Z`: optional short-lived hotfix cut from `main` or release freeze cut from `dev`, deleted after merge.
- **Trying unreleased work:** consumer docs always pin a release tag; contributors can test unreleased commits with
  `--kit=https://github.com/minspec/uxor:dev` or a 40-char commit SHA (branch names containing `/` are not supported by
  `ux:install`).
- **Authorship, attribution, and mentions:** commit under your own authorized Git identity, preserve human authorship
  and legal notices, and never publish which AI model, assistant, provider, or version performed, reviewed, or routed
  project work (in commits, branches, PRs, issues, comments, files, or artifacts; technical docs may name tools and
  supported integrations). Never write an at-sign followed by an account or team name in public GitHub text unless
  [`.github/mention-allowlist`](.github/mention-allowlist) permits it — describe scoped packages, test tags, and bot
  commands in plain words. Check outgoing text before pushing:

```bash
python3 -I -S -B tools/check_github_mentions.py --redact --allow-file .github/mention-allowlist --ai-credits-file .github/ai-credits <message-file>
```

- **Stacked PRs:** base a follow-up branch on its parent branch and retarget once the parent merges; add fixup commits on
  top after review rather than rewriting history.

### Test first

Writing a failing test before the fix is recommended so review sees the guarantee fail red (expected vs. received
values) and pass green, ideally in separate commits. For refactors where existing tests stay green, prove test
sensitivity with [`tools/plant-fault.py`](tools/plant-fault.py) (`config/tests/planted-faults.json`; see
[`docs/TESTING.md`](docs/TESTING.md#fault-catalog)) for Playwright or a manual scratch clone for PHPUnit/website tests.
Keep reusable faults in `config/tests/planted-faults.json`, `tools/tests/test_planted_faults.py`, and *Fault catalog*.

**Changelog.** Record user-visible changes under `## [Unreleased]` in [`CHANGELOG.md`](CHANGELOG.md) (or in the
numbered section when targeting a release branch) using `Added`, `Changed`, `Fixed`, or `Removed` from the user's
perspective.

## Releases

UXor declares versions solely through `## [X.Y.Z]` headings in `CHANGELOG.md` and publishes annotated git tags `X.Y.Z`
(without a `v` prefix; see [`docs/NOTES.md`](docs/NOTES.md)) from `main` after full fresh verification.

The maintainer chooses each release number (UXor is in `0.x` [Semantic Versioning](https://semver.org/); skipped numbers
need no headings or tags; prereleases are not yet supported by publication tooling).

- **Ordinary releases (`dev` -> `main`):** keep a draft release PR open from `dev` to `main` during the cycle so merges
  into `dev` get fresh cross-browser and Tier 3 feedback. When ready to ship, land a release-cut PR
  into `dev` moving `## [Unreleased]` entries to `## [X.Y.Z]` (no date in the heading), leaving an empty
  `## [Unreleased]`, updating compare links, and running `python3 -I -S -B tools/llms_txt.py`.
- **Urgent hotfixes (`release/X.Y.Z` -> `main`):** branch from `main`, prepare the changelog heading and `llms.txt`,
  merge into `main`, and delete the branch.
- **Required checks:** `main`'s ruleset requires `CI result`, `Release checks` (which runs
  `tools/release-plan.sh --dry-run` with `--expect-new` on `dev` or `--expect X.Y.Z` on `release/X.Y.Z`,
  `check_companions.py --live`, Tier 3 suites, and Firefox/WebKit fresh), `Mentions`, `CodeQL`,
  up-to-date branch, and maintainer approval.
- **Automated publication:** after CI passes on `main`, [`.github/workflows/release.yml`](.github/workflows/release.yml)
  verifies a fresh Docker install (`tools/tests/docker-install.sh`), tags `X.Y.Z` and publishes the *Latest* GitHub
  Release via `tools/release-plan.sh` (if GitHub refuses a workflow-modifying tag push, push
  `git tag -a X.Y.Z <merge-commit> -m "UXor X.Y.Z" && git push origin X.Y.Z` manually and re-run `release.yml`),
  triggers [`.github/workflows/pages.yml`](.github/workflows/pages.yml) to build and verify GitHub Pages from that exact
  tag, and syncs `main` back into `dev` via `uxor-release-sync` (fast-forwarding `dev`, opening `sync/X.Y.Z`, or
  falling back to `git checkout -b sync/X.Y.Z origin/dev && git merge --no-ff origin/main`). Preview the tag plan
  anytime with `git fetch origin main --tags && tools/release-plan.sh --dry-run --ref origin/main`, and see
  [`docs/CI.md`](docs/CI.md#release-publication-and-github-pages) for full publication internals and
  recovery steps.
