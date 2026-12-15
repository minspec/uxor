# shellcheck shell=bash disable=SC2154 # app_composer and app_dir: set by the script that sources this file
# What a fresh install of the kit does, the same on a Symfony skeleton (fresh-install.sh) and in a Symfony Docker
# project (docker-install.sh): INSTALL.md's install steps, the recipes it installs, and the app a user writes. Both
# source it from the app's directory. The Docker smoke check selects a subset of the recipes and fixture files.
#
#   app <command> [args...]   runs a command in the app (on the host, or in its container)
#   app_console [args...]     runs the app's bin/console
#   app_composer              the Composer command there (word-split: `php composer.phar` is two words)
#   app_dir                   the app's directory there

# the recipes installed, in this order: a page block and its layouts, a form block, then each recipe with a PHP part or
# Composer packages of its own
install_recipes=(dashboard-home signup data-table data-table-live autocomplete date-picker chart dropzone editor markdown-editor oauth)
# the minimum supported Toolkit by default, as CI's fresh installs pass it (UX_TOOLKIT_VERSION=… for another one)
toolkit_version="${UX_TOOLKIT_VERSION:-3.9.0}"

# INSTALL.md's install steps, command for command:
# - contrib recipes: tales-from-a-dev/twig-tailwind-extra (the `tailwind_classes` filter of every recipe) registers
#   its bundle through one
# - symfony/ux-twig-component as a regular dependency, with TwigBundle (its bundle needs it): required only through
#   `--dev symfony/ux-toolkit`, its symfony/property-access is dev-only, so FrameworkBundle leaves property_access
#   off while Flex enables TwigComponentBundle in every environment, and cache:clear fails ("non-existent service
#   property_accessor")
# - symfony/http-client with the toolkit, which downloads kits from GitHub with it
# - AssetMapper (the layouts' importmap entrypoint) and StimulusBundle (it loads the recipes' controllers)
require_kit_packages() {
    # shellcheck disable=SC2086 # app_composer may be several words
    {
        app $app_composer config extra.symfony.allow-contrib true
        app $app_composer require --no-interaction --no-progress "symfony/twig-bundle:^8.2" "symfony/ux-twig-component:^3.9"
        app $app_composer require --no-interaction --no-progress --dev "symfony/ux-toolkit:$toolkit_version" symfony/http-client:^8.2
        app $app_composer require --no-interaction --no-progress symfony/asset-mapper:^8.2 symfony/stimulus-bundle:^3.9
    }
}

# `ux:install` of each recipe from <kit> (a kit name or a GitHub URL), its log in <logs>/install-<recipe>.log. The
# optional recipe list selects the application under test. Both applications install Chart for its AssetMapper steps.
# installer prints the Composer packages a recipe needs: each printed command runs through a shell, as a user pasting
# it would (a constraint such as `^7.4|^8.0` would pipe the line into another command), before the next recipe (a
# recipe's PHP in src/ can need its packages to boot the app, e.g. data-table-live's Live Component).
install_kit_recipes() {
    local kit="$1" logs="$2" recipe arguments
    shift 2
    if [ "$#" -eq 0 ]; then set -- "${install_recipes[@]}"; fi
    for recipe in "$@"; do
        app_console ux:install "$recipe" --kit="$kit" --no-interaction > "$logs/install-$recipe.log" 2>&1 \
            || { cat "$logs/install-$recipe.log"; echo "FAIL: ux:install $recipe"; exit 1; }
        if ! grep -Eq '^ *\$ composer require (.* )?symfony/framework-bundle:\^8\.2( |$)' "$logs/install-$recipe.log"; then
            echo "FAIL: ux:install $recipe must include the kit's FrameworkBundle requirement"
            return 1
        fi
        if grep -E '^ *\$ npm install( |$)' "$logs/install-$recipe.log"; then
            echo "FAIL: ux:install $recipe suggests an npm install"
            return 1
        fi
        grep -h '^ *\$ composer require ' "$logs/install-$recipe.log" | sed 's/^ *\$ composer //' | while IFS= read -r arguments; do
            echo "ux:install $recipe suggested: composer $arguments"
            app sh -c "$app_composer $arguments --no-interaction --no-progress" < /dev/null
        done
    done

    # Register Chart's browser dependency using the arguments printed by the installer.
    local -a packages
    read -ra packages <<< "$(sed -n 's/^ *\$ php bin\/console importmap:require //p' "$logs/install-chart.log")"
    local package chart=''
    for package in "${packages[@]}"; do
        case "${package%%@*}" in
            chart.js) chart="$package" ;;
        esac
    done
    if [ -z "$chart" ]; then
        echo "FAIL: ux:install chart must suggest registering chart.js with AssetMapper"
        return 1
    fi
    app_console importmap:require -- "$chart"
    # shellcheck disable=SC2016 # PHP reads the application's import map.
    app "${php:-php}" -r '$map = require "importmap.php"; exit(isset($map["chart.js"]) ? 0 : 1);'
}

