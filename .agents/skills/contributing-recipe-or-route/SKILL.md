---
name: contributing-recipe-or-route
description: Use when adding, renaming, moving or removing a UXor recipe, a test-host route or another name that tools read.
---

# Add, move or remove a recipe or a route

Follow `AGENTS.md` and the authorized task. Reuse existing recipe ports (`attributes`, `uxor_safe_url`, `form-theme`, shared JS modules in `dialog`/`floating`/`navigation`/`turbo`, Stimulus values/events) and update every touch point in one pass.

## Adding a recipe

0. **Scaffold first (`tools/scaffold-recipe.py`)**: start with `python3 -I -S -B tools/scaffold-recipe.py <recipe> [--type=component|block|layout] [--stimulus] [--php] --dry-run` (drop `--dry-run` to generate compliant starter files and a tailored next-steps checklist).
1. **Manifest (`<recipe>/manifest.json`)**: copy the pinned `$schema` from an existing recipe (`stat-card/manifest.json`); set `type` (`component`/`block`), PascalCase `name`, `copy-files` (`templates/`, plus `assets/` and `src/` when present), direct `dependencies.recipe` (including `attributes` for `uxor_safe_attributes`/`uxor_safe_url`, `form-theme` where used, and `dialog`/`floating`/`navigation`/`turbo` for `../lib/uxor-*.js` imports), and direct `dependencies.composer` with single ranges only (never `|`).
2. **Templates (`<recipe>/templates/components/<Name>.html.twig`)**: document every prop (`## <type> <description>`) and block (`{##- <description> -#}`); filter printed attributes via `|uxor_safe_attributes`, links via `|uxor_safe_url`, and POST `<form>` actions via `|uxor_safe_url('same_origin', null)` inside an `{% if %}` guard; use theme role utilities only (no palette colors, `dark:` overrides, inline `style=`/`on*=`, `data-turbo-temporary`, or `logout_path()`/`logout_url()`); write full `lucide:<name>` icons and import them with `(cd test-host && php bin/console ux:icons:import lucide:<name>)`.
3. **Stimulus controller (`<recipe>/assets/controllers/uxor_<snake>_controller.js`)**: expose kebab-case `data-controller="uxor-<kebab>"` with typed Stimulus values/events; keep `connect()` idempotent and clean up in `disconnect()`; no global state, `DOMContentLoaded`, or `turbo:load`; import shared helpers from `../lib/uxor-*.js` (register any new shared module in `docs/RECIPES.md`).
4. **Optional PHP (`<recipe>/src/UXor/<Recipe>/`, namespace `App\UXor\<Recipe>`)**: add PSR-4 autoloading in `test-host/composer.json`, register services in `test-host/config/services.yaml` when defining Twig extensions/components/services, add `<recipe>/src` to `mago.toml` (`[source].paths`), and document the PHP API by hand in `<recipe>/README.md`.
5. **Documentation (`<recipe>/README.md`)**: `# Title`, one-line summary, first example, `## Installation` with only `::: installation`, `## Usage` with ```` ```twig {"preview":true} ```` examples, and `## API Reference` with `::: api-reference`.
6. **Test-host fixtures, hostile props, CSS, and screenshots**: register form blocks in `test-host/src/Kit/PreviewForms.php`, tag/link/image/POST props in `test-host/src/Command/HostilePropsCommand.php`, and new CSS source paths in `test-host/assets/styles/toolkit-fixtures.css` + `tests/e2e/prepare-tests.mjs`; rebuild CSS (`(cd test-host && php bin/console tailwind:build)`), then record and inspect missing baselines (`npx playwright test --project=examples --update-snapshots=missing`).
7. **Tests, contrast, catalog, and changelog**: add a Playwright spec (and `/lab` route/template/`lab-pages.json` for Turbo/Live labs), update `config/tests/inventory.json` and regenerate `docs/TEST-INVENTORY.md` (`python3 -I -S -B tools/test_inventory.py --write`), add new token pairs to `config/tests/contrast-pairs.json`, add the `docs/RECIPES.md` row (`✦` for controllers), run `python3 -I -S -B tools/llms_txt.py`, and add a `CHANGELOG.md` entry.

## Adding, moving, or removing a test-host route

Update every route registry together:
- `uxor_security` category on the route or controller (plus `uxor_csrf` for non-`/lab` POST routes; verified by `RouteSecurityTest`).
- `/lab` path in `config/tests/lab-pages.json` (or non-GET entry with reason in `NON_PAGE_ROUTES` in `test-host/tests/Functional/LabPageInventoryTest.php`).
- Path lists in `test-host/tests/Security/SecurityHeadersTest.php` and `tests/e2e/inventory.ts`.
- Citations and screenshot baselines in `config/tests/inventory.json` (regenerate `docs/TEST-INVENTORY.md` with `python3 -I -S -B tools/test_inventory.py --write`).

## Renaming or removing recipes, routes, or CI/test names

- Update every reader and fixture together (`tools/ci-changes.sh`, `tools/tests/ci-changes.sh`, `tools/ci/plan_lanes.py`, `.github/workflows/*.yml`, `config/tests/inventory.json`, `docs/TEST-INVENTORY.md`, `tools/monthly/trends.py`, `playwright.config.ts`).
- Remove obsolete `<recipe>/tests/screenshots/*.png` baselines when renaming or deleting examples (recipes load directly from `<recipe>/`, so there are no synced copies under `test-host/`).
- Shipped names are compatibility interfaces: document breaking changes and migration steps in `CHANGELOG.md`.

## Verify

Run `./tools/check --changed --run`, then run the PHP, `ux-toolkit-kit-lint`, and Playwright commands printed by `./tools/check --changed` (`contributing-run-tests`), and re-run `./tools/check` after committing.

Deep reference: [CONTRIBUTING.md, *Adding a recipe*](../../../CONTRIBUTING.md#adding-a-recipe), [CONTRIBUTING.md, *Conventions*](../../../CONTRIBUTING.md#conventions), [CONTRIBUTING.md, *CI and test names*](../../../CONTRIBUTING.md#ci-and-test-names), [docs/TEST-HOST-SECURITY.md, *Route inventory*](../../../docs/TEST-HOST-SECURITY.md#route-inventory).
