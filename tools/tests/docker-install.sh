#!/usr/bin/env bash
# On a fresh Symfony Docker project (dunglas/symfony-docker: FrankenPHP in worker mode, its PHP image, the latest
# Symfony by default), README.md's install steps with the kit downloaded from GitHub, the archive users get
# (`--kit=https://github.com/xormania/uxor:<ref>`), give the same pages as fresh-install.sh.
# The CI smoke check uses a smaller fixture while still testing installation and HTTPS in the container.
#
#   KIT_REF=<tag or full commit SHA> tools/tests/docker-install.sh [--smoke]
#   (SYMFONY_VERSION=… default 8.1.*, KIT_REPOSITORY=… default the owner/name of manifest.json's
#   homepage; needs Docker and git)
set -euo pipefail

check_options=()
case "${1:-}" in
    --smoke) check_options=(--smoke); shift ;;
esac
if [ "$#" -ne 0 ]; then
    echo 'usage: KIT_REF=<tag or commit SHA> tools/tests/docker-install.sh [--smoke]' >&2
    exit 2
fi

root="$(cd "$(dirname "$0")/../.." && pwd)"
ref="${KIT_REF:?set KIT_REF to a tag or a full commit SHA of the kit}"
# the repository manifest.json's homepage names (https://github.com/<owner>/<name>)
repository="${KIT_REPOSITORY:-$(sed -n 's#^ *"homepage": *"https://github\.com/\([^/"]*/[^/"]*\)".*#\1#p' "$root/manifest.json")}"
[ -n "$repository" ] || { echo "manifest.json has no https://github.com/<owner>/<name> homepage: set KIT_REPOSITORY" >&2; exit 1; }
export SYMFONY_VERSION="${SYMFONY_VERSION:-8.1.*}"
# the template commit docs/NOTES.md records for the test host
template_commit=422756611d61e0108600ed7ec1370ec677d0e8d0
work="$(mktemp -d)"
app="$work/app"
cleanup() {
    if [ -f "$app/compose.yaml" ]; then
        (
            cd "$app"
            docker compose down -v --remove-orphans > /dev/null 2>&1
            # the container created most project files as root: delete them from a container too
            docker compose run --rm --no-deps -T --entrypoint find php /app -mindepth 1 -delete > /dev/null 2>&1
        ) || true
    fi
    rm -rf "$work" || true
}
trap cleanup EXIT

git clone --quiet https://github.com/dunglas/symfony-docker "$app"
git -C "$app" checkout --quiet "$template_commit"
cd "$app"
# FrankenPHP 1.13 (Mercure 1.0) refuses the template's Mercure configuration: the test host's Caddyfile and no
# `demo` directive, as in docs/NOTES.md's Symfony Docker section
cp "$root/test-host/frankenphp/Caddyfile" frankenphp/Caddyfile
sed -i '/MERCURE_EXTRA_DIRECTIVES/d' compose.override.yaml
# the test host's compose.yaml: the template's, with its ports published on loopback only
cp "$root/test-host/compose.yaml" compose.yaml

docker compose build --pull
# the first start creates the Symfony project (the template's entrypoint)
docker compose up --wait --wait-timeout 600 || { docker compose logs php; exit 1; }

x() { docker compose exec -T php "$@"; }

# the shared steps (install-scenario.sh), run in the container
app() { x "$@"; }
app_console() { x bin/console "$@"; }
app_composer=composer
app_dir=/app
# shellcheck source=tools/tests/install-scenario.sh
. "$root/tools/tests/install-scenario.sh"
require_kit_packages
kit="https://github.com/$repository:$ref"
if [ "${#check_options[@]}" -gt 0 ]; then
    install_kit_recipes "$kit" "$work" dashboard-home signup data-table data-table-live chart
    add_fresh_app "$root" \
        config/packages/ux_icons.yaml \
        src/Controller/{Dashboard,Registration,LiveOrders}Controller.php \
        src/Twig/Components/LiveOrders.php \
        templates/{dashboard,registration,live_orders}
else
    install_kit_recipes "$kit" "$work"
    add_fresh_app "$root"
fi

# fresh workers for the new code
docker compose restart php
docker compose up --wait --wait-timeout 300

"$root/tools/tests/check-fresh-app.sh" "${check_options[@]}" https://localhost --noproxy '*' --insecure || {
    echo "--- routes"; x bin/console debug:router --no-interaction 2>&1 | head -30 || true
    echo "--- logs"; docker compose logs --tail 50 php || true
    exit 1
}
echo "ok: $(x bin/console --version --no-ansi | head -1), kit $repository:$ref from GitHub, in Symfony Docker"
