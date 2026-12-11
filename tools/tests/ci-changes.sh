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

all='lint-kit php static-site runtime-export fresh-install contrast test-host workflows prod-image'
kit='lint-kit php static-site runtime-export fresh-install test-host'
kit_contrast='lint-kit php static-site runtime-export fresh-install contrast test-host'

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
check 'test-host'                 tests/e2e/examples/pages.spec.ts
check 'test-host'                 tests/e2e/a11y.spec.ts tests/e2e/csp.spec.ts tests/e2e/theme-toggle.spec.ts
check 'test-host'                 tests/e2e/examples/fit.spec.ts
check 'test-host'                 tests/e2e/examples/baselines.spec.ts
check 'test-host'                 tests/e2e/lab.section-nav.spec.ts
check 'php runtime-export test-host prod-image' test-host/assets/styles/toolkit-fixtures.css
check 'php runtime-export test-host prod-image'     test-host/templates/lab/components/LiveAutocomplete.html.twig
check 'php runtime-export test-host prod-image'     test-host/src/Controller/OAuthFixtureController.php
check 'php runtime-export test-host prod-image'     test-host/templates/oauth/account.html.twig
for path in test-host/templates/lab/{nav_menu,_nav_menu_items,_header}.html.twig \
    test-host/src/Controller/{Forms,Preview}Controller.php test-host/assets/controllers/dropzone_echo_controller.js; do
    check 'php runtime-export test-host prod-image' "$path"
done
check 'php runtime-export test-host prod-image' test-host/templates/shared/_brand.html.twig test-host/assets/styles/xor.css test-host/config/packages/symfonycasts_tailwind.yaml
check 'php static-site runtime-export test-host prod-image' tools/kit/KitReader.php

