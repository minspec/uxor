# CI and workflows

This guide is the canonical reference for UXor's GitHub Actions workflows, change-based lane selection, targeted
browser execution, caching, audits, release checks, and local CI reproduction. For local setup and pull request policy,
see [Contributing to UXor](../CONTRIBUTING.md); for Playwright and PHPUnit testing patterns, see
[Testing patterns](TESTING.md).

## Workflow overview

UXor runs nine GitHub Actions workflows under `.github/workflows/`, each with read-only top-level permissions
(`contents: read`), commit-SHA-pinned actions, and job-scoped writes only where reviewed by
[`tools/security_policy.py`](../tools/security_policy.py). Every scheduled workflow runs its cron trigger on the default
branch (`main`) and dispatches actual checks against `dev` via a *Start on dev* job so failures appear where fixes land.

| Workflow | File | Triggers | Required check / Role |
|---|---|---|---|
| *CI* | [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) | Branch `push`, fork `pull_request` (and base-branch `edited`), daily schedule (`29 5 * * *` -> `dev`), manual | Publishes required `CI result` (plus distinct daily/engines-only/skipped verdicts) |
| *Release checks* | [`.github/workflows/release-checks.yml`](../.github/workflows/release-checks.yml) | `pull_request` to `main`, daily schedule -> `dev`, manual | Publishes `Release checks` required on `main` (Tier 3 suite, `prod-image`, cross-browser, release plan, live companions) |
| *Release* | [`.github/workflows/release.yml`](../.github/workflows/release.yml) | `workflow_run` after `CI` succeeds on `main`, manual on `main` | Verifies fresh Docker install, tags `X.Y.Z`, publishes GitHub Release, calls `pages.yml`, syncs `main` into `dev` |
| *Pages* | [`.github/workflows/pages.yml`](../.github/workflows/pages.yml) | `workflow_call` from `release.yml`, manual on `main` | Builds the latest published non-prerelease tag, deploys to GitHub Pages, and verifies live URLs |
| *Audit* | [`.github/workflows/audit.yml`](../.github/workflows/audit.yml) | Weekly Monday (`17 6 * * 1` -> `dev`), lockfile/importmap `pull_request`, manual | Runs `npm audit --package-lock-only`, `composer audit --locked`, and `bin/console importmap:audit` |
| *CodeQL* | [`.github/workflows/codeql.yml`](../.github/workflows/codeql.yml) | `push` (`main`, `dev`), all `pull_request`, weekly Tuesday, manual | Required `CodeQL` scanning for `actions`, `javascript-typescript`, and `python` (no `paths:` filter so rulesets always receive a result) |
| *Metadata* | [`.github/workflows/metadata.yml`](../.github/workflows/metadata.yml) | `pull_request` (`opened`, `edited`, `reopened`, `synchronize`) | Required `Mentions` check verifying PR title, description, and commits via [`tools/check_github_mentions.py`](../tools/check_github_mentions.py) |
| *Monthly* | [`.github/workflows/monthly.yml`](../.github/workflows/monthly.yml) | Monthly on the 3rd -> `dev`, ready-for-review release PRs to `main`, manual | Report-only PHP coverage/Infection mutants, JS controller coverage, cross-browser screenshot diffs, interaction timings, trends |
| *Refresh image pins* | [`.github/workflows/refresh-images.yml`](../.github/workflows/refresh-images.yml) | Daily schedule (`13 0 * * *`), manual | Reads `dev` as data from `main` to check `tools/playwright-image.json` and opens a pin PR via the `image-refresh` App |

```text
Push / Fork PR / Daily
  |
  v
ci.yml: Changes (ci-changes.sh + select_browser_tests.py + plan_lanes.py)
  |
  +---> Quick checks (Tool tests always; Contrast & Workflows when selected)
  +---> Lint kit (locked + minimum)
  +---> Importmap packages ---> Kit PHP and Runtime export / Browser checks (1-3 targeted or 8 full Chromium; + 6x Firefox & WebKit)
  +---> Static site (website PHPUnit + build + website.spec.ts)
  +---> Fresh install (Symfony 7.4 skeleton) & Fresh install (Symfony Docker 8.1)
  +---> Production image (frankenphp_prod, linux/amd64)
  +---> Build cache (dev/main pushes only; writes ghcr.io/xormania/uxor-cache)
  |
  v
CI result (required)
  |
  +--> [on main push success] --> release.yml: Check install -> Tag & Release
                                    |-> pages.yml: Build latest tag -> Deploy -> Live checks
                                    |-> sync-dev (uxor-release-sync): fast-forward dev or sync/X.Y.Z PR
```

## Branch roles, rulesets, and pull request semantics

Branch rulesets require `CI result`, `Mentions`, and `CodeQL` on `dev`, `work/*` (excluding `work/*--*`), `release/*`,
and `main`, with `main` additionally requiring up-to-date branches, code-owner approval, and `Release checks`. Every
release target runs all verification lanes unconditionally fresh without reusing prior results.