# The app a user writes: a dashboard page and a registration page (tools/tests/fixtures/fresh-app), then a cache built
# from scratch: cache:clear keeps the cached routes when its own boot rebuilt the container in the same second as their
# build (the route cache checks the container file's mtime, one-second resolution), and the controllers copied here
# would answer 404 (docs/NOTES.md)
add_fresh_app() {
    local root="$1"
    shift
    if [ "$#" -eq 0 ]; then set -- .; fi
    tar -C "$root/tools/tests/fixtures/fresh-app" -c -- "$@" | app tar -x -C "$app_dir"
    app rm -rf var/cache
    app_console cache:warmup --no-interaction > /dev/null
}

# The native skeleton checks the PHP the application received. Install the tool separately so it cannot
# supply missing application dependencies or change Flex configuration.
verify_installed_attributes() {
    local root=$1 work=$2 kit=$3 version command failed=0
    local file=src/UXor/Attributes/SafeAttributesExtension.php
    local tools="$work/mago"
    cmp "$kit/attributes/$file" "$file" || return 1
    version=$(python3 -I -S -B -c 'import sys, tomllib; print(tomllib.load(open(sys.argv[1], "rb"))["version"])' "$root/mago.toml")
    mkdir "$tools"
    # shellcheck disable=SC2086 # app_composer may be several words
    $app_composer --working-dir="$tools" require --no-plugins --no-scripts --no-interaction --no-progress "carthage-software/mago:$version"
    local -a mago=("$tools/vendor/bin/mago" --config "$tools/consumer.toml")
    printf '%s\n' '[source]' 'paths = ["src"]' 'includes = ["vendor"]' > "$tools/consumer.toml"
    for command in formatter linter analyzer; do
        if ! "${mago[@]}" list-files --command "$command" | grep -Fx -- "$file"; then
            echo "FAIL: Mago $command did not select the installed $file" >&2
            return 1
        fi
    done
    "${mago[@]}" format --check "$file" || failed=1
    "${mago[@]}" lint "$file" || failed=1
    "${mago[@]}" analyze "$file" || failed=1
    return "$failed"
}

