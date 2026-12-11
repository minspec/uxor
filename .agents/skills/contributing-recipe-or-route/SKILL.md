---
name: contributing-recipe-or-route
description: Use when adding, renaming, moving or removing a UXor recipe, a test-host route or another name that tools read.
---

# Add, move or remove a recipe or a route

Follow `AGENTS.md` and the authorized task. Use the checklists below so every hand-edited touch point is updated in one pass.

## Adding a recipe

1. **Manifest (`<recipe>/manifest.json`)**:
   - Copy the pinned `$schema` URL from an existing recipe (such as `stat-card/manifest.json`).
   - Set `type` (`component` or `block`), `name` (PascalCase), and `copy-files` (`{"templates/": "templates/"}`, plus `"assets/": "assets/"` and `"src/": "src/"` when present).
   - Declare all direct `dependencies.recipe` (including `attributes` whenever templates use `uxor_safe_attributes` or `uxor_safe_url`, and shared JS recipes like `dialog`, `floating`, `navigation`, `turbo` when importing `../lib/uxor-*.js`).
   - Declare all direct `dependencies.composer` with no constraint or a single range (`^3.5`), never `|` ranges (`^7.4|^8.0` breaks pasted shell commands): `html_cva` needs `twig/html-extra` and `twig/extra-bundle`; `tailwind_classes` needs `tales-from-a-dev/twig-tailwind-extra:^1.3.0`, `twig/html-extra:^3.24.0`, and `symfony/ux-twig-component:^3.5`; icons need `symfony/ux-icons`.
2. **Templates (`<recipe>/templates/components/<Name>.html.twig` and `<Name>/<Part>.html.twig`)**:
   - Precede every prop in `{% props %}` with `## <type> <description>` and every `{% block %}` with `{##- <description> -#}`.
   - Filter printed `attributes` with `|uxor_safe_attributes`; sanitize link props with `|uxor_safe_url`; sanitize every POST `<form>` action with `|uxor_safe_url('same_origin', null)` inside an enclosing `{% if %}` guard.
   - Use theme role utilities only (no Tailwind palette colors, no `dark:` color overrides, no inline `style=` or `on*=` handlers, no `data-turbo-temporary`, no `logout_path()`/`logout_url()`).
   - Write icons as full quoted `lucide:<name>` names and import them into `test-host/assets/icons/` with `(cd test-host && php bin/console ux:icons:import lucide:<name>)`.
3. **Stimulus controller (`<recipe>/assets/controllers/uxor_<snake>_controller.js`)**:
   - Use kebab-case `data-controller="uxor-<kebab>"`. Keep `connect()` idempotent and clean up all listeners/state in `disconnect()`.
   - No global state, `DOMContentLoaded`, or `turbo:load` listeners; import shared helpers from `../lib/uxor-*.js`.
   - New shared JS module under `<recipe>/assets/lib/uxor-<name>.js`: add it to `test-host/.gitignore` and `docs/RECIPES.md` (*Shared code*).
4. **Optional PHP (`<recipe>/src/UXor/<Recipe>/`, namespace `App\UXor\<Recipe>`)**:
   - Add a PSR-4 autoload entry in `test-host/composer.json` and ignore synced copies in `test-host/.gitignore`.
   - Document the PHP API in `<recipe>/README.md` by hand (`::: api-reference` covers Twig and Stimulus only).
5. **Documentation (`<recipe>/README.md`)**:
   - Order: `# Title`, one-line summary, first example, `## Installation` containing only `::: installation` (never a manual Version table), `## Usage` with ```` ```twig {"preview":true} ```` examples, and `## API Reference` with `::: api-reference`.
