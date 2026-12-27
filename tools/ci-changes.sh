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
# Usage: git diff --name-only --no-renames <base> HEAD | tools/ci-changes.sh [<base> [<head>]]
# Test:  tools/tests/ci-changes.sh

set -euo pipefail

script_dir=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)

base=${1:-}
head_ref=${2:-}

jobs=(lint-kit php static-site runtime-export fresh-install contrast test-host workflows)
declare -A run
for job in "${jobs[@]}"; do run[$job]=false; done

all() { for job in "${jobs[@]}"; do run[$job]=true; done; }
on() { for job in "$@"; do run[$job]=true; done; }

read_candidate_file() {
    local rel=$1
    if [ -n "$head_ref" ]; then
        git show "$head_ref:$rel" 2>/dev/null
    else
        [ -f "$rel" ] && [ ! -L "$rel" ] && cat -- "$rel"
    fi
}

# Returns 0 (fail-closed: changed) unless base is provided and all non-metadata fields plus npm lifecycle hooks
# of package.json are identical (npm ci executes preinstall/install/postinstall/prepublish/prepare hooks).
package_json_runtime_changed() {
    [ -n "$base" ] || return 0
    local base_norm head_norm filter
    filter='if type == "object" then .scripts = ((.scripts // {}) | if type == "object" then with_entries(select(.key | IN("preinstall","install","postinstall","prepublish","preprepare","prepare","postprepare"))) else error("bad scripts") end) | del(.description, .keywords, .homepage, .repository, .bugs) else error("not object") end'
    base_norm=$(git show "$base:package.json" 2>/dev/null | jq -eS "$filter" 2>/dev/null) || return 0
    head_norm=$(read_candidate_file package.json | jq -eS "$filter" 2>/dev/null) || return 0
    [ "$base_norm" = "$head_norm" ] && return 1
    return 0
}

# Returns 0 (fail-closed: changed) unless base is provided, only export-ignore/linguist/comment lines changed in
# .gitattributes, and the sorted file list produced by `git archive` is identical.
gitattributes_archive_changed() {
    [ -n "$base" ] || return 0
    local target_ref=${head_ref:-HEAD}
    if [ -z "$head_ref" ]; then
        git diff --quiet HEAD -- .gitattributes 2>/dev/null || return 0
    fi
    local base_tree head_tree
    python3 -I -S -B -c '
import difflib, subprocess, sys
base_ref, target_ref = sys.argv[1], sys.argv[2]
def show(ref: str) -> str:
    p = subprocess.run(["git", "show", f"{ref}:.gitattributes"], capture_output=True, text=True, check=False)
    if p.returncode != 0:
        raise SystemExit(1)
    return p.stdout
a = show(base_ref).splitlines()
b = show(target_ref).splitlines()
def allowed(line: str) -> bool:
    s = line.strip()
    if not s or s.startswith("#"):
        return True
    parts = s.split()
    return len(parts) >= 2 and all(p == "export-ignore" or p.startswith("linguist-") for p in parts[1:])
for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b).get_opcodes():
    if tag == "equal":
        continue
    if not all(allowed(x) for x in a[i1:i2]) or not all(allowed(x) for x in b[j1:j2]):
        raise SystemExit(1)
' "$base" "$target_ref" 2>/dev/null || return 0
    base_tree=$(git archive --format=tar "$base" 2>/dev/null | tar -tf - 2>/dev/null | LC_ALL=C sort) || return 0
    head_tree=$(git archive --format=tar "$target_ref" 2>/dev/null | tar -tf - 2>/dev/null | LC_ALL=C sort) || return 0
    [ "$base_tree" = "$head_tree" ] && return 1
    return 0
}

