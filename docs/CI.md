# CI and workflows

This guide is the canonical reference for UXor's GitHub Actions workflows, change-based lane selection, targeted
browser execution, caching, audits, release checks, and local CI reproduction. For local setup and pull request policy,
see [Contributing to UXor](../CONTRIBUTING.md); for Playwright and PHPUnit testing patterns, see
[Testing patterns](TESTING.md).

## Workflow overview

UXor runs ten GitHub Actions workflows under `.github/workflows/`, each with read-only top-level permissions
(`contents: read`), commit-SHA-pinned actions, and job-scoped writes only where reviewed by
[`tools/security_policy.py`](../tools/security_policy.py). Every scheduled workflow runs its cron trigger on the default
branch (`main`) and dispatches actual checks against `dev` via a *Start on dev* job so failures appear where fixes land.

| Workflow | File | Triggers | Required check / Role |
|---|---|---|---|
| *CI* | [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) | Branch `push`, fork `pull_request` (and base-branch `edited`), daily schedule (`29 5 * * *` -> `dev`), manual | Publishes required `CI result` (plus distinct daily/engines-only/skipped verdicts) |
| *Release checks* | [`.github/workflows/release-checks.yml`](../.github/workflows/release-checks.yml) | `pull_request` to `main`, daily schedule -> `dev`, manual | Publishes `Release checks` required on `main` (Tier 3 suite, cross-browser, release plan, live companions) |
| *Release* | [`.github/workflows/release.yml`](../.github/workflows/release.yml) | `workflow_run` after `CI` succeeds on `main`, manual on `main` | Verifies fresh Docker install, tags `X.Y.Z`, publishes GitHub Release, calls `pages.yml`, syncs `main` into `dev` |
| *Pages* | [`.github/workflows/pages.yml`](../.github/workflows/pages.yml) | `workflow_call` from `release.yml`, manual on `main` | Builds the latest published non-prerelease tag, deploys to GitHub Pages, and verifies live URLs |
| *Audit* | [`.github/workflows/audit.yml`](../.github/workflows/audit.yml) | Weekly Monday (`17 6 * * 1` -> `dev`), lockfile/importmap `pull_request`, manual | Runs `npm audit --package-lock-only`, `composer audit --locked`, and `bin/console importmap:audit` |
| *CodeQL* | [`.github/workflows/codeql.yml`](../.github/workflows/codeql.yml) | `push` (`main`, `dev`), all `pull_request`, weekly Tuesday, manual | Required `CodeQL` scanning for `actions`, `javascript-typescript`, and `python` (no `paths:` filter so rulesets always receive a result) |
| *Metadata* | [`.github/workflows/metadata.yml`](../.github/workflows/metadata.yml) | `pull_request` (`opened`, `edited`, `reopened`, `synchronize`) | Required `Mentions` check verifying PR title, description, and commits via [`tools/check_github_mentions.py`](../tools/check_github_mentions.py) |
| *Monthly* | [`.github/workflows/monthly.yml`](../.github/workflows/monthly.yml) | Monthly on the 3rd -> `dev`, ready-for-review release PRs to `main`, manual | Report-only PHP coverage/Infection mutants, JS controller coverage, cross-browser screenshot diffs, interaction timings, trends |
| *Refresh image pins* | [`.github/workflows/refresh-images.yml`](../.github/workflows/refresh-images.yml) | Daily schedule (`13 0 * * *`), manual | Reads `dev` as data from `main` to check `config/ci/playwright-image.json` and opens a pin PR via the `image-refresh` App |
| *Test change review* | [`.github/workflows/test-review.yml`](../.github/workflows/test-review.yml) | Manual on `main` | Optional TypeSafe comparison of two public test descriptions |

