<!-- Generated from config/project/ontology.json by `python3 -I -S -B tools/ontology.py --write`. Do not edit by hand. -->
# Project ontology

Canonical vocabulary, standing boundaries, entity relationships, and retired terms for this repository.

- **Sole source:** [`config/project/ontology.json`](../config/project/ontology.json)
- **Authority:** Repository maintainers (.github/CODEOWNERS)
- **Stability:** Low-entropy carrier: define only durable architectural boundaries, deliverables, trust splits, and retired collisions — never enumerations of individual recipes, layouts, routes, PHP classes, or transient scripts. Routine feature, bugfix, and refactor PRs must never modify this file, coin canonical terms mid-task, or widen allowPaths/exemptPaths. If work hits a genuine naming gap or boundary change, flag it to the maintainer and proceed without editing the ontology.
- **Amendment:** Dedicated maintainer-ratified change only (.github/CODEOWNERS); never piggyback onto unrelated work. After maintainer approval, edit config/project/ontology.json, regenerate docs/ONTOLOGY.md (`python3 -I -S -B tools/ontology.py --write`) and root indexes (`python3 -I -S -B tools/llms_txt.py`), and verify with `python3 -I -S -B tools/ontology.py --check`.
- **Companion trust handoff:** See [Optional companion packages](../INSTALL.md#optional-companion-packages) and [SECURITY.md](../SECURITY.md#companion-packages) for companion provenance and private security disclosure.
- **Specimen rule:** Banned wording in *Retired and banned terms* appears only so contributors and automated checks recognize and reject it. Never reuse a banned term outside its listed exceptions.

## Standing boundaries

- **Shipped kit vs. repository tooling:** Only recipe directories and kit metadata exported by `git archive HEAD` ship to applications via `ux:install`; `config/`, `test-host/`, `website/`, `tools/`, `tests/`, and `docs/` are contributor and publishing infrastructure excluded via `.gitattributes` `export-ignore`.
- **Internal test host vs. public demo app:** `test-host/` is this repository's internal Symfony fixture host for PHPUnit, Playwright, and preview export; the public showcase application lives in a separate repository (`minspec/uxor-demo-app`).
- **Static documentation website vs. runtime export vs. live test host:** `website/` generates static documentation, portable Markdown, and machine-readable indexes; `runtime-export` captures static recipe preview snapshots from `test-host/`; GitHub Pages publishes only static files and never runs PHP.
- **UXor kit vs. optional companion packages:** The UXor Toolkit kit ships zero Composer or Node.js dependencies; `minspec/uxor-companion` (UXor Companion) and `minspec/symple` (Symple) are independent `require-dev` Composer packages in separate repositories with their own release cycles and security boundaries.
- **Repository governance vs. consuming applications:** UXor's contributor policies, CI lanes, ontology checks, and test-host fixtures govern this repository only and never transfer to a consuming Symfony application.
- **Reusable ports vs. thin adapters:** Reusable pure stdlib/domain ports (`tools/lib/`, `tools/kit/`) own shared parsing, validation, and kit-reading logic; CLI entry points (`tools/`), CI workflows (`.github/workflows/`), the internal fixture host (`test-host/`), and the static site generator (`website/`) stay thin adapters over those ports.

## Canonical terms and relationships

| Term | ID | Kind | In kit archive | Location |
| --- | --- | --- | --- | --- |
| [UXor kit](#kit) | `kit` | deliverable | yes | [`manifest.json`](../manifest.json) |
| [recipe](#recipe) | `recipe` | deliverable | yes | [`docs/RECIPES.md`](RECIPES.md) |
| [Twig component](#component) | `component` | concept | yes | [`docs/RECIPES.md`](RECIPES.md) |
| [page block](#block) | `block` | concept | yes | [`docs/RECIPES.md`](RECIPES.md) |
| [shared recipe](#shared-code) | `shared-code` | concept | yes | [`docs/RECIPES.md`](RECIPES.md) |
| [test host](#test-host) | `test-host` | internal | no | [`test-host`](../test-host) |
| [documentation website](#website) | `website` | deliverable | no | [`website`](../website) |
| [runtime export](#runtime-export) | `runtime-export` | deliverable | no | [`tools/build-static.sh`](../tools/build-static.sh) |
| [UXor Demo App](#demo-app) | `demo-app` | external | no | [https://minspec.github.io/uxor-demo-app/](https://minspec.github.io/uxor-demo-app/) |
| [UXor Companion](#uxor-companion) | `uxor-companion` | external | no | [https://minspec.github.io/uxor-companion/](https://minspec.github.io/uxor-companion/) |
| [Symple](#symple) | `symple` | external | no | [https://minspec.github.io/symple/](https://minspec.github.io/symple/) |
| [consuming application](#consuming-application) | `consuming-application` | external | no | [`INSTALL.md`](../INSTALL.md) |

### kit

**UXor kit** — The Tailwind CSS v4 Symfony UX Toolkit kit shipped by this repository (`minspec/uxor`) via `git archive` and installed into Symfony applications with `ux:install`.

- **Location:** [`manifest.json`](../manifest.json) (deliverable; ships in kit archive)
- **Aliases:** `kit`
- **Relations:** ships [recipe](#recipe); verified by [test host](#test-host); documented by [documentation website](#website); extended by [UXor Companion](#uxor-companion); extended by [Symple](#symple); installed into [consuming application](#consuming-application)
- **Not:** not the internal Symfony fixture app — use [test host](#test-host); not the optional Composer companion package (`minspec/uxor-companion`) — use [UXor Companion](#uxor-companion); not the separate public showcase site — use [UXor Demo App](#demo-app).

### recipe

**recipe** — An installable top-level kit directory containing a `manifest.json` whose templates, styles, Stimulus controllers, or PHP classes are copied directly into a consuming application by `ux:install`.

- **Location:** [`docs/RECIPES.md`](RECIPES.md) (deliverable; ships in kit archive)
- **Aliases:** none
- **Relations:** part of [UXor kit](#kit); installed into [consuming application](#consuming-application)
- **Not:** not a runtime Composer library — use [UXor Companion](#uxor-companion).

### component

**Twig component** — A reusable UI recipe invoked with `<twig:...>` syntax, with optional `uxor-*` Stimulus behavior.

- **Location:** [`docs/RECIPES.md`](RECIPES.md) (concept; ships in kit archive)
- **Aliases:** `component`
- **Relations:** kind of [recipe](#recipe)
- **Not:** not a multi-component page composition — use [page block](#block); not a dependency-only helper recipe — use [shared recipe](#shared-code).

### block

**page block** — A higher-level recipe composing multiple Twig components into a page section or screen.

- **Location:** [`docs/RECIPES.md`](RECIPES.md) (concept; ships in kit archive)
- **Aliases:** `block`
- **Relations:** kind of [recipe](#recipe); composes [Twig component](#component)
- **Not:** not a single reusable UI primitive — use [Twig component](#component).

### shared-code

**shared recipe** — A dependency-only recipe supplying shared Twig, PHP, CSS, or JavaScript helpers installed automatically by dependent recipes.

- **Location:** [`docs/RECIPES.md`](RECIPES.md) (concept; ships in kit archive)
- **Aliases:** `shared code`
- **Relations:** kind of [recipe](#recipe); supports [Twig component](#component)
- **Not:** not a standalone UI component — use [Twig component](#component).

### test-host

**test host** — The internal Symfony application under `test-host/` that mounts repository recipes to run PHPUnit, PHPStan, Playwright fixtures, and static preview export.

- **Location:** [`test-host`](../test-host) (internal; excluded from kit archive)
- **Aliases:** `Symfony test host`
- **Relations:** verifies [UXor kit](#kit); exports [runtime export](#runtime-export); separate from [UXor Demo App](#demo-app)
- **Not:** not the separate public showcase application (`minspec/uxor-demo-app`) — use [UXor Demo App](#demo-app); not the static documentation builder (`website/`) — use [documentation website](#website); not a shipped kit deliverable — use [UXor kit](#kit).

### website

**documentation website** — The standalone static site generator under `website/` that builds UXor's GitHub Pages documentation, recipe catalog, portable Markdown, and machine-readable indexes.

- **Location:** [`website`](../website) (deliverable; excluded from kit archive)
- **Aliases:** `website`
- **Relations:** documents [UXor kit](#kit); embeds [runtime export](#runtime-export); links to [UXor Demo App](#demo-app); links to [UXor Companion](#uxor-companion); links to [Symple](#symple)
- **Not:** not the legacy term "gallery" for the published site — use [documentation website](#website); not the dynamic Symfony fixture host — use [test host](#test-host).

### runtime-export

**runtime export** — Static HTML recipe preview snapshots and compiled assets exported from `test-host/` and published alongside `website/` on GitHub Pages.

- **Location:** [`tools/build-static.sh`](../tools/build-static.sh) (deliverable; excluded from kit archive)
- **Aliases:** none
- **Relations:** exported by [test host](#test-host); embedded by [documentation website](#website)
- **Not:** not a live PHP server on GitHub Pages — use [test host](#test-host).

### demo-app

**UXor Demo App** — The separate standalone Symfony showcase application (`minspec/uxor-demo-app`) demonstrating UXor recipes together in an end-user site.

- **Location:** [https://minspec.github.io/uxor-demo-app/](https://minspec.github.io/uxor-demo-app/) (external; excluded from kit archive)
- **Aliases:** `public demo app`
- **Relations:** showcases [UXor kit](#kit); separate from [test host](#test-host)
- **Not:** not this repository's internal `test-host/` application — use [test host](#test-host).

### uxor-companion

**UXor Companion** — The optional independent `require-dev` Composer package (`minspec/uxor-companion`) providing Symfony AI Mate skills, bundled reference resources, and catalog tooling for UXor.

- **Location:** [https://minspec.github.io/uxor-companion/](https://minspec.github.io/uxor-companion/) (external; excluded from kit archive)
- **Aliases:** `minspec/uxor-companion`
- **Relations:** extends [UXor kit](#kit); separate from [UXor kit](#kit)
- **Not:** not the UXor Toolkit kit itself — use [UXor kit](#kit); not a monorepo `packages/uxor/` directory inside this repository — use [UXor Companion](#uxor-companion).

### symple

**Symple** — The optional independent `require-dev` Composer plugin (`minspec/symple`) providing general Symfony static-analysis and headless browser diagnostic tooling.

- **Location:** [https://minspec.github.io/symple/](https://minspec.github.io/symple/) (external; excluded from kit archive)
- **Aliases:** `symple`, `minspec/symple`
- **Relations:** extends [UXor kit](#kit); separate from [UXor kit](#kit); separate from [UXor Companion](#uxor-companion)
- **Not:** not UXor-specific UI documentation or catalog tooling — use [UXor Companion](#uxor-companion).

### consuming-application

**consuming application** — An independent Symfony application that installs UXor recipes and owns its own code, design choices, tests, and contributor workflow.

- **Location:** [`INSTALL.md`](../INSTALL.md) (external; excluded from kit archive)
- **Aliases:** `application`
- **Relations:** installs [recipe](#recipe); separate from [test host](#test-host)
- **Not:** not UXor's internal `test-host/` fixture app — use [test host](#test-host).

## Retired and banned terms

Checked deterministically across tracked repository files by `python3 -I -S -B tools/ontology.py --check`.

| Banned term | Use instead | Why banned | Explicit exceptions |
| --- | --- | --- | --- |
| demo/ (repository directory) | [test host](#test-host) | Collides with the separate public demo application (`minspec/uxor-demo-app`) and misnames the internal Symfony test host. | none (beyond global exemptions) |
| legacy Demo* internal fixture classes, routes, and env vars | [test host](#test-host) | Reintroduces retired `Demo*` class names, `/oauth-demo/*` routes, or `DEMO_*` environment variables removed in favor of `test-host` and `*Fixture*` names. | none (beyond global exemptions) |
| sync-demo, demo-php, plant-router.php, sync-kit, DEMO-SECURITY.md | [test host](#test-host) | Names retired internal scripts, fixtures, or docs replaced by direct recipe loading (`test-host/config/packages/uxor_recipes.php`), `test-host-php`, `test-host-router.php`, and `TEST-HOST-SECURITY.md`. | none (beyond global exemptions) |
| gallery (for UXor's documentation website) | [documentation website](#website) | Obscures that `website/` publishes UXor's full documentation, guides, and machine-readable indexes, not only a visual gallery. | none (beyond global exemptions) |
| flowbite (outside legal attribution and changelog history) | [UXor kit](#kit) | UXor no longer uses the Flowbite CSS/JS/icon namespace; all shipped identifiers live under `uxor` and `lucide:` (legal attribution stays in `NOTICE`). | none (beyond global exemptions) |
| packages/uxor | [UXor Companion](#uxor-companion) | The Composer companion package moved out of this repository into `minspec/uxor-companion`. | none (beyond global exemptions) |
| Jev (retired advisory CI diagnosis subsystem) | standard fresh CI lanes | Advisory Jev diagnosis plumbing was removed; referencing it suggests a subsystem that no longer exists. | none (beyond global exemptions) |

Global checker exemptions (documents that record history, attribution, or banned specimens): `CHANGELOG.md`, `NOTICE`, `docs/ONTOLOGY.md`, `config/project/ontology.json`, `tools/ontology.py`, `tools/lib/ontology.py`, `tools/tests/test_ontology.py`.