# Returns 0 (fail-closed: changed) unless base is provided and all ATX headings (which KitReader derives preview
# example IDs from) and fenced code blocks (preserving exact fence syntax/indentation) in <path> are identical.
readme_fences_changed() {
    local rel=$1
    [ -n "$base" ] || return 0
    python3 -I -S -B -c '
import os, re, subprocess, sys
base_ref, head_ref, rel = sys.argv[1], sys.argv[2], sys.argv[3]
p = subprocess.run(["git", "show", f"{base_ref}:{rel}"], capture_output=True, text=True, check=False)
if p.returncode != 0:
    raise SystemExit(1)
base_md = p.stdout
if head_ref:
    q = subprocess.run(["git", "show", f"{head_ref}:{rel}"], capture_output=True, text=True, check=False)
    if q.returncode != 0:
        raise SystemExit(1)
    head_md = q.stdout
else:
    if os.path.islink(rel) or not os.path.isfile(rel):
        raise SystemExit(1)
    with open(rel, encoding="utf-8") as fh:
        head_md = fh.read()

OPEN_RE = re.compile(r"^ {0,3}(\x60{3,}|~{3,})(.*)$")
HEADING_RE = re.compile(r"^ {0,3}#{1,6}(?:[ \t]|$)")
def signature(text: str) -> list[tuple]:
    out = []
    in_fence = None
    buf = []
    for line in text.splitlines():
        if in_fence is None:
            if HEADING_RE.match(line):
                out.append(("h", line.strip()))
                continue
            m = OPEN_RE.match(line)
            if m:
                marker, info = m.group(1), m.group(2)
                if marker[0] == chr(96) and chr(96) in info:
                    continue
                in_fence = (marker[0], len(marker), line)
                buf = []
        else:
            ch, n, open_line = in_fence
            if re.match(rf"^ {{0,3}}{re.escape(ch)}{{{n},}}[ \t]*$", line):
                out.append(("f", open_line, buf))
                in_fence = None
                buf = []
            else:
                buf.append(line)
    if in_fence is not None:
        out.append(("f", in_fence[2], buf))
    return out
raise SystemExit(0 if signature(base_md) == signature(head_md) else 1)
' "$base" "$head_ref" "$rel" 2>/dev/null && return 1
    return 0
}

# Returns 0 iff base is provided and ONLY YAML comments and/or the `jobs.quick` job changed in .github/workflows/ci.yml.
# Parses both revisions through the trusted base's shared YAML 1.2 AST parser (tools/lib/workflow_yaml.py).
ci_yml_only_quick_changed() {
    [ -n "$base" ] || return 1
    python3 -I -S -B -c '
import importlib.util, os, subprocess, sys, tempfile

base_ref, head_ref, script_dir = sys.argv[1], sys.argv[2], sys.argv[3]

def git_show(ref: str, rel: str) -> str | None:
    p = subprocess.run(["git", "show", f"{ref}:{rel}"], capture_output=True, text=True, check=False)
    return p.stdout if p.returncode == 0 else None

# Load workflow_yaml.py from the trusted base revision so an untrusted candidate tree cannot tamper
# with the YAML parser. Fall back beside script_dir only when invoked from a separate trusted
# checkout against a synthetic test repository (e.g. tools/tests/ci-changes.sh temp repos).
parser_src = git_show(base_ref, "tools/lib/workflow_yaml.py")
if parser_src is None:
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=False)
    script_repo = os.path.realpath(os.path.dirname(script_dir))
    cwd_repo = os.path.realpath(top.stdout.strip()) if top.returncode == 0 and top.stdout.strip() else ""
    local_parser = os.path.join(script_dir, "lib", "workflow_yaml.py")
    if cwd_repo and cwd_repo != script_repo and not os.path.islink(local_parser) and os.path.isfile(local_parser):
        with open(local_parser, encoding="utf-8") as fh:
            parser_src = fh.read()
    else:
        raise SystemExit(1)

with tempfile.TemporaryDirectory() as tmpdir:
    mod_path = os.path.join(tmpdir, "workflow_yaml.py")
    with open(mod_path, "w", encoding="utf-8") as fh:
        fh.write(parser_src)
    spec = importlib.util.spec_from_file_location("_ci_changes_workflow_yaml", mod_path)
    if spec is None or spec.loader is None:
        raise SystemExit(1)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)

base_yml = git_show(base_ref, ".github/workflows/ci.yml")
if base_yml is None:
    raise SystemExit(1)
if head_ref:
    head_yml = git_show(head_ref, ".github/workflows/ci.yml")
    if head_yml is None:
        raise SystemExit(1)
else:
    rel = ".github/workflows/ci.yml"
    if os.path.islink(rel) or not os.path.isfile(rel):
        raise SystemExit(1)
    with open(rel, encoding="utf-8") as fh:
        head_yml = fh.read()

class _InvalidYaml(Exception):
    pass