6. **Test-host fixtures, hostile props, CSS, and screenshots**:
   - Form blocks: register a preview form in `test-host/src/Kit/PreviewForms.php`.
   - Tag (`as`), link, image, or POST action props: register in `test-host/src/Command/HostilePropsCommand.php`.
   - New CSS utility source paths: register in `test-host/assets/styles/toolkit-fixtures.css` and `tests/e2e/prepare-tests.mjs`.
   - Sync and build CSS: `php tools/sync-test-host && (cd test-host && php bin/console tailwind:build)` (delete stale `test-host/public/assets/` if present).
   - Record missing screenshot baselines: `npx playwright test --project=examples --update-snapshots=missing`, inspect every `<recipe>/tests/screenshots/<example>-{light,dark}.png`, and commit them with the recipe.
7. **Tests, contrast pairs, catalog, and changelog**:
   - Recipes with a controller: add a spec (`tests/e2e/lab.<scenario>.spec.ts` or `<recipe>/tests/<recipe>.spec.ts`), and for Turbo/Live labs register `SCENARIOS` in `test-host/src/Controller/LabController.php`, template in `test-host/templates/lab/`, and path in `tests/e2e/lab-pages.json` (or `NON_PAGE_ROUTES` in `test-host/tests/Functional/LabPageInventoryTest.php`).
   - Add the recipe's row to `docs/TEST-INVENTORY.md` (`python3 -I -B tools/test_inventory.py`).
   - New foreground/background token pairings: add to `tools/contrast/pairs.json` (`min: 4.5` text, `3` icons/bars/focus rings).
   - Add the recipe row to `docs/RECIPES.md` (`✦` if it ships a controller), regenerate indexes with `python3 -I -B tools/llms_txt.py`, and add a user-facing entry to `CHANGELOG.md`.

## Adding, moving, or removing a test-host route

Update every route registry together:

- `uxor_security` category on the route or controller class (and `uxor_csrf` for non-`/lab` POST routes; verified by `RouteSecurityTest`).
- `/lab` page path in `tests/e2e/lab-pages.json` (or non-GET entry with reason in `NON_PAGE_ROUTES` in `test-host/tests/Functional/LabPageInventoryTest.php`).
- Path lists in `test-host/tests/Security/SecurityHeadersTest.php` and `tests/e2e/inventory.ts`.
- Citations and screenshot baselines in `docs/TEST-INVENTORY.md`.

## Renaming or removing recipes, routes, or CI/test names

- Search for every reader before changing a name: `tools/ci-changes.sh`, `tools/tests/ci-changes.sh`, `tools/ci/plan_lanes.py`, `.github/workflows/*.yml`, `docs/TEST-INVENTORY.md`, `tools/monthly/trends.py`, and `playwright.config.ts`. Update all readers and fixtures in the same change.
- `tools/sync-test-host` never deletes: remove renamed or deleted copies under `test-host/` yourself, and delete obsolete `<recipe>/tests/screenshots/*.png` baselines in the same change.
- Shipped names (recipes, components, controllers, PHP classes) are compatibility interfaces: record breaking changes and migration steps in `CHANGELOG.md`.

## Verify

Run `tools/check --changed --run` (covers `recipe-contracts`, `recipe-imports`, `js-duplication`, `docs-lint`, `icon-lint`, `fence-coverage`, `readme-versions`, `readme-pairing`, `contrast`, `llms-txt`, `test-inventory`, `check-kit-archive`, and `security-policy`), then run the PHP, `ux-toolkit-kit-lint`, and Playwright commands printed by `tools/check --changed` (`contributing-run-tests`), and re-run `tools/check` after committing.

Deep reference: [CONTRIBUTING.md, *Adding a recipe*](../../../CONTRIBUTING.md#adding-a-recipe), [CONTRIBUTING.md, *Conventions*](../../../CONTRIBUTING.md#conventions), [CONTRIBUTING.md, *CI and test names*](../../../CONTRIBUTING.md#ci-and-test-names), [docs/TEST-HOST-SECURITY.md, *Route inventory*](../../../docs/TEST-HOST-SECURITY.md#route-inventory).
