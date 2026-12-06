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

jobs=(lint-kit php static-site runtime-export fresh-install contrast demo workflows prod-image)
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
        website/*) on static-site ;;
        # The workflow, this script and the lanes' plan and verdict (tools/ci/lane-evidence.mjs: what runs, what is
        # reused, what passes) decide what runs: a change to any of them runs everything
        .github/workflows/ci.yml | tools/ci-changes.sh | tools/tests/ci-changes.sh | tools/ci/lane-evidence.mjs) all ;;

        # The production image holds these too (demo/Dockerfile.dockerignore).
        LICENSE | NOTICE) on prod-image ;;

        # Read by people and agents: Contrast checks the generated lists, the plans' status and what the markdown teaches.
        CHANGELOG.md | FOR-AGENTS.md | docs/* | CONTRIBUTING.md | AGENTS.md | SECURITY.md | .agents/* | .claude/*) on contrast ;;
        .github/pull_request_template.md) on contrast ;;
        .github/dependabot.yml) ;;

        # The other workflows. CI cannot run them (they deploy, tag or upload), so it runs the jobs that run what they
        # run: pages.yml builds the static site, release.yml checks the install from GitHub (docker-install.sh) and
        # calls pages.yml. audit.yml and codeql.yml run themselves on the pull request that changes them.
        .github/workflows/pages.yml) on static-site runtime-export workflows ;;
        .github/workflows/release.yml) on static-site runtime-export fresh-install workflows ;;
        .github/workflows/audit.yml | .github/workflows/codeql.yml) on workflows ;;
        # refresh-images.yml runs on its schedule and by hand, never on a push: actionlint only. Its updater's cases
        # (tools/ci/image-refresh.mjs) run in Tool tests, on every run
        .github/workflows/refresh-images.yml) on workflows ;;
        # monthly.yml runs on its schedule and by hand on dev, never on a push, and no job here runs what it runs (the
        # browser tests' opt-in coverage, tests/e2e/coverage.ts, is part of the browser tests below)
        .github/workflows/monthly.yml) on workflows ;;
        # The advisory Jev step every job calls on a failure (.github/actions/jev-diagnosis): a passing job never runs
        # it, so no job checks it by passing; actionlint checks each call's inputs against it
        .github/actions/jev-diagnosis/*) on workflows ;;
        # release-checks.yml runs on the release pull request, daily on dev and by hand, never on a push, and no job
        # here runs it: actionlint only (it is required on the release pull request)
        .github/workflows/release-checks.yml) on workflows ;;
        # jev.yml and metadata.yml run on their own events, never in CI: actionlint only. CODEOWNERS, the mentions'
        # allowlist and the AI credit list are read by Tool tests (the security policy, the mention check's cases), on
        # every run
        .github/workflows/jev.yml | .github/workflows/metadata.yml) on workflows ;;
        .github/CODEOWNERS | .github/mention-allowlist | .github/ai-credits) ;;
        .github/*) all ;;

        # The browser tests and their tools. tools/test-inventory.mjs (Contrast) reads which specs and PHPUnit tests
        # exist and which recipes ship a controller.
        # Kit PHP's LabPageInventoryTest and the browser accessibility scan read the same list of lab pages.
        tests/e2e/lab-pages.json) on php demo ;;
        # The release checks' own specs and their leak detector run in the release projects only (playwright.config.ts,
        # with RELEASE_CHECKS: release-checks.yml), never in CI's browser job; the inventory names the specs, and the
        # detector's cases run in Tool tests
        tests/e2e/release.*.spec.ts) on contrast ;;
        tests/e2e/leak-detector.mjs) ;;
        tests/e2e/*.spec.ts) on contrast demo ;;
        # tools/playwright-image.*: the browser image the browser job pulls and playwright.config.ts runs (its cases run
        # in Tool tests, on every run)
        tests/* | playwright.config.ts | tools/prepare-tests.mjs) on demo ;;
        tools/playwright-image.mjs | tools/playwright-image.json) on static-site demo ;;
        package.json | package-lock.json) on static-site contrast demo ;;

        # Repository tools, each with the jobs that run it
        tools/ci/image-refresh*) ;;
        tools/contrast/* | tools/llms-txt.mjs | tools/docs-lint.mjs | tools/test-inventory.mjs) on contrast ;;
        llms.txt) on static-site contrast ;;
        # The kit's name and repository from manifest.json: llms-txt (Contrast) writes them, name-check reads them; the
        # demo reads manifest.json itself
        tools/kit-identity.mjs) on contrast ;;
        # icon-lint runs in Contrast; its cases in Tool tests, on every run
        tools/icon-lint.mjs) on contrast ;;
        tools/fence-coverage.mjs) on contrast static-site runtime-export ;;
        # The README checks: Contrast runs them and their cases, the browser job's node --test runs the cases too
        tools/readme-versions.mjs | tools/readme-pairing.mjs) on contrast ;;
        tools/build-static.sh) on static-site runtime-export ;;
        tools/tests/fresh-install.sh | tools/tests/check-fresh-app.sh | tools/tests/docker-install.sh) on fresh-install ;;
        tools/tests/install-scenario.sh) on fresh-install ;;
        tools/tests/live-action.php | tools/tests/fixtures/fresh-app/*) on fresh-install ;;
        tools/tests/sync-demo.sh | tools/tests/fixtures/sync-kit/*) on demo ;;
        tools/phpstan.neon | tools/ci/phpstan/composer.json | tools/ci/phpstan/composer.lock) on php ;;
        # The jobs' own CI tools: Kit PHP turns its JUnit report into failed attempts; Jev diagnoses both jobs' failures;
        # the rest (the results summary, the job metrics, the shard plan) is the browser job's. CI result, which runs on
        # every run, also runs ci-metrics.mjs and the shard plan's timings
        # Advisory steps only (after a failure, or the job metrics), Jev's diagnosis from jev.yml's own checkout, and the
        # release checks' tools: no CI job's verdict depends on them, so their cases (Tool tests) check them
        tools/ci/junit-attempts.mjs | tools/ci/jev-diagnosis.mjs | tools/ci/jev-observe.mjs | tools/ci/jev-ci.json | tools/ci/step-attempts.mjs) ;;
        tools/ci/ci-metrics.mjs | tools/ci/release-checks.mjs | tools/ci/release-evidence.mjs | tools/ci/release-failure.mjs | tools/ci/release-timings.mjs) ;;
        tools/ci/with-playwright-browser.sh) on static-site ;;
        tools/ci/background.mjs) on static-site demo ;;
        # the shard plan and the results summary (run-provenance.mjs is its import) decide the browser job's verdict
        tools/ci/*) on demo ;;
        # Tools' cases and their fixtures, and the monthly report tools: Tool tests runs them on every run
        # The name check reads every file, so Tool tests runs it on every run too
        tools/tests/*.test.mjs | tools/tests/fixtures/playwright-results/* | tools/tests/fixtures/junit/* | tools/tests/fixtures/ci-metrics/* | tools/monthly/*) ;;
        tools/name-check.mjs) ;;
        # release.yml's plan: Workflows runs its cases and its dry run
        tools/release-plan.sh | tools/tests/release-plan.sh) on workflows ;;
        # Tool tests runs each of these against the real kit or its own config, on every run, and nothing else does
        tools/check-companions.mjs | tools/check-github-mentions.mjs | tools/js-duplication.mjs | tools/kit-former-names.json) ;;
        tools/recipe-imports.mjs | tools/security-policy.mjs | tools/security-sinks.json | tools/tests/fixtures/release-checks/*) ;;
        # The kit archive allowlist runs in Quick checks on every run and in Lint kit
        tools/check-kit-archive.mjs) on lint-kit ;;
        # the PHP binary of the browser tests against a Docker demo (playwright.config.ts, PHP_BINARY)
        tools/demo-php) on demo ;;
        # tools/sync-demo also builds the production image: its builder copies the recipes into the demo with it
        tools/kit/*) on php static-site runtime-export demo prod-image ;;
        tools/sync-demo) on php runtime-export demo prod-image ;;
        # the production image's harness: a change to it runs it
        tools/tests/prod-image.sh) on php runtime-export demo prod-image ;;
        tools/*) on php runtime-export demo ;;


        # The remaining lab templates and OAuth fixture are exercised by the Toolkit projects.
        # The shared fallback still covers eagerly loaded controllers, including the lab's Dropzone listener.
        demo/templates/lab/* | demo/templates/oauth/* | demo/src/Controller/OAuthDemoController.php) on php runtime-export demo prod-image ;;

        # Shared Symfony host and build inputs. docker-install.sh copies
        # the demo's Compose file and Caddyfile into a fresh Symfony Docker project. The demo image's build inputs also
        # run the production image's lane (demo/Dockerfile, target frankenphp_prod, built and run by
        # tools/tests/prod-image.sh), which no other job builds.
        demo/compose.yaml | demo/frankenphp/Caddyfile) on php runtime-export demo fresh-install prod-image ;;
        demo/Dockerfile | demo/Dockerfile.dockerignore | demo/compose.override.yaml | demo/frankenphp/*) on php runtime-export demo prod-image ;;
        # what the production image installs and how it boots in prod: its packages and its configuration. Lint kit also
        # installs the symfony/ux-toolkit version the lock holds (its locked lane reads it on each run)
        demo/composer.lock) on php runtime-export demo prod-image lint-kit ;;
        demo/composer.json | demo/config/*) on php runtime-export demo prod-image ;;
        demo/tests/*) on php runtime-export demo contrast ;;
        # the rest of what the image admits (demo/Dockerfile.dockerignore): the app runs differently in prod (no
        # development package, no Toolkit bundle), so a change to any of its files runs the image
        demo/bin/* | demo/src/* | demo/templates/* | demo/assets/* | demo/public/* | demo/.env | demo/importmap.php | demo/symfony.lock) on php runtime-export demo prod-image ;;
        demo/*) on php runtime-export demo ;;

        # A recipe's own specs and screenshot baselines: only the browser tests read them, and the
        # inventory check which specs exist
        */tests/*.spec.ts) on contrast demo ;;
        */tests/*) on demo ;;

        # The kit's README.md is read by people and agents and by Contrast (what the markdown teaches);
        # no install, lint, PHP test or page reads it.
        README.md) on contrast ;;
        INSTALL.md) on static-site contrast ;;

        # The runtime and installs consume the root kit assets. The published website serves its own CSS and JS.
        kit.css) on lint-kit php runtime-export fresh-install contrast demo prod-image ;;
        kit.js) on lint-kit php runtime-export fresh-install demo prod-image ;;

        # Anything else is part of the kit (recipes, manifest.json, .gitattributes...).
        # Contrast checks the theme's roles, what the markdown teaches and the palette colors of the recipes' templates
        # (tools/docs-lint.mjs), the recipe tables and the controllers' rows; it reads every file in a directory (a
        # recipe: tools/readme-pairing.mjs pairs its code with its README, tools/readme-versions.mjs its README with its
        # manifest) and the root files below
        *)
            # A recipe's README.md (one level down): the toolkit's lint checks its headings, the gallery's page renders
            # it, the demo and browser tests render its preview examples, Kit PHP checks those examples for known
            # recipes, and Contrast reads it; the installs never read it.
            if [[ $path =~ ^[^/]+/README\.md$ ]]; then
                on lint-kit static-site runtime-export demo contrast prod-image
                [ -f "${path%%/*}/manifest.json" ] && on php
                continue
            fi
            on lint-kit php static-site runtime-export fresh-install demo
            # The production image holds what its allow-list names (demo/Dockerfile.dockerignore) and renders it without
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
                case "$path" in
                    # Root files omitted from the production image's runtime context.
                    icon.svg | .gitattributes | .gitignore | .editorconfig) ;;
                    *) on prod-image ;;
                esac
            fi
            case "$path" in
                # manifest.json: llms.txt holds its description, name and homepage (tools/llms-txt.mjs)
                */* | manifest.json) on contrast ;;
            esac
            ;;
    esac

    # What Contrast's lints read wherever it lies: any markdown outside demo/ (tools/docs-lint.mjs, tools/icon-lint.mjs)
    # and a recipe's templates (tools/docs-lint.mjs, tools/icon-lint.mjs). The demo's copies of the recipes are not read.
    if [[ $path != demo/* && ( $path == *.md || ( $path != website/* && $path =~ ^[^/]+/templates/ ) ) ]]; then on contrast; fi
done

for job in "${jobs[@]}"; do echo "$job=${run[$job]}"; done
