#!/usr/bin/env bash
#
# tools/ci-changes.sh: for each change below, the CI jobs it runs. A job missing from a case's list must be skipped.
# check takes the changed paths; check_git makes the change in a scratch repository and reads its paths as CI does
# (git diff --name-only --no-renames), so a deletion or a rename is classified by every path it touches.

set -euo pipefail
cd "$(dirname "$0")/../.."

# Give fixed lane cases their own guide catalog. Keep the real recipe manifests so
# classifications that check recipe directories still exercise this checkout's layout.
root=$PWD
inputs=$(mktemp -d)
trap 'rm -rf -- "$inputs"' EXIT
mkdir -p "$inputs/website/resources"
catalog="$inputs/website/resources/guides.json"
echo '{"sample":{"file":"docs/new-user-guide.md"}}' > "$catalog"
for manifest in */manifest.json; do
    recipe=${manifest%/manifest.json}
    ln -s "$root/$recipe" "$inputs/$recipe"
done
select_jobs() (cd "$inputs" && "$root/tools/ci-changes.sh")

failures=0
check() {
    local expected="$1"; shift
    local actual
    actual=$(printf '%s\n' "$@" | select_jobs | sed -n 's/=true$//p' | paste -sd ' ' -)
    if [ "$actual" != "$expected" ]; then
        echo "FAIL: $* -> '$actual', expected '$expected'"
        failures=$((failures + 1))
    fi
}