# Read by people and agents: Contrast checks the generated lists and what the markdown teaches
check 'contrast'                  .github/pull_request_template.md
check 'contrast'                  CONTRIBUTING.md AGENTS.md CLAUDE.md docs/NOTES.md docs/CI.md docs/AGENT-ASSURANCE.md .agents/skills/contributing-pr-review/SKILL.md .claude/skills/contributing-pr-review
check 'contrast'                  CHANGELOG.md
check 'contrast'                  docs/TESTING.md
check 'contrast'                  docs/APPLICATION-TESTING.md
check 'contrast'                  FOR-AGENTS.md
check 'contrast'                  docs/RECIPES.md docs/PROJECT-AGENTS-SNIPPET.md
# The website publishes the guides listed in website/resources/guides.json.
check 'contrast'                  docs/GUIDE.md
check 'prod-image'                LICENSE
check 'prod-image'                NOTICE
check 'contrast'                  tools/docs_lint.py tools/llms_txt.py tools/lib/markdown.py
# The standalone publisher exports llms.txt and Contrast checks its source.
check 'static-site contrast' llms.txt
check ''                          tools/test_inventory.py tools/ontology.py tools/lib/php-sinks.php
check 'contrast'                  tools/icon_lint.py
check ''                          tools/tests/test_icon_lint.py
# What the lints read wherever it lies: a recipe's templates (icon-lint) and any markdown outside test-host/ (docs-lint,
# icon-lint); the test host's copies of the recipes are not read
check "$kit_contrast prod-image"     input/templates/components/Input.html.twig
check "$kit_contrast prod-image"     kbd/templates/components/Kbd.html.twig
check "$kit_contrast prod-image"     dropdown/templates/components/Dropdown/SubTrigger.html.twig
check 'contrast test-host'             tests/e2e/NOTES.md
check 'php runtime-export contrast test-host' tools/NOTES.md
check 'php runtime-export test-host prod-image' test-host/templates/components/Input.html.twig
check 'php runtime-export test-host'      test-host/README.md
# the lock Lint kit's locked lane reads the Toolkit version from
check 'lint-kit php runtime-export test-host prod-image' test-host/composer.lock
check 'static-site runtime-export contrast'      tools/fence_coverage.py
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
check ''                          tools/ci/image_refresh.py tools/ci/__init__.py
# monthly.yml runs on its schedule and by hand, never on a push: actionlint only. Its tools' cases (tools/monthly/) run
# in Tool tests, on every run, so they select no job; the browser tests' opt-in coverage (tests/e2e/coverage.ts) is part
# of the browser tests
check 'workflows'                 .github/workflows/monthly.yml
# release-checks.yml runs on the release pull request, daily and by hand, never on a push, and no CI job runs it:
# actionlint only. Its tools (tools/ci/release_*.py) and specs (release.*.spec.ts, the leak detector) run in the release
# projects only; their cases are Tool tests', the inventory names the specs (Contrast)
check 'workflows'                 .github/workflows/release-checks.yml
check ''                          tools/ci/release_timings.py tools/ci/release_checks.py tools/ci/release_evidence.py tools/ci/release_failure.py
check ''                          tests/perf/baseline.json
check ''                          tools/tests/test_release_timings.py
check ''                          tests/e2e/release.fuzz.spec.ts tests/e2e/release.long-session.spec.ts
check 'test-host'                 tests/e2e/leak-detector.mjs tests/e2e/coverage.test.mjs tests/e2e/leak-detector.test.mjs
# metadata.yml runs on its own events: actionlint; CODEOWNERS, the mentions' allowlist and the AI list: Tool tests
check 'workflows'                 .github/workflows/metadata.yml
check ''                          .github/CODEOWNERS .github/mention-allowlist .github/ai-credits
check ''                          tools/monthly/js_coverage.py tools/monthly/php-scope.php tools/monthly/test_monthly.py
check 'test-host'                      tests/e2e/coverage.ts
check "$all"                      .github/workflows/ci.yml
# the lane planner, verdict and browser selector decide what runs and what passes, as ci-changes.sh does
check "$all"                      tools/ci/plan_lanes.py
check "$all"                      tools/ci/select_browser_tests.py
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
# The production image's lane, for everything the image holds (test-host/Dockerfile.dockerignore): a recipe's manifest,
# README, templates/, assets/, src/ and config/, and a new or deleted top-level directory or a new root file, which the
# list may have to name. Not a recipe's tests/ or another file the list leaves out, or root files the image never holds.
check "$kit_contrast prod-image"             alert/templates/components/Alert.html.twig
check "$kit_contrast prod-image"             alert/assets/controllers/uxor_alert_controller.js
check "$kit_contrast prod-image"             oauth/src/UXor/OAuth/OAuthClient.php
check "$kit_contrast prod-image"             editor/src/UXor/Editor/EditorExtension.php
check "$kit_contrast prod-image"             oauth/config/uxor_oauth.example.yaml
check 'test-host'                                 alert/tests/alert.spec.ts
check 'test-host'                                 alert/tests/screenshots/with-list-dark.png
check "$kit_contrast"                        alert/docs/notes.txt
check "$kit_contrast prod-image"             brand-new-dir/notes.txt
check "$kit_contrast prod-image"             NEW-ROOT-FILE.md
check "$kit prod-image"                      NEW-ROOT-FILE.txt
check 'lint-kit php runtime-export fresh-install test-host prod-image' kit.js
check 'lint-kit'                             icon.svg
check ''                                     .gitignore .editorconfig mago.toml
check_git "$kit_contrast prod-image"         'mkdir -p old-top-dir && echo x > old-top-dir/file.txt && git add old-top-dir && git -c user.name=t -c user.email=t@t commit -qm old && git rm -q -r old-top-dir'
check_git "$kit_contrast prod-image"         'mkdir -p added-recipe/templates && echo "{}" > added-recipe/manifest.json && echo x > added-recipe/templates/X.html.twig && git add added-recipe'
# a README in a directory that is not a recipe is a new directory too; an existing recipe's README is not
check 'lint-kit static-site runtime-export contrast test-host prod-image' brand-new-dir/README.md
# the test host, every entry the image admits; not its tests, README or development files
check 'php runtime-export test-host prod-image' test-host/src/Controller/HomeController.php
check 'php runtime-export test-host prod-image' test-host/.env
check 'php runtime-export test-host prod-image' test-host/importmap.php
check 'php runtime-export test-host prod-image' test-host/symfony.lock
check 'php runtime-export test-host prod-image' test-host/public/index.php
check 'php runtime-export test-host prod-image' test-host/bin/console
check 'php'                                     test-host/phpunit.dist.xml
check 'php'                                     test-host/.env.test
check 'php'                                     test-host/AGENTS.md test-host/CLAUDE.md test-host/mate/extensions.php test-host/mate/config.php test-host/mate/AGENT_INSTRUCTIONS.md
check ''                                        test-host/.editorconfig
check 'test-host prod-image'                    test-host/.gitignore
check 'php'                                     test-host/tests/Functional/TestHostExportTest.php
# the image's own harness
check 'prod-image'                              tools/tests/prod-image.sh
# the kit's manifest: llms.txt (Contrast) holds its name, homepage and description
check "$kit_contrast prod-image"     manifest.json
check 'contrast'                  tools/kit_identity.py
# the name check and its cases: Tool tests, on every run
check ''                          tools/name_check.py tools/tests/test_name_check.py