def normalize_without_quick(source: str):
    doc = mod.parse_workflow_yaml(source, file=".github/workflows/ci.yml")
    if doc.fatal or doc.problems or doc.root is None or doc.anchors or doc.explicit_tags or doc.alias_references:
        return None

    def to_data(node):
        if isinstance(node, mod.ScalarNode):
            return ("s", node.value, node.style in ("\x27", "\""))
        if isinstance(node, mod.SequenceNode):
            return ("seq", [to_data(item) for item in node.value])
        if isinstance(node, mod.MappingNode):
            out = {}
            for k, v in node.value:
                if not isinstance(k, mod.ScalarNode):
                    raise _InvalidYaml()
                out[k.value] = to_data(v)
            return ("map", out)
        raise _InvalidYaml()

    try:
        root = to_data(doc.root)
    except _InvalidYaml:
        return None
    if root[0] != "map":
        return None
    top_map = dict(root[1])
    jobs = top_map.get("jobs")
    if not isinstance(jobs, tuple) or jobs[0] != "map" or "quick" not in jobs[1]:
        return None
    other_jobs = {k: v for k, v in jobs[1].items() if k != "quick"}
    top_map["jobs"] = ("map", other_jobs)
    return top_map

a = normalize_without_quick(base_yml)
b = normalize_without_quick(head_yml)
raise SystemExit(0 if a is not None and b is not None and a == b else 1)
' "$base" "$head_ref" "$script_dir" 2>/dev/null
}