# the change, as git commands run in a scratch repository holding every workflow of this one
check_git() {
    local expected="$1" change="$2"
    local repo actual
    repo=$(mktemp -d)
    (
        cd "$repo"
        git init -q && mkdir -p .github/workflows
        cp "$OLDPWD"/.github/workflows/*.yml .github/workflows/
        git add -A && git -c user.name=t -c user.email=t@t commit -qm base
        eval "$change"
        git -c user.name=t -c user.email=t@t commit -qam change
    )
    actual=$(git -C "$repo" diff --name-only --no-renames HEAD^ HEAD | select_jobs | sed -n 's/=true$//p' | paste -sd ' ' -)
    rm -rf "$repo"
    if [ "$actual" != "$expected" ]; then
        echo "FAIL: $change -> '$actual', expected '$expected'"
        failures=$((failures + 1))
    fi
}

all='lint-kit php static-site runtime-export fresh-install contrast demo workflows prod-image'
kit='lint-kit php static-site runtime-export fresh-install demo'
kit_contrast='lint-kit php static-site runtime-export fresh-install contrast demo'

# the classifier prints a line for each lane of ci.yml's Changes job and no other, whatever the change
for paths in '' some-new-file.txt .github/workflows/ci.yml tests/e2e/examples/pages.spec.ts; do
    printed=$(printf '%s\n' "$paths" | select_jobs | sed 's/=.*$//' | paste -sd ' ' -)
    if [ "$printed" != "$all" ]; then
        echo "FAIL: ${paths:-no path} -> lines for '$printed', expected '$all'"
        failures=$((failures + 1))
    fi
done

# Read by people only
check ''                          .github/dependabot.yml
check 'static-site'               website/templates/pages/base.html.twig website/assets/site.css
check 'static-site'               website/tests/browser/website.spec.ts website/composer.lock
check 'contrast demo'            tests/e2e/examples/pages.spec.ts
check 'contrast demo'   tests/e2e/a11y.spec.ts tests/e2e/csp.spec.ts tests/e2e/theme-toggle.spec.ts
check 'contrast demo'   tests/e2e/examples/fit.spec.ts
check 'contrast demo'   tests/e2e/examples/baselines.spec.ts
check 'contrast demo'   tests/e2e/lab.section-nav.spec.ts
check 'php runtime-export demo prod-image' demo/assets/styles/toolkit-fixtures.css
check 'php runtime-export demo prod-image'     demo/templates/lab/components/LiveAutocomplete.html.twig
check 'php runtime-export demo prod-image'     demo/src/Controller/OAuthDemoController.php
check 'php runtime-export demo prod-image'     demo/templates/oauth/account.html.twig
for path in demo/templates/lab/{nav_menu,_nav_menu_items,_header}.html.twig \
    demo/src/Controller/{Forms,Preview}Controller.php demo/assets/controllers/dropzone_echo_controller.js; do
    check 'php runtime-export demo prod-image' "$path"
done
check 'php runtime-export demo prod-image' demo/templates/shared/_brand.html.twig demo/assets/styles/shared.css demo/config/packages/symfonycasts_tailwind.yaml
check 'php static-site runtime-export demo prod-image' tools/kit/KitReader.php

# Read by people and agents: Contrast checks the generated lists, the plans and what the markdown teaches
check 'contrast'                  .github/pull_request_template.md
check 'contrast'                  docs/ROADMAP.md CONTRIBUTING.md AGENTS.md docs/NOTES.md .agents/skills/contributing-pr-review/SKILL.md .claude/skills/contributing-pr-review
check 'contrast'                  CHANGELOG.md
check 'contrast'                  docs/TESTING.md
check 'contrast'                  docs/APPLICATION-TESTING.md
check 'contrast'                  FOR-AGENTS.md
check 'contrast'                  docs/RECIPES.md docs/PROJECT-AGENTS-SNIPPET.md
# The website publishes the guides listed in website/resources/guides.json.
check 'contrast'                  docs/GUIDE.md
check 'prod-image'                LICENSE
check 'prod-image'                NOTICE
check 'contrast'                  tools/docs-lint.mjs tools/llms-txt.mjs
# The standalone publisher exports llms.txt and Contrast checks its source.
check 'static-site contrast' llms.txt
check 'contrast'                  tools/test-inventory.mjs
check 'contrast'                  tools/icon-lint.mjs
check ''                          tools/tests/icon-lint.test.mjs
# What the lints read wherever it lies: a recipe's templates (icon-lint) and any markdown outside demo/ (docs-lint,
# icon-lint); the demo's copies of the recipes are not read
check "$kit_contrast prod-image"     input/templates/components/Input.html.twig
check "$kit_contrast prod-image"     kbd/templates/components/Kbd.html.twig
check "$kit_contrast prod-image"     dropdown/templates/components/Dropdown/SubTrigger.html.twig
check 'contrast demo'             tests/e2e/NOTES.md
check 'php runtime-export contrast demo' tools/NOTES.md
check 'php runtime-export demo prod-image' demo/templates/components/Input.html.twig
check 'php runtime-export demo'      demo/README.md
# the lock Lint kit's locked lane reads the Toolkit version from
check 'lint-kit php runtime-export demo prod-image' demo/composer.lock
check 'static-site runtime-export contrast'      tools/fence-coverage.mjs
check 'static-site runtime-export'               tools/build-static.sh
# INSTALL.md supplies the standalone install page and Contrast.
check 'static-site contrast'      INSTALL.md
# the kit's README.md: no install, lint, PHP test or page reads it; Contrast does
check 'contrast'                  README.md

# A workflow: actionlint reads it, and the jobs that run what it runs check that part (a workflow's own triggers run
# the rest: audit.yml and codeql.yml run on the pull request that changes them)
check 'static-site runtime-export workflows'     .github/workflows/pages.yml
check 'static-site runtime-export fresh-install workflows' .github/workflows/release.yml
check 'workflows'                 .github/workflows/audit.yml
check 'workflows'                 .github/workflows/codeql.yml
check 'workflows'                 .github/workflows/refresh-images.yml
check ''                          tools/ci/image-refresh.mjs
# monthly.yml runs on its schedule and by hand, never on a push: actionlint only. Its tools' cases (tools/monthly/) run
# in Tool tests, on every run, so they select no job; the browser tests' opt-in coverage (tests/e2e/coverage.ts) is part
# of the browser tests
check 'workflows'                 .github/workflows/monthly.yml
# release-checks.yml runs on the release pull request, daily and by hand, never on a push, and no CI job runs it:
# actionlint only. Its tools (tools/ci/release-*.mjs) and specs (release.*.spec.ts, the leak detector) run in the release
# projects only; their cases are Tool tests', the inventory names the specs (Contrast)
check 'workflows'                 .github/workflows/release-checks.yml
check ''                          tools/ci/release-timings.mjs tools/ci/release-checks.mjs tools/ci/release-evidence.mjs tools/ci/release-failure.mjs
check 'demo'                      tests/perf/baseline.json
check ''                          tools/tests/release-timings.test.mjs
check 'contrast'                  tests/e2e/release.fuzz.spec.ts tests/e2e/release.long-session.spec.ts
check ''                          tests/e2e/leak-detector.mjs tools/tests/leak-detector.test.mjs
# jev.yml and metadata.yml run on their own events: actionlint; CODEOWNERS, the mentions' allowlist and the AI list: Tool tests
check 'workflows'                 .github/workflows/jev.yml .github/workflows/metadata.yml
check ''                          .github/CODEOWNERS .github/mention-allowlist .github/ai-credits
check ''                          tools/monthly/js-coverage.mjs tools/monthly/php-scope.php tools/monthly/monthly.test.mjs
check 'demo'                      tests/e2e/coverage.ts
check "$all"                      .github/workflows/ci.yml
# the lanes' plan and CI result's verdict (tools/ci/lane-evidence.mjs) decide what runs and what passes, as the selector does
check "$all"                      tools/ci/lane-evidence.mjs
check "$all"                      .github/workflows/nightly.yml
check "$all"                      .github/actions/setup/action.yml
check_git 'static-site runtime-export workflows' 'git rm -q .github/workflows/pages.yml'
check_git 'workflows'             'git rm -q .github/workflows/codeql.yml'
check_git 'workflows'             'git rm -q .github/workflows/monthly.yml'
check_git 'workflows'             'git rm -q .github/workflows/release-checks.yml'
check_git "$all"                  'git mv .github/workflows/pages.yml .github/workflows/site.yml'
check_git "$all"                  'git mv .github/workflows/ci.yml .github/workflows/checks.yml'

# A path no rule names is part of the kit
# A manifest makes a directory a recipe, which the inventory check (Contrast) reads
check "$kit_contrast prod-image"     new-recipe/manifest.json
check "$kit_contrast prod-image"     tabs/manifest.json
check_git "$kit_contrast prod-image" 'mkdir -p tabs && echo "{}" > tabs/manifest.json && git add tabs && git -c user.name=t -c user.email=t@t commit -qm tabs && git rm -q tabs/manifest.json'
check "$kit prod-image"              some-new-file.txt
# The production image's lane, for everything the image holds (demo/Dockerfile.dockerignore): a recipe's manifest,
# README, templates/, assets/, src/ and config/, and a new or deleted top-level directory or a new root file, which the
# list may have to name. Not a recipe's tests/ or another file the list leaves out, or root files the image never holds.
check "$kit_contrast prod-image"             alert/templates/components/Alert.html.twig
check "$kit_contrast prod-image"             alert/assets/controllers/alert_controller.js
check "$kit_contrast prod-image"             oauth/src/UXor/OAuth/OAuthClient.php
check "$kit_contrast prod-image"             editor/src/UXor/Editor/EditorExtension.php
check "$kit_contrast prod-image"             oauth/config/uxor_oauth.example.yaml
check 'contrast demo'                        alert/tests/alert.spec.ts
check 'demo'                                 alert/tests/screenshots/with-list-dark.png
check "$kit_contrast"                        alert/docs/notes.txt
check "$kit_contrast prod-image"             brand-new-dir/notes.txt
check "$kit_contrast prod-image"             NEW-ROOT-FILE.md
check "$kit prod-image"                      NEW-ROOT-FILE.txt
check 'lint-kit php runtime-export fresh-install demo prod-image' kit.js
check "$kit"                                 icon.svg
check_git "$kit_contrast prod-image"         'mkdir -p old-top-dir && echo x > old-top-dir/file.txt && git add old-top-dir && git -c user.name=t -c user.email=t@t commit -qm old && git rm -q -r old-top-dir'
check_git "$kit_contrast prod-image"         'mkdir -p added-recipe/templates && echo "{}" > added-recipe/manifest.json && echo x > added-recipe/templates/X.html.twig && git add added-recipe'
# a README in a directory that is not a recipe is a new directory too; an existing recipe's README is not
check 'lint-kit static-site runtime-export contrast demo prod-image' brand-new-dir/README.md
# the test host, every entry the image admits; not its tests, README or development files
check 'php runtime-export demo prod-image' demo/src/Controller/HomeController.php
check 'php runtime-export demo prod-image' demo/.env
check 'php runtime-export demo prod-image' demo/importmap.php
check 'php runtime-export demo prod-image' demo/symfony.lock
check 'php runtime-export demo prod-image' demo/public/index.php
check 'php runtime-export demo prod-image' demo/bin/console
check 'php runtime-export demo'            demo/phpunit.dist.xml
check 'php runtime-export contrast demo'   demo/tests/Functional/DemoExportTest.php
# the image's own harness
check 'php runtime-export demo prod-image' tools/tests/prod-image.sh
# the kit's manifest: llms.txt (Contrast) holds its name, homepage and description
check "$kit_contrast prod-image"     manifest.json
check 'contrast'                  tools/kit-identity.mjs
# the name check and its cases: Tool tests, on every run
check ''                          tools/name-check.mjs tools/tests/name-check.test.mjs

check "$all"                      tools/ci-changes.sh
check 'workflows'                 tools/release-plan.sh
check 'workflows'                 tools/tests/release-plan.sh
# tools/test-inventory.mjs (Contrast) reads which specs and PHPUnit tests exist and the recipes' controllers.
# Kit PHP and the browser tests read the shared list of accessibility scan paths.
check 'php demo'                  tests/e2e/lab-pages.json
check 'contrast demo'    tests/e2e/lab.side-nav.spec.ts
check 'contrast demo'             tests/e2e/lab.popover.spec.ts
check 'demo'                      tests/e2e/transitions.ts
check 'contrast demo'             tabs/tests/tabs.spec.ts
check 'demo'                      playwright.config.ts tools/prepare-tests.mjs tools/tests/prepare-tests.test.mjs
check 'static-site demo'          tools/playwright-image.mjs tools/playwright-image.json
check 'static-site'               tools/ci/with-playwright-browser.sh
check 'static-site demo'          tools/ci/background.mjs
check ''                          tools/tests/playwright-image.test.mjs
check 'demo'                      alert/tests/screenshots/default-light.png
check 'php runtime-export contrast demo' demo/tests/Editor/EditorTypeTest.php
check 'php runtime-export demo prod-image' demo/src/Controller/LabController.php
check 'static-site contrast demo' package.json package-lock.json
check 'contrast'                  tools/contrast/pairs.json
check 'php runtime-export demo prod-image' demo/src/Demo/DataTableCollector.php
check 'php'                       tools/phpstan.neon tools/ci/phpstan/composer.json tools/ci/phpstan/composer.lock
check 'fresh-install'             tools/tests/fresh-install.sh
check 'fresh-install'             tools/tests/install-scenario.sh
check 'fresh-install'             tools/tests/live-action.php
check 'fresh-install'             tools/tests/fixtures/fresh-app/templates/home.html.twig
check 'demo'                      tools/tests/fixtures/sync-kit/manifest.json
check 'demo'                      tools/ci/playwright-summary.mjs tools/ci/run-provenance.mjs
# the job metrics run in advisory steps only (the browser job's, CI result's): their cases are Tool tests'
check ''                          tools/ci/ci-metrics.mjs
# the shard plan runs in the browser job (plan, verify) and in CI result (timings); the timings it reads are a test file
check 'demo'                      tools/ci/shard-plan.mjs
check 'demo'                      tests/shard-timings.json
check ''                          tools/tests/shard-plan.test.mjs
# Jev's tools: advisory steps after a failure, and jev.yml's own checkout; their cases are Tool tests'
check ''                          tools/ci/junit-attempts.mjs
check ''                          tools/ci/jev-diagnosis.mjs tools/ci/jev-observe.mjs tools/ci/jev-ci.json
# a failed step's log as Jev's attempts: the jobs run it only after a failure, so only its cases (Tool tests) check it
check ''                          tools/ci/step-attempts.mjs
# a failed step's log as Jev's attempts: the jobs run it only after a failure, so only its cases (Tool tests) check it
check ''                          tools/ci/step-attempts.mjs
# the Jev step's composite action: a passing job never runs it; actionlint (Workflows) checks every call's inputs
check 'workflows'                 .github/actions/jev-diagnosis/action.yml
# tools' cases and their fixtures run in Tool tests, on every run: no other job
check ''                          tools/tests/playwright-summary.test.mjs tools/tests/fixtures/playwright-results/timed.json
check ''                          tools/tests/fixtures/junit/phpunit.xml tools/tests/fixtures/junit/node-test.xml
check ''                          tools/tests/ci-metrics.test.mjs tools/tests/fixtures/ci-metrics/jobs.jsonl
check 'php runtime-export demo prod-image' tools/sync-demo
# tools Tool tests runs against the real kit or its own config, on every run
check ''                          tools/security-policy.mjs tools/security-sinks.json tools/check-github-mentions.mjs
check ''                          tools/js-duplication.mjs tools/recipe-imports.mjs tools/kit-former-names.json
check ''                          tools/tests/fixtures/release-checks/run.json
check 'lint-kit'                  tools/check-kit-archive.mjs
check 'demo'                      tools/demo-php
check 'php runtime-export fresh-install demo prod-image' demo/compose.yaml
check 'php runtime-export fresh-install demo prod-image' demo/frankenphp/Caddyfile
# the demo image's other build inputs: the production image's lane too (it builds and runs frankenphp_prod)
check 'php runtime-export demo prod-image' demo/Dockerfile
check 'php runtime-export demo prod-image' demo/Dockerfile.dockerignore
check 'php runtime-export demo prod-image' demo/compose.override.yaml
check 'php runtime-export demo prod-image' demo/frankenphp/docker-entrypoint.sh
check 'php runtime-export demo prod-image' demo/frankenphp/conf.d/20-app.prod.ini
# what the production image installs and how it boots in prod: the lane too
check 'lint-kit php runtime-export demo prod-image' demo/composer.lock demo/src/Kernel.php
check 'php runtime-export demo prod-image' demo/composer.json
check 'php runtime-export demo prod-image' demo/config/packages/twig.yaml
check 'php runtime-export demo prod-image' demo/config/services.yaml
# the demo's code, templates and assets are not the image's build inputs on their own
check 'php runtime-export demo prod-image' demo/src/Kernel.php demo/templates/base.html.twig demo/assets/app.js
check "$kit_contrast prod-image"             side-nav/assets/controllers/side_nav_controller.js
# a recipe's README.md: the lint, the gallery's page of it (Kit PHP: RecipeDocsTest, RecipePageTest), the static site, the
# browser tests' examples and Contrast
check 'lint-kit php static-site runtime-export contrast demo prod-image' side-nav/README.md
check 'lint-kit php runtime-export fresh-install contrast demo prod-image' kit.css
# the theme recipe's copy of kit.css (contrast check) and a recipe's template (tools/docs-lint.mjs: no palette color)
check "$kit_contrast prod-image"             theme/assets/styles/uxor.css
check "$kit_contrast prod-image"             button/templates/components/Button.html.twig
check "$kit_contrast prod-image"             layouts/templates/layouts/app.html.twig
# what the kit archive holds (.gitattributes): the kit's jobs
check "$kit"                      .gitattributes
# tools/readme-pairing.mjs (Contrast) pairs a recipe's code with its README, tools/readme-versions.mjs its README with
# its manifest: any file of a recipe runs Contrast, a README alone and a manifest alone too
check "$kit_contrast prod-image"             alert/templates/components/Alert.html.twig
check "$kit_contrast prod-image"             data-table/src/Table/DataTable.php
check 'lint-kit php static-site runtime-export contrast demo prod-image' alert/README.md
check "$kit_contrast prod-image"             alert/manifest.json
check "$kit_contrast"             alert/docs/README.md
check "$kit_contrast prod-image"             alert/assets/manifest.json
check_git "$kit_contrast prod-image"         'mkdir -p alert/templates && echo a > alert/templates/x.html.twig && git add alert'
check 'contrast'                  tools/readme-pairing.mjs tools/readme-versions.mjs
check ''                          tools/tests/readme-pairing.test.mjs
check ''                          tools/tests/jev-diagnosis.test.mjs
check ''                          tools/tests/step-attempts.test.mjs
check 'lint-kit php runtime-export fresh-install contrast demo prod-image' docs/NOTES.md kit.css

# Published guides registered in website/resources/guides.json select static-site too.
check 'static-site'               website/resources/guides.json
check 'static-site contrast'      docs/new-user-guide.md
jq '. + {testing: {file: "docs/APPLICATION-TESTING.md"}, guide: {file: "docs/GUIDE.md"}}' "$catalog" > "$catalog.next"
mv "$catalog.next" "$catalog"
check 'static-site contrast'      docs/APPLICATION-TESTING.md
check 'static-site contrast'      docs/GUIDE.md
check 'demo'                      tests/e2e/browser-diagnostics.mjs
check 'demo'                      tests/e2e/browser-diagnostics.d.mts

if [ "$failures" -gt 0 ]; then
    exit 1
fi
echo 'ci-changes: every case runs the expected jobs'
