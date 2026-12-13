---
name: contributing-run-tests
description: Use before running any UXor suite or check locally, to choose the checks a change needs and run them safely on a shared machine.
---

# Run the checks a change needs

Follow `AGENTS.md` and the authorized task. Start with `./tools/check`, then run only the lane suites your change selects.

## 1. Preflight, static checks, and lane selection

```bash
./tools/doctor --json                   # inspect local tool/runtime readiness (--for=docs|recipe|php|e2e|all)
./tools/check --changed                 # classify diff via tools/ci-changes.sh and print matching local commands
./tools/check --changed --json          # machine-readable changed-file lane and command plan
./tools/check --changed --run --fast    # print matching commands and run selected fast static checks (~2 s)
./tools/check --fast                    # all 18 fast static checks (~3 s, no Node.js)
./tools/check                           # all static checks + isolated Python tool unit tests (no Node.js)
```

- **Direct Python invocations**: run individual tools with `python3 -I -S -B tools/<tool>.py`, and individual unit-test files with `python3 -B -m unittest tools/tests/test_<tool>.py`.
- **Worktrees without `node_modules`**: `./tools/check` uses Python stdlib only (`tools/contrast/tailwind-palette.json`); do not symlink `node_modules` into a worktree.
- **Committed-tree checks**: `check_kit_archive.py`, `readme_pairing.py`, `test_verification_docs.py`, and `git archive HEAD` lint inspect `HEAD`. Re-run `./tools/check` **after** committing.

## 2. Shared-machine ports and test-host prep

Check listening ports first (`ss -ltn` on Linux, `lsof -nP -iTCP -sTCP:LISTEN` on macOS) and stop only servers/containers you start:

| Variable | Default | Used by |
|---|---|---|
| `TEST_HOST_PORT` | `8000` | Managed PHP built-in server (`playwright.config.ts`) |
| `PW_BROWSER_PORT` | `3000` | Managed Playwright Docker browser server (`playwright.config.ts`) |
| `WEBSITE_PORT` | `8037` | Static website test server (`website/playwright.config.ts`) |
| `COMPOSE_PROJECT_NAME`, `HTTP_PORT`, `HTTPS_PORT`, `HTTP3_PORT` | Compose defaults | Docker test host (`test-host/compose.yaml`; export all four together and match `TEST_HOST_URL`) |

- **Contributor CLI shortcuts (`./tools/dev`)**: `./tools/dev bootstrap [--for=...]`, `./tools/dev hooks [install|uninstall|status]`, `./tools/dev check`, `./tools/dev lint-kit`, `./tools/dev php`, `./tools/dev phpstan`, `./tools/dev mago [website]`, `./tools/dev mate <args...>` (auto-routes to the running Compose `php` container or native PHP), `./tools/dev site`, and `./tools/dev e2e` (prefix `TEST_HOST_URL=https://localhost` for Docker).
- **Docker host** (keep `XDEBUG_MODE=off`): `(cd test-host && docker compose up --wait && docker compose exec php bin/console tailwind:build)`
- **Native PHP 8.4+**: `(cd test-host && composer install && php bin/console tailwind:build)`
- Delete stale `test-host/public/assets/` before testing live sources (or re-run `asset-map:compile` if testing compiled assets).

## 3. Lane suites (run what `./tools/check --changed` selects)

- **Kit PHP (`php` lane)**: `./tools/dev php` and `./tools/dev phpstan` (PHPStan level 8 is the CI gate; `./tools/dev mago` runs fast local Mago diagnostics), or run the underlying lane commands directly:
  ```bash
  (cd test-host && composer validate --no-check-publish --strict)
  { git ls-files -z '*.php' ':(exclude)website/**'; git ls-files -z test-host/bin/console test-host/bin/phpunit; } | xargs -0 -n1 php -l -f
  (cd test-host && dirs=(templates); for m in ../*/manifest.json; do d="${m%/manifest.json}/templates"; [ -d "$d" ] && dirs+=("$d"); done; php bin/console lint:twig "${dirs[@]}")
  (cd test-host && CREATE_SNAPSHOTS=false bin/phpunit)
  (cd test-host && php bin/console cache:warmup --env=test)
  dirs=(); for m in */manifest.json; do [ -d "${m%/manifest.json}/src" ] && dirs+=("${m%/manifest.json}/src"); done
  tools/ci/phpstan/vendor/bin/phpstan analyse -c config/tools/phpstan.neon --autoload-file=test-host/vendor/autoload.php -- "${dirs[@]}" test-host/src/DataTable test-host/tests
  ```
- **Kit archive lint (`lint-kit` lane; commit first)**: `./tools/dev lint-kit`, or:
  ```bash
  python3 -I -S -B tools/check_kit_archive.py
  tmp=$(mktemp -d) && git archive HEAD | tar -x -C "$tmp" && test-host/vendor/bin/ux-toolkit-kit-lint "$tmp" && rm -rf "$tmp"
  test-host/vendor/bin/ux-toolkit-kit-debug .
  ```
- **Playwright browsers (`test-host` lane; use `--workers=2`)**: `./tools/dev e2e` or:
  ```bash
  node --test 'tests/e2e/*.test.mjs'
  npx playwright test --project=smoke --project=examples --workers=2                                        # Chromium (managed native PHP)
  TEST_HOST_URL=https://localhost npx playwright test --project=smoke --project=examples --workers=2        # Chromium (Docker host)
  npx playwright test --project=smoke-firefox --project=examples-firefox --workers=2                        # Firefox behavior
  npx playwright test --project=smoke-webkit --project=examples-webkit --workers=2                          # WebKit behavior
  npm run test:e2e:diagnostics -- tests/e2e/<spec>.spec.ts -g '<test title>'                                # trace + browser-diagnostics.json + profiler tokens
  ./tools/dev mate tools:call symfony-profiler-get --token='<token>' --format=json                          # inspect captured test-host profile
  ```
- **Website (`static-site` lane)**: `./tools/dev site` (and `./tools/dev mago website` for local Mago diagnostics on `website/`), or:
  ```bash
  (cd website && composer install && vendor/bin/phpunit)
  tools/build-static.sh _site/uxor --website-only --base-path=/uxor
  WEBSITE_OUTPUT="$PWD/_site/uxor" npx playwright test --config=website/playwright.config.ts
  ```

## 4. Interpret failures and report results

- Browser tests block external requests and fail on console/page errors, local >= 400 responses, or CSP violations (`tests/e2e/fixtures.ts`).
- A pass only on retry is a flake to fix, not a pass. Never update `<recipe>/tests/screenshots/*.png` baselines as a side effect.
- For Mago, Symfony AI Mate, and optional Serena/Mate MCP setup (`./tools/setup-agent`), see [`contributing-dev-tooling`](../contributing-dev-tooling/SKILL.md).
- Report every check as **passed**, **failed**, or **not run** (with the exact environment reason).

Deep reference: [CONTRIBUTING.md, *Setup*](../../../CONTRIBUTING.md#setup), [CONTRIBUTING.md, *Checks*](../../../CONTRIBUTING.md#checks), [docs/TESTING.md, *Browsers*](../../../docs/TESTING.md#browsers), [docs/TESTING.md, *Worker budget*](../../../docs/TESTING.md#worker-budget), [docs/TESTING.md, *Browser request profiles*](../../../docs/TESTING.md#browser-request-profiles).