# The static website publishes the guides listed in this catalog. A newly added guide must select static-site
# whatever directory its source lives in. A malformed catalog selects static-site conservatively.
guide_paths=$(jq -er '
    if type == "object" and all(.[]; (.file | type == "string" and length > 0))
    then .[].file else error("invalid guide catalog") end
' website/resources/guides.json) || guide_paths='*'
while IFS= read -r path; do
    [ -n "$path" ] || continue
    # Kit PHP checks syntax even for repository helpers and fixtures otherwise covered by Tool tests.
    if [[ $path == *.php && $path != website/* ]]; then on php; fi
    if [[ $guide_paths == '*' || $'\n'$guide_paths$'\n' == *$'\n'"$path"$'\n'* ]]; then
        on static-site
    fi
    case "$path" in
        # The standalone website owns its templates, dependencies, static browser tests and assets.
        # tools/llms_txt.py (Contrast) reads website/resources/guides.json and verifies website/resources/recipe-categories.json.
        website/mago.toml | website/.gitignore) ;;
        website/resources/guides.json | website/resources/recipe-categories.json) on static-site contrast ;;
        website/*) on static-site ;;
        # The workflow decides what runs; editing only comments or the unconditional `quick` job needs only Workflows
        # (actionlint) + unconditional Quick checks. Any other edit to ci.yml fails closed and runs everything fresh.
        # tools/ci-changes.sh, tools/ci/plan_lanes.py, and tools/ci/select_browser_tests.py are read from the trusted
        # comparison base in CI and verified by unconditional Tool tests (Quick checks), so editing them needs no browser shards.
        .github/workflows/ci.yml)
            if ci_yml_only_quick_changed; then
                on workflows contrast
            else
                all
            fi
            ;;
        tools/ci-changes.sh | tools/ci/plan_lanes.py | tools/ci/select_browser_tests.py) ;;

        # Legal files shipped in the kit archive: checked by Tool tests (kit archive allowlist and bundled-guide checks).
        LICENSE | NOTICE) ;;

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
        .github/workflows/test-review.yml) on workflows ;;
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

        # Structured repository configuration under config/, classified per domain.
        config/index.json | config/ci/browser-scope.json | config/ci/shard-timings.json) ;;
        config/ci/playwright-image.json) on static-site test-host ;;
        config/project/project.json) on static-site contrast test-host ;;
        config/project/companions.json | config/project/ontology.json) on static-site contrast ;;
        config/project/kit.json) on lint-kit ;;
        config/security/sinks.json) on php ;;
        config/tests/contrast-pairs.json) on contrast ;;
        # Kit PHP's LabPageInventoryTest and the browser accessibility scan read the same list of lab pages.
        config/tests/lab-pages.json) on php test-host ;;
        config/tests/inventory.json | config/tests/perf-baseline.json | config/tests/planted-faults.json) ;;
        config/tools/agent-setup.json) ;;
        config/tools/kit-context-v1.schema.json | config/tools/kit-context-index-v3.schema.json) on static-site ;;
        config/tools/phpstan.neon) on php ;;
        config/website/site.json) on static-site ;;
        config/*) all ;;

        # The browser tests and their tools. tools/test_inventory.py runs unconditionally in Tool tests
        # (Quick checks), so browser spec paths do not need to select Contrast.
        # The release checks' own specs run in the release projects only (playwright.config.ts, with RELEASE_CHECKS:
        # release-checks.yml), never in CI's browser job; Tool tests' inventory check runs on every push.
        # Playwright helper unit tests (tests/e2e/*.test.mjs) and leak-detector.mjs run in Browser checks (shard 1).
        tests/e2e/release.*.spec.ts) ;;
        # tests/e2e/playwright-image.mjs and config/ci/playwright-image.json pin the browser image used by static-site and test-host
        tests/e2e/playwright-image.mjs) on static-site test-host ;;
        tests/e2e/leak-detector.mjs | tests/e2e/*.test.mjs | tests/e2e/prepare-tests.mjs) on test-host ;;
        tests/* | playwright.config.ts) on test-host ;;
        # Quick checks runs pure Python + PHP without Node.js; only Playwright jobs install npm dependencies.
        # CI never invokes package.json "scripts"; skip static-site/test-host when only scripts or metadata changed.
        package.json)
            if package_json_runtime_changed; then
                on static-site test-host
            fi
            ;;
        package-lock.json) on static-site test-host ;;

        # Repository tools, each with the jobs that run it
        tools/ci/image_refresh* | tools/ci/__init__.py) ;;
        tools/lib/kit.py) on contrast static-site runtime-export ;;
        # tools/lib/php-sinks.php, scaffold, and contributor CLI libraries are covered by unconditional Tool tests.
        tools/lib/php-sinks.php | tools/lib/scaffold.py | tools/lib/doctor.py | tools/lib/dev.py | tools/lib/commit_msg.py | tools/lib/setup_agent.py) ;;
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
        tools/ci/phpstan/composer.json | tools/ci/phpstan/composer.lock | tools/ci/phpstan/compare.py) on php ;;
        tools/ci/phpstan/__init__.py | tools/tests/fixtures/php-analysis/*) on php ;;
        tools/ci/mago/*) on php ;;
        mago.toml) on php fresh-install ;;
        # The release checks' tools: no CI push job runs them, so their cases (Tool tests) check them
        tools/ci/release_checks.py | tools/ci/release_evidence.py | tools/ci/release_failure.py | tools/ci/release_timings.py) ;;
        tools/ci/with-playwright-browser.sh) on static-site ;;
        tools/ci/browser-checkout.patterns) on test-host ;;
        # Pure-Python CI orchestration helpers: zero browser-output impact; covered by unconditional Tool tests
        # (including workflow-invocation contract assertions against .github/workflows/ci.yml).
        tools/ci/background.py | tools/ci/image_cache.py | tools/ci/playwright_summary.py | tools/ci/run_provenance.py | tools/ci/run_python_tests.py | tools/ci/shard_plan.py | tools/ci/wait_for_job.py) ;;
        # Fail-closed catch-all for any new/unclassified file under tools/ci/.
        tools/ci/*) on test-host ;;
        # release.yml's plan: Workflows runs its cases and its dry run (must precede tools/tests/*)
        tools/release-plan.sh | tools/tests/release-plan.sh) on workflows ;;
        # Tools' cases and their fixtures, local contributor helpers, git hooks, and the monthly report tools:
        # Tool tests runs them on every run.
        # The name check, ontology check, test inventory, and kit archive allowlist also run unconditionally in Tool tests
        tools/tests/* | tools/hooks/* | tools/monthly/* | tools/__init__.py) ;;
        tools/name_check.py | tools/ontology.py | tools/test_inventory.py | tools/check_kit_archive.py) ;;
        # Tool tests runs each of these against the real kit or its own config, on every run, and nothing else does
        tools/check | tools/check_companions.py | tools/check_github_mentions.py | tools/js_duplication.py) ;;
        tools/recipe_contracts.py | tools/recipe_imports.py | tools/security_policy.py) ;;
        tools/doctor | tools/dev | tools/setup-agent | tools/scaffold-recipe.py) ;;
        tools/plant-fault.py) ;;
        # Playwright's native test server uses the router and project ports. Shard one tests this setup.
        tools/test-host-php | tools/test-host-router.php) on test-host ;;
        tools/kit/*) on php static-site runtime-export test-host ;;
        tools/*) on php runtime-export test-host ;;


        # The remaining lab templates and OAuth fixture are exercised by the Toolkit projects.
        # The shared fallback still covers eagerly loaded controllers, including the lab's Dropzone listener.
        test-host/templates/lab/* | test-host/templates/oauth/* | test-host/src/Controller/OAuthFixtureController.php) on php runtime-export test-host ;;

        # Shared Symfony host and build inputs. docker-install.sh copies
        # the test host's Compose file and Caddyfile into a fresh Symfony Docker project.
        # Kit PHP's ProductionConfigurationTest reads test-host/Dockerfile.
        test-host/Dockerfile) on php test-host ;;
        test-host/compose.yaml | test-host/frankenphp/Caddyfile) on fresh-install test-host ;;
        test-host/compose.override.yaml | test-host/frankenphp/*) on test-host ;;
        # Browser checks' tracked-files check relies on test-host/.gitignore.
        test-host/.gitignore) on test-host ;;
        test-host/.editorconfig) ;;
        # Lint kit installs the symfony/ux-toolkit version test-host/composer.lock holds (its locked lane reads it on each run).
        test-host/composer.lock) on php runtime-export test-host lint-kit ;;
        test-host/composer.json | test-host/config/*) on php runtime-export test-host ;;
        # PHPUnit tests, test-only env/config, and Mate guidance are checked exclusively by Kit PHP (Tool tests' inventory check runs unconditionally).
        test-host/src/Command/ExportStaticCommand.php) on php runtime-export ;;
        test-host/bin/phpunit | test-host/tests/* | test-host/phpunit.dist.xml | test-host/.env.test | test-host/AGENTS.md | test-host/CLAUDE.md | test-host/mate/*) on php ;;
        test-host/*) on php runtime-export test-host ;;

        # The kit's README.md is read by people and agents and by Contrast (what the markdown teaches);
        # no install, lint, PHP test or page reads it.
        README.md) on contrast ;;
        INSTALL.md) on static-site contrast ;;

        # Repository metadata and archive-only root files: never need the test host browser shards.
        .gitignore | .editorconfig | .devcontainer/*) ;;
        .gitattributes)
            on lint-kit
            if gitattributes_archive_changed; then
                on fresh-install
            fi
            ;;
        icon.svg) on lint-kit ;;

        # The runtime and installs consume the root kit assets. The published website serves its own CSS and JS.
        kit.css) on lint-kit php runtime-export fresh-install contrast test-host ;;
        kit.js) on lint-kit php runtime-export fresh-install test-host ;;

        # Anything else is part of the kit (recipes, manifest.json, .gitattributes...).
        # Contrast checks the theme's roles, what the markdown teaches and the palette colors of the recipes' templates
        # (tools/docs_lint.py), the recipe tables and the controllers' rows; it reads every file in a directory (a
        # recipe: tools/readme_pairing.py pairs its code with its README, tools/readme_versions.py its README with its
        # manifest) and the root files below
        *)
            # A recipe's own specs and screenshot baselines (depth 1 only: <recipe>/tests/*): only the browser tests
            # read them (Tool tests' inventory check runs unconditionally). Nested tests/ directories under shipped
            # recipe code (such as <recipe>/templates/tests/* or <recipe>/assets/tests/*) fall through to the
            # shipped-recipe lanes below.
            if [[ $path =~ ^[^/]+/tests/ ]]; then
                on test-host
            elif [[ $path =~ ^[^/]+/README\.md$ ]]; then
                # A recipe's README.md (one level down): the toolkit's lint checks its headings, the website's page
                # renders it, Kit PHP checks its examples for known recipes, and Contrast reads it; the installs never
                # read it. Browser tests (test-host) only render fenced code examples, so prose-only edits skip test-host.
                on lint-kit static-site runtime-export contrast
                if readme_fences_changed "$path"; then
                    on test-host
                fi
                [ -f "${path%%/*}/manifest.json" ] && on php
                continue
            else
                on lint-kit php static-site runtime-export fresh-install test-host
                case "$path" in
                    # manifest.json: llms.txt holds its description, name and homepage (tools/llms_txt.py)
                    */* | manifest.json) on contrast ;;
                esac
            fi
            ;;
    esac

    # What Contrast's lints read wherever it lies: any markdown outside test-host/ (tools/docs_lint.py, tools/icon_lint.py)
    # and a recipe's templates (tools/docs_lint.py, tools/icon_lint.py). The test host's copies of the recipes are not read.
    if [[ $path != test-host/* && ( $path == *.md || ( $path != website/* && $path =~ ^[^/]+/templates/ ) ) ]]; then on contrast; fi
done

for job in "${jobs[@]}"; do echo "$job=${run[$job]}"; done