check "$all"                      tools/ci-changes.sh
check ''                          tools/tests/ci-changes.sh
check 'workflows'                 tools/release-plan.sh
check 'workflows'                 tools/tests/release-plan.sh
# tools/test_inventory.py runs unconditionally in Tool tests (Quick checks), so spec paths do not need Contrast.
# Kit PHP and the browser tests read the shared list of accessibility scan paths.
check 'php test-host'                  tests/e2e/lab-pages.json
check 'test-host'                      tests/e2e/lab.side-nav.spec.ts
check 'test-host'                      tests/e2e/lab.popover.spec.ts
check 'test-host'                      tests/e2e/transitions.ts
check 'test-host'                      tabs/tests/tabs.spec.ts
check 'test-host'                      playwright.config.ts tests/e2e/prepare-tests.mjs tests/e2e/prepare-tests.test.mjs tests/e2e/browser-request-failures.test.mjs tests/e2e/test-host-playwright-server.test.mjs
check 'static-site test-host'          tests/e2e/playwright-image.mjs tools/playwright-image.json
check 'static-site'               tools/ci/with-playwright-browser.sh
check 'static-site test-host'          tools/ci/background.py tools/ci/image_cache.py
check 'test-host'                 tests/e2e/playwright-image.test.mjs
check 'test-host'                      alert/tests/screenshots/default-light.png
check 'php'                            test-host/tests/Editor/EditorTypeTest.php
check 'php runtime-export test-host prod-image' test-host/src/Controller/LabController.php
check 'static-site test-host'     package.json package-lock.json
check 'contrast'                  tools/contrast/pairs.json tools/contrast/__init__.py tools/contrast/check.py tools/lib/__init__.py tools/lib/companions.py tools/lib/js_ast.py tools/lib/markdown.py tools/lib/ontology.py docs/ONTOLOGY.md
check 'static-site contrast'      tools/companions.json tools/ontology.json
check 'static-site runtime-export contrast' tools/lib/kit.py
check 'php runtime-export test-host prod-image' test-host/src/DataTable/DataTableCollector.php
check 'php'                       tools/phpstan.neon tools/ci/phpstan/composer.json tools/ci/phpstan/composer.lock
check 'fresh-install'             tools/tests/fresh-install.sh
check 'fresh-install'             tools/tests/install-scenario.sh
check 'fresh-install'             tools/tests/live-action.php
check 'fresh-install'             tools/tests/fixtures/fresh-app/templates/home.html.twig
check 'php'                       tools/tests/sync-test-host.sh tools/tests/fixtures/sync-test-host/manifest.json
check 'test-host'                      tools/ci/playwright_summary.py tools/ci/run_provenance.py
# the shard plan runs in the browser job (plan, verify); the timings it reads are a test file
check 'test-host'                      tools/ci/shard_plan.py
check 'test-host'                      tests/shard-timings.json
check ''                          tools/tests/test_shard_plan.py
# tools' cases and their fixtures run in Tool tests, on every run: no other job
check ''                          tools/tests/test_playwright_summary.py tools/tests/witnesses.py tools/tests/workflow_step.py tools/tests/__init__.py tools/__init__.py tools/tests/fixtures/playwright-results/timed.json tools/tests/fixtures/release-checks/projects.json
check 'php runtime-export test-host prod-image' tools/sync-test-host
# tools Tool tests runs against the real kit or its own config, on every run
check ''                          tools/check tools/tests/test_check.py
check ''                          tools/security_policy.py tools/check_github_mentions.py tools/check_companions.py tools/tests/test_js_ast.py
check 'php'                       tools/security-sinks.json
check ''                          tools/js_duplication.py tools/recipe_contracts.py tools/recipe_imports.py tools/tests/test_recipe_contracts.py
check ''                          tools/plant-fault.py tools/test-host-router.php tools/planted-faults.json
check ''                          tools/check_kit_archive.py
check 'test-host'                      tools/test-host-php
check 'fresh-install test-host prod-image' test-host/compose.yaml
check 'fresh-install test-host prod-image' test-host/frankenphp/Caddyfile
# the test host image's other build inputs: the production image's lane too (it builds and runs frankenphp_prod)
# Kit PHP's ProductionConfigurationTest reads test-host/Dockerfile directly.
check 'php test-host prod-image'  test-host/Dockerfile
check 'test-host prod-image'      test-host/Dockerfile.dockerignore
check 'test-host prod-image'      test-host/compose.override.yaml
check 'test-host prod-image'      test-host/frankenphp/docker-entrypoint.sh
check 'test-host prod-image'      test-host/frankenphp/conf.d/20-app.prod.ini
# what the production image installs and how it boots in prod: the lane too
check 'lint-kit php runtime-export test-host prod-image' test-host/composer.lock test-host/src/Kernel.php
check 'php runtime-export test-host prod-image' test-host/composer.json
check 'php runtime-export test-host prod-image' test-host/config/packages/twig.yaml
check 'php runtime-export test-host prod-image' test-host/config/services.yaml
# the test host's code, templates and assets are not the image's build inputs on their own
check 'php runtime-export test-host prod-image' test-host/src/Kernel.php test-host/templates/base.html.twig test-host/assets/app.js
check "$kit_contrast prod-image"             side-nav/assets/controllers/uxor_side_nav_controller.js
# a recipe's README.md: the lint, Kit PHP (test-host tests and preview rendering), Static site (RecipeDocsTest, RecipePageTest),
# Runtime export, Contrast, browser examples and the production image
check 'lint-kit php static-site runtime-export contrast test-host prod-image' side-nav/README.md
check 'lint-kit php runtime-export fresh-install contrast test-host prod-image' kit.css
# the theme recipe's copy of kit.css (contrast check) and a recipe's template (tools/docs_lint.py: no palette color)
check "$kit_contrast prod-image"             theme/assets/styles/uxor.css
check "$kit_contrast prod-image"             button/templates/components/Button.html.twig
check "$kit_contrast prod-image"             layouts/templates/layouts/app.html.twig
# what the kit archive holds (.gitattributes): only archive-consuming jobs (lint-kit, fresh-install)
check 'lint-kit fresh-install'    .gitattributes
# tools/readme_pairing.py (Contrast) pairs a recipe's code with its README, tools/readme_versions.py its README with
# its manifest: any file of a recipe runs Contrast, a README alone and a manifest alone too
check "$kit_contrast prod-image"             alert/templates/components/Alert.html.twig
check "$kit_contrast prod-image"             data-table/src/Table/DataTable.php
check 'lint-kit php static-site runtime-export contrast test-host prod-image' alert/README.md
check "$kit_contrast prod-image"             alert/manifest.json
check "$kit_contrast"             alert/docs/README.md
check "$kit_contrast prod-image"             alert/assets/manifest.json
check_git "$kit_contrast prod-image"         'mkdir -p alert/templates && echo a > alert/templates/x.html.twig && git add alert'
check 'contrast'                  tools/readme_pairing.py tools/readme_versions.py
check 'contrast'                  tools/php-surface.php
check ''                          tools/tests/test_readme_pairing.py
check ''                          tools/tests/test_plan_lanes.py
check ''                          tools/tests/test_select_browser_tests.py
check 'lint-kit php runtime-export fresh-install contrast test-host prod-image' docs/NOTES.md kit.css