# Verify a single recipe in complete isolation from a clean pre-recipe Symfony skeleton snapshot so it cannot borrow
# bundles or packages from other installed recipes. Exercises: ux:install, replaying emitted `composer require`,
# optional UX Icons 3.x non-downgrade, dev HTTP 200 render, and `composer install --no-dev` prod HTTP 200 render.
verify_one_standalone_recipe() {
    local root="$1" baseline="$2" work="$3" recipe="$4" preinstall="$5" template_body="$6" expected_marker="$7" assert_icons_v3="$8"
    local standalone="$work/standalone-$recipe"
    local log="$work/standalone-$recipe.log"
    local php_bin="${php:-php}"
    cp -a "$baseline" "$standalone"
    (
        cd "$standalone" || exit 1
        if [ -n "$preinstall" ]; then
            # shellcheck disable=SC2086 # app_composer may be several words
            $app_composer require --no-interaction --no-progress "$preinstall"
        fi
        "$php_bin" bin/console ux:install "$recipe" --kit=kit-local --no-interaction > "$log" 2>&1 \
            || { cat "$log"; echo "FAIL: standalone ux:install $recipe"; exit 1; }
        if grep -E '^ *\$ npm install( |$)' "$log"; then
            echo "FAIL: standalone ux:install $recipe suggests an npm install"
            exit 1
        fi
        local arguments
        grep -h '^ *\$ composer require ' "$log" | sed 's/^ *\$ composer //' | while IFS= read -r arguments; do
            echo "standalone ux:install $recipe suggested: composer $arguments"
            sh -c "$app_composer $arguments --no-interaction --no-progress" < /dev/null
        done
        if [ "$assert_icons_v3" = 1 ]; then
            # shellcheck disable=SC2016 # PHP reads composer.lock directly.
            "$php_bin" -r '
                $lock = json_decode((string) file_get_contents("composer.lock"), true, 512, JSON_THROW_ON_ERROR);
                $pkgs = array_merge($lock["packages"] ?? [], $lock["packages-dev"] ?? []);
                $icons = array_values(array_filter($pkgs, static fn (array $p): bool => ($p["name"] ?? "") === "symfony/ux-icons"));
                $ver = ltrim($icons[0]["version"] ?? "", "v");
                if (!str_starts_with($ver, "3.") || version_compare($ver, "3.9.0", "<")) {
                    fwrite(STDERR, "FAIL: symfony/ux-icons {$ver} is outside ^3.9\n");
                    exit(1);
                }
                echo "standalone ".$argv[1].": symfony/ux-icons stayed at {$ver}\n";
            ' -- "$recipe"
        fi
        if grep -q 'UXIconsBundle' config/bundles.php; then
            mkdir -p config/packages
            cp "$root/tools/tests/fixtures/fresh-app/config/packages/ux_icons.yaml" config/packages/ux_icons.yaml
        fi
        mkdir -p src/Controller templates/probe
        cat > src/Controller/ProbeController.php <<'PHP'
<?php

namespace App\Controller;

use Symfony\Bundle\FrameworkBundle\Controller\AbstractController;
use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\Routing\Attribute\Route;

final class ProbeController extends AbstractController
{
    #[Route('/probe', name: 'app_probe')]
    public function __invoke(): Response
    {
        return $this->render('probe/index.html.twig');
    }
}
PHP
        printf '%s\n' "$template_body" > templates/probe/index.html.twig

        # Dev boot + HTTP 200 render through App\Kernel.
        rm -rf var/cache
        "$php_bin" bin/console cache:warmup --no-interaction > /dev/null
        # shellcheck disable=SC2016 # PHP boots App\Kernel and inspects response content.
        "$php_bin" -r '
            require "vendor/autoload.php";
            (new Symfony\Component\Dotenv\Dotenv())->bootEnv(".env");
            $kernel = new App\Kernel("dev", true);
            $response = $kernel->handle(Symfony\Component\HttpFoundation\Request::create("/probe"));
            if (200 !== $response->getStatusCode() || !str_contains((string) $response->getContent(), $argv[1])) {
                fwrite(STDERR, "FAIL: standalone dev render of ".$argv[2]." returned HTTP ".$response->getStatusCode()."\n");
                exit(1);
            }
        ' -- "$expected_marker" "$recipe"

        # Production --no-dev install + HTTP 200 render (catches bundles/deps accidentally pulled only via dev).
        # shellcheck disable=SC2086 # app_composer may be several words
        APP_ENV=prod APP_DEBUG=0 $app_composer install --no-dev --no-interaction --no-progress
        rm -rf var/cache
        APP_ENV=prod APP_DEBUG=0 "$php_bin" bin/console cache:warmup --no-interaction > /dev/null
        # shellcheck disable=SC2016 # PHP boots App\Kernel in prod without dev dependencies.
        APP_ENV=prod APP_DEBUG=0 "$php_bin" -r '
            require "vendor/autoload.php";
            (new Symfony\Component\Dotenv\Dotenv())->bootEnv(".env");
            $kernel = new App\Kernel("prod", false);
            $response = $kernel->handle(Symfony\Component\HttpFoundation\Request::create("/probe"));
            if (200 !== $response->getStatusCode() || !str_contains((string) $response->getContent(), $argv[1])) {
                fwrite(STDERR, "FAIL: standalone prod --no-dev render of ".$argv[2]." returned HTTP ".$response->getStatusCode()."\n");
                exit(1);
            }
        ' -- "$expected_marker" "$recipe"
        echo "ok: standalone $recipe renders HTTP 200 in dev and prod (--no-dev)"
    )
}

verify_standalone_recipes() {
    local root="$1" baseline="$2" work="$3"
    local accordion_twig segmented_twig
    accordion_twig='<twig:Accordion idPrefix="probe-acc">
    <twig:Accordion:Item value="one" :open="true">
        <twig:Accordion:Trigger>First section</twig:Accordion:Trigger>
        <twig:Accordion:Content>First body.</twig:Accordion:Content>
    </twig:Accordion:Item>
</twig:Accordion>'
    segmented_twig='<twig:SegmentedControl name="billing" value="monthly" label="Billing">
    <twig:SegmentedControl:Item value="monthly">Monthly</twig:SegmentedControl:Item>
    <twig:SegmentedControl:Item value="annual">Annual</twig:SegmentedControl:Item>
</twig:SegmentedControl>'

    # Accordion: pre-installed symfony/ux-icons:^3.9 must not be downgraded, and html_cva() must render standalone.
    verify_one_standalone_recipe \
        "$root" "$baseline" "$work" \
        accordion \
        'symfony/ux-icons:^3.9' \
        "$accordion_twig" \
        'uxor-accordion' \
        1

    # SegmentedControl: clean skeleton with zero other recipes must install twig/extra-bundle and render html_cva().
    verify_one_standalone_recipe \
        "$root" "$baseline" "$work" \
        segmented-control \
        '' \
        "$segmented_twig" \
        'uxor-segmented-control' \
        0
}
