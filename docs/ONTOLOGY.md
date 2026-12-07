<!-- Generated from tools/ontology.json by `node tools/ontology.mjs --write`. Do not edit by hand. -->
# Project ontology

Canonical vocabulary, standing boundaries, entity relationships, and retired terms for this repository.

- **Sole source:** [`tools/ontology.json`](../tools/ontology.json)
- **Authority:** Repository maintainers (.github/CODEOWNERS)
- **Amendment:** Edit tools/ontology.json, regenerate docs/ONTOLOGY.md with `node tools/ontology.mjs --write` and root indexes with `node tools/llms-txt.mjs`, and verify with `node tools/ontology.mjs --check`.
- **Companion trust handoff:** See [Optional companion packages](../INSTALL.md#optional-companion-packages) and [SECURITY.md](../SECURITY.md#companion-packages) for companion provenance and private security disclosure.
- **Specimen rule:** Banned wording in *Retired and banned terms* appears only so contributors and automated checks recognize and reject it. Never reuse a banned term outside its listed exceptions.

## Standing boundaries

- **Shipped kit vs. repository tooling:** Only recipe directories and kit metadata exported by `git archive HEAD` ship to applications via `ux:install`; `test-host/`, `website/`, `tools/`, `tests/`, and `docs/` are contributor and publishing infrastructure excluded via `.gitattributes` `export-ignore`.
- **Internal test host vs. public demo app:** `test-host/` is this repository's internal Symfony fixture host (`/lab`, `/forms`, `/preview`, `/oauth-fixture`) for PHPUnit, Playwright, and preview export; the public demo application lives in a separate repository (`xormania/uxor-demo-app`).
- **Static documentation website vs. runtime export vs. live test host:** `website/` generates static HTML, portable Markdown, `llms.txt`, `llms-full.txt`, and `recipes.json`; `runtime-export` captures static recipe preview snapshots from `test-host/`; GitHub Pages publishes only static files and never runs PHP.
- **UXor kit vs. optional companion packages:** The UXor Toolkit kit ships zero Composer or Node.js dependencies; `xormania/uxor` (UXor Companion) and `xormania/php-xor` are independent `require-dev` Composer packages in separate repositories with their own release cycles and security boundaries.
- **Repository governance vs. consuming applications:** UXor's contributor policies, CI lanes, ontology checks, and test-host fixtures govern this repository only and never transfer to a consuming Symfony application.

## Canonical terms and relationships

| Term | ID | Kind | In kit archive | Location |
| --- | --- | --- | --- | --- |
| [UXor kit](#kit) | `kit` | deliverable | yes | [`manifest.json`](../manifest.json) |
| [recipe](#recipe) | `recipe` | deliverable | yes | [`docs/RECIPES.md`](RECIPES.md) |
| [Twig component](#component) | `component` | concept | yes | [`button/manifest.json`](../button/manifest.json) |
| [page block](#block) | `block` | concept | yes | [`dashboard-home/manifest.json`](../dashboard-home/manifest.json) |
| [shared recipe](#shared-code) | `shared-code` | concept | yes | [`attributes/manifest.json`](../attributes/manifest.json) |
| [UXor form theme](#form-theme) | `form-theme` | deliverable | yes | [`form-theme/manifest.json`](../form-theme/manifest.json) |
| [UXor layouts](#layouts) | `layouts` | deliverable | yes | [`layouts/manifest.json`](../layouts/manifest.json) |
| [test host](#test-host) | `test-host` | internal | no | [`test-host`](../test-host) |
| [lab fixtures](#lab-fixtures) | `lab-fixtures` | internal | no | [`test-host/src/Controller/LabController.php`](../test-host/src/Controller/LabController.php) |
| [form fixtures](#form-fixtures) | `form-fixtures` | internal | no | [`test-host/src/Controller/FormsController.php`](../test-host/src/Controller/FormsController.php) |
| [OAuth fixtures](#oauth-fixtures) | `oauth-fixtures` | internal | no | [`test-host/src/Controller/OAuthFixtureController.php`](../test-host/src/Controller/OAuthFixtureController.php) |
| [preview surface](#preview-surface) | `preview-surface` | internal | no | [`test-host/src/Controller/PreviewController.php`](../test-host/src/Controller/PreviewController.php) |
| [documentation website](#website) | `website` | deliverable | no | [`website`](../website) |
| [runtime export](#runtime-export) | `runtime-export` | deliverable | no | [`tools/build-static.sh`](../tools/build-static.sh) |
| [UXor Demo App](#demo-app) | `demo-app` | external | no | [https://xormania.github.io/uxor-demo-app/](https://xormania.github.io/uxor-demo-app/) |
| [UXor Companion](#uxor-companion) | `uxor-companion` | external | no | [https://xormania.github.io/uxor-companion/](https://xormania.github.io/uxor-companion/) |
| [php-xor](#php-xor) | `php-xor` | external | no | [https://xormania.github.io/php-xor/](https://xormania.github.io/php-xor/) |
| [consuming application](#consuming-application) | `consuming-application` | external | no | [`INSTALL.md`](../INSTALL.md) |

### kit

**UXor kit** — The Tailwind CSS v4 Symfony UX Toolkit kit shipped by this repository via `git archive` and installed into Symfony applications with `ux:install`.

- **Location:** [`manifest.json`](../manifest.json) (deliverable; ships in kit archive)
- **Aliases:** `kit`
- **Relations:** ships [recipe](#recipe); verified by [test host](#test-host); documented by [documentation website](#website); extended by [UXor Companion](#uxor-companion); extended by [php-xor](#php-xor); installed into [consuming application](#consuming-application)
- **Not:** not the internal Symfony fixture app — use [test host](#test-host); not the optional Composer companion package (`xormania/uxor`) — use [UXor Companion](#uxor-companion); not the separate public showcase site — use [UXor Demo App](#demo-app).

### recipe

**recipe** — An installable top-level kit directory containing a `manifest.json` whose templates, Stimulus controllers, styles, or PHP classes are copied directly into a consuming application by `ux:install`.

- **Location:** [`docs/RECIPES.md`](RECIPES.md) (deliverable; ships in kit archive)
- **Aliases:** none
- **Relations:** part of [UXor kit](#kit); installed into [consuming application](#consuming-application)
- **Not:** not a runtime Composer library — use [UXor Companion](#uxor-companion).

### component

**Twig component** — A reusable UI recipe invoked with `<twig:...>` syntax (with optional Stimulus behavior under `uxor-*` controllers).

- **Location:** [`button/manifest.json`](../button/manifest.json) (concept; ships in kit archive)
- **Aliases:** `component`
- **Relations:** kind of [recipe](#recipe)
- **Not:** not a multi-component page composition — use [page block](#block); not an application page shell — use [UXor layouts](#layouts).

### block

**page block** — A higher-level recipe composing multiple Twig components into a complete page section or screen (such as login, signup, settings profile, or dashboard home).

- **Location:** [`dashboard-home/manifest.json`](../dashboard-home/manifest.json) (concept; ships in kit archive)
- **Aliases:** `block`
- **Relations:** kind of [recipe](#recipe); composes [Twig component](#component)
- **Not:** not a base HTML document shell — use [UXor layouts](#layouts).

### shared-code

**shared recipe** — A dependency-only recipe (`attributes`, `floating`, `navigation`, `turbo`) supplying shared Twig/PHP or JavaScript helpers installed automatically by dependent recipes.

- **Location:** [`attributes/manifest.json`](../attributes/manifest.json) (concept; ships in kit archive)
- **Aliases:** `shared code`
- **Relations:** kind of [recipe](#recipe); supports [Twig component](#component)
- **Not:** not a standalone UI component — use [Twig component](#component).

### form-theme

**UXor form theme** — The shipped Symfony Form theme recipe (`form/uxor_layout.html.twig` and widget templates) styling Symfony forms with UXor tokens.

- **Location:** [`form-theme/manifest.json`](../form-theme/manifest.json) (deliverable; ships in kit archive)
- **Aliases:** `form theme`
- **Relations:** kind of [recipe](#recipe); verified by [form fixtures](#form-fixtures)
- **Not:** not internal `/forms` test-host form types — use [form fixtures](#form-fixtures).

### layouts

**UXor layouts** — The shipped base Twig layout recipe providing app, auth, blank, and error shells with strict CSP nonces, pre-paint theming, and Turbo/form-reset wiring.

- **Location:** [`layouts/manifest.json`](../layouts/manifest.json) (deliverable; ships in kit archive)
- **Aliases:** none
- **Relations:** kind of [recipe](#recipe); verified by [lab fixtures](#lab-fixtures)
- **Not:** not internal test-host wrapper templates — use [test host](#test-host).

### test-host

**test host** — The internal Symfony application under `test-host/` that mounts the repository's recipes to run PHPUnit, PHPStan, Playwright, and static preview export.

- **Location:** [`test-host`](../test-host) (internal; excluded from kit archive)
- **Aliases:** `Symfony test host`
- **Relations:** verifies [UXor kit](#kit); serves [lab fixtures](#lab-fixtures); serves [form fixtures](#form-fixtures); serves [OAuth fixtures](#oauth-fixtures); serves [preview surface](#preview-surface); exports [runtime export](#runtime-export); separate from [UXor Demo App](#demo-app)
- **Not:** not the separate public demo application (`xormania/uxor-demo-app`) — use [UXor Demo App](#demo-app); not the static documentation builder (`website/`) — use [documentation website](#website); not a shipped kit deliverable — use [UXor kit](#kit).

### lab-fixtures

**lab fixtures** — Internal `/lab` and `/lab/layouts` test-host routes exercising Turbo Drive, Frames, Streams, Live Components, and layout transitions under Playwright and PHPUnit.

- **Location:** [`test-host/src/Controller/LabController.php`](../test-host/src/Controller/LabController.php) (internal; excluded from kit archive)
- **Aliases:** none
- **Relations:** served by [test host](#test-host); verifies [UXor kit](#kit)
- **Not:** not shipped application layouts or blocks — use [UXor layouts](#layouts).

### form-fixtures

**form fixtures** — Internal `/forms` test-host routes and Symfony form types (`FixtureFormType`, `AutocompleteFixtureType`, `EditorFixtureType`, `MarkdownFixtureType`, `UploadFixtureType`) verifying `form-theme` rendering and submissions.

- **Location:** [`test-host/src/Controller/FormsController.php`](../test-host/src/Controller/FormsController.php) (internal; excluded from kit archive)
- **Aliases:** none
- **Relations:** served by [test host](#test-host); verifies [UXor form theme](#form-theme)
- **Not:** not the shipped Symfony form theme recipe — use [UXor form theme](#form-theme).

### oauth-fixtures

**OAuth fixtures** — Internal `/oauth-fixture/*` routes, `oauth_fixture` firewall, and in-process session-backed mock providers verifying the `oauth`, `social-login`, and `connected-accounts` recipes.

- **Location:** [`test-host/src/Controller/OAuthFixtureController.php`](../test-host/src/Controller/OAuthFixtureController.php) (internal; excluded from kit archive)
- **Aliases:** none
- **Relations:** served by [test host](#test-host); verifies [UXor kit](#kit)
- **Not:** not production OAuth provider implementations — use [recipe](#recipe).

### preview-surface

**preview surface** — The `/preview/<recipe>/<example>` test-host route that renders `{"preview":true}` README Twig examples dynamically for Playwright screenshots and static export.

- **Location:** [`test-host/src/Controller/PreviewController.php`](../test-host/src/Controller/PreviewController.php) (internal; excluded from kit archive)
- **Aliases:** none
- **Relations:** served by [test host](#test-host); exports [runtime export](#runtime-export)
- **Not:** not the static documentation site — use [documentation website](#website).

### website

**documentation website** — The standalone static site generator under `website/` that builds UXor's GitHub Pages documentation, recipe catalog, portable Markdown, `llms.txt`, `llms-full.txt`, and `recipes.json`.

- **Location:** [`website`](../website) (deliverable; excluded from kit archive)
- **Aliases:** `website`
- **Relations:** documents [UXor kit](#kit); embeds [runtime export](#runtime-export); links to [UXor Demo App](#demo-app); links to [UXor Companion](#uxor-companion); links to [php-xor](#php-xor)
- **Not:** not the legacy term "gallery" for the published site — use [documentation website](#website); not the dynamic Symfony fixture host — use [test host](#test-host).

### runtime-export

**runtime export** — The static HTML recipe preview pages and compiled CSS/AssetMapper assets exported from `test-host/` and published alongside `website/` on GitHub Pages.

- **Location:** [`tools/build-static.sh`](../tools/build-static.sh) (deliverable; excluded from kit archive)
- **Aliases:** none
- **Relations:** exported by [test host](#test-host); embedded by [documentation website](#website)
- **Not:** not a live PHP server on GitHub Pages — use [test host](#test-host).

### demo-app

**UXor Demo App** — The separate standalone Symfony demonstration application (`xormania/uxor-demo-app`) showcasing UXor recipes together in an end-user site.

- **Location:** [https://xormania.github.io/uxor-demo-app/](https://xormania.github.io/uxor-demo-app/) (external; excluded from kit archive)
- **Aliases:** `public demo app`
- **Relations:** showcases [UXor kit](#kit); separate from [test host](#test-host)
- **Not:** not this repository's internal `test-host/` application — use [test host](#test-host).

### uxor-companion

**UXor Companion** — The optional independent `require-dev` Composer package (`xormania/uxor`, repository `xormania/uxor-companion`) providing Symfony AI Mate skills, bundled reference resources, and catalog tooling for UXor.

- **Location:** [https://xormania.github.io/uxor-companion/](https://xormania.github.io/uxor-companion/) (external; excluded from kit archive)
- **Aliases:** `xormania/uxor companion`
- **Relations:** extends [UXor kit](#kit); separate from [UXor kit](#kit)
- **Not:** not the UXor Toolkit kit itself — use [UXor kit](#kit); not a monorepo `packages/uxor/` directory inside this repository — use [UXor Companion](#uxor-companion).

### php-xor

**php-xor** — The optional independent `require-dev` Composer plugin (`xormania/php-xor`) providing general Symfony static-analysis (Mago/Serena) and headless browser diagnostic tooling.

- **Location:** [https://xormania.github.io/php-xor/](https://xormania.github.io/php-xor/) (external; excluded from kit archive)
- **Aliases:** `xormania/php-xor`
- **Relations:** extends [UXor kit](#kit); separate from [UXor kit](#kit); separate from [UXor Companion](#uxor-companion)
- **Not:** not UXor-specific UI documentation or catalog tooling — use [UXor Companion](#uxor-companion).

### consuming-application

**consuming application** — An independent Symfony application that installs UXor recipes and owns its own code, design choices, tests, and contributor workflow.

- **Location:** [`INSTALL.md`](../INSTALL.md) (external; excluded from kit archive)
- **Aliases:** `application`
- **Relations:** installs [recipe](#recipe); separate from [test host](#test-host)
- **Not:** not UXor's internal `test-host/` fixture app — use [test host](#test-host).

## Retired and banned terms

Checked deterministically across tracked repository files by `node tools/ontology.mjs --check`.

| Banned term | Use instead | Why banned | Explicit exceptions |
| --- | --- | --- | --- |
| demo/ (repository directory) | [test host](#test-host) | Collides with the separate public demo application (`xormania/uxor-demo-app`) and misnames the internal Symfony test host. | `tools/tests/fixtures/build-static/older-output/**` |
| legacy Demo* internal fixture classes, routes, and env vars | [test host](#test-host) | Reintroduces retired `Demo*` class names, `/oauth-demo/*` routes, or `DEMO_*` environment variables removed in favor of `test-host` and `*Fixture*` names. | none (beyond global exemptions) |
| sync-demo, demo-php, plant-router.php, sync-kit, DEMO-SECURITY.md | [test host](#test-host) | Names retired internal scripts, fixtures, or docs replaced by `sync-test-host`, `test-host-php`, `test-host-router.php`, `fixtures/sync-test-host`, and `TEST-HOST-SECURITY.md`. | none (beyond global exemptions) |
| gallery (for UXor's documentation website) | [documentation website](#website) | Obscures that `website/` publishes UXor's full documentation, guides, and machine-readable indexes (`llms.txt`, `recipes.json`), not only a visual gallery. | `tools/tests/fixtures/build-static/older-output/**` |
| flowbite (outside legal attribution and changelog history) | [UXor kit](#kit) | UXor no longer uses the Flowbite CSS/JS/icon namespace; all shipped identifiers live under `uxor` and `lucide:` (legal attribution stays in `NOTICE`). | none (beyond global exemptions) |
| packages/uxor | [UXor Companion](#uxor-companion) | The Composer companion package moved out of this repository into `xormania/uxor-companion`. | none (beyond global exemptions) |
| Jev (retired advisory CI diagnosis subsystem) | standard fresh CI lanes (see tools/ci/plan-lanes.mjs) | Advisory Jev diagnosis plumbing was removed; referencing it suggests a subsystem that no longer exists. | `tools/security-policy.mjs`, `tools/tests/security-policy.test.mjs` |

Global checker exemptions (documents that record history, attribution, or banned specimens): `CHANGELOG.md`, `NOTICE`, `docs/ONTOLOGY.md`, `tools/ontology.json`, `tools/ontology.mjs`, `tools/lib/ontology.mjs`, `tools/tests/ontology.test.mjs`.