# Published guides registered in website/resources/guides.json select static-site too.
# tools/llms_txt.py (Contrast) reads website/resources/guides.json and verifies website/resources/recipe-categories.json.
check 'static-site contrast'      website/resources/guides.json
check 'static-site contrast'      website/resources/recipe-categories.json
check 'static-site contrast'      docs/new-user-guide.md
jq '. + {testing: {file: "docs/APPLICATION-TESTING.md"}, guide: {file: "docs/GUIDE.md"}, contributing: {file: "CONTRIBUTING.md", audience: "contributor"}, ci: {file: "docs/CI.md", audience: "contributor"}, "testing-patterns": {file: "docs/TESTING.md", audience: "contributor"}, "agent-assurance": {file: "docs/AGENT-ASSURANCE.md", audience: "contributor"}}' "$catalog" > "$catalog.next"
mv "$catalog.next" "$catalog"
check 'static-site contrast'      docs/APPLICATION-TESTING.md
check 'static-site contrast'      docs/GUIDE.md
check 'static-site contrast'      CONTRIBUTING.md
check 'static-site contrast'      docs/CI.md
check 'static-site contrast'      docs/TESTING.md
check 'static-site contrast'      docs/AGENT-ASSURANCE.md
check 'test-host'                      tests/e2e/browser-diagnostics.mjs
check 'test-host'                      tests/e2e/browser-diagnostics.d.mts

if [ "$failures" -gt 0 ]; then
    exit 1
fi
echo 'ci-changes: every case runs the expected jobs'
