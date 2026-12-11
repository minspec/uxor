#!/usr/bin/env bash
#
# Which CI jobs a change could affect. Reads the changed paths, one per line, on stdin and prints one
# `<job>=true|false` line per job of .github/workflows/ci.yml, for $GITHUB_OUTPUT. A job is skipped only when none of
# the paths could change what it checks. A path not listed counts as part of the kit, which runs every job but
# Contrast and Workflows (a recipe's templates and markdown run Contrast too). A workflow runs Workflows
# (actionlint) and the jobs that run the same commands it runs; a workflow or a file under .github/ that is not listed
# runs everything. Tool tests runs on every push, so a file only it reads selects no job; it also checks the test
# inventory, which a renamed or added file anywhere can break.
#
# Usage: git diff --name-only --no-renames <base> HEAD | tools/ci-changes.sh <base>
# Test:  tools/tests/ci-changes.sh

set -euo pipefail

jobs=(lint-kit php static-site runtime-export fresh-install contrast test-host workflows prod-image)
declare -A run
for job in "${jobs[@]}"; do run[$job]=false; done

all() { for job in "${jobs[@]}"; do run[$job]=true; done; }
on() { for job in "$@"; do run[$job]=true; done; }

# The static website publishes the guides listed in this catalog. A newly added guide must select static-site
# whatever directory its source lives in. A malformed catalog selects static-site conservatively.
guide_paths=$(jq -er '
    if type == "object" and all(.[]; (.file | type == "string" and length > 0))
    then .[].file else error("invalid guide catalog") end
' website/resources/guides.json) || guide_paths='*'
while IFS= read -r path; do
    [ -n "$path" ] || continue
    if [[ $guide_paths == '*' || $'\n'$guide_paths$'\n' == *$'\n'"$path"$'\n'* ]]; then
        on static-site
    fi
    case "$path" in
        # The standalone website owns its templates, dependencies, static browser tests and assets.
        # tools/llms_txt.py (Contrast) reads website/resources/guides.json and verifies website/resources/recipe-categories.json.
        website/resources/guides.json | website/resources/recipe-categories.json) on static-site contrast ;;
        website/*) on static-site ;;
        # The workflow, this script, the lane planner (tools/ci/plan_lanes.py), and the browser selector
        # (tools/ci/select_browser_tests.py) decide what runs: a change to any of them runs everything fresh
        .github/workflows/ci.yml | tools/ci-changes.sh | tools/ci/plan_lanes.py | tools/ci/select_browser_tests.py) all ;;

        # The production image holds these too (test-host/Dockerfile.dockerignore).
        LICENSE | NOTICE) on prod-image ;;

        # Read by people and agents: Contrast checks the generated lists and what the markdown teaches.
        CHANGELOG.md | FOR-AGENTS.md | docs/* | CONTRIBUTING.md | AGENTS.md | CLAUDE.md | SECURITY.md | .agents/* | .claude/*) on contrast ;;
        .github/pull_request_template.md) on contrast ;;
        .github/dependabot.yml) ;;

        # The other workflows. CI cannot run them (they deploy, tag or upload), so it runs the jobs that run what they
        # run: pages.yml builds the static site, release.yml checks the install from GitHub (docker-install.sh) and
        # calls pages.yml. audit.yml and codeql.yml run themselves on the pull request that changes them.
        .github/workflows/pages.yml) on static-site runtime-export workflows ;;
        .github/workflows/release.yml) on static-site runtime-export fresh-install workflows ;;
        .github/workflows/audit.yml | .github/workflows/codeql.yml) on workflows ;;
        # refresh-images.yml runs on its schedule and by hand, never on a push: actionlint only. Its updater's cases
        # (tools/ci/image_refresh.py) run in Tool tests, on every run
        .github/workflows/refresh-images.yml) on workflows ;;
        # monthly.yml runs on its schedule and by hand on dev, never on a push, and no job here runs what it runs (the
        # browser tests' opt-in coverage, tests/e2e/coverage.ts, is part of the browser tests below)
        .github/workflows/monthly.yml) on workflows ;;
        # release-checks.yml runs on the release pull request, daily on dev and by hand, never on a push, and no job
        # here runs it: actionlint only (it is required on the release pull request)
        .github/workflows/release-checks.yml) on workflows ;;
        # metadata.yml runs on its own events, never in CI: actionlint only. CODEOWNERS, the mentions'
        # allowlist and the AI credit list are read by Tool tests (the security policy, the mention check's cases), on
        # every run
        .github/workflows/metadata.yml) on workflows ;;
        .github/CODEOWNERS | .github/mention-allowlist | .github/ai-credits) ;;
        .github/*) all ;;

        # The browser tests and their tools. tools/test_inventory.py runs unconditionally in Tool tests
        # (Quick checks), so browser spec paths do not need to select Contrast.
        # Kit PHP's LabPageInventoryTest and the browser accessibility scan read the same list of lab pages.
        tests/e2e/lab-pages.json) on php test-host ;;
        # The release checks' own specs run in the release projects only (playwright.config.ts, with RELEASE_CHECKS:
        # release-checks.yml), never in CI's browser job; Tool tests' inventory check runs on every push.
        # Playwright helper unit tests (tests/e2e/*.test.mjs) and leak-detector.mjs run in Browser checks (shard 1).
        tests/e2e/release.*.spec.ts) ;;
        tests/perf/baseline.json) ;;
        # tests/e2e/playwright-image.mjs and tools/playwright-image.json pin the browser image used by static-site and test-host
        tests/e2e/playwright-image.mjs | tools/playwright-image.json) on static-site test-host ;;
        tests/e2e/leak-detector.mjs | tests/e2e/*.test.mjs | tests/e2e/prepare-tests.mjs) on test-host ;;
        tests/* | playwright.config.ts) on test-host ;;
        # Quick checks runs pure Python + PHP without Node.js; only Playwright jobs install npm dependencies.
        package.json | package-lock.json) on static-site test-host ;;

        # Repository tools, each with the jobs that run it
        tools/ci/image_refresh* | tools/ci/__init__.py) ;;
        tools/lib/kit.py) on contrast static-site runtime-export ;;
        # tools/lib/php-sinks.php is executed only by tools/security_policy.py in unconditional Tool tests.
        tools/lib/php-sinks.php) ;;
        tools/companions.json | tools/ontology.json) on static-site contrast ;;
        tools/contrast/* | tools/lib/* | tools/llms_txt.py | tools/docs_lint.py) on contrast ;;
        llms.txt) on static-site contrast ;;
        # The kit's name and repository from manifest.json: llms_txt (Contrast) writes them, name_check reads them; the
        # test-host reads manifest.json itself
        tools/kit_identity.py) on contrast ;;
        # icon_lint runs in Contrast; its cases in Tool tests, on every run
        tools/icon_lint.py) on contrast ;;
        tools/fence_coverage.py) on contrast static-site runtime-export ;;
        # The README checks: Contrast runs them and their cases
        tools/readme_versions.py | tools/readme_pairing.py | tools/php-surface.php) on contrast ;;
        tools/build-static.sh) on static-site runtime-export ;;
        tools/tests/fresh-install.sh | tools/tests/check-fresh-app.sh | tools/tests/docker-install.sh) on fresh-install ;;
        tools/tests/install-scenario.sh) on fresh-install ;;
        tools/tests/live-action.php | tools/tests/fixtures/fresh-app/*) on fresh-install ;;
        # Kit PHP runs tools/tests/sync-test-host.sh against its fixture kit.
        tools/tests/sync-test-host.sh | tools/tests/fixtures/sync-test-host/*) on php ;;
        tools/phpstan.neon | tools/ci/phpstan/composer.json | tools/ci/phpstan/composer.lock) on php ;;
        # The release checks' tools: no CI push job runs them, so their cases (Tool tests) check them
        tools/ci/release_checks.py | tools/ci/release_evidence.py | tools/ci/release_failure.py | tools/ci/release_timings.py) ;;
        tools/ci/with-playwright-browser.sh) on static-site ;;
        tools/ci/background.py | tools/ci/image_cache.py) on static-site test-host ;;
        # the shard plan and the results summary (run_provenance.py is its import) decide the browser job's verdict
        tools/ci/*) on test-host ;;
        # Tools' cases and their fixtures, and the monthly report tools: Tool tests runs them on every run
        # The name check, ontology check, test inventory, and kit archive allowlist also run unconditionally in Tool tests
        tools/tests/test_*.py | tools/tests/ci-changes.sh | tools/tests/witnesses.py | tools/tests/workflow_step.py | tools/tests/__init__.py | tools/tests/fixtures/playwright-results/* | tools/tests/fixtures/release-checks/* | tools/monthly/* | tools/__init__.py) ;;
        tools/name_check.py | tools/ontology.py | tools/test_inventory.py | tools/check_kit_archive.py) ;;
        # release.yml's plan: Workflows runs its cases and its dry run
        tools/release-plan.sh | tools/tests/release-plan.sh) on workflows ;;
        # Tool tests runs each of these against the real kit or its own config, on every run, and nothing else does
        tools/check | tools/check_companions.py | tools/check_github_mentions.py | tools/js_duplication.py) ;;
        tools/recipe_contracts.py | tools/recipe_imports.py | tools/security_policy.py) ;;
        # Kit PHP's TwigAstContractTest verifies exact |raw parity against tools/security-sinks.json (Tool tests also checks it).
        tools/security-sinks.json) on php ;;
        tools/plant-fault.py | tools/test-host-router.php | tools/planted-faults.json) ;;
        # the PHP binary of the browser tests against a Docker test host (playwright.config.ts, PHP_BINARY)
        tools/test-host-php) on test-host ;;
        # tools/sync-test-host also builds the production image: its builder copies the recipes into the test host with it
        tools/kit/*) on php static-site runtime-export test-host prod-image ;;
        tools/sync-test-host) on php runtime-export test-host prod-image ;;
        # the production image's harness: only the prod-image job runs it
        tools/tests/prod-image.sh) on prod-image ;;
        tools/*) on php runtime-export test-host ;;


        # The remaining lab templates and OAuth fixture are exercised by the Toolkit projects.
        # The shared fallback still covers eagerly loaded controllers, including the lab's Dropzone listener.
        test-host/templates/lab/* | test-host/templates/oauth/* | test-host/src/Controller/OAuthFixtureController.php) on php runtime-export test-host prod-image ;;

        # Shared Symfony host and build inputs. docker-install.sh copies
        # the test host's Compose file and Caddyfile into a fresh Symfony Docker project. The test host image's build inputs also
        # run the production image's lane (test-host/Dockerfile, target frankenphp_prod, built and run by
        # tools/tests/prod-image.sh), which no other job builds. Kit PHP's ProductionConfigurationTest reads test-host/Dockerfile.
        test-host/Dockerfile) on php test-host prod-image ;;
        test-host/compose.yaml | test-host/frankenphp/Caddyfile) on fresh-install test-host prod-image ;;
        test-host/Dockerfile.dockerignore | test-host/compose.override.yaml | test-host/frankenphp/*) on test-host prod-image ;;
        # tools/tests/prod-image.sh parses test-host/.gitignore directly; Browser checks' tracked-files check also relies on it.
        test-host/.gitignore) on test-host prod-image ;;
        test-host/.editorconfig) ;;
        # what the production image installs and how it boots in prod: its packages and its configuration. Lint kit also
        # installs the symfony/ux-toolkit version the lock holds (its locked lane reads it on each run)
        test-host/composer.lock) on php runtime-export test-host prod-image lint-kit ;;
        test-host/composer.json | test-host/config/*) on php runtime-export test-host prod-image ;;
        # PHPUnit tests, test-only env/config, and Mate guidance are checked exclusively by Kit PHP (Tool tests' inventory check runs unconditionally).
        test-host/tests/* | test-host/phpunit.dist.xml | test-host/.env.test | test-host/AGENTS.md | test-host/CLAUDE.md | test-host/mate/*) on php ;;
        # the rest of what the image admits (test-host/Dockerfile.dockerignore): the app runs differently in prod (no
        # development package, no Toolkit bundle), so a change to any of its files runs the image
        test-host/bin/* | test-host/src/* | test-host/templates/* | test-host/assets/* | test-host/public/* | test-host/.env | test-host/importmap.php | test-host/symfony.lock) on php runtime-export test-host prod-image ;;
        test-host/*) on php runtime-export test-host ;;

        # A recipe's own specs and screenshot baselines: only the browser tests read them (Tool tests' inventory check runs unconditionally)
        */tests/*) on test-host ;;

        # The kit's README.md is read by people and agents and by Contrast (what the markdown teaches);
        # no install, lint, PHP test or page reads it.
        README.md) on contrast ;;
        INSTALL.md) on static-site contrast ;;

        # Repository metadata and archive-only root files: never need the test host browser shards.
        .gitignore | .editorconfig | mago.toml) ;;
        .gitattributes) on lint-kit fresh-install ;;
        icon.svg) on lint-kit ;;

        # The runtime and installs consume the root kit assets. The published website serves its own CSS and JS.
        kit.css) on lint-kit php runtime-export fresh-install contrast test-host prod-image ;;
        kit.js) on lint-kit php runtime-export fresh-install test-host prod-image ;;

        # Anything else is part of the kit (recipes, manifest.json, .gitattributes...).
        # Contrast checks the theme's roles, what the markdown teaches and the palette colors of the recipes' templates
        # (tools/docs_lint.py), the recipe tables and the controllers' rows; it reads every file in a directory (a
        # recipe: tools/readme_pairing.py pairs its code with its README, tools/readme_versions.py its README with its
        # manifest) and the root files below
        *)
            # A recipe's README.md (one level down): the toolkit's lint checks its headings, the website's page renders
            # it, the test host and browser tests render its preview examples, Kit PHP checks those examples for known
            # recipes, and Contrast reads it; the installs never read it.
            if [[ $path =~ ^[^/]+/README\.md$ ]]; then
                on lint-kit static-site runtime-export test-host contrast prod-image
                [ -f "${path%%/*}/manifest.json" ] && on php
                continue
            fi
            on lint-kit php static-site runtime-export fresh-install test-host
            # The production image holds what its allow-list names (test-host/Dockerfile.dockerignore) and renders it without
            # the development packages: the runtime's root files (kit.css, kit.js, manifest.json), and from each
            # recipe its manifest.json, README.md, templates/, assets/, src/ and
            # config/. A change to any of them runs the image's lane, and so does a path in no known place (a new
            # top-level directory, a new root file, a top-level directory deleted), which can need the list changed. A
            # recipe's tests/ and anything else the list leaves out do not.
            if [[ $path == */* ]]; then
                if [ -f "${path%%/*}/manifest.json" ]; then
                    [[ $path =~ ^[^/]+/(manifest\.json$|(templates|assets|src|config)/) ]] && on prod-image
                else
                    on prod-image
                fi
            else
                on prod-image
            fi
            case "$path" in
                # manifest.json: llms.txt holds its description, name and homepage (tools/llms_txt.py)
                */* | manifest.json) on contrast ;;
            esac
            ;;
    esac

    # What Contrast's lints read wherever it lies: any markdown outside test-host/ (tools/docs_lint.py, tools/icon_lint.py)
    # and a recipe's templates (tools/docs_lint.py, tools/icon_lint.py). The test host's copies of the recipes are not read.
    if [[ $path != test-host/* && ( $path == *.md || ( $path != website/* && $path =~ ^[^/]+/templates/ ) ) ]]; then on contrast; fi
done

for job in "${jobs[@]}"; do echo "$job=${run[$job]}"; done
