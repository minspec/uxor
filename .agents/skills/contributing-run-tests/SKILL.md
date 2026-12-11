---
name: contributing-run-tests
description: Use before running any UXor suite or check locally, to choose the checks a change needs and run them safely on a shared machine.
---

# Run the checks a change needs

Follow `AGENTS.md` and the authorized task. Use the concrete commands below directly; open the linked sections only for deeper reference.

## 1. Choose checks and run static verification

Start with `tools/check` (standalone shell executable; no `npm` script wrapper):

```bash
tools/check --changed                 # classify the diff via tools/ci-changes.sh and print matching local commands
tools/check --changed --run --fast    # print matching commands and execute selected static checks (~2 s)
tools/check --fast                    # all 18 fast static checks (~3 s)
tools/check                           # all static checks + isolated python3 -I -B unittest (no Node.js)
```

- **Fresh worktrees without `node_modules`**: do not create untracked symlinks inside the worktree. `tools/contrast/check.py` and `tools/docs_lint.py` read `tools/contrast/tailwind-palette.json` directly with Python stdlib and require no `node_modules`.
- **Committed-tree checks**: `tools/check_kit_archive.py`, `tools/readme_pairing.py`, `tools/tests/test_verification_docs.py`, and `git archive HEAD` lint inspect `HEAD`. Re-run `tools/check` **after** committing any new file, recipe edit, or documentation link change.

## 2. Shared-machine ports and cleanup

Check ports in use before starting servers (`ss -ltn` on Linux, `lsof -nP -iTCP -sTCP:LISTEN` on macOS). Stop only the servers and containers you started.

| Variable | Default | Used by |
|---|---|---|
| `TEST_HOST_PORT` | `8000` | Managed PHP built-in server (`playwright.config.ts`) |
| `PW_BROWSER_PORT` | `3000` | Managed Playwright Docker browser server (`playwright.config.ts`) |
| `WEBSITE_PORT` | `8037` | Static website test server (`website/playwright.config.ts`) |
| `COMPOSE_PROJECT_NAME`, `HTTP_PORT`, `HTTPS_PORT`, `HTTP3_PORT` | Compose defaults | Docker test host (`test-host/compose.yaml`) |

Export all four Docker variables in every command when overriding Docker ports: `tools/test-host-php` discovers the container from the environment, and `TEST_HOST_URL` must match `https://localhost:<HTTPS_PORT>`.

## 3. Prepare the test host before PHP or browser runs

- **Docker** (FrankenPHP worker mode, PHP 8.5, HTTPS, Xdebug off):
  ```bash
  (cd test-host && docker compose up --wait && docker compose exec php php ../tools/sync-test-host && docker compose exec php bin/console tailwind:build)
  ```
  Keep `XDEBUG_MODE=off` for browser runs (`develop` aborts deep Twig renders at 512 frames).
- **Native PHP 8.4+**:
  ```bash
  php tools/sync-test-host && (cd test-host && composer install && php bin/console tailwind:build)
  ```
- **Stale compiled assets**: `test-host/public/assets/` overrides live sources. Delete `test-host/public/assets/` to test current JS/CSS, or re-run `(cd test-host && php bin/console asset-map:compile)` if serving compiled assets.
- `tests/e2e/prepare-tests.mjs` runs as Playwright `globalSetup` under a file lock: it syncs `<recipe>/tests/*.spec.ts` into `tests/e2e/examples/recipes/` and rebuilds changed CSS.

## 4. Run the lane suites

- **Kit PHP** (`php` lane):
  ```bash
  { git ls-files -z '*.php' ':(exclude)website/**'; git ls-files -z test-host/bin/console test-host/bin/phpunit tools/sync-test-host; } | xargs -0 -n1 php -l -f
  (cd test-host && dirs=(templates); for m in ../*/manifest.json; do d="${m%/manifest.json}/templates"; [ -d "$d" ] && dirs+=("$d"); done; php bin/console lint:twig "${dirs[@]}")
  (cd test-host && CREATE_SNAPSHOTS=false bin/phpunit)
  dirs=(); for m in */manifest.json; do [ -d "${m%/manifest.json}/src" ] && dirs+=("${m%/manifest.json}/src"); done
  phpstan analyse -c tools/phpstan.neon --autoload-file=test-host/vendor/autoload.php -- "${dirs[@]}" test-host/src/DataTable test-host/tests
  ```
- **Kit archive lint** (`lint-kit` lane; commit first):
  ```bash
  python3 -I -B tools/check_kit_archive.py
  tmp=$(mktemp -d) && git archive HEAD | tar -x -C "$tmp" && test-host/vendor/bin/ux-toolkit-kit-lint "$tmp" && rm -rf "$tmp"
  test-host/vendor/bin/ux-toolkit-kit-debug .
  ```
- **Playwright browsers** (`test-host` lane; **worker budget: `--workers=2`**, matching CI shards):
  ```bash
  node --test 'tests/e2e/*.test.mjs'                                                                        # Playwright helper unit tests
  npx playwright test --project=smoke --project=examples --workers=2                                        # Chromium (managed native PHP)
  TEST_HOST_URL=https://localhost npx playwright test --project=smoke --project=examples --workers=2        # Chromium (running Docker host)
  TEST_HOST_URL=http://127.0.0.1:8000 PHP_BINARY=php npx playwright test --workers=2                        # running native server
  npx playwright test --project=smoke-firefox --project=examples-firefox --workers=2                        # Firefox behavior
  npx playwright test --project=smoke-webkit --project=examples-webkit --workers=2                          # WebKit behavior
  tools/tests/sync-test-host.sh                                                                             # sync parity with ux:install
  ```
- **Website** (`static-site` lane):
  ```bash
  (cd website && composer install && vendor/bin/phpunit)
  tools/build-static.sh _site/uxor --website-only --base-path=/uxor
  WEBSITE_OUTPUT="$PWD/_site/uxor" npx playwright test --config=website/playwright.config.ts
  ```
- **Diagnostics on a single browser failure**:
  ```bash
  npm run test:e2e:diagnostics -- tests/e2e/<spec>.spec.ts -g '<test title>'
  ```
  Writes `browser-diagnostics.json` beside `trace.zip` under `playwright-results/diagnostics/`.

## 5. Interpret failures and report results

- Every browser test blocks external requests and fails on any console error, page error, failed/4xx/5xx local request, or CSP violation (`tests/e2e/fixtures.ts`).
- A test that passes only on retry is a flaky failure to fix, not a pass.
- Never update `<recipe>/tests/screenshots/*.png` baselines as a side effect to make a run pass.
- Report every check as **passed**, **failed**, or **not run** (with the exact environment reason for any check not run).

Deep reference: [CONTRIBUTING.md, *Setup*](../../../CONTRIBUTING.md#setup), [CONTRIBUTING.md, *Checks*](../../../CONTRIBUTING.md#checks), [docs/TESTING.md, *Browsers*](../../../docs/TESTING.md#browsers), [docs/TESTING.md, *Worker budget*](../../../docs/TESTING.md#worker-budget).