| Branch or event | Target / role | CI scope & verdict name |
|---|---|---|
| `main` | Latest published release (default branch; only same-repo `dev` or `release/X.Y.Z` PRs allowed) | All lanes unconditionally fresh, full 8 Chromium + 6 Firefox + 6 WebKit shards; `CI result` |
| `dev` | Next release and default target for ordinary PRs, Dependabot, and daily schedules | Compared against last successful `dev` push; full 8 Chromium shards when `test-host` runs; `CI result` |
| `type/short-topic` (same-repo push) | Ordinary feature/fix/docs branches created from `dev` | Diffed from merge-base with `dev` (or verified green ancestor on active `work/*` or `release/X.Y.Z`); targeted browser scope when eligible; `CI result` |
| `work/<initiative>` and `work/<initiative>--<slice>` | Long-running multi-release integration branch and its slice branches | `work/*` diffs against `dev`; maintainer slice branches diff against their active `work/*` parent; `CI result` |
| `release/X.Y.Z` | Short-lived hotfix cut from `main` or optional release freeze (deleted after merge) | Pushes run all lanes unconditionally fresh (Chromium-only in `ci.yml`); PR into `main` adds `release-checks.yml` cross-browser Firefox/WebKit; `CI result` + `Release checks` |
| Same-repo `pull_request` | Pull request whose head lives in `xormania/uxor` | Runs `result` with step-level skips (no checkout or verdict) to publish `CI result (push runs separately)` (or `CI result (metadata edit only)` on title/body edits) so the branch push's `CI result` remains the required verdict; base-branch edits (`changes.base != null`) run fresh CI |
| Fork `pull_request` | Pull request from a contributor fork | Runs selected lanes fresh on the proposed merge commit; first-time contributors may require maintainer workflow approval; `CI result` |
| Daily / `engines_only` dispatch | Scheduled `dev` run or manual cross-browser dispatch | Publishes `CI result (daily)` or `CI result (engines only)` so partial/scheduled runs never satisfy required `CI result` |