To review a moved test, choose **Actions → Test change review → Run workflow** on `main`. Supply a
[versioned TypeSafe model ID](https://docs.typesafe.ai/models) and four short descriptions. For each version
of the test, describe the fixture state and actions in one field and the required outcome in the other.
Each field accepts up to 500 characters. Use public information only. The inputs can appear in Actions
logs and are sent to TypeSafe. Leave out logs, personal information and private code.

For example, compare a warm asset export that contains retired files with a clean export. Both can produce
the expected output. Only the warm run proves that the exporter leaves retired files behind.
Each request asks one question. The setup and outcome questions each receive only their two corresponding
fields. The evidence question needs all four to identify missing context. Three runs make nine requests
for the same pair. The summary shows the model ID and each answer. If the requests take longer
than two minutes in total, the job stops without publishing partial results. Check differences
against the tests themselves. Agreement does not establish coverage.

This workflow has no checkout, job token permissions or pull request trigger. Only its one step uses
the configured `TYPESAFE_API_KEY` binding. No contributor setup is needed. Review results are independent
of the required checks, browser selection and release decisions.

```text
Push / Fork PR / Daily
  |
  v
ci.yml: Changes (ci-changes.sh + select_browser_tests.py + plan_lanes.py)
  |
  +---> Quick checks (Tool tests always; Contrast & Workflows when selected)
  +---> Lint kit (locked + minimum)
  +---> Importmap packages ---> Kit PHP and Runtime export / Browser checks (1-3 targeted or 8 full Chromium; + 6x Firefox & WebKit)
  +---> Static site (website PHPUnit + build; + website.spec.ts when static-site-browser=run)
  +---> Fresh install (Symfony 7.4 skeleton) & Fresh install (Symfony Docker 8.1)
  +---> Build cache (dev/main pushes only; writes ghcr.io/minspec/uxor-cache)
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
| `dev` | Next release and default target for ordinary PRs, Dependabot, and daily schedules | Compared against last successful `dev` push; targeted browser scope and `fresh-install` closure skipping when a green comparison base exists (full 8 shards if none or on daily runs); `CI result` |
| `type/short-topic` (same-repo push) | Ordinary feature/fix/docs branches created from `dev` | Diffed from merge-base with `dev` (or verified green ancestor on active `work/*` or `release/X.Y.Z`). Follow-up pushes to open PRs into `dev` can skip verified checks with unchanged inputs. Targeted browser scope when eligible. `CI result` |
| `work/<initiative>` and `work/<initiative>--<slice>` | Long-running multi-release integration branch and its slice branches | `work/*` diffs against `dev`; maintainer slice branches diff against their active `work/*` parent; `CI result` |
| `release/X.Y.Z` | Short-lived hotfix cut from `main` or optional release freeze (deleted after merge) | Pushes run all lanes unconditionally fresh (Chromium-only in `ci.yml`); PR into `main` adds `release-checks.yml` cross-browser Firefox/WebKit; `CI result` + `Release checks` |
| Same-repo `pull_request` | Pull request whose head lives in `minspec/uxor` | Runs `result` with step-level skips (no checkout or verdict) to publish `CI result (push runs separately)` (or `CI result (metadata edit only)` on title/body edits) so the branch push's `CI result` remains the required verdict; base-branch edits (`changes.base != null`) run fresh CI |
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
| *(always on)* | *Quick checks* (*Tool tests* step) | Every full CI run (security policy, ontology, test inventory, name check, kit archive, recipe contracts/imports, JS duplication, companion policy, parallel isolated Python tool tests via `tools/ci/run_python_tests.py`) |
| `lint-kit` | *Lint kit* (`locked`, `minimum`) | Kit files (`manifest.json`, recipes, `kit.css`, `kit.js`, `icon.svg`, `.gitattributes`), `test-host/composer.lock` |
| `php` | *Kit PHP and Runtime export* | PHP files outside `website/` (syntax), recipes (code, manifests, READMEs), `kit.css`, `kit.js`, `test-host/**` (including `test-host/tests/*`, `phpunit.dist.xml`, Mate files), `config/tests/lab-pages.json`, `config/tools/phpstan.neon`, `tools/ci/phpstan/*`, `config/security/sinks.json`, `tools/kit/*` |
| `static-site` | *Static site* | `website/**`, every `file` listed in [`website/resources/guides.json`](../website/resources/guides.json), `llms.txt`, `config/project/project.json`, `config/project/companions.json`, `config/project/ontology.json`, `tools/lib/kit.py`, `tools/fence_coverage.py`, `tools/build-static.sh`, `tools/ci/with-playwright-browser.sh`, `tools/kit/*`, `package-lock.json`, `package.json` (outside scripts/metadata-only edits), Playwright image pin, recipes (code/manifests/READMEs), `pages.yml`, `release.yml` (Chromium `website.spec.ts` skipped via `static-site-browser=skip` on non-release, non-dispatch runs with a comparison base when only markdown guides/`llms.txt` and non-website-runtime files changed) |
| `runtime-export` | *Kit PHP and Runtime export* | `test-host/` runtime files, recipes (code/manifests/READMEs), `kit.css`, `kit.js`, `tools/build-static.sh`, `tools/fence_coverage.py`, `tools/lib/kit.py`, `tools/kit/*`, `pages.yml`, `release.yml` |
| `fresh-install` | *Fresh install*, *Fresh install (Symfony Docker)* | Shipped kit files (`.gitattributes` when exported archive contents change, `manifest.json`, `kit.css`, `kit.js`, recipes outside `README.md`/`tests/`), `test-host/compose.yaml`, `test-host/frankenphp/Caddyfile`, `tools/tests/{fresh-install,docker-install,check-fresh-app,install-scenario}.sh`, `tools/tests/live-action.php`, `tools/tests/fixtures/fresh-app/*`, `release.yml` (subject to `fresh-install` closure scoping below) |
| `contrast` | *Quick checks* (*Contrast* step) | Any Markdown file outside `test-host/` (including all `docs/*`, `CONTRIBUTING.md`, `README.md`, `INSTALL.md`, `CHANGELOG.md`, recipe READMEs), any `<recipe>/templates/**`, `kit.css`, `manifest.json`, `llms.txt`, `website/resources/{guides,recipe-categories}.json`, `tools/contrast/*`, `tools/docs_lint.py`, `tools/icon_lint.py`, `tools/llms_txt.py`, `tools/fence_coverage.py`, `tools/readme_*.py`, `tools/php-surface.php`, `tools/lib/*` |
| `test-host` | *Browser checks* (Chromium) | Recipes (code, manifests, `*/tests/*`, and `<recipe>/README.md` when fenced code blocks change — prose-only edits skip `test-host`), `kit.css`, `kit.js`, `manifest.json`, `test-host/` runtime & Docker files (not `test-host/tests/*`), `tests/**` (except `release.*.spec.ts`), `playwright.config.ts`, `package-lock.json`, `package.json` (outside scripts/metadata-only edits), `config/ci/playwright-image.json`, `config/tests/lab-pages.json`, `tools/ci/browser-checkout.patterns` (and unclassified `tools/ci/*`), `tools/test-host-php`, `tools/kit/*` |
| `workflows` | *Quick checks* (*Workflows* step) | Any `.github/workflows/*.yml`, `tools/release-plan.sh`, `tools/tests/release-plan.sh` |
| `engines` | *Browser checks* (Firefox + WebKit) | `main` pushes, fork PRs targeting `main`, `dev` daily runs, manual `engines` / `engines_only` dispatches, or every `test-host` push when `ENGINES_ON=every-push` |

Shared helper job *Importmap packages* (`importmap`) runs once whenever any of `php`, `runtime-export`, `test-host`, or
`engines` is planned as `run`, sharing a single `importmap-packages` artifact across all consumers. Edits to
`.github/workflows/ci.yml` outside comments and the unconditional `quick` job force **all lanes** to run fresh
(`quick`-only or comment-only edits select only `workflows` and `contrast` plus unconditional *Quick checks*). Edits to
`tools/ci-changes.sh`, `tools/ci/plan_lanes.py`, `tools/ci/select_browser_tests.py`, pure-Python `tools/ci/*.py`
helpers, `config/ci/browser-scope.json`, and `config/ci/shard-timings.json` trigger no browser shards or
`fresh-install`: *Changes* executes the trusted comparison base's copy of `ci-changes.sh`, `select_browser_tests.py`,
and `plan_lanes.py`, and unconditional *Tool tests* verifies every CI helper and config against its unit and workflow
contract suites.

### Comparison-base resolution and fresh release verification

*Changes* reads `tools/ci-changes.sh`, `tools/ci/select_browser_tests.py`, and `tools/ci/plan_lanes.py` from the
resolved comparison base (`$from`), never from the candidate commit, so a pull request cannot weaken its own lane
selection; any lane unknown to that base runs unconditionally.

- **Feature pushes:** compare against the merge-base with `dev`, or walk up to 20 recent green `CI result` push runs on
  an active maintainer `work/<initiative>` parent or `release/X.Y.Z` target to pick the nearest verified ancestor.
- **`dev` pushes & fork PRs:** `dev` compares against its last successful `dev` push (using targeted browser scope and
  `fresh-install` closure skipping when a green comparison base exists, or running full if none); fork PRs use GitHub's
  target base and run selected lanes fresh on the proposed merge commit.
- **`main`, `release/*`, PRs targeting `main`, and full manual dispatches:** bypass diff narrowing and run **every
  lane unconditionally fresh** (`lint-kit`, `php`, `static-site`, `runtime-export`, `fresh-install`, `contrast`,
  `test-host`, `workflows`, `importmap`, plus Firefox/WebKit on `main` and fork PRs targeting `main`, and fresh Tier 3
  + Firefox/WebKit in `release-checks.yml`). [`tools/security_policy.py`](../tools/security_policy.py)
  forbids artifact-marker reuse (`steps.reuse`) and release skip shortcuts (`run=false`).

### Follow-up pushes to an open PR into dev

For an ordinary same-repository feature push, *Changes* first classifies the whole PR. The trusted planner then
checks up to three consecutive successful CI pushes on that branch from the past week. The search starts at the
previous branch tip and stops at a failed or unfinished push or after 100 first-parent commits. This works across
a merge from `dev` even when the earlier feature commit and the new `dev` base are on opposite sides of the merge.

For each eligible commit, the same trusted classifier checks the diff from that commit to the new head. A lane can
drop out only if the classifier finds no relevant change and that exact run attempt passed *Changes*, *Quick checks*,
*CI result* and the lane's own checks. PHP and runtime export need separate step results. Both fresh installs must have passed.
Website coverage includes Chromium. Kit browser coverage requires every full Chromium shard. A skipped job or a
targeted browser run cannot establish full coverage. The *Changes* summary records the earlier commit, run attempt
and skipped lanes. The current verdict reports skips and requires every selected check to pass on the new head.

For example, after a recipe change passes, merging a `dev` update to the website and installation tests can keep
those checks while skipping the unchanged kit browser suite. README pairing, Contrast, workflow checks and browser
scope still use the whole PR. First pushes, force pushes, work branches, cross-browser runs, changed selection
policy and missing evidence keep the original selection. PR events, including base edits, keep their merge checks.

Preview the whole diff locally with `printf '%s\n' docs/CI.md | bash tools/ci-changes.sh` or
`git diff --name-only --no-renames origin/dev HEAD | bash tools/ci-changes.sh origin/dev HEAD` (passing `<base> <head>`
enables base-aware narrowing; omitting `<base>` fails closed).

## Targeted and full browser selection

On feature-branch pushes, `dev` pushes with a verified green comparison base, and pull requests not targeting `main`,
[`tools/ci/select_browser_tests.py`](../tools/ci/select_browser_tests.py) narrows localized recipe, README
fenced-example, and spec edits from 8 Chromium shards down to 1-3 targeted shards while keeping every full-suite
boundary fail-closed.

```text
git diff --name-status <base>..HEAD
  |
  v
select_browser_tests.py scope (run from trusted <base>)
  |
  +---> [localized recipe / README fence / spec on feature branch, PR, or dev push]
  |       |-> plan_lanes.py: mode=targeted, shards=1..3 (<=220s: 1, <=450s: 2, <=650s: 3)
  |       |-> Browser checks: playwright --list -> select_browser_tests.py filter
  |       |-> fail closed if any changed recipe/spec matches 0 tests
  |       |-> shard_plan.py + verify (exact --test-list parity)
  |
  +---> [main / release/* / PR->main / daily / dispatch / engines / no base / foundational / shared / >650s]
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
- **Full suite when browser checks run (8 Chromium shards):** `main`, `release/*`, PRs targeting `main`, daily `dev`,
  `workflow_dispatch`, and `engines` runs, or runs without a verified comparison base; foundational recipes (`theme`,
  `layouts`, `theme-toggle`, `attributes`); any `<recipe>/assets/styles/*.css` (globally imported in
  `toolkit-fixtures.css`); shared browser-affecting files (`test-host/**`, `.github/workflows/ci.yml` outside
  `quick`-only edits, `tools/ci/browser-checkout.patterns`, `tools/kit/**`, `config/ci/playwright-image.json`,
  `config/tests/lab-pages.json`, `tools/test-host-php`, `tools/test-host-router.php`, `config/project/project.json`,
  unknown `tools/**` or `.github/**` paths,
  `tests/e2e/fixtures.ts`, `kit.css`, `kit.js`, `manifest.json`, `playwright.config.ts`, `package-lock.json`, and
  non-scripts/metadata edits to `package.json`); added or deleted recipes/specs; or any targeted selection exceeding the
  3-shard budget (`650s` recorded serial time).
- **Zero-test fail-closed guard:** inside *Browser checks*, `select_browser_tests.py filter` filters `all.json` into
  `selected.json` covering matching `a11y.spec.ts` URLs, `examples.spec.ts` / `fit.spec.ts` recipe prefixes,
  `lab.value-matrix.spec.ts` describe groups, `<recipe>/tests/*.spec.ts`, `baselines.spec.ts`, `hostile-props.spec.ts`,
  and `smoke.spec.ts`. If any changed recipe or spec matches zero tests, `filter` exits 1 rather than silently passing.
- **`fresh-install` closure scoping:** `select_browser_tests.py` parses
  `tools/tests/install-scenario.sh`, `fresh-install.sh`, and `docker-install.sh` fail-closed to compute the transitive
  set of recipes those scripts install. On feature branches, non-`main` PRs, and `dev` pushes with a verified green
  comparison base, edits confined to non-manifest files of recipes strictly outside that installed closure skip
  `fresh-install` and `docker-install`. Both jobs remain unconditional on `main`, `release/*`, PRs targeting `main`,
  daily `dev`, `workflow_dispatch`, `engines`, runs without a verified comparison base, and any `manifest.json` or
  install-script change.

## Reproducing CI locally

Run `./tools/check` for all fast static checks and Python tool unit tests without Node.js, or `./tools/check --changed`
for CI's initial selection and targeted Playwright scope. Local selection needs no Actions history.

```sh
./tools/check                       # all 18 fast static checks + parallel isolated Python tool tests (zero Node.js)
./tools/check --fast                # 18 fast static checks only (skip unittest suite)
./tools/check --changed             # classify diff vs origin/dev and print matching commands + targeted Playwright hint
./tools/check --changed --run       # print commands and execute selected static checks + tool tests
./tools/check --changed --committed # inspect <base>..HEAD only (ignore working-tree edits)
./tools/check --base <ref>          # override comparison base for --changed and readme-pairing
```

For heavier lanes that need PHP, Docker, or Playwright, `./tools/check --changed` prints the exact commands for your
diff. Core lane commands from the repository root:

```sh
# Kit PHP: dash-safe PHP syntax lint, Composer validate, Twig syntax, PHPUnit, PHPStan (or run ./tools/dev php)
{ git ls-files -z '*.php' ':(exclude)website/**'; git ls-files -z test-host/bin/console test-host/bin/phpunit; } | xargs -0 -n1 php -l -f
(cd test-host && composer validate --no-check-publish --strict)
(cd test-host && php bin/console tailwind:build)
(cd test-host && dirs=(templates); for m in ../*/manifest.json; do d="${m%/manifest.json}/templates"; [ -d "$d" ] && dirs+=("$d"); done; php bin/console lint:twig "${dirs[@]}")
(cd test-host && CREATE_SNAPSHOTS=false bin/phpunit)
(cd test-host && php bin/console cache:warmup --env=test)
dirs=(); for m in */manifest.json; do [ -d "${m%/manifest.json}/src" ] && dirs+=("${m%/manifest.json}/src"); done
tools/ci/phpstan/vendor/bin/phpstan analyse -c config/tools/phpstan.neon --autoload-file=test-host/vendor/autoload.php -- "${dirs[@]}" test-host/src/DataTable test-host/tests

