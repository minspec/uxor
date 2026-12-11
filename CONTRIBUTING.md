# Contributing to UXor

This guide covers contributions to UXor's Symfony UX Toolkit kit.
The kit lives in the root `manifest.json` and the recipe directories. The optional companion Composer packages
([`xormania/uxor`](https://github.com/xormania/uxor-companion) and
[`xormania/php-xor`](https://github.com/xormania/php-xor)) live in their own repositories
([Optional companion packages](INSTALL.md#optional-companion-packages)). To use the kit in a Symfony
application, start with [INSTALL.md](INSTALL.md).

UXor's requirements and compatibility commitments govern its design, APIs, documentation and tests. Toolkit
installation support and the icon set (`lucide`) are current integration choices that can evolve as UXor's needs
change. Preserve legal attribution in `NOTICE` and assess changes to shipped interfaces for compatibility.

For a first contribution, fork the repository, create a descriptive branch from `dev`, and open a pull request
back to `dev`. A draft is welcome while you investigate or finish checks. Small fixes do not need a work order.
The [commit and pull request guide](#commits-and-pull-requests) explains the review process.

You do not need an AI assistant, a particular editor or access to the maintainer's services to contribute.
Use the checks relevant to your change, and describe any environment limitation in the pull request.

## Project boundaries

This repository develops and ships UXor's Symfony UX Toolkit kit (its UI recipes, static documentation website,
and Symfony test host). The optional companion Composer packages
([`xormania/uxor`](https://github.com/xormania/uxor-companion) and
[`xormania/php-xor`](https://github.com/xormania/php-xor)) live in their own repositories with independent
release cycles, tests, and private security disclosure channels ([SECURITY.md](SECURITY.md#companion-packages)).

This guide governs contributions to UXor and publication of UXor project work. It is not a policy for applications
that install UXor: those applications keep their own instructions, ownership, review and release decisions.

| Context | Source or application root | Guidance and runtime |
|---|---|---|
| Toolkit contribution | Root `manifest.json` and top-level recipe directories | This guide and [root agent guidance](AGENTS.md); edit recipe sources here |
| Project documentation website | `website/` | Builds release guides, recipe pages, portable Markdown and discovery files from the kit sources. See [Docs](#docs). |
| Toolkit test host | `test-host/` | [Local Docker setup](#setup) and [test-host guidance](test-host/AGENTS.md). Pages uses its exported recipe previews at `/preview/`. The host also runs the local lab, layout, OAuth and form fixtures. The public demo app is a separate project, linked from the kit's site. |
| Application using UXor | The application's own root | [FOR-AGENTS.md](FOR-AGENTS.md) for kit use; the application owner's governance and runtime |

The test host is a test host for this repository, not a template for consuming applications. Diagnose it through the
PHP runtime, dependencies, cache and Mate installation that actually serve `test-host/`.

Read task-specific contributor procedures when needed: [Setup](#setup), [Checks](#checks), [Docs](#docs)
and [Releases](#releases). Keep personal preferences and work assignments in
local, ignored settings rather than tracked project guidance. The ignore rules cover `CLAUDE.local.md` and
`.claude/settings.local.json`; use equivalent private configuration for other clients.

## Repository layout

| Path | In the `ux:install` download | What it is |
|------|---------------------------|---|
| `manifest.json`, `INSTALL.md`, `kit.css`, `kit.js`, `icon.svg`, `<recipe>/` (minus `<recipe>/tests/`), `README.md`, `LICENSE`, `NOTICE` | yes | the kit, its readme and license |
| `website/` | no | Static project website. It renders release documentation and recipe pages from the kit sources. |
| `test-host/` | no | Symfony test host: browser fixtures, the layout fixture under `/lab/layouts` and recipe previews. Its exporter renders preview frames under `/preview/`. |
| `tools/sync-test-host` | no | copies every recipe into `test-host/` the way `ux:install --force` does |
| `tools/test-host-php` | no | runs PHP in the test host's container, for the Playwright specs (`TEST_HOST_URL`) |
| `tools/contrast/` | no | WCAG contrast check of the theme's color roles |
| `tools/llms_txt.py`, `tools/lib/` | no | shared kit/Markdown/companion helpers (`tools/lib/`) and the generator (`tools/llms_txt.py`) that writes the website’s recipe category index, `llms.txt`, the recipe table of `FOR-AGENTS.md` from `docs/RECIPES.md`, the companion sections of `INSTALL.md` and `SECURITY.md` from `tools/companions.json`, and each recipe README’s published catalog link and revision installation guide link beside `::: installation` |
| `tools/docs_lint.py`, `tools/fence-coverage.mjs` | no | what the markdown examples teach, and a website page for every recipe and README example (*Docs*) |
| `tools/recipe-contracts.mjs` | no | static contract check across recipe manifests, templates, and README Twig fences: direct recipe/Composer dependencies (including `attributes`), prop/CVA/boolean validation, `same_origin` POST `<form>` actions, no `data-turbo-temporary`, no `logout_path()`/`logout_url()`, no secret-like `CopyButton` `value`, no duplicate `form_errors(form)` beside `form_widget(form)`, no `app.flashes` under `layouts/*`, and no shadowed outer props inside nested `<twig:Child>` (*Checks*) |
| `tools/recipe-imports.mjs` | no | every relative import in a recipe's JavaScript names a file the recipe or its recipe dependencies install (*Checks*) |
| `tools/js-duplication.mjs` | no | the copies of code in the recipes' JavaScript: the duplicated lines stay within a budget, and no recipe declares again a name a shared module exports (*Checks*, *Shared code*) |
| `tools/readme_versions.py`, `tools/readme-pairing.mjs` | no | each recipe README renders its manifest's dependencies (`::: installation`) and writes no version table, and changes with the recipe's code unless a commit waives it (*Docs*) |
| `tools/icon_lint.py` | no | every icon in the recipes' templates and the markdown is a `lucide:` name written in full (*Docs*) |
| `tools/ci/playwright_summary.py` | no | reads a CI shard's Playwright report: the job summary, annotations, `failed-attempts.json` and `durations.json` ([`docs/TESTING.md`](docs/TESTING.md), *Reading CI results*) |
| `tools/ci/plan_lanes.py` | no | plans CI's fresh lanes and browser matrix and evaluates *CI result*: enforces unconditional fresh runs on `release/*`, `main`, and pull requests targeting `main` with zero artifact-marker reuse ([`docs/TESTING.md`](docs/TESTING.md), *Fresh release verification*) |
| `tools/ci/wait_for_job.py` | no | waits, bounded, for another job of the same run, found by its name through GitHub's API, and goes on only when it succeeded, in this attempt or in an earlier one this attempt did not re-run; it backs off (3 s to 15 s), stops after 60 requests and waits out a rate limit's reset rather than polling: the browser shards' wait for *Importmap packages* |
| `tools/ci/background.py` | no | starts a command in the background of a CI job and waits for it in a later step, bounded, failing with the command's own error: the browser jobs' Playwright image pull ([`docs/TESTING.md`](docs/TESTING.md), *Build cache*) |
| `.agents/skills/contributing-*/`, `.claude/skills/` | no | the contributor skills, one procedure each that links into this guide, and Claude Code's links to them |
| `tools/ci/shard_plan.py`, `tests/shard-timings.json` | no | splits each browser's CI shards by recorded test time (`--test-list`), checks that the shards hold every test once, falls back to `--shard` without usable timings, and refreshes the timings from a run ([`docs/TESTING.md`](docs/TESTING.md), *Shard balance*) |
| `tools/ci/release_timings.py` | no | the release checks' timings against `tests/perf/baseline.json`, report only, and a new baseline from a run ([`docs/TESTING.md`](docs/TESTING.md), *Release checks*) |
| `tools/ci/release_evidence.py` | no | the release checks' structural evidence: each release project ran a test, each release spec ran and skipped none ([`docs/TESTING.md`](docs/TESTING.md), *Release checks*) |
| `tools/release-plan.sh` | no | what `release.yml` tags and publishes for each version: the commit, the tag's state, the notes; refuses a tag on another commit (*Releases*) |
| `tools/monthly/` | no | the monthly job's scope and reports: PHP coverage of the recipes' `src/` and Infection's surviving mutants, the controllers' JS coverage, the Firefox and WebKit screenshots against the Chromium baselines, the interaction timings, and the trends against the previous run ([`docs/TESTING.md`](docs/TESTING.md), *Monthly job*) |
| `tools/check_github_mentions.py`, `.github/mention-allowlist`, `.github/ai-credits` | no | the required account-reference and AI-credit check on pull request metadata and commit messages (*Commits and pull requests*); this is not a complete public-attribution check |
| `tools/check_companions.py`, `tools/companions.json` | no | declarative companion metadata (`xormania/uxor` and `xormania/php-xor`) and verification of companion references, plus `--live` checks of published Packagist releases, repository metadata, bundled reference digest, and Mate tools (*Checks*) |
| `tools/ontology.py`, `tools/ontology.json`, `docs/ONTOLOGY.md` | no | low-entropy, maintainer-ratified project ontology defining durable architectural boundaries, canonical terms, and retired-term bans (amended only in dedicated maintainer-approved changes); generates [`docs/ONTOLOGY.md`](docs/ONTOLOGY.md) and feeds `llms.txt` and `recipes.json` (*Checks*) |
| `tools/check_kit_archive.py` | no | fail-closed allowlist check for `git archive HEAD`: permits only the shipped root files plus each recipe's `manifest.json`, `README.md`, and declared `copy-files` sources (excluding `<recipe>/tests/`), rejecting unexpected files, directories, symlinks, hardlinks, non-regular entries and path traversal (*Checks*) |
| `tools/security_policy.py`, `tools/security-sinks.json` | no | the repository trust gate: immutable Actions, read-only workflow defaults, reviewed executable rendering sinks, no tracked generated output, legacy `.mjs` allowlist ratchet, current release support and protected agent instructions ([`docs/AGENT-ASSURANCE.md`](docs/AGENT-ASSURANCE.md)) |
| `tools/phpstan.neon` | no | PHPStan's level and extensions (Symfony, PHPUnit) for the recipes' PHP and the test host's tables and tests |
| `mago.toml` | no | optional local Mago configuration for recipe and test-host PHP (used with `xormania/php-xor`) |
| `tools/tests/` | no | the cases of `tools/ci-changes.sh`, `tools/ci/plan_lanes.py`, `tools/ci/playwright_summary.py`, `tools/ci/shard_plan.py`, `tools/ci/background.py`, `tools/ci/wait_for_job.py`, `tools/ci/release_timings.py`, `tools/ci/release_evidence.py`, `tools/prepare-tests.mjs`, `tools/icon_lint.py`, `tools/readme_versions.py`, `tools/readme-pairing.mjs`, `tools/recipe-contracts.mjs` (`tools/tests/recipe-contracts.test.mjs`), `tools/recipe-imports.mjs` and `tools/js-duplication.mjs` (all three also run on the kit itself), `tools/security_policy.py`, `tools/check_github_mentions.py` and `tools/release-plan.sh`; `release.yml`'s check and release jobs, with `gh`, `git push` and the install check stubbed; that every workflow reads only build caches some build writes; `sync-test-host` parity with `ux:install`; install of the kit on a fresh Symfony skeleton (exported kit, Symfony 7.4) and in a fresh Symfony Docker project (GitHub's archive, Symfony 8.1) |
| `tests/e2e/`, `playwright.config.ts`, `<recipe>/tests/` | no | Playwright tests against the test host; screenshot baselines |
| `tests/perf/baseline.json` | no | the release checks' timing baseline: per step and metric, the median and spread, with the commit and date ([`docs/TESTING.md`](docs/TESTING.md), *Release checks*) |
| `tools/build-static.sh` | no | builds the documentation website and the static recipe previews, separately in CI and together for Pages (*Releases*) |
| `tools/prepare-tests.mjs` | no | what the browser tests need, safe with several Playwright processes in one checkout: the recipe specs' runnable copies and the test host's CSS (*Checks*) |
| `FOR-AGENTS.md`, `llms.txt` | no | the page for coding agents given the repository's URL, and the list of every page for them ([llms.txt](https://llmstxt.org/)) |
| `docs/`, `.github/` | no | notes on the toolkit and platform behavior this repository works around ([`docs/NOTES.md`](docs/NOTES.md)), the test host's deployment boundary and route inventory ([`docs/TEST-HOST-SECURITY.md`](docs/TEST-HOST-SECURITY.md)), agent assurance and adversarial evaluations ([`docs/AGENT-ASSURANCE.md`](docs/AGENT-ASSURANCE.md)), a snippet that projects using the kit paste into their own `AGENTS.md` ([`docs/PROJECT-AGENTS-SNIPPET.md`](docs/PROJECT-AGENTS-SNIPPET.md)), the testing patterns ([`docs/TESTING.md`](docs/TESTING.md)), CODEOWNERS, CI, the website on GitHub Pages (`pages.yml`), CodeQL code scanning, the weekly npm, Composer and importmap dependency audits (`audit.yml`; all tracked npm and Composer lockfiles and `test-host/importmap.php`, also on relevant pull requests), the monthly coverage, mutation, cross-browser and timings reports (`monthly.yml`), the release checks (`release-checks.yml`: on the release pull request, daily on `dev` and by hand), Dependabot's update pull requests, the pull request template |

`ux:install` downloads GitHub's archive of the repository; `export-ignore` in `.gitattributes` keeps
everything else out of it (the test host, website, tests, tools, and repository files such as this one, `AGENTS.md`,
and `SECURITY.md`). Keep any new path out of the archive the same way unless users of the kit need it.

## Setup

The test host runs in [Symfony Docker](https://github.com/dunglas/symfony-docker) with FrankenPHP in worker mode,
PHP 8.5 and HTTPS. Docker is enough to serve it locally. Symfony AssetMapper fetches browser packages and
TailwindBundle builds CSS with the standalone Tailwind binary. The host has one stylesheet entry, the
[Toolkit fixture stylesheet](test-host/assets/styles/toolkit-fixtures.css), which imports the kit stylesheet and scans
installed recipes, labs (the layout fixture among them), forms, OAuth fixtures, and recipe README examples.
When adding utility sources, include each source in `toolkit-fixtures.css` and in the
[CSS rebuild check](tools/prepare-tests.mjs).

```bash
(
    cd test-host
    docker compose up --wait
    docker compose exec php php ../tools/sync-test-host
    docker compose exec php bin/console tailwind:build
)
```

The first startup builds the image and installs the Composer packages. Add `--watch` to the Tailwind command to
rebuild CSS as you edit.

The test host starts with Xdebug off. To debug with it, set a mode on the `up` command, from `test-host/`:
`XDEBUG_MODE=debug docker compose up --wait` (or `develop`); Compose recreates the container with the new setting.
Do not run the browser tests with `develop` on ([`docs/TESTING.md`](docs/TESTING.md), *Browsers*).

Open https://localhost to reach the lab index (the test host listens on this machine only) and accept the certificate of Caddy's local
authority. The container sees the whole repository in `/app` and runs the test host from `/app/test-host`, as on disk;
FrankenPHP restarts its workers when a file changes. After changing a recipe, run `tools/sync-test-host` and
`tailwind:build` again. `tools/sync-test-host` never deletes: remove a renamed or deleted recipe file from `test-host/`
yourself. `docker compose down` stops the test host.

The test host image builds from the repository, not from `test-host/`: `compose.override.yaml` sets `context: ..` and
`dockerfile: test-host/Dockerfile`, and `test-host/Dockerfile.dockerignore` is the list of what a build may read (BuildKit
uses it for this Dockerfile alone). To build it by hand, run `docker compose build` from `test-host/`, or from the root
`docker buildx build -f test-host/Dockerfile --target frankenphp_dev .`. `docker buildx bake` resolves a compose file's
relative `context` against its own working directory, not the file's, so CI's bake steps run from the root with
`--set '*.context=.'`.

The production image (`frankenphp_prod`) bundles the kit, synced recipes, and compiled assets into one container. Build
and verify it from a clean clone with
`docker buildx build --platform linux/amd64 --target frankenphp_prod --load -t uxor-test-host-prod -f test-host/Dockerfile .`
and `tools/tests/prod-image.sh uxor-test-host-prod` (run `tools/tests/prod-image.sh no-such-image` to check build
context cleanliness without building). Production boot fails closed unless `UXOR_TEST_HOST_ALLOW_PRODUCTION=1` and a
unique 32+ character `APP_SECRET` are set; see [`docs/TEST-HOST-SECURITY.md`](docs/TEST-HOST-SECURITY.md).

Without Docker, with PHP 8.4 or later and Composer: run `tools/sync-test-host`, then
`(cd test-host && composer install && php bin/console tailwind:build && php bin/console asset-map:compile)`, and serve
the test host with `php -S 127.0.0.1:8000 -t test-host/public tools/test-host-router.php`. The router forwards application
and AssetMapper routes to Symfony and serves public files directly. Recompile when using compiled assets.

For the repository's Node-based checks and Playwright runner, use Node.js (CI uses 26) and install the tooling
from the checkout root:

```bash
npm ci
```

The contributor skills in `.agents/skills/` are optional helpers; [`AGENTS.md`](AGENTS.md) points an agent
to the guides that describe them, and no check requires them.

Playwright's browser runs in Docker in the `mcr.microsoft.com/playwright` image pinned by digest in
`tools/playwright-image.json` so screenshots match the committed baselines. After bumping `@playwright/test`, run
`node tools/playwright-image.mjs --refresh` and commit the new pin ([`docs/NOTES.md`](docs/NOTES.md), *Screenshots*).

To inspect the running test host from the command line (the profile of a request, the container's services), the test host
ships [Symfony AI Mate](https://symfony.com/doc/current/ai/components/mate.html) as a dev dependency. Set
`PROFILER_COLLECT=1` in `test-host/.env.dev.local` and use the runtime serving the test host: from `test-host/`, run
`docker compose exec php vendor/bin/mate tools:list` for the Compose stack, or `vendor/bin/mate tools:list` for a
native setup ([`docs/TESTING.md`](docs/TESTING.md), *Counts from the profiler*). Coding agents read
`test-host/AGENTS.md`; Mate maintains the marked block, while repository guidance lives outside it.

The test host trusts the repository it serves: it compiles every `{"preview":true}` README example as Twig and exposes
development lab routes, so run it only on trusted checkouts. The public website is the static export; see
[`docs/TEST-HOST-SECURITY.md`](docs/TEST-HOST-SECURITY.md) for the trust boundary and route inventory.

### Publishing consumer guides

Each entry in the [guide registry](website/resources/guides.json) names one Markdown file, its public URL
slug, its product section and the task it helps a visitor complete. Register a guide once to publish it in the
website directory, HTML, portable Markdown, sitemap and machine-readable index.
Edit the recipe groupings in [the toolkit catalog](docs/RECIPES.md). Run `python3 -I -B tools/llms_txt.py` after editing
a recipe catalog or guide to refresh the category and discovery indexes, and `python3 -I -B tools/llms_txt.py --check` to
verify without writing files.

## Checks

CI runs on every branch push and on pull requests from forks. Fork contributions are checked at their proposed
merge with the target branch; a maintainer may need to approve a first-time contributor's workflow run in GitHub.
Same-repository pull requests use their branch's push run, with a differently named skipped result on the pull
request event so it cannot satisfy the required *CI result* early. GitHub can display the unevaluated name
expression for this skipped job. Read the branch push's *CI result* for its verdict.
Each job runs when the change could affect what
it checks ([`tools/ci-changes.sh`](tools/ci-changes.sh)); pushes to `main`, and a full run by hand, run everything.

Feature pushes normally use their merge base with `dev`. For a release branch with a verified CI result, a branch
targeting it can compare against the nearer shared commit on that release branch. A fork pull request uses the target
base supplied by GitHub and runs selected lanes fresh. A push to `dev` is compared with the commit of its last
successful run, so every merge since is checked; with none, everything runs. Pushes to `main` or `release/*`, pull
requests targeting `main`, and full manual runs execute every lane unconditionally fresh without skipping or reusing
prior-run results (see [Fresh release verification](docs/TESTING.md#fresh-release-verification)). *Tool tests* runs in
every full CI run and checks what any path can break: security policy, test inventory names and archive contents.

In the *Changes* job, *Plan the lanes* records which lanes run for the commit and why. Once a day on `dev`, the daily
run executes both *Fresh install* jobs (freshly resolved dependencies) and the cross-browser Firefox and WebKit shards
(3 shards each). GitHub schedules run on the default
branch, `main`; each scheduled workflow starts its work on `dev`, where fixes land. The rulesets require *CI result*,
which passes only when every selected lane runs fresh and passes. Daily and engines-only runs report their own result
names, so they cannot satisfy that required check. Other required checks depend on the target branch.

`main` requires the branch to be up to date before merge. The current `dev` ruleset does not; maintainers may ask
for an update when another change affects the contribution. There is no merge queue. The classifier is read from the
comparison base on feature and `dev` runs, so a change cannot alter its own lane selection; a lane that base does not
know runs. A path with no classification counts as kit input until the classifier and its tests say otherwise. A
deletion counts as a change to its path, and a rename as a change to both paths.

*Tool tests*, *Contrast* and *Workflows* run as steps of *Quick checks* (Tool tests on every run, the other two when
selected). *Toolkit browser verification* runs Chromium shards fresh (8 shards) whenever selected; `ci.yml` keeps
`release/*` branch pushes Chromium-only. Firefox and WebKit run on `dev`'s daily run, on `main`, on fork pull requests
targeting `main`, on manual `engines` and `engines_only` dispatches, and inside *Release checks* (`release-checks.yml`)
on every pull request targeting `main` (`ENGINES_ON` in `ci.yml`; see [`docs/TESTING.md`](docs/TESTING.md#browsers)).

To see which jobs a path selects, run the classifier from the repository root:

```sh
printf '%s\n' website/templates/pages/index.html.twig | bash tools/ci-changes.sh
git diff --name-only --no-renames <base> HEAD | bash tools/ci-changes.sh <base>
```

The [classifier cases](tools/tests/ci-changes.sh) cover individual and combined inputs. A change to
website navigation selects the website checks. A change to a recipe README can also affect live
previews because its annotated examples execute as Twig. A change to the browser diagnostics
recorder affects the Playwright fixtures that import it. The *Changes* job records the paths and
decisions for the actual run.

*Lint kit* lints the kit exactly as users download it (`git archive HEAD`, honoring `.gitattributes` `export-ignore`).
Every top-level directory remaining in the exported archive must be a recipe with a `manifest.json`; any unexpected
directory fails the lint immediately. The *Fresh install* jobs install from the same exported archive.

*Workflows* runs [actionlint](https://github.com/rhysd/actionlint) with ShellCheck on every workflow: YAML, expressions,
job graph, action and reusable workflow inputs, and the shell of each `run` step. Then it runs
`tools/tests/release-plan.sh` and `tools/release-plan.sh --dry-run --ref origin/main` (*Releases*): it fails when a
version's tag points at another commit than the one `release.yml` would tag.

The PHP ones run on your machine as shown, or in the container: prefix them with
`docker compose exec php` from `test-host/`, with paths relative to `test-host/`
(`docker compose exec php bash ../tools/tests/sync-test-host.sh`).

```bash
# lint the kit as users download it. git archive exports committed files only: commit first
tmp=$(mktemp -d) && git archive HEAD | tar -x -C "$tmp" && test-host/vendor/bin/ux-toolkit-kit-lint "$tmp"
test-host/vendor/bin/ux-toolkit-kit-debug .              # lists each recipe with its files and dependencies: check yours

python3 -I -B tools/contrast/check.py               # every pair in tools/contrast/pairs.json meets its contrast minimum
python3 -I -B tools/llms_txt.py --check             # website categories, llms.txt and the FOR-AGENTS.md recipe table match their sources (see Docs)
python3 -I -B tools/name_check.py                   # no file writes the kit's github.com, raw or website URL with wrong repository casing (see Renaming the kit)
python3 -I -B tools/ontology.py --check             # tools/ontology.json validates, docs/ONTOLOGY.md matches it, and tracked files contain no banned retired vocabulary
python3 -I -B tools/docs_lint.py                    # no markdown example teaches palette colors, dark: overrides, inline handlers or styles; no recipe template uses a palette color (see Docs)
python3 -I -B tools/icon_lint.py                    # every icon in the recipes' templates and the markdown is a lucide: name written in full; lists the names chosen by a Twig expression (see Docs)
node tools/fence-coverage.mjs                       # every README example is one the test host reads; after tools/build-static.sh _site, --site _site checks every recipe and example
node tools/test-inventory.mjs                       # docs/TEST-INVENTORY.md has a matrix row per recipe with a controller, a row per rule of FOR-AGENTS.md's Working well, names existing tests and cites every tests/e2e spec and test-host PHPUnit class
python3 -I -B tools/readme_versions.py              # each recipe README renders its manifest.json with ::: installation and has no version table (see Docs)
node tools/readme-pairing.mjs [--base <ref>]        # each recipe whose code your commits change has its README changed, or a Docs-waiver trailer; base: where HEAD left origin/dev (see Docs)
node tools/recipe-contracts.mjs                     # direct recipe/Composer deps (including attributes), prop/CVA/boolean validation, same_origin POST <form> actions, no data-turbo-temporary/logout_path()/secret-like CopyButton value/duplicate form_errors(form)/layouts/* app.flashes/shadowed nested props
node tools/recipe-imports.mjs                       # every relative import in a recipe's JS names a file the recipe or its dependencies.recipe install (shared JS modules: dialog, floating, navigation, turbo)
node tools/js-duplication.mjs                       # the recipes' JS copies no run of 40 tokens beyond the budget it lists, and declares no name a shared module exports (see Shared code)
python3 -I -B tools/security_policy.py              # immutable Actions and read-only defaults; reviewed executable sinks; no generated output; .mjs ratchet; current support and protected agent rules
node --test 'tools/tests/*.test.mjs' 'tests/e2e/*.test.mjs'   # cases of tests/e2e/coverage.ts, tools/prepare-tests.mjs, tools/readme-pairing.mjs, tools/recipe-contracts.mjs, tools/recipe-imports.mjs and tools/js-duplication.mjs (which also run on the kit)
python3 -B -m unittest tools/tests/test_release_timings.py tools/monthly/test_monthly.py   # or run tools/check for isolated tracked execution across tools/tests/test_*.py and tools/monthly/test_*.py
tools/tests/sync-test-host.sh                            # tools/sync-test-host copies what ux:install copies, on a test kit (needs test-host/vendor)
find ./*/src -name '*.php' -not -path './test-host/*' -not -path './tools/*' -print0 | xargs -0 -n1 php -l   # the syntax of the recipes' PHP
(cd test-host && CREATE_SNAPSHOTS=false bin/phpunit)                            # the PHP tests (test-host/tests/): the data tables' limits, Live and Twig components, snapshots, profiler counts
dirs=(); for manifest in */manifest.json; do if [ -d "${manifest%/manifest.json}/src" ]; then dirs+=("${manifest%/manifest.json}/src"); fi; done
phpstan analyse -c tools/phpstan.neon --autoload-file=test-host/vendor/autoload.php -- "${dirs[@]}" test-host/src/DataTable test-host/tests   # use the locked tool with its Symfony and PHPUnit extensions
tools/tests/fresh-install.sh                        # a new Symfony app installs 11 recipes (dashboard-home, signup, data-table, data-table-live, autocomplete, date-picker, chart, dropzone, editor, markdown-editor, oauth) from the last commit (PHP=…, COMPOSER_BIN=…: other binaries)
KIT_REF=<pushed commit SHA or tag> tools/tests/docker-install.sh   # the same in a new Symfony Docker project (Symfony 8.1), kit downloaded from GitHub
KIT_REF=<pushed commit SHA or tag> tools/tests/docker-install.sh --smoke   # Docker CI: representative installed pages, assets and a Live action over HTTPS
npx playwright test                                 # every browser test, in Chromium, Firefox and WebKit: see below
npx playwright test --project=smoke --project=examples   # Toolkit on Chromium, including screenshots and the layout fixture
actionlint                                          # every workflow, with ShellCheck on its run steps (CI pins actionlint 1.7.12 and ShellCheck 0.11.0)
```

For the release-check browser projects and monthly coverage, mutation, timing, and cross-browser screenshot commands,
see [`docs/TESTING.md`](docs/TESTING.md) (*Release checks* and *Monthly job*).

Run `tools/sync-test-host` and `bin/console tailwind:build` first so the PHP tests render the current recipes and CSS.
Use `CREATE_SNAPSHOTS=true bin/phpunit` to create intentionally added snapshots. A change in a component's markup changes its snapshot in
`test-host/tests/Twig/__snapshots__/`: rewrite it with `UPDATE_SNAPSHOTS=true bin/phpunit` and review it like code. CI
runs them with `CREATE_SNAPSHOTS=false`, so a missing snapshot fails there. The patterns are in
[`docs/TESTING.md`](docs/TESTING.md) (*PHP tests*).

`npx playwright test` runs six projects by default. Chromium uses `smoke` and `examples`.
Firefox appends `-firefox` to each name and WebKit appends `-webkit`. Use `--project` to select one or
more projects. The standard Firefox and WebKit projects skip `@screenshot` comparisons and the broad axe
scans of `a11y.spec.ts`. See [Browsers](docs/TESTING.md#browsers) for the cross-browser screenshot report.
A project can leave a spec's tagged cases out, so before reading a red or a green, list what runs:
`npx playwright test --list <spec>` prints each test with its project.

CI runs 8 Chromium shards (and 3 Firefox / 3 WebKit shards, or 4 per engine on `engines_only`), sharing a single
`importmap-packages` artifact downloaded once per run (`tools/ci/wait_for_job.py`). Shards retry a failed test once
and report failures and flakes in the job summary and annotations; see [`docs/TESTING.md`](docs/TESTING.md) (*Reading CI
results*, *Shard balance*, and *Fresh release verification*). Every release (`release/* -> main` and `main`) verifies
the full product fresh with no artifact-marker reuse or prior-run pass borrowing.

- `smoke` checks Toolkit behavior, including forms, Turbo and Live Component labs, the layout fixture's layouts and
  block flows (`/lab/layouts`), hostile props, CSP and interaction counts. Its Chromium accessibility scans cover forms, labs and actual light and dark recipe
  previews. See [Interaction counts](docs/TESTING.md#interaction-counts).
- `examples` compares the README example screenshots and the layout fixture's page screenshots, and runs each
  recipe's own specs (`<recipe>/tests/*.spec.ts`, prepared under `tests/e2e/examples/recipes/`).
- The separate [website browser suite](website/tests/browser/website.spec.ts) scans the generated index, guides
  and recipe pages. It checks the preview iframe URLs and excludes iframe contents from its axe scan.

A test that brings a new technique (a way to provoke a state, to observe a cost, to send what a crafted request
sends) is written up in [`docs/TESTING.md`](docs/TESTING.md), with its core and a link to the spec: apps built with
the kit reuse those patterns.

Every test of every project blocks requests leaving the test host, and fails on a console error, a page error, a local
request that fails or answers >= 400, or a Content Security Policy violation (`tests/e2e/fixtures.ts`).
The test host enforces a strict policy (`test-host/src/EventListener/SecurityHeadersListener.php`): scripts and styles run
only with the request's nonces, which the layouts print (`layouts/README.md`), and no inline event handler or style
attribute runs, README previews included.

Against the Docker test host, run `TEST_HOST_URL=https://localhost npx playwright test --workers=2`: the specs then run PHP in
the container (`tools/test-host-php`). Two workers is what each CI shard runs, against its own test host. A test host started with
other ports or a project name (`docker compose -p <name>`) needs `COMPOSE_PROJECT_NAME`, `HTTP_PORT`, `HTTPS_PORT` and
`HTTP3_PORT` exported in the shell for every command, because `tools/test-host-php` finds the project only from the
environment, and a later `docker compose up` (such as turning Xdebug on) without the ports recreates the test host on the
default ports. Put the HTTPS port in `TEST_HOST_URL` (`https://localhost:8443`). For a manually started native test host, pass its URL in `TEST_HOST_URL` and route Symfony requests with the native setup command above.
For an already running native server, also set `PHP_BINARY=php` or its PHP executable. For managed native servers,
choose a free `TEST_HOST_PORT`. Every port a local run takes comes from a variable, with its default in the file that
reads it: `TEST_HOST_PORT` and `PW_BROWSER_PORT` (the Playwright browser server) in `playwright.config.ts`,
`WEBSITE_PORT` in `website/playwright.config.ts`, and `HTTP_PORT`, `HTTPS_PORT` and `HTTP3_PORT` for the Docker test host. On a shared machine, choose free values
(`ss -ltn` on Linux or `lsof -nP -iTCP -sTCP:LISTEN` on macOS lists the ports in use) and stop only the servers
you started. [The Playwright configuration](playwright.config.ts) defines how the tests connect to
the browser server. Before tests run, `tools/prepare-tests.mjs` checks the stylesheet's source digest in
`test-host/var/tailwind/toolkit-fixtures.sources.sha256`. Labs, the layout fixture, forms and recipe previews share that
one entry, whose inputs include the README examples and the shared recipe and host styles. Playwright prepares runnable copies of the recipe specs in `tests/e2e/examples/recipes/` when it loads
its configuration and rebuilds changed CSS before running tests. Each step holds a lock so concurrent test
processes can share a checkout. When the server uses compiled assets in `test-host/public/assets/`, rerun
`bin/console asset-map:compile` from `test-host/` after rebuilding CSS. A compile left there by the native setup or a
runtime export is served in place of the sources: delete `test-host/public/assets/` to test the current JS and CSS.

The [website](#docs) lists each recipe's examples at `/r/<recipe>/`. The Symfony host renders individual
previews at `/preview/<recipe>/<example>?theme=light` or `?theme=dark`. The example ID comes from the
preceding heading, with `default` under the recipe title and `-2`, `-3` and so on for repeated headings.

### Image pins

Hosted browser CI uses the Microsoft Playwright image pinned in
[`tools/playwright-image.json`](tools/playwright-image.json).

The [Refresh images workflow](.github/workflows/refresh-images.yml) checks the Playwright image pin daily. It proposes pin updates through ordinary PR checks. Set the repository variable `UXOR_IMAGE_REFRESH_APP_CLIENT_ID`
to the client ID of an App installed only for this repository with Contents and Pull requests write access.
Put `UXOR_IMAGE_REFRESH_APP_PRIVATE_KEY` in the `image-refresh` environment and restrict deployment branches
for that environment to `main`. Without the App configuration the workflow reports available changes.
Dependabot's regular version checks run on a consolidated monthly slot targeting `dev` (with auto-rebase
disabled and a 7-day cooldown; security updates remain immediate). GitHub runs the schedules after the
workflows are on the default branch.

## Conventions

- **Behavior in Stimulus only.** Name every kit controller `assets/controllers/uxor_<name>_controller.js`
  (`data-controller="uxor-<name>"`). A controller's `connect()` must work
  when it runs again on the same element, since Turbo and Live Components reconnect controllers. `disconnect()` undoes
  everything `connect()` set up. No global state, and no `DOMContentLoaded` or `turbo:load` listeners. A Stimulus action on
  `turbo:before-cache@document` is allowed, to reset state before Turbo snapshots the page (`popover` closes). A frame
  visit promoted to history dispatches it too, with the page still on screen and the copy already taken: skip the
  reset then, and reset what Back must not show when the copy connects. The `turbo` recipe's module answers both
  questions (`isPromotedFrameCache()`, `isKeptOnCache(element)`, `isCachedCopy(controller, mark)`): import it.
- **Shared code.** Logic two recipes need lives once, in a shared recipe: JS modules in `dialog`
  (`dialog/assets/lib/uxor-dialog.js`, which depends on `turbo`), `floating`, `navigation`, and `turbo` (which ships
  two JS modules, `uxor-turbo.js` and `uxor-pending.js`, and two Stimulus controllers, `uxor-change-cue` and
  `uxor-ephemeral`), plus shared Twig security filters in `attributes` (`SafeAttributesExtension.php`). Each shared JS
  recipe ships a `manifest.json` copying `assets/`, one or more modules under `assets/lib/uxor-<name>.js` (declaring
  any recipe dependencies of its own in `manifest.json`), and a README listing its exports. A recipe imports a shared
  JS module by its relative path (`../lib/uxor-turbo.js`) and lists the recipe in `dependencies.recipe`
  (`tools/recipe-imports.mjs` checks JS imports; `tools/recipe-contracts.mjs` checks direct template and filter
  dependencies, including `attributes`); add any new shared module to `test-host/.gitignore` and a row to
  `docs/RECIPES.md`'s *Shared code* table. A shared function has one meaning wherever it is called: what differs
  between recipes stays in each controller. `node tools/js-duplication.mjs` fails a new copy of 40 tokens or more
  beyond the budget it holds, and a declaration of a name a shared module exports; lower its `BUDGET` when a change
  removes copies.
- **No inline code.** Recipes print no `<style>` element and no `style="…"` or `on…="…"` attribute, and an inline
  `<script>` only in the layouts' `<head>`, with `csp_script_nonce`. A Content Security Policy blocks inline code
  without its nonce, no nonce covers an attribute, and with a nonce per request Turbo reports the `<style>` of every
  page it fetches. Behavior goes in a controller, CSS in the theme, and a size computed from data in an attribute
  other than `style` (`Progress` draws its bar as an `<svg width>`). The test host's policy fails the browser tests on a
  violation (*Checks*).
- **Props that shape markup are checked** (`docs/GUIDE.md`, *Security*). A tag prop (`as`) is lower-cased and kept
  only when it is one of the tags its `##` line lists, right after `{% props %}`:
  `{%- set as = as|lower in ['div', 'a'] ? as|lower : 'div' -%}`. An attribute name taken from data is escaped with
  `|e('html_attr_relaxed')` and dropped when it starts with `on`. A template that prints its `attributes` on an
  element filters them first with `{%- set attributes = attributes|uxor_safe_attributes -%}` from the `attributes`
  recipe (see `button/templates/components/Button.html.twig`): no `on…`, `srcset` or `ping`, and `href`, `formaction`
  and `src`, in any case, through the link and image policies; one that only passes them to another component
  (`{{ ...attributes }}`) leaves it to that component. A link prop goes through `|uxor_safe_url` (see
  `breadcrumb/templates/components/Breadcrumb/Item.html.twig`), and every POST `<form>` action in a recipe template
  goes through `|uxor_safe_url('same_origin', null)` so cross-origin, scheme-relative, and backslash actions omit both
  form and token (`tools/recipe-contracts.mjs` enforces that, alongside direct `attributes`/recipe/Composer dependencies,
  valid prop/CVA/boolean bindings, no `data-turbo-temporary`, no `logout_path()`/`logout_url()`, no secret-like
  `CopyButton` `value`, no duplicate `form_errors(form)` beside `form_widget(form)`, no `app.flashes` under `layouts/*`,
  and no shadowed outer props inside nested `<twig:Child>`). Add each new tag, link, image, or POST action prop to
  `test-host/src/Command/HostilePropsCommand.php`, which `tests/e2e/hostile-props.spec.ts` checks; it also verifies no
  POST `<form>` component is missing from `ACTION_PROPS` and renders every component given `on…` attributes on its own
  (add the markup of one that does not render alone).
- **Recipe format** (checked by `ux-toolkit-kit-lint`):
  - `manifest.json` with `type` and `name`;
  - `README.md` opening with `# Title`, then a one-line summary;
  - each prop in `{% props %}` preceded by a `## <type> <description>` line, and each `{% block %}` preceded by a
    `{##- <description> -#}` comment (see `stat-card/templates/components/StatCard.html.twig`);
  - root element `attributes.defaults({...|tailwind_classes})`, variants with `html_cva`;
  - a controller's `@target`, `@value` and `@action` comment tags, if it has any, match its code.
- **Naming.** Recipe folders in lower kebab case (`stat-card`), components in PascalCase (`StatCard`, parts
  `Sidebar:Item`), controller files in snake case and used in kebab case (`uxor_theme_toggle_controller.js`,
  `data-controller="uxor-theme-toggle"`). Recipe and controller names are UXor interfaces; their origin does not constrain
  naming. Treat changes to shipped names as compatibility changes and document any migration.
- **Colors** only through the theme's role utilities (`bg-brand`, `text-heading`, `border-default`…); text on a solid
  fill through its on-fill role (`text-fg-on-brand` on `bg-brand`, `fg-on-dark` on `bg-dark`…).
- **Motion.** A transition names the properties it animates (`transition-colors`, `transition-[translate,border-color]`,
  never `transition-all`, no layout property unless it is the point, like the sidebar's width) and stops under reduced
  motion with `motion-reduce:transition-none`. Loaders (spinners, skeletons, and autocomplete's remote spinner) stay
  static under reduced motion (`motion-reduce:animate-none`). A controller that waits for a fade before hiding or
  removing an element does it at once under `prefers-reduced-motion`; never wait for a `transitionend` that may not
  come. Use the theme's motion and loading tokens (`--uxor-motion-duration-subtle` at 60ms for fast panel swaps,
  `--uxor-motion-duration-fast` at 100ms for short feedback, `--uxor-motion-duration-normal` at 150ms for drawer, page
  and chart entrances, `--uxor-loading-delay` at 200ms before revealing local pending indicators, and
  `--uxor-change-cue-hold` at 400ms for opt-in change-cue emphasis), the shared `.uxor-transition-*` and
  `.uxor-pending-status` classes in `theme/assets/styles/uxor.css`, and the shared native `<dialog>` transitions in
  `dialog/assets/lib/uxor-dialog.js`. CSS entrances share `--uxor-motion-ease-out`. Update focus and selection as soon
  as the user acts. `tests/e2e/motion.spec.ts` checks each moving recipe.
- **Twig inside components.** In a component's content (`<twig:X>…</twig:X>`), `block('name')` and `{% block %}`
  belong to the component: reach the surrounding template's blocks with `block(outerBlocks.name)`.
- **Turbo forms.** A submitted form answers with a redirect (303) when it succeeds and 422 when it shows errors;
  Turbo Drive rejects a 200.
- **PHP in recipes.** A recipe may ship PHP classes, in `<recipe>/src/UXor/<Recipe>/`: `ux:install` copies
  them into the app's `src/` unchanged, so their namespace is `App\UXor\<Recipe>` (Symfony's default root
  namespace, and apart from the app's own classes). Apps extend them; the classes themselves stay generic. The test host
  autoloads them from the recipe (a `psr-4` line per recipe in `test-host/composer.json`), so it boots before
  `tools/sync-test-host` has copied them: add that line with a new recipe's PHP. The kit
  lint does not read PHP: CI checks its syntax and runs PHPStan at level 8 on it (*Kit PHP* job), and the
  fresh-install tests run it in a new app. The README documents the PHP contract by hand: the generated API section
  covers Twig props and Stimulus controllers only.
- **Never commit** `vendor/`, `test-host/vendor/`, `website/vendor/`, `test-host/var/`, `test-host/public/assets/`, `test-host/assets/vendor/`, `node_modules/`,
  Playwright output (`test-results/`, `playwright-report/`, `playwright-results/`).

### CI and test names

- **Workflows** use short sentence-case names for their responsibility, such as *Release checks* or *Refresh image
  pins*.
- **Jobs** use short sentence-case names that identify what they validate or produce, such as *Browser checks* or
  *Lint kit*. Use a literal display name for a job that can be skipped before matrix expansion. GitHub shows
  that name as written when the job is skipped. Keep the condition at job level so a skip uses no runner.
- **Matrix variants** append the inputs that distinguish each running job in parentheses. Use
  `(<suite> (<browser> <shard>/<total>))` for browser shards, as in *Browser checks (Toolkit browser verification
  (chromium 2/8))*, and the selected version or target for other matrices, as in *Lint kit (locked)*. Keep the base
  name consistent across variants. Verify the labels in Actions for both a run and a skip when changing them.
- **Steps** start with an action verb and name its target, such as *Verify the published release tag*.
- **Job and step IDs** use lower kebab case and describe the job or step's role, as in `lint-kit` or `verify-tag`.
  Keep IDs stable when changing display names.
- **Test titles** state the expected behavior in the present tense and include the condition that changes it. For
  example, `the deploy stops when a newer release appears or the tag moves`. Use group names for shared context
  and include the case or input in parameterized titles. Follow the framework's convention for method names.
- **Names read by tooling** are compatibility interfaces. Search for the exact name in workflow triggers, evidence
  checks, metrics, diagnostics and test selectors before renaming it. Update the consumers and fixtures together.
  Coordinate required check renames with the maintainer and the target branch rulesets. Reserve *CI result* for
  the required full verdict. Use distinct names for partial and skipped verdicts so they cannot satisfy that check.
- **A CI lane's name**, an output of `tools/ci-changes.sh`, is read by that classifier and its cases
  (`tools/tests/ci-changes.sh`), by `LANES` in `tools/ci/plan_lanes.py` and by the jobs in
  `.github/workflows/ci.yml`. A browser lane's names are read further: its test keys by `tools/monthly/trends.py`,
  and its Playwright projects by `.github/workflows/monthly.yml`. Add,
  rename or remove a lane in all of them, with their tests, in one change.

## Adding a recipe

1. Create `<recipe>/manifest.json`. Copy the pinned `$schema` URL from one of this kit's own recipes (`stat-card`),
   which describes the current Toolkit installation format. Then set:
   - `type`: `component`, or `block` for a page section;
   - `name`: the component name (`StatCard`);
   - `copy-files`: `{"templates/": "templates/"}`, plus `"assets/": "assets/"` when the recipe has a controller and
     `"src/": "src/"` when it ships PHP (see *PHP in recipes*);
   - `dependencies`: `recipe` lists the kit recipes it uses directly (including `attributes` when its templates call
     `uxor_safe_attributes` or `uxor_safe_url`), `composer` the packages its templates or PHP need.
     `tailwind_classes` needs `tales-from-a-dev/twig-tailwind-extra:^1.3.0`, `twig/html-extra:^3.24.0` and
     `symfony/ux-twig-component:^3.5`; `html_cva` needs `twig/html-extra` and `twig/extra-bundle`; icons need
     `symfony/ux-icons`. The kit lint's `composer.symbol-undeclared` warning and `node tools/recipe-contracts.mjs`
     report missing direct recipe and Composer dependencies (alongside prop/CVA/boolean and template contract checks).

   Give a package no constraint (`symfony/form`) or a single range (`^3.5`), never `^7.4|^8.0`: `ux:install` prints
   the constraints in a `composer require` command users paste, and the shell reads `|` as a pipe.
2. Add the files: the component in `<recipe>/templates/components/<Name>.html.twig`, each part `<Name>:<Part>` in
   `<recipe>/templates/components/<Name>/<Part>.html.twig`, and a controller in
   `<recipe>/assets/controllers/<snake_name>_controller.js` (`uxor_theme_toggle_controller.js` for `theme-toggle`).
3. Write `<recipe>/README.md` in this order: `# Title`, a one-line summary, a first example, `## Installation` holding
   only the line `::: installation` (the toolkit replaces it with the install steps), `## Usage`, more examples under
   `##` or `###` headings, and `## API Reference` holding `::: api-reference` for recipes with Twig components or
   documented Stimulus controllers. Open each example with ```` ```twig {"preview":true} ````: the test host renders it and
   Playwright screenshots it in light and dark. A plain ```` ```twig ```` block is shown as code only.
4. Run `tools/sync-test-host`, then `(cd test-host && php bin/console tailwind:build && php bin/console asset-map:compile)`: the
   host serves the compiled CSS. Open `/preview/<recipe>/<example>?theme=dark` on the running [Symfony host](#setup).
   To review the rendered documentation and its embedded previews together, build the complete [local site](#docs)
   and open `/uxor/r/<recipe>/`.
   - Icons: Iconify on demand is off in the test host, so import each icon the recipe uses
     (`(cd test-host && php bin/console ux:icons:import lucide:<name>)`) and commit it under `test-host/assets/icons/`.
   - A block that takes a Symfony form gets one for its previews in `test-host/src/Kit/PreviewForms.php`.
5. Record the recipe's screenshots with `npx playwright test --project=examples --update-snapshots=missing`. It writes
   only the baselines that do not exist yet, as `<recipe>/tests/screenshots/<example>-light.png` and `-dark.png`.
   Look at each one, and add them to the same commit as the recipe.
6. A recipe with a controller gets a Playwright spec in `tests/e2e/`. If the behavior must survive Turbo visits,
   frames or streams, or Live Component re-renders, test it on a `/lab` page:
   - add the scenario to `SCENARIOS`, with a route, in `test-host/src/Controller/LabController.php`;
   - add its template to `test-host/templates/lab/`;
   - write the spec as `tests/e2e/lab.<scenario>.spec.ts`;
   - add its path to `tests/e2e/lab-pages.json`. For a route without GET, record its route name and reason in
     `NON_PAGE_ROUTES` in `test-host/tests/Functional/LabPageInventoryTest.php`.

   Either way, add the recipe's row to the matrix of `docs/TEST-INVENTORY.md`: `node tools/test-inventory.mjs` fails
   while a recipe with a controller has no row. `LabPageInventoryTest` checks the scan against Symfony's registered routes.

   If the recipe puts a text, icon or bar color on a background that `tools/contrast/pairs.json` does not cover yet,
   add a row there: `fg`, `bg`, `min` (4.5 for text, 3 for icons, bars and focus rings) and `usage`.
7. Add a row for the recipe to the matching table in `docs/RECIPES.md` (mark it ✦ if it ships a Stimulus
   controller), run `python3 -I -B tools/llms_txt.py` to refresh the website categories and agent indexes,
   and add an entry to `CHANGELOG.md` (see *Changelog*). Commit, then run
   the checks that cover a new recipe: the kit lint, `ux-toolkit-kit-debug`, `python3 -I -B tools/contrast/check.py` if you added pairs, and
   `npx playwright test`. CI runs all of them.

**A test-host route.** Adding, moving or removing a route in `test-host/` changes the same lists each time:

- its `uxor_security` category, on the route or its controller's class
  ([`docs/TEST-HOST-SECURITY.md`](docs/TEST-HOST-SECURITY.md), *Route inventory*), and outside `/lab` the `uxor_csrf`
  mechanism of a route that accepts POST; `RouteSecurityTest` checks both;
- a `/lab` page's path in `tests/e2e/lab-pages.json`, or its name and reason in `NON_PAGE_ROUTES` (step 6);
- the path lists that name the page: `test-host/tests/Security/SecurityHeadersTest.php` and `tests/e2e/inventory.ts`;
- the rows of `docs/TEST-INVENTORY.md` that cite its spec or its test titles, and its screenshot baselines.

## Docs

Build the project website from the repository root with PHP, Composer and Node.js:

```sh
tools/build-static.sh _site --website-only --base-path=/uxor
```

The website reads the guide registry (`website/resources/guides.json`), the Markdown it references and the kit's recipe
sources. Edit a guide at its source. The same tagged content reaches GitHub and the published
website. Website templates, styles and navigation live in `website/`. This build works without installing the test host.

A complete release adds the rendered recipe previews from a second build.
To inspect the combined site locally, serve both outputs under the same base path:

```sh
tools/build-static.sh _site/uxor --base-path=/uxor
python3 -m http.server 8001 --bind 127.0.0.1 --directory _site
```

Open `http://127.0.0.1:8001/uxor/` for the documentation; its recipe pages embed the previews. The public demo app
is a separate project, linked from the kit's site.
Run the [Symfony host](#setup)
to exercise features that need a Symfony server.

The recipe tables in `docs/RECIPES.md` supply the website’s category index, the recipe lists in
`FOR-AGENTS.md` and the release index in `llms.txt`. Edit the table once, then run
`python3 -I -B tools/llms_txt.py` and commit the resulting indexes. CI runs its
`--check` mode in *Contrast*. It fails when:

- a directory with a `manifest.json` is missing from the tables, listed twice, or a row names no recipe;
- the website category index in `website/resources/recipe-categories.json`, `llms.txt` or the generated recipe
  table in `FOR-AGENTS.md` differs from the generator output;
- `FOR-AGENTS.md` or `docs/PROJECT-AGENTS-SNIPPET.md` names a recipe that does not exist (`ux:install <name>`, a
  `<name>/README.md` link).

`llms.txt` describes a published release, never a branch: the version of the newest `## [X.Y.Z]` heading in
`CHANGELOG.md` (the tag `release.yml` puts on the commit that adds it). On the release pull request, before the tag
exists, the script writes it from the working tree with its links at that version; once the tag exists, `llms.txt`
is the copy the tag holds, so a recipe merged since never appears in it before its release. The script reads the
tags (`git fetch --tags` in a shallow clone); `--check` says when the file differs.

**What the docs teach.** Agents copy examples from the markdown, so `python3 -I -B tools/docs_lint.py` (also in *Contrast*)
fails a code block, in any markdown file outside `test-host/`, that shows a palette color (a color utility naming a Tailwind palette color that is not a theme role, from
`tailwindcss/theme.css` and `theme/assets/styles/uxor.css` as the contrast check reads them: `bg-blue-700`, `text-white`); a `dark:` color
override; an inline `on…=` handler; or a `style=` attribute. Raw HTML in prose counts too. Inline code does not: the rules quote what they forbid there. Every line of a recipe's templates
(`<recipe>/templates/**/*.twig`) is checked for palette colors too: text on a solid fill uses its `fg-on-*` role. A
block that shows what not to do says so after its language:

````markdown
```twig do-not
<button onclick="openMenu()">Menu</button>
```
````

A `markdown` block is read as a document: its code blocks are checked, its prose is not.

**Icons.** `python3 -I -B tools/icon_lint.py` (in *Contrast*) reads every `<twig:ux:icon>` and `ux_icon()` in the recipes'
templates and in the markdown, as docs-lint reads it, and fails a name that is not a quoted name of UX Icons'
`lucide` set written in full (`lucide:search`): `ux:icons:lock` only finds those. A name chosen by a Twig
expression (`name="{{ icons[variant] }}"`) passes when it builds no name (no `~`, no text around `{{ }}`), changes
none with a filter other than `default`, every quoted value it can take is a `lucide:` name written in full (keys
and compared strings are not values), and its template or code block writes the names in full (Toast's `icons` map);
the check lists each one. Its cases are in `tools/tests/test_icon_lint.py`.

**Every example has its page.** `node tools/fence-coverage.mjs` (in *Contrast*) reads each recipe's README as the
test host does (`tools/kit/KitReader.php`): a block opening at the start of a line with
```` ```<language> {"preview":true} ```` is an example, named after the heading above it. A block that looks like
one but that the test host skips (indented in a list, JSON that does not parse, `"preview"` not `true`) fails, and so does
a recipe without a README. `tools/build-static.sh` (*Static site*, `pages.yml`) runs it again with `--site` on the assembled release: every recipe needs its `r/<recipe>/` page and a link from the index, every example its light and
dark preview pages, and a saved page that no source names fails too. It then checks all five discovery files
(`sitemap.xml`, `robots.txt`, `llms.txt`, `llms-full.txt`, and `recipes.json`): none names the export's own origin,
`sitemap.xml` lists every recipe page under the base path, `robots.txt` points to the sitemap, `llms-full.txt` names
the public site URL, `recipes.json` is valid JSON, and each Markdown file `llms.txt` links on the site is one the
copy holds (by default the repository's GitHub Pages URL).

**READMEs state the manifest.** `python3 -I -B tools/readme_versions.py` (in *Contrast*) reads each recipe's `README.md`.
It must have the `::: installation` line, on a line of its own outside code blocks: the toolkit renders the install
steps from the recipe's `manifest.json`, which is what `ux:install` reads, so the versions match by construction. A
README writes no version of its own: a table with a Version column outside code blocks fails, even one that matches
the manifest. There is no waiver: fix the README.

**A recipe change comes with its README.** `node tools/readme-pairing.mjs` (in *Contrast*) reads the branch's changes
since the comparison base the *Changes* job computes in the workflow (a merge that brings `dev` in adds
nothing). A recipe whose code changed (any file under it but `README.md` and `tests/`, its `manifest.json`
included) fails unless its `README.md` changed too, or a commit of the branch waives it with a trailer, in the last
paragraph of its message:

```text
fix(alert): correct the variant class order

Docs-waiver: alert class order only, nothing the README shows changes
```

`Docs-waiver: <recipe> <reason>`, one line per recipe: the recipe must exist and the reason must say why the README
still holds. A waiver for another recipe, or without a reason, fails. Each accepted waiver is printed and listed in
the job summary, so reviewers see them; prefer updating the README. Run it before pushing:
`node tools/readme-pairing.mjs`, or `--base <ref>` for another base.

**Renaming the kit.** `manifest.json`'s `name` (the display name) and `homepage` (the repository,
`https://github.com/<owner>/<repo>`) are the only place the tools and the test host read them: `tools/llms_txt.py`
(through `tools/kit_identity.py`), the test host's pages (the `kit_reader` Twig global), the browser tests' index heading,
`tools/tests/docker-install.sh`'s default repository, and `release.yml`'s tag message; the website's base path is the
repository's name (`ci.yml`, `pages.yml`). The markdown keeps literal URLs, because GitHub renders it as written. To
rename: change `manifest.json`, rename the repository on
GitHub, run `python3 -I -B tools/llms_txt.py`, then `python3 -I -B tools/name_check.py` (CI's *Tool tests*, in *Quick checks*, runs it), which lists
every URL of the homepage's repository (`github.com/<owner>/<repo>`, its raw files, `<owner>.github.io/<repo>`) written in another case; the owner's other repositories pass;
`CHANGELOG.md`'s released sections are history and are left as written. The display name in prose (`UXor is…`) and
the code names (`App\UXor`, `uxor-*.js`, `uxor*.css`) are renamed by hand, with a breaking entry in `CHANGELOG.md`.

## Screenshots

`<recipe>/tests/screenshots/*.png` are the baselines Playwright compares screenshots with. Never update them as a
side effect. A visual change is a commit of its own:

1. Run `npx playwright test --project=examples --update-snapshots`. It rewrites every baseline that differs.
2. Keep only the files you meant to change (check `git status`), and review them.

## Commits and pull requests

**Commit titles** use `type(scope): verb and outcome`, or `type: verb and outcome` when the change spans areas.
Write in plain words, begin the description with an imperative verb, and keep it to 72 characters without a
trailing period.

- `type`: `feat` (new recipe or behavior), `fix`, `docs`, `test`, `ci`, `chore` (tooling, dependencies).
- `scope`: the recipe (`sidebar`, `form-theme`) or the area (`test-host`, `ci`, `tools`), in lower kebab case.
- Use the body to explain why and what was checked when the title needs more context.

Examples include `feat(stat-card): show the trend as text` and `fix(layouts): show flash messages in every layout`.

**Branches** follow a deterministic layout so contributors and automation never guess where to target work:

- **`main`** (default branch): the latest published release (what unversioned `ux:install` pulls). Never target
  ordinary pull requests at `main` — *Release checks* rejects any pull request into `main` whose head is not
  same-repository `dev` or `release/X.Y.Z`.
- **`dev`**: the next release and the default target for all ordinary pull requests, Dependabot updates, and daily
  scheduled checks. Start ordinary contribution branches from `dev` and name them `type/short-topic` in
  lower kebab case (`feat/*`, `fix/*`, `docs/*`, `test/*`, `ci/*`, `chore/*`, `refactor/*`), such as
  `fix/modal-focus` or `docs/install-guide`. Keep agent, provider and harness names out of branch prefixes and topics.
- **`work/<initiative>`** (optional, slices: `work/<initiative>--<slice>`): long-running, multi-release initiatives
  kept isolated while `dev` continues shipping patch and minor releases (for example, a multi-week CSS migration).
  Covered by the `work` ruleset (excluding `work/*--*`); track scope and progress in its draft pull request to `dev`,
  merge slice pull requests into `work/<initiative>`, and periodically merge `dev` into it.
- **`release/X.Y.Z`** (optional, short-lived): urgent hotfixes cut from `main` when `dev` already carries later work,
  or an explicit release freeze cut from `dev`. Deleted after merge into `main` (*Releases* below).

Maintainers review and merge contributions; contributors can use a fork and need only the permissions to open a pull
request against `dev`.

**Trying unreleased work in an app.** The consumer documentation (README, `INSTALL.md`, the guide, `FOR-AGENTS.md`,
`llms.txt`, the website) names a release.
Installing from a branch is for contributors: `--kit=https://github.com/xormania/uxor:dev` takes the work merged
since the last release, and a full 40-character commit SHA takes one commit (a branch name holding `/`, such as
`feat/x`, does not work: use its SHA). Without a version, `ux:install` takes `main`.

**Pull request titles** follow the commit title format and describe the overall outcome, such as
`ci: give skipped jobs readable names`. Keep each pull request to one topic. Use GitHub's Draft status while
work is in progress and [the template](.github/pull_request_template.md) to explain why and how it was checked.
GitHub-generated merge titles and automated dependency pull requests use their generated form.

For behavior or test changes, identify the affected guarantees and their tests, including coverage added, changed
or removed, reused test support and any remaining gaps. A short paragraph or list is enough; use a coverage table
when it makes a larger change easier to review. Update [`docs/TEST-INVENTORY.md`](docs/TEST-INVENTORY.md) when its
coverage map changes. Documentation-only changes can simply say that no runtime behavior changed. Report checks
as passed, failed or not run, and give the relevant CI result for the current commit before merge.

**Authorship, attribution, and mentions:** commit under your own authorized Git identity, preserve human authorship and
legal attribution, and never publish which AI model, assistant, provider, or version performed, reviewed, or routed
project work (in commits, branch names, pull requests, issues, comments, files, or artifacts; technical docs may still
name supported tools and integrations). Never write an at-sign followed by an account or team name in public GitHub text
unless [`.github/mention-allowlist`](.github/mention-allowlist) permits it — describe scoped packages, test tags, and
bot commands in plain words.

The *Metadata* workflow runs [`tools/check_github_mentions.py`](tools/check_github_mentions.py) against pull request
titles, descriptions, and new commits (using `.github/mention-allowlist` and `.github/ai-credits` to reject unallowlisted
mentions, AI `<Word>-by:` trailers, and last-paragraph "Generated with" footers). Check outgoing text locally before
pushing:

```bash
python3 tools/check_github_mentions.py --allow-file .github/mention-allowlist --ai-credits-file .github/ai-credits <message-file>
```

Passing this syntax check does not by itself prove compliance with the public work attribution rule.

Use plain words throughout. Pull requests are merged with a merge commit (no squash, no rebase), preserving the
branch's commits and their authorship.

A pull request can be stacked on another: based on its parent's branch, it is retargeted when the parent merges.
Once a commit has been reviewed or verified, adding commits on top of it, rather than rewriting it, keeps that review
valid.

### Test first

Writing the test first is recommended, not required: it helps a pull request through review, because the test is
seen to fail without the change and pass with it. Commit the test before the code, so one commit shows the failure
and the next the pass, and give both results in the pull request. A failure shows the most when it is the assertion
that states the guarantee, with its expected and received values, rather than a timeout or a setup error. When a
change gives the test nothing new to see (a refactor, a value moved to one home), a planted fault can show it instead:
`tools/plant-fault.py` applies one from `tools/planted-faults.json` in a private clone and runs Playwright against it
([`docs/TESTING.md`](docs/TESTING.md), *Fault catalog*); it plants Playwright faults only, so a PHPUnit or website
fault needs a clone made by hand. A fault kept for later is added to `tools/planted-faults.json`, with its case in
`tools/tests/test_planted_faults.py` and its row in *Fault catalog*. Generated copies go in the commit whose source
changed.

**Changelog.** Record user-visible changes in the pull request that makes them. During development, add the
entry under `## [Unreleased]` in [`CHANGELOG.md`](CHANGELOG.md). When the pull request targets a prepared release
branch, add it to that release's numbered section so it appears in the published notes. Use the appropriate
`Added`, `Changed`, `Fixed` or `Removed` category and describe the change from the user's perspective.

## Releases

Versions are git tags `X.Y.Z` without a `v`, for compatibility with supported Toolkit versions
(see [`docs/NOTES.md`](docs/NOTES.md)). The version is declared in one place: a `## [X.Y.Z]` heading in
`CHANGELOG.md`, the number alone. The date a version was published is its tag's and its GitHub Release's.

The maintainer chooses each release number and may skip unused numbers. An agent preparing a release uses the
number the maintainer supplied; changelog categories do not select it. UXor is in the initial `0.x` development
stage described by [Semantic Versioning](https://semver.org/): its public interfaces are not yet stable.
The changelog and release notes describe changes and migration needs, including anything that breaks installed
recipes.

The current release tools publish plain `X.Y.Z` versions. Prereleases such as `0.3.5-rc.1` need support in
version parsing and release publication before this workflow can publish them correctly.
The public website currently follows the latest non-prerelease.

Ordinary releases ship directly from **`dev` → `main`** — keep a draft `Release X.Y.Z` (or `Next release`) pull
request open from `dev` to `main` during the cycle so every merge into `dev` triggers fresh cross-browser,
production-image, and release-suite verification without splitting work onto a parallel branch. On pull requests into
`main`, *Release plan and companions* runs in parallel with the browser and image suites (never blocking them while a
release PR is still in draft), and still gates the required *Release checks* verdict:

- On **`dev` → `main`**, `tools/release-plan.sh --dry-run --ref "$GITHUB_SHA" --expect-new` requires `CHANGELOG.md`
  to add a new untagged `## [X.Y.Z]` heading with notes on the pull request's merge commit.
- On **`release/X.Y.Z` → `main`** (urgent hotfix or optional freeze branch), `tools/release-plan.sh --dry-run --ref "$GITHUB_SHA" --expect X.Y.Z`
  requires that exact version first, untagged, added by the merge commit, with notes.

When ready to cut the release, land one release-cut pull request into `dev` (or commit on `release/X.Y.Z`) that moves
the entries under `## [Unreleased]` to `## [X.Y.Z]`, leaves an empty `## [Unreleased]` section, updates the compare
links at the bottom, and runs `python3 -I -B tools/llms_txt.py`. Compare with the previous actual release: a release of `0.3.5`
after `0.3.2` links `0.3.2...0.3.5`; skipped numbers need no headings or tags. The heading carries no date:
`release.yml` tags and publishes the version after CI passes on `main`, and the tag and the GitHub Release record when.

Run `python3 -I -B tools/llms_txt.py` in that commit. It takes the version from the new changelog heading, so the commit
that `release.yml` tags already contains `llms.txt` linking the chosen tag. During ordinary development,
`llms.txt` keeps the last release's version.

CI runs on the release pull request, as do the release checks (`release-checks.yml`: timings, harsh conditions,
long sessions, wide matrices, fuzzing and properties; [`docs/TESTING.md`](docs/TESTING.md), *Release checks*).
Their timings report against the baseline and fail nothing until their tolerances are set; the other checks can
fail. The release pull request must satisfy all checks required by
[`main`'s ruleset](https://github.com/xormania/uxor/rules), including *CI result* and *Release checks*.
Merging it starts publication after CI passes on `main`.

A fix that cannot wait for the next development release starts from `main` on a short-lived `release/X.Y.Z` branch and
goes to `main` in its own pull request (deleted after merge). The maintainer chooses its version too; prepare its
changelog heading, references and checks as above. This keeps unrelated work on `dev` out of the urgent release.

Once the release pull request is merged and CI passes on `main`, `.github/workflows/release.yml` finishes publication:

1. **Plan tags ([`tools/release-plan.sh`](tools/release-plan.sh)):** maps each `## [X.Y.Z]` heading to the first-parent
   merge commit on `main` that introduced it, extracts its changelog notes at that commit, and fails if an existing tag
   points to another commit. Preview the plan anytime with
   `git fetch origin main --tags && tools/release-plan.sh --dry-run --ref origin/main`.
2. **Verify install:** with a read-only token, installs the merge commit from GitHub in a fresh Symfony Docker app
   (`tools/tests/docker-install.sh`).
3. **Tag and release:** tags that verified commit `X.Y.Z` and publishes the GitHub Release marked *Latest* (if GitHub
   refuses a workflow-modifying tag push, push `git tag -a X.Y.Z <merge commit> -m "UXor X.Y.Z" && git push origin X.Y.Z`
   by hand and re-run `release.yml`).
4. **Sync `main` back into `dev` (`sync-dev`):** using a dedicated GitHub App (`UXOR_RELEASE_SYNC_APP_CLIENT_ID` repo
   variable and `UXOR_RELEASE_SYNC_APP_PRIVATE_KEY` in the `main`-only `release-sync` environment, listed in `dev`'s
   ruleset bypass), strictly fast-forwards `dev` to the newly tagged commit on `main` so `dev` immediately carries tag
   `X.Y.Z` (never force-pushing). If `dev` has already diverged (for example after an urgent hotfix release or a
   concurrent merge to `dev`), `sync-dev` automatically opens a `sync/X.Y.Z` pull request into `dev` instead. If the
   App is not configured (for example on a fork), sync manually with
   `git checkout -b sync/X.Y.Z origin/dev && git merge --no-ff origin/main`.
5. **Publish GitHub Pages (`.github/workflows/pages.yml`):** builds the latest published non-prerelease tag with
   `tools/build-static.sh <dir> --base-path=/<repository> --release-from-tags --branch=main` (combining the static
   website from `website/` and exported recipe previews from `test-host/`), checks that no newer release superseded it,
   deploys to Pages, and verifies `release.json`, `recipes.json`, canonical URLs, `preview/button/default/light/`,
   `sitemap.xml`, `robots.txt`, `llms.txt`, `llms-full.txt`, and Markdown handoffs live.
   If Pages fails after the Release exists, re-run `pages.yml` manually on `main`. Locally, delete
   `test-host/public/assets/` after running a runtime export to resume serving development assets.