After `release.yml` tags a release on `main`, its *Sync main into dev* (`sync-dev`) job mints a short-lived token for
the `uxor-release-sync` GitHub App inside the `main`-only `release-sync` environment (listed in `dev`'s ruleset bypass).
It strictly fast-forwards `dev` when possible and opens a checked `sync/X.Y.Z` pull request into `dev` whenever `dev`
has diverged; the App intentionally lacks `workflows: write` permission, so workflow-modifying syncs stop with a clear
manual merge instruction.

## Change-based lane selection

The *Changes* job runs [`tools/ci-changes.sh`](../tools/ci-changes.sh) from the trusted comparison base and feeds its
output into [`tools/ci/plan_lanes.py`](../tools/ci/plan_lanes.py) to plan every fresh lane in `LANES`. Any unclassified
path defaults fail-closed to kit inputs, deletions count at their path, and renames count at both old and new paths.

| Lane (`LANES`) | CI job(s) | Selected when these paths change |
|---|---|---|
| *(always on)* | *Quick checks* (*Tool tests* step) | Every full CI run (security policy, ontology, test inventory, name check, kit archive, recipe contracts/imports, JS duplication, companion policy, Python tool tests) |
| `lint-kit` | *Lint kit* (`locked`, `minimum`) | Kit files (`manifest.json`, recipes, `kit.css`, `kit.js`, `icon.svg`, `.gitattributes`), `test-host/composer.lock` |
| `php` | *Kit PHP and Runtime export* | Recipes (code, manifests, READMEs), `kit.css`, `kit.js`, `test-host/**` (including `test-host/tests/*`, `phpunit.dist.xml`, Mate files), `tests/e2e/lab-pages.json`, `tools/phpstan.neon`, `tools/ci/phpstan/*`, `tools/tests/sync-test-host.sh`, `tools/security-sinks.json`, `tools/kit/*`, `tools/sync-test-host` |
| `static-site` | *Static site* | `website/**`, every `file` listed in [`website/resources/guides.json`](../website/resources/guides.json), `llms.txt`, `tools/companions.json`, `tools/ontology.json`, `tools/lib/kit.py`, `tools/fence_coverage.py`, `tools/build-static.sh`, `tools/ci/{background.py,image_cache.py,with-playwright-browser.sh}`, `tools/kit/*`, `package*.json`, Playwright image pin, recipes (code/manifests/READMEs), `pages.yml`, `release.yml` |
| `runtime-export` | *Kit PHP and Runtime export* | `test-host/` runtime files, recipes (code/manifests/READMEs), `kit.css`, `kit.js`, `tools/build-static.sh`, `tools/fence_coverage.py`, `tools/lib/kit.py`, `tools/kit/*`, `tools/sync-test-host`, `pages.yml`, `release.yml` |
| `fresh-install` | *Fresh install*, *Fresh install (Symfony Docker)* | Shipped kit files (`.gitattributes`, `manifest.json`, `kit.css`, `kit.js`, recipes outside `README.md`/`tests/`), `test-host/compose.yaml`, `test-host/frankenphp/Caddyfile`, `tools/tests/{fresh-install,docker-install,check-fresh-app,install-scenario}.sh`, `tools/tests/live-action.php`, `tools/tests/fixtures/fresh-app/*`, `release.yml` (subject to feature-branch closure scoping below) |
| `contrast` | *Quick checks* (*Contrast* step) | Any Markdown file outside `test-host/` (including all `docs/*`, `CONTRIBUTING.md`, `README.md`, `INSTALL.md`, `CHANGELOG.md`, recipe READMEs), any `<recipe>/templates/**`, `kit.css`, `manifest.json`, `llms.txt`, `website/resources/{guides,recipe-categories}.json`, `tools/contrast/*`, `tools/docs_lint.py`, `tools/icon_lint.py`, `tools/llms_txt.py`, `tools/fence_coverage.py`, `tools/readme_*.py`, `tools/php-surface.php`, `tools/lib/*` |
| `test-host` | *Browser checks* (Chromium) | Recipes (code, manifests, READMEs, `*/tests/*`), `kit.css`, `kit.js`, `manifest.json`, `test-host/` runtime & Docker files (not `test-host/tests/*`), `tests/**` (except `release.*.spec.ts` and `tests/perf/baseline.json`), `playwright.config.ts`, `package*.json`, `tools/playwright-image.json`, `tools/ci/*` (shard/summary/background), `tools/test-host-php`, `tools/kit/*`, `tools/sync-test-host` |
| `workflows` | *Quick checks* (*Workflows* step) | Any `.github/workflows/*.yml`, `tools/release-plan.sh`, `tools/tests/release-plan.sh` |
| `prod-image` | *Production image* | Every entry admitted by `test-host/Dockerfile.dockerignore` (`manifest.json`, `kit.css`, `kit.js`, `LICENSE`, `NOTICE`, recipe `manifest.json`/`README.md`/`templates/`/`assets/`/`src/`/`config/`, test-host runtime & Docker files, `test-host/.gitignore`, `tools/kit/*`, `tools/sync-test-host`), `tools/tests/prod-image.sh`, or any added/removed top-level path |
| `engines` | *Browser checks* (Firefox + WebKit) | `main` pushes, fork PRs targeting `main`, `dev` daily runs, manual `engines` / `engines_only` dispatches, or every `test-host` push when `ENGINES_ON=every-push` |

Shared helper job *Importmap packages* (`importmap`) runs once whenever any of `php`, `runtime-export`, `test-host`, or
`engines` is planned as `run`, sharing a single `importmap-packages` artifact across all consumers. Edits to
`.github/workflows/ci.yml`, `tools/ci-changes.sh`, `tools/ci/plan_lanes.py`, or
`tools/ci/select_browser_tests.py` force **all lanes** to run fresh.

### Comparison-base resolution and fresh release verification

*Changes* reads `tools/ci-changes.sh` and `tools/ci/select_browser_tests.py` from the resolved comparison base
(`$from`), never from the candidate commit, so a pull request cannot weaken its own lane selection; any lane unknown to
that base runs unconditionally.

- **Feature pushes:** compare against the merge-base with `dev`, or walk up to 20 recent green `CI result` push runs on
  an active maintainer `work/<initiative>` parent or `release/X.Y.Z` target to pick the nearest verified ancestor.
- **`dev` pushes & fork PRs:** `dev` compares against its last successful `dev` push (or runs all if none); fork PRs
  use GitHub's target base and run selected lanes fresh on the proposed merge commit.
- **`main`, `release/*`, PRs targeting `main`, and full manual dispatches:** bypass diff narrowing and run **every
  lane unconditionally fresh** (`lint-kit`, `php`, `static-site`, `runtime-export`, `fresh-install`, `contrast`,
  `test-host`, `workflows`, `prod-image`, `importmap`, plus Firefox/WebKit on `main` and fork PRs targeting `main`, and
  fresh Tier 3 + `prod-image` + Firefox/WebKit in `release-checks.yml`). [`tools/security_policy.py`](../tools/security_policy.py)
  forbids artifact-marker reuse (`steps.reuse`) and release skip shortcuts (`run=false`).

Preview lane selection locally: `printf '%s\n' docs/CI.md | bash tools/ci-changes.sh` or
`git diff --name-only --no-renames origin/dev HEAD | bash tools/ci-changes.sh`.

## Targeted and full browser selection

On feature-branch pushes and pull requests, [`tools/ci/select_browser_tests.py`](../tools/ci/select_browser_tests.py)
narrows localized recipe, README, and spec edits from 8 Chromium shards down to 1-3 targeted shards while keeping every
full-suite boundary fail-closed.

```text
git diff --name-status <base>..HEAD
  |
  v
select_browser_tests.py scope (run from trusted <base>)
  |
  +---> [localized recipe / README / spec on feature branch]
  |       |-> plan_lanes.py: mode=targeted, shards=1..3 (<=220s: 1, <=450s: 2, <=650s: 3)
  |       |-> Browser checks: playwright --list -> select_browser_tests.py filter
  |       |-> fail closed if any changed recipe/spec matches 0 tests
  |       |-> shard_plan.py + verify (exact --test-list parity)
  |
  +---> [dev / main / release/* / PR->main / daily / dispatch / engines / foundational / shared / >650s]
          |-> plan_lanes.py: mode=full, shards=8 (CHROMIUM_SHARDS)
          |-> Browser checks: playwright --list -> shard_plan.py + verify (all tests)

Same scope engine locally: ./tools/check --changed
```

- **2-layer reverse dependency graph:** `select_browser_tests.py` builds the dependency graph across all recipes from
  five sources: `manifest.json` recipe dependencies, Twig tags/components/filters (`<twig:...>`,
  `extends`/`include`/`use`/`embed`/`form_theme`, `uxor_*`, `data-controller`), JavaScript imports and `uxor-*`
  controller references, PHP `App\UXor\*` references, and 1-hop README preview references. README preview references
  are terminal 1-hop sinks so changing a small component used in another recipe's README tests both previews without
  expanding into unrelated code dependents.
- **Unconditional full-suite triggers (8 Chromium shards):** `dev`, `main`, `release/*`, PRs targeting `main`,
  `daily`/`dispatch`/`engines` runs; foundational recipes (`theme`, `layouts`, `theme-toggle`, `attributes`); any
  `<recipe>/assets/styles/*.css` (globally imported in `toolkit-fixtures.css`); shared files (`test-host/**`,
  `tools/**`, `.github/**`, `tests/e2e/fixtures.ts`, `kit.css`, `kit.js`, `manifest.json`, `playwright.config.ts`,
  `package*.json`); added or deleted recipes/specs; or any targeted selection exceeding the 3-shard budget (`650s`
  recorded serial time).
- **Zero-test fail-closed guard:** inside *Browser checks*, `select_browser_tests.py filter` filters `all.json` into
  `selected.json` covering matching `a11y.spec.ts` URLs, `examples.spec.ts` / `fit.spec.ts` recipe prefixes,
  `lab.value-matrix.spec.ts` describe groups, `<recipe>/tests/*.spec.ts`, `baselines.spec.ts`, `hostile-props.spec.ts`,
  and `smoke.spec.ts`. If any changed recipe or spec matches zero tests, `filter` exits 1 rather than silently passing.
- **Feature-branch `fresh-install` closure scoping:** `select_browser_tests.py` parses
  `tools/tests/install-scenario.sh`, `fresh-install.sh`, and `docker-install.sh` fail-closed to compute the transitive
  set of recipes those scripts install. On feature branches only, edits confined to non-manifest files of recipes
  strictly outside that installed closure skip `fresh-install` and `docker-install`. Both jobs remain unconditional on
  `dev`, `main`, `release/*`, PRs targeting `main`, daily runs, and any `manifest.json` or install-script change.

## Reproducing CI locally

Run `./tools/check` for all fast static checks and Python tool unit tests without Node.js, or `./tools/check --changed`
to mirror CI's exact lane selection and targeted Playwright scope locally.

```sh
./tools/check                       # all 18 fast static checks + isolated Python tool tests (zero Node.js)
./tools/check --fast                # 18 fast static checks only (skip unittest suite)
./tools/check --changed             # classify diff vs origin/dev and print matching commands + targeted Playwright hint
./tools/check --changed --run       # print commands and execute selected static checks + tool tests
./tools/check --changed --committed # inspect <base>..HEAD only (ignore working-tree edits)
./tools/check --base <ref>          # override comparison base for --changed and readme-pairing
```

For heavier lanes that need PHP, Docker, or Playwright, `./tools/check --changed` prints the exact commands for your
diff. Core lane commands from the repository root:

```sh
# Kit PHP: dash-safe PHP syntax lint, Composer validate, sync parity, Twig syntax, PHPUnit, PHPStan
{ git ls-files -z '*.php' ':(exclude)website/**'; git ls-files -z test-host/bin/console test-host/bin/phpunit tools/sync-test-host; } | xargs -0 -n1 php -l -f
(cd test-host && composer validate --no-check-publish --strict)
php tools/sync-test-host && (cd test-host && php bin/console tailwind:build)
bash tools/tests/sync-test-host.sh
(cd test-host && dirs=(templates); for m in ../*/manifest.json; do d="${m%/manifest.json}/templates"; [ -d "$d" ] && dirs+=("$d"); done; php bin/console lint:twig "${dirs[@]}")
(cd test-host && CREATE_SNAPSHOTS=false bin/phpunit)
dirs=(); for m in */manifest.json; do [ -d "${m%/manifest.json}/src" ] && dirs+=("${m%/manifest.json}/src"); done
phpstan analyse -c tools/phpstan.neon --autoload-file=test-host/vendor/autoload.php -- "${dirs[@]}" test-host/src/DataTable test-host/tests

# Lint kit (git archive exports committed files only: commit first)
tmp=$(mktemp -d) && git archive HEAD | tar -x -C "$tmp" && test-host/vendor/bin/ux-toolkit-kit-lint "$tmp" && rm -rf "$tmp"

# Static site & Runtime export
(cd website && composer install && vendor/bin/phpunit)
tools/build-static.sh _site/uxor --website-only --base-path=/uxor
WEBSITE_OUTPUT="$PWD/_site/uxor" npx playwright test --config=website/playwright.config.ts
tools/build-static.sh _site --runtime-only --base-path=/uxor  # delete test-host/public/assets/ afterwards

# Browser checks (against running Docker test host, Xdebug off)
node --test 'tests/e2e/*.test.mjs'
TEST_HOST_URL=https://localhost npx playwright test --project=smoke --project=examples --workers=2

# Workflows, Fresh install, Production image
actionlint && bash tools/tests/release-plan.sh && tools/release-plan.sh --dry-run --ref origin/main
tools/tests/fresh-install.sh
docker buildx build --platform linux/amd64 --target frankenphp_prod --load -t uxor-test-host-prod -f test-host/Dockerfile .
tools/tests/prod-image.sh uxor-test-host-prod
```

## Core CI jobs, shards, caches, and worker budget

Each CI job isolates its runtime dependencies, runs deterministic checks before slower suites, and reports per-step
outcomes without short-circuiting downstream diagnostics.

### Quick checks

*Quick checks* combines *Workflows*, *Tool tests* (always on), and *Contrast* on one PHP 8.4 runner with zero Node.js.
Steps run in order — *Workflows* (`actionlint`, `tools/release-plan.sh --dry-run`, `tools/tests/release-plan.sh`), then
*Tool tests* (security policy, inventory, names, ontology, archive, contracts, imports, JS duplication, companions,
Python `unittest`), then *Contrast* (contrast pairs, `llms_txt.py --check`, `docs_lint.py`, `icon_lint.py`,
`fence_coverage.py`, `readme_versions.py`, `readme_pairing.py`) — each preceded by a clean-tree guard (`git status` /
`git diff --quiet HEAD`) and running with `!cancelled()` so *CI result* inspects every per-lane output independently.

### Kit PHP and Lint kit

*Kit PHP and Runtime export* (`php` job) runs both the `php` and `runtime-export` lanes on one `ubuntu-24.04-arm`
runner sharing checkout, PHP 8.4, the `importmap-packages` artifact, `composer install`, and the Tailwind CLI binary,
while publishing independent per-lane `php` and `runtime-export` outputs to `CI result`. Within the `php` lane,
deterministic checks run ahead of PHPUnit (`!cancelled()` after `test-host` installs so all failures report together):

1. **Syntax & Composer:** `php -l -f` on tracked PHP outside `website/` plus extensionless scripts
   (`test-host/bin/console`, `test-host/bin/phpunit`, `tools/sync-test-host`), then `composer validate --no-check-publish --strict`.
2. **Install, parity & Twig:** `tools/sync-test-host`, `composer install`, `tailwind:build`, `vendor/bin/mate discover`
   diff check, `tools/tests/sync-test-host.sh` parity check, and `bin/console lint:twig` across `test-host/templates`
   and every `<recipe>/templates`.
3. **PHPUnit & PHPStan:** `CREATE_SNAPSHOTS=false bin/phpunit`, and PHPStan level 8 (`tools/phpstan.neon`, installed
   from `tools/ci/phpstan/composer.lock`) across recipe `src/`, `test-host/src/DataTable`, and `test-host/tests`.
4. **Runtime export (`runtime-export` lane):** verifies `git diff --quiet HEAD --` before running
   `tools/build-static.sh _site --runtime-only --base-path=/uxor` so `php` steps cannot pollute the exported previews,
   and verifies every README light/dark preview.

*Lint kit* lints `git archive HEAD` (honoring `.gitattributes` `export-ignore`) on one `ubuntu-24.04-arm` runner in
isolated scratch directories against both `locked` (the `symfony/ux-toolkit` version in `test-host/composer.lock`) and
`minimum` (`UX_TOOLKIT_MINIMUM_VERSION: 3.8.0`). Any unexpected top-level directory remaining in the archive fails the
lint.

### Browsers and shard balance

*Toolkit browser verification* runs Chromium (`--project=smoke --project=examples`) in 1-3 targeted shards on eligible
feature branches or `CHROMIUM_SHARDS` (8) full shards; *Cross-browser verification* runs Firefox and WebKit (`-firefox`,
`-webkit`) in 6 shards each. Browser shards wait for the single *Importmap packages*
artifact using bounded backoff in [`tools/ci/wait_for_job.py`](../tools/ci/wait_for_job.py) (3-15 s intervals,
60-request cap, rate-limit aware).

- **Duration-balanced sharding ([`tools/ci/shard_plan.py`](../tools/ci/shard_plan.py)):** rather than Playwright's
  count-based `--shard=N/M`, each shard runs `--list --reporter=json`, assigns recorded durations from
  `tests/shard-timings.json`, packs tests longest-first (greedy LPT) into balanced `--test-list` files, and runs a
  `verify` pass proving every test appears in exactly one shard. Serial files, prefix-colliding titles, and unnameable
  titles stay grouped as whole files; if fewer than half of listed tests have timings, all shards fall back uniformly
  to `--shard=N/M`. Refresh timings from a green run with:

```sh
gh run download <run-id> --pattern 'playwright-results-*' --dir /tmp/shards
python3 -I -S -B tools/ci/shard_plan.py timings --shards /tmp/shards --previous tests/shard-timings.json --out tests/shard-timings.json
```

- **Worker budget:** each CI browser shard runs `--workers=2` on GitHub's 4-vCPU `ubuntu-24.04` runners, leaving CPU
  headroom for the containerized FrankenPHP test host and Playwright browser server on the same VM, with
  `XDEBUG_MODE: 'off'` and `PW_DIRECT_NETWORK=1`.
- **Engine schedule (`ENGINES_ON: daily`):** Chromium runs on every push selecting `test-host`. Firefox and WebKit run
  fresh on `dev`'s daily run (opening/updating/closing the `engines` issue on failure/recovery), on `main` pushes, on
  fork PRs targeting `main`, on manual `engines` / `engines_only` dispatches, and inside `release-checks.yml` on every
  PR targeting `main`. `ci.yml` keeps `release/*` branch pushes Chromium-only. Setting `ENGINES_ON: every-push` runs
  all three engines on every push.
- **Temporary Firefox override:** [`tools/ci/firefox-override.json`](../tools/ci/firefox-override.json) and
  [`tools/ci/firefox-override.sh`](../tools/ci/firefox-override.sh) install Firefox r1575 inside the pinned Playwright
  1.65.1 image on Firefox lanes (and managed local Firefox runs) to avoid an upstream r1572 content-process crash.

### Build cache and static outputs

- **Runner topology (`ubuntu-24.04-arm` vs. `ubuntu-24.04`):** architecture-independent PHP, Python, shell, and API
  jobs run on `ubuntu-24.04-arm` (`ci.yml`: `start`, `changes`, `lint-kit`, `importmap`, `php` [*Kit PHP and Runtime
  export*], `fresh-install`, `result`, `engines-issue`; all jobs in `audit.yml` and `metadata.yml`; `monthly.yml`:
  `start`, `eligible`, `php`, `report`; `release-checks.yml`: `start`, `changed`, `release-plan`, `complete`,
  `verdict`, `issue`; `release.yml`: `release`, `sync-dev`). Jobs with pinned x86_64 binaries, `linux/amd64` Docker
  builds, or Playwright browsers stay on `ubuntu-24.04` (`ci.yml`: `quick`, `static-site`, `docker-install`,
  `prod-image`, `cache`, `test-host`; `release-checks.yml`: `checks`, `engines`, `prod-image`; `monthly.yml`:
  `browsers`; `release.yml`: `check`; `codeql.yml`; `pages.yml`; `refresh-images.yml`).
- **Build cache, prebuilt dev image & Playwright mirror:** `ghcr.io/xormania/uxor-cache` is written only by `ci.yml`'s
  *Build cache* job (on `dev`/`main` pushes, job-scoped `packages: write`) and read by PRs, `release-checks.yml`, and
  `monthly.yml` ([`tools/tests/test_workflow_cache.py`](../tools/tests/test_workflow_cache.py),
  [`tools/tests/test_image_cache.py`](../tools/tests/test_image_cache.py)). Alongside the `:dev`/`:main` BuildKit
  layer cache, [`tools/ci/image_cache.py`](../tools/ci/image_cache.py) publishes:
  1. a content-addressed `linux/amd64` prebuilt `frankenphp_dev` image (`ghcr.io/xormania/uxor-cache:dev-<16-hex>`,
     hashed over `test-host/Dockerfile`, `test-host/compose.yaml`, `test-host/compose.override.yaml`, and
     `test-host/frankenphp/**`) that non-release `ci.yml` browser shards and `monthly.yml` pull as `app-php-dev`
     (skipping Buildx setup and `bake --load` on hit, falling back to local build on miss; `main`, `release/*`, PRs
     targeting `main`, and `release-checks.yml` always build locally);
  2. a digest-verified mirror of the pinned Playwright image (`ghcr.io/xormania/uxor-cache:playwright-<short12>`) that
     all browser jobs (`ci.yml`, `release-checks.yml`, `monthly.yml`, and `tools/ci/with-playwright-browser.sh`) pull
     in the background via [`tools/ci/background.py`](../tools/ci/background.py) with 2-attempt pinned MCR fallback.
  Browser servers bind-mount local `node_modules` read-only (`node /opt/browser/node_modules/playwright/cli.js
  run-server`) instead of running `npx -y`.
- **Static site & Runtime export:** *Static site* checks `website/` PHP syntax, runs `website/vendor/bin/phpunit`,
  builds with `tools/build-static.sh _site --website-only --base-path=/uxor`, verifies `fence_coverage.py --site` and
  all five discovery files (`sitemap.xml`, `robots.txt`, `llms.txt`, `llms-full.txt`, `recipes.json`), and runs
  `website/tests/browser/website.spec.ts`. *Runtime export* runs inside *Kit PHP and Runtime export* (`php` job) using
  the shared `importmap-packages` artifact and Tailwind build.
- **Production image:** builds `test-host/Dockerfile` (`target: frankenphp_prod`, `linux/amd64`, repo-root context
  filtered by `test-host/Dockerfile.dockerignore`) and runs [`tools/tests/prod-image.sh`](../tools/tests/prod-image.sh)
  ([`tools/tests/test_prod_image_workflow.py`](../tools/tests/test_prod_image_workflow.py) enforces three-way parity
  with `Dockerfile.dockerignore` and `tools/ci-changes.sh`).
- **CI result verdict:** stays active at job level on `pull_request` events (`if: always() && github.event_name !=
  'schedule'` on `ubuntu-24.04-arm`) so GitHub evaluates its dynamic check name cleanly instead of displaying the raw
  expression string on skipped jobs. On same-repository and title/body-only `pull_request` runs, step-level guards skip
  `actions/checkout` and `plan_lanes.py verdict` and run only a lightweight `skipped-note` summary step, publishing
  `CI result (push runs separately)` or `CI result (metadata edit only)`. On full runs, `tools/ci/plan_lanes.py
  verdict` requires every planned `run` lane (including *Quick checks*' individual outputs, *Kit PHP and Runtime
  export*'s independent `php` and `runtime-export` outputs, and both *Fresh install* jobs) to succeed and every `skip`
  lane to stay skipped; `daily` and `engines_only` dispatches publish distinct verdict names so they can never satisfy
  required `CI result`.

## Locked and moving lanes

Some CI lanes test locked versions for determinism while others intentionally resolve current upstream releases to catch
what a new user hits today. Check resolved dependency versions in a moving lane's log before assuming a kit regression.

| Job | Fixed / pinned inputs | Moving inputs (resolved per run) |
|---|---|---|
| *Quick checks* | PHP 8.4 (`PHP_VERSION`), actionlint & ShellCheck by version + SHA-256 | PHP 8.4 patch release |
| *Importmap packages* | `test-host/importmap.php`, `test-host/composer.lock` | CDN download (3 attempts; shared as artifact) |
| *Kit PHP and Runtime export* | `test-host/composer.lock`, PHP 8.4, `tools/ci/phpstan/composer.lock` | PHP 8.4 patch release |
| *Static site* | `website/composer.lock`, `package-lock.json`, pinned Playwright image digest | PHP 8.4 and Node 26 patch releases |
| *Browser checks* | `test-host/composer.lock`, `importmap.php`, `package-lock.json`, Playwright image digest, `test-host/Dockerfile` base digests | Debian packages & PHP extensions when build cache misses |
| *Lint kit* | `locked`: `test-host/composer.lock` Toolkit version; `minimum`: `UX_TOOLKIT_MINIMUM_VERSION` (`3.8.0`) | Transitive Toolkit dependencies |
| *Fresh install* (skeleton & Docker) | `UX_TOOLKIT_MINIMUM_VERSION` (`3.8.0`), Symfony Docker template commit | Symfony 7.4.\* / 8.1.\*, FrankenPHP template image, Composer packages |

### Dependency audits, image pins, CodeQL, and Metadata

- **Audits ([`.github/workflows/audit.yml`](../.github/workflows/audit.yml)):** runs weekly Monday on `dev` (via *Start
  on dev*), manually, and on lockfile/importmap PRs (checking only the affected project on PRs; all on workflow edits).
  Runs `npm audit --package-lock-only` (`package-lock.json`), `composer audit --locked` (`website/`, `test-host/`,
  `tools/ci/phpstan/`), and `bin/console importmap:audit` (`test-host/importmap.php`, installing `--no-scripts` and
  passing `AUDIT_GITHUB_TOKEN` only to a temporary `api.github.com`-scoped client removed on step exit; GitHub returns
  up to 30 advisories per default page; a separate non-failing `importmap:outdated` step reports newer versions vs.
  unreachable registries; guarded by [`tools/tests/test_importmap_audit.py`](../tools/tests/test_importmap_audit.py)).
- **Image pin refreshes ([`.github/workflows/refresh-images.yml`](../.github/workflows/refresh-images.yml)):** checks
  `tools/playwright-image.json` daily from `main` (reading `dev` as data) and opens a pin PR via
  `UXOR_IMAGE_REFRESH_APP_CLIENT_ID` and the `main`-only `image-refresh` secret `UXOR_IMAGE_REFRESH_APP_PRIVATE_KEY`
  (or records a summary without the App). Dependabot updates run monthly against `dev` (7-day cooldown; security updates
  immediate).
- **CodeQL & Metadata:** [`.github/workflows/codeql.yml`](../.github/workflows/codeql.yml) scans `actions`,
  `javascript-typescript`, and `python` on `main`/`dev` pushes, every PR, and weekly Tuesdays with no `paths:` filter
  (required by branch rulesets). [`.github/workflows/metadata.yml`](../.github/workflows/metadata.yml) runs required
  *Mentions* on PR titles, descriptions, and new commits (verifying Dependabot exemptions via GitHub's merged-PR API).

## Release checks, monthly reports, releases, and GitHub Pages

Four specialized workflows handle Tier 3 release verification, monthly code coverage/mutation/timing reports, tag and
GitHub Release publication, and GitHub Pages deployment.

### Release checks workflow

[`.github/workflows/release-checks.yml`](../.github/workflows/release-checks.yml) runs on every pull request targeting
`main`, daily on `dev` (via *Start on dev*), and on manual dispatch, always fresh against the immutable triggering SHA
(`release-checks-target/` verified against `github.sha`, while runner/evidence tools run from `github.workflow_sha`):

- *What to check* rejects PRs targeting `main` unless head is same-repository `dev` or `release/X.Y.Z`.
- *Release plan and companions* runs in parallel (`tools/release-plan.sh --dry-run` with `--expect-new` for `dev` or
  `--expect X.Y.Z` for `release/X.Y.Z`, plus `python3 -I -S -B tools/check_companions.py --live`) so draft release PRs
  still receive full test feedback while gating the verdict.
- *Release suite* splits Tier 3 across three parallel Chromium lanes (`release` at 1 worker for timings, long-session,
  fuzzing, and randomized PHPUnit properties; `dark` at 2 workers; and `harsh` at 3 workers), verified by
  [`tools/ci/release_checks.py`](../tools/ci/release_checks.py) and [`tools/ci/release_evidence.py`](../tools/ci/release_evidence.py)
  (deriving the expected contract independently from `RELEASE_LANE` and uploading `release-checks-{results,report}-<lane>`).
- *Cross-browser verification* (6 Firefox + 6 WebKit shards on PRs into `main`), *Production image* (`frankenphp_prod`
  fresh), and *Complete release suite* (gated at job level on manual `workflow_dispatch` with `record=true`, publishing
  `release-baseline` after verifying `HARNESS` in [`tools/ci/release_timings.py`](../tools/ci/release_timings.py)).
- *Release checks* (required on `main`; daily/manual runs publish `Release checks (daily)` / `Release checks (manual)`)
  gates on every required job; daily failures manage the `release-checks` issue, and daily fixes take effect once merged
  to `dev`. For Tier 3 test mechanics, seed replay, and local runs, see [Testing patterns — Release checks](TESTING.md#release-checks).

### Monthly reports

[`.github/workflows/monthly.yml`](../.github/workflows/monthly.yml) runs report-only quality telemetry on the 3rd of each
month on `dev` (via *Start on dev*), on ready-for-review release PRs into `main` (compared against the last green `dev`
run), and on manual dispatch (checking the branch it starts from, 90-day artifact retention):

- *PHP coverage and mutants:* PCOV line/method coverage and Infection MSI / surviving mutants scoped to recipe `src/`
  via [`tools/monthly/php-scope.php`](../tools/monthly/php-scope.php).
- *Browsers:* 6 Chromium V8 JS-coverage shards (`JS_COVERAGE`, mapped to `<recipe>/assets/controllers/*.js` and
  `<recipe>/assets/lib/*.js` via `tools/monthly/js_coverage.py`), 6 Firefox + 6 WebKit `@screenshot` diff shards
  (`PW_SCREENSHOTS=all`, no retries), and 1 Chromium timing shard running `counts.spec.ts` 5 times (`PW_TIMINGS`).
- *Monthly report:* merges shards into `trends.md` / `monthly.json` against the last green run on the same ref (missing
  or empty reports fail loudly instead of printing 0%).

Run locally (outputs land in gitignored `coverage/`; clear `coverage/js/raw/` between runs):

```sh
php tools/monthly/php-scope.php coverage/php
(cd test-host && CREATE_SNAPSHOTS=false bin/phpunit --configuration ../coverage/php/phpunit.xml --coverage-clover ../coverage/php/clover.xml)
python3 -I -S -B tools/monthly/php_coverage.py --out coverage/php coverage/php/clover.xml
(cd test-host && php /path/to/infection.phar --configuration=../coverage/php/infection.json5 --threads=max)
python3 -I -S -B tools/monthly/infection.py --out coverage/php coverage/php/infection/infection.json
JS_COVERAGE="$PWD/coverage/js/raw" TEST_HOST_URL=https://localhost npx playwright test --project=smoke --project=examples
python3 -I -S -B tools/monthly/js_coverage.py --out coverage/js coverage/js/raw
python3 -I -S -B tools/monthly/trends.py --out coverage/trends --php coverage/php/php-coverage.json \
    --infection coverage/php/infection-summary.json --js coverage/js/js-coverage.json
```

### Release publication and GitHub Pages

Once `CI` succeeds on `main`, [`.github/workflows/release.yml`](../.github/workflows/release.yml) runs four jobs:

1. *Check the new version's install* (read-only): finds untagged `## [X.Y.Z]` headings in `CHANGELOG.md`, validates
   commits via [`tools/release-plan.sh`](../tools/release-plan.sh), and tests the newest untagged merge commit in a
   fresh Symfony Docker app (`tools/tests/docker-install.sh`).
2. *Tag and publish new versions* (`contents: write`, concurrency `release`): re-runs `tools/release-plan.sh` from
   `main`, tags `X.Y.Z`, and publishes the *Latest* GitHub Release (plus best-effort non-Latest Releases for older tags).
3. *Publish documentation* (calls [`.github/workflows/pages.yml`](../.github/workflows/pages.yml)): resolves GitHub's
   latest stable non-prerelease tag from the Releases API alone (no input picks the checkout), builds that tag commit
   with `tools/build-static.sh _site --base-path="/${GITHUB_REPOSITORY#*/}" --release-from-tags --branch=main`, writes
   `release.json`, re-verifies freshness before deploying (`github-pages`), and probes the live site (`release.json`,
   `recipes.json`, canonical URLs for `/`, `/r/button/`, and every guide in `website/resources/guides.json`
   (`/install/`, `/docs/`, `/application-testing/`, `/changelog/`, `/contributing/`, `/ci/`, `/testing/`,
   `/agent-assurance/`), `/preview/button/default/light/`, `sitemap.xml`, `robots.txt`, `llms.txt`, `llms-full.txt`,
   and `r/button.md`).
4. *Sync main into dev* (`release-sync` environment): fast-forwards `dev` or opens `sync/X.Y.Z`.

## Diagnosing CI failures

Start from the workflow's *Summary* page before diving into raw logs: *Changes* lists why every lane ran, *Quick checks*
lists per-step outcomes, and each browser shard finishes with
[`tools/ci/playwright_summary.py`](../tools/ci/playwright_summary.py).

- **Playwright summary & artifacts:** browser shards run with `retries: 1` and summarize failed and retry-recovered
  flaky tests as `[project] file:line › title` (remapping recipe specs to `<recipe>/tests/*.spec.ts`), runtime versions,
  and slowest tests/files (`durations.json`; unknown attempt times show as `>=`). GitHub caps annotations at 10 per kind
  per step, so read the job summary for the full list. `playwright-results-<browser>-<shard>` (30 days) holds
  `results.json`, `summary.md`, `failed-attempts.json`, `durations.json`, and `shard-plan.json`;
  `playwright-report-<browser>-<shard>` (7 days) keeps traces on failures or flakes. `playwright_summary.py` exits `0`
  when a report parsed (Playwright's exit code decides pass/fail), `2` missing report, `3` invalid report, `4` setup
  failure (*tests not reached*). Run locally after `CI=1 npx playwright test` with
  `python3 -I -S -B tools/ci/playwright_summary.py`.
- **Browser profiler traces:** for local browser debugging with Symfony profiler correlation, use
  `npm run test:e2e:diagnostics -- <spec>` ([Browser request profiles](TESTING.md#browser-request-profiles)).

| Failing job or check | Where to read the cause | Local reproduction |
|---|---|---|
| *Quick checks* (*Tool tests* / *Contrast*) | Job summary step table & failed check log | `./tools/check` (or `./tools/check --fast`) |
| *Quick checks* (*Workflows*) | `actionlint` or `release-plan.sh` output | `actionlint && bash tools/tests/release-plan.sh` |
| *Lint kit* (`locked` / `minimum`) | Kit lint output on exported archive | Commit first, then export `git archive HEAD` and run `ux-toolkit-kit-lint` |
| *Kit PHP and Runtime export* | Separate Syntax, Twig, Mate, Sync, PHPUnit, PHPStan, and Runtime export steps | `./tools/check --changed` `[php]` / `[runtime-export]` blocks |
| *Static site* | Website PHPUnit, `fence_coverage.py --site`, or `website.spec.ts` | `(cd website && vendor/bin/phpunit)` and `tools/build-static.sh _site --website-only --base-path=/uxor` |
| *Browser checks* | *Playwright summary*, `failed-attempts.json`, `trace.zip` | `TEST_HOST_URL=https://localhost npx playwright test <spec> --project=smoke --workers=2` |
| *Fresh install* / *Production image* | Resolved versions in log (`ok: Symfony ...`) or `prod-image.sh` step | `tools/tests/fresh-install.sh` or `tools/tests/prod-image.sh` |
| *Metadata* (*Mentions*) | Redacted surface name (`pull-request-title`, `commit <sha>`) | `python3 -I -S -B tools/check_github_mentions.py --redact --allow-file .github/mention-allowlist --ai-credits-file .github/ai-credits --commit HEAD` |

## Naming standard and changing CI lanes safely

Workflow, job, matrix, step, and test names follow the [CI and test naming standard](../CONTRIBUTING.md#ci-and-test-names),
and any change to workflows or lane plumbing must preserve fail-closed trust boundaries enforced by
[`tools/security_policy.py`](../tools/security_policy.py) and `.github/CODEOWNERS`.

When adding, renaming, or removing a CI lane, update all consumers together in one change:

1. [`tools/ci-changes.sh`](../tools/ci-changes.sh) (path classification) and
   [`tools/tests/ci-changes.sh`](../tools/tests/ci-changes.sh) (positive and negative cases), plus
   [`tools/tests/test_ci_changes_audit.py`](../tools/tests/test_ci_changes_audit.py) if browser-lane allowlists change.
2. `LANES` and verdict evaluation in [`tools/ci/plan_lanes.py`](../tools/ci/plan_lanes.py) and
   [`tools/tests/test_plan_lanes.py`](../tools/tests/test_plan_lanes.py).
3. Job definitions and outputs in [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) (plus `monthly.yml` /
   `tools/monthly/trends.py` for browser lanes).
4. Local command mappings in [`tools/check`](../tools/check) and
   [`tools/tests/test_check.py`](../tools/tests/test_check.py), and this reference (`docs/CI.md`).
5. Run `python3 -I -S -B tools/security_policy.py`, `shellcheck -x tools/ci-changes.sh tools/tests/ci-changes.sh`,
   `actionlint`, and `./tools/check` before pushing. Every workflow edit must keep actions SHA-pinned,
   `persist-credentials: false` on every checkout, read-only top-level permissions, `env:` for untrusted expressions,
   and no `actions/setup-node` outside `SETUP_NODE_JOBS` (see [Agent assurance](AGENT-ASSURANCE.md)).