# Lint kit (git archive exports committed files only: commit first; or run ./tools/dev lint-kit)
tmp=$(mktemp -d) && git archive HEAD | tar -x -C "$tmp" && test-host/vendor/bin/ux-toolkit-kit-lint "$tmp" && rm -rf "$tmp"

# Static site & Runtime export (_site/ is gitignored)
(cd website && composer install && vendor/bin/phpunit)
tools/build-static.sh _site/uxor --website-only --base-path=/uxor
WEBSITE_OUTPUT="$PWD/_site/uxor" npx playwright test --config=website/playwright.config.ts
tools/build-static.sh _site/uxor --runtime-only --base-path=/uxor  # delete test-host/public/assets/ afterwards

# Browser checks (against running Docker test host, Xdebug off)
node --test 'tests/e2e/*.test.mjs'
TEST_HOST_URL=https://localhost npx playwright test --project=smoke --project=examples --workers=2

# Workflows & Fresh install (real production verification of shipped recipes)
actionlint && bash tools/tests/release-plan.sh && tools/release-plan.sh --dry-run --ref origin/main
tools/tests/fresh-install.sh
KIT_REF=<pushed-sha> tools/tests/docker-install.sh --smoke
```

## Core CI jobs, shards, caches, and worker budget

Each CI job isolates its runtime dependencies, runs deterministic checks before slower suites, and reports per-step
outcomes without short-circuiting downstream diagnostics.

### Quick checks

*Quick checks* combines *Workflows*, *Tool tests* (always on), and *Contrast* on one PHP 8.4 runner with zero Node.js.
Steps run in order — *Workflows* (`actionlint`, `tools/release-plan.sh --dry-run`, `tools/tests/release-plan.sh`), then
*Tool tests* (security policy, inventory, names, ontology, archive, contracts, imports, JS duplication, companions,
and parallel isolated Python `unittest` subprocesses via [`tools/ci/run_python_tests.py`](../tools/ci/run_python_tests.py)
with `UXOR_CHECK_WORKERS` override), then *Contrast* (contrast pairs, `llms_txt.py --check`, `docs_lint.py`, `icon_lint.py`,
`fence_coverage.py`, `readme_versions.py`, `readme_pairing.py`) — each preceded by a clean-tree guard (`git status` /
`git diff --quiet HEAD`) and running with `!cancelled()` so *CI result* inspects every per-lane output independently.

### Kit PHP and Lint kit

*Kit PHP and Runtime export* (`php` job) runs both the `php` and `runtime-export` lanes on one `ubuntu-24.04-arm`
runner sharing checkout, PHP 8.4, the `importmap-packages` artifact, `composer install`, and the Tailwind CLI binary,
while publishing independent per-lane `php` and `runtime-export` outputs to `CI result`. Within the `php` lane,
deterministic checks run ahead of PHPUnit (`!cancelled()` after `test-host` installs so all failures report together):

1. **Syntax & Composer:** `php -l -f` on tracked PHP outside `website/` plus extensionless scripts
   (`test-host/bin/console`, `test-host/bin/phpunit`), then `composer validate --no-check-publish --strict`.
2. **Install, Mate & Twig:** `composer install`, `tailwind:build`, `vendor/bin/mate discover`
   diff check, and `bin/console lint:twig` across `test-host/templates`
   and every `<recipe>/templates`.
3. **PHPUnit & PHPStan:** `CREATE_SNAPSHOTS=false bin/phpunit`, and PHPStan level 8 (`config/tools/phpstan.neon`, installed
   from `tools/ci/phpstan/composer.lock`) across recipe `src/`, `test-host/src/DataTable`, and `test-host/tests`.
4. **PHP comparison.** PHPStan and Mago also inspect the same tracked recipe PHP, test-host sources, tests,
   configuration, entry points and `tools/kit`. The independent file list must match Mago's analyzer, linter
   and formatter selections and PHPStan's file trace. The website, managed Mate extension list and PHPUnit
   launcher are outside this comparison. The `php-comparison` artifact retains the paths, versions, diagnostic
   locations, rules, formatting differences and control results for 30 days.

   Missing reports, scope drift, broken tools and lost control coverage fail Kit PHP. Existing project findings
   in this wider scope are advisory. PHPStan must detect all four deliberate errors. Mago must detect the
   return type, nullable receiver and PHPUnit errors. The report tracks its known miss on an invalid argument
   to a service resolved by ID. `php tools/tests/fixtures/php-analysis/verify.php` runs the four valid examples
   and checks Composer Semver against supported and unsupported versions. PHPStan must report `string|null`
   for both editor fields. Changes to the Mago version in the root `mago.toml` select both Kit PHP and Fresh
   install so the native consumer check can use the same version. Its installed files have a separate scope.

   After `./tools/dev php`, run `python3 -I -S -B tools/ci/phpstan/compare.py --output /tmp/php-comparison.json`
   with the Mago version in `mago.toml`. Compare the affected files and rules with the base revision when
   changing an analyzer, its configuration or a shared PHP contract.
5. **Runtime export (`runtime-export` lane):** verifies `git diff --quiet HEAD --` before running
   `tools/build-static.sh _site --runtime-only --base-path=/uxor` so `php` steps cannot pollute the exported previews,
   and verifies every README light/dark preview.

*Lint kit* lints `git archive HEAD` (honoring `.gitattributes` `export-ignore`) on one `ubuntu-24.04-arm` runner in
isolated scratch directories against both `locked` (the `symfony/ux-toolkit` version in `test-host/composer.lock`) and
`minimum` (`UX_TOOLKIT_MINIMUM_VERSION: 3.8.0`). Any unexpected top-level directory remaining in the archive fails the
lint.

### Browsers and shard balance

*Toolkit browser verification* runs Chromium (`--project=smoke --project=examples`) in 1-3 targeted shards on eligible
feature branches, non-`main` PRs, and `dev` pushes (with a verified green comparison base), or `CHROMIUM_SHARDS` (8) full shards; *Cross-browser verification* runs Firefox and WebKit (`-firefox`,
`-webkit`) in 6 shards each. Browser shards wait for the single *Importmap packages*
artifact using bounded backoff in [`tools/ci/wait_for_job.py`](../tools/ci/wait_for_job.py) (3-15 s intervals,
60-request cap, rate-limit aware).

- **Duration-balanced sharding ([`tools/ci/shard_plan.py`](../tools/ci/shard_plan.py)):** rather than Playwright's
  count-based `--shard=N/M`, each shard runs `--list --reporter=json`, assigns recorded durations from
  `config/ci/shard-timings.json`, packs tests longest-first (greedy LPT) into balanced `--test-list` files, and runs a
  `verify` pass proving every test appears in exactly one shard. Serial files, prefix-colliding titles, and unnameable
  titles stay grouped as whole files; if fewer than half of listed tests have timings, all shards fall back uniformly
  to `--shard=N/M`. Refresh timings from a green run with:

```sh
gh run download <run-id> --pattern 'playwright-results-*' --dir /tmp/shards
python3 -I -S -B tools/ci/shard_plan.py timings --shards /tmp/shards --previous config/ci/shard-timings.json --out config/ci/shard-timings.json
```

- **Worker budget:** each CI browser shard runs `--workers=2` on GitHub's 4-vCPU `ubuntu-24.04` runners, leaving CPU
  headroom for the containerized FrankenPHP test host and Playwright browser server on the same VM, with
  `XDEBUG_MODE: 'off'` and `PW_DIRECT_NETWORK=1`.
- **Engine schedule (`ENGINES_ON: daily`):** Chromium runs on every push selecting `test-host`. Firefox and WebKit run
  fresh on `dev`'s daily run (opening/updating/closing the `engines` issue on failure/recovery), on `main` pushes, on
  fork PRs targeting `main`, on manual `engines` / `engines_only` dispatches, and inside `release-checks.yml` on every
  PR targeting `main`. `ci.yml` keeps `release/*` branch pushes Chromium-only. Setting `ENGINES_ON: every-push` runs
  all three engines on every push.

### Build cache and static outputs

- **Runner topology (`ubuntu-24.04-arm` vs. `ubuntu-24.04`):** architecture-independent PHP, Python, shell, and API
  jobs run on `ubuntu-24.04-arm` (`ci.yml`: `start`, `changes`, `lint-kit`, `importmap`, `php` [*Kit PHP and Runtime
  export*], `fresh-install`, `result`, `engines-issue`; all jobs in `audit.yml` and `metadata.yml`; `monthly.yml`:
  `start`, `eligible`, `php`, `report`; `release-checks.yml`: `start`, `changed`, `release-plan`, `complete`,
  `verdict`, `issue`; `release.yml`: `release`, `sync-dev`). Jobs with pinned x86_64 binaries, `linux/amd64` Docker
  builds, or Playwright browsers stay on `ubuntu-24.04` (`ci.yml`: `quick`, `static-site`, `docker-install`, `cache`,
  `test-host`; `release-checks.yml`: `checks`, `engines`; `monthly.yml`: `browsers`; `release.yml`: `check`;
  `codeql.yml`; `pages.yml`; `refresh-images.yml`).
- **Build cache, prebuilt dev image & Playwright mirror:** `ghcr.io/minspec/uxor-cache` is written only by `ci.yml`'s
  *Build cache* job (on `dev`/`main` pushes, job-scoped `packages: write`) and read by PRs, `release-checks.yml`, and
  `monthly.yml` ([`tools/tests/test_workflow_cache.py`](../tools/tests/test_workflow_cache.py),
  [`tools/tests/test_image_cache.py`](../tools/tests/test_image_cache.py)). Alongside the `:dev`/`:main` BuildKit
  layer cache, [`tools/ci/image_cache.py`](../tools/ci/image_cache.py) publishes:
  1. a content-addressed `linux/amd64` prebuilt `frankenphp_dev` image (`ghcr.io/minspec/uxor-cache:dev-<16-hex>`,
     hashed over `test-host/Dockerfile`, `test-host/compose.yaml`, `test-host/compose.override.yaml`, and
     `test-host/frankenphp/**`) that non-release `ci.yml` browser shards and `monthly.yml` pull as `app-php-dev`
     (skipping Buildx setup and `bake --load` on hit, falling back to local build on miss; `main`, `release/*`, PRs
     targeting `main`, and `release-checks.yml` always build locally);
  2. a digest-verified mirror of the pinned Playwright image (`ghcr.io/minspec/uxor-cache:playwright-<short12>`) that
     all browser jobs (`ci.yml`, `release-checks.yml`, `monthly.yml`, and `tools/ci/with-playwright-browser.sh`) pull
     in the background via [`tools/ci/background.py`](../tools/ci/background.py) with 2-attempt pinned MCR fallback.
  Browser servers bind-mount local `node_modules` read-only (`node /opt/browser/node_modules/playwright/cli.js
  run-server`) instead of running `npx -y`.
- **Static site & Runtime export:** *Static site* checks `website/` PHP syntax, builds with
  `tools/build-static.sh _site/uxor --website-only --base-path=/uxor` (verifying `fence_coverage.py --site` and all five
  discovery files: `sitemap.xml`, `robots.txt`, `llms.txt`, `llms-full.txt`, `recipes.json`), and runs
  `website/vendor/bin/phpunit`. When `changes.outputs.static-site-browser == 'run'`, it also installs Playwright and runs
  `website/tests/browser/website.spec.ts` in Chromium; on non-release, non-dispatch runs with a comparison base where
  only markdown guides/`llms.txt` (and non-website-runtime files) changed, `static-site-browser=skip` skips Node,
  Playwright image pulls, and Chromium while still running PHP syntax, the static build, and website PHPUnit. *Runtime
  export* runs inside *Kit PHP and Runtime export* (`php` job) using the shared `importmap-packages` artifact and
  Tailwind build.
- **Fresh installs (production verification):** `test-host/` is development/test-only (`App\Kernel` unconditionally
  refuses `APP_ENV=prod` and `test-host/Dockerfile` builds only `frankenphp_dev`). Real production verification of
  shipped UXor recipes (`composer install --no-dev`, `APP_ENV=prod`, and Symfony Docker) runs through
  [`tools/tests/fresh-install.sh`](../tools/tests/fresh-install.sh) and
  [`tools/tests/docker-install.sh`](../tools/tests/docker-install.sh).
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
| *Browser checks* | `test-host/composer.lock`, `importmap.php`, `package-lock.json`, Playwright image digest, `test-host/Dockerfile` base digest | Debian packages & PHP extensions when build cache misses |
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
  `config/ci/playwright-image.json` daily from `main` (reading `dev` as data) and opens a pin PR via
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
- *Cross-browser verification* (6 Firefox + 6 WebKit shards on PRs into `main`) and *Complete release suite* (gated at
  job level on manual `workflow_dispatch` with `record=true`, publishing `release-baseline` after verifying `HARNESS`
  in [`tools/ci/release_timings.py`](../tools/ci/release_timings.py)).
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
| *Kit PHP and Runtime export* | Separate Syntax, Twig, Mate, PHPUnit, PHPStan, and Runtime export steps | `./tools/check --changed` `[php]` / `[runtime-export]` blocks |
| *Static site* | Website PHPUnit, `fence_coverage.py --site`, or `website.spec.ts` | `(cd website && vendor/bin/phpunit)` and `tools/build-static.sh _site/uxor --website-only --base-path=/uxor` |
| *Browser checks* | *Playwright summary*, `failed-attempts.json`, `trace.zip` | `TEST_HOST_URL=https://localhost npx playwright test <spec> --project=smoke --project=examples --workers=2` (recipe specs use `tests/e2e/examples/recipes/<recipe>.<file>.spec.ts`) |
| *Fresh install* (skeleton & Symfony Docker) | Resolved versions in log (`ok: Symfony ...`) | `tools/tests/fresh-install.sh` or `KIT_REF=<pushed-sha> tools/tests/docker-install.sh --smoke` |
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
