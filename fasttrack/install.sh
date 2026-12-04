#!/usr/bin/env bash
set -euo pipefail

distribution_url=@FASTTRACK_BASE_URL@
website_sha256=@FASTTRACK_WEBSITE_SHA256@
revision=@FASTTRACK_COMMIT@
upstream=138993880ccc17bc49d8ea74a0d3449c00465128
upstream_sha256=0f531701ae60f765881e0c3cfcadeb6c6fd93bbc753e8ab58d635c19ff789e7c

usage() {
    echo 'Usage: bash -s -- PROJECT [--template website]' >&2
    exit 2
}

fail() {
    printf 'Fast Track: %s\n' "$*" >&2
    exit 1
}

check_directory() {
    local path=${1:-/} role=$2 metadata acl mode
    if [[ $path != / ]]; then check_directory "${path%/*}" parent; fi
    [[ -d $path && ! -L $path ]] || fail "Expected a physical directory: $path"

    if [[ $OSTYPE == darwin* ]]; then
        metadata=$(stat -f '%u %Op' "$path") || fail "Cannot inspect permissions: $path"
        # Darwin ACLs can grant access beyond the mode bits. A deny-only ACL
        # is common on home directories and cannot grant write access.
        acl=$(LC_ALL=C /bin/ls -ldeq "$path") || fail "Cannot inspect ACL: $path"
        if [[ $acl == *$'\n'* && ${acl#*$'\n'} == *' allow '* ]]; then
            fail "Directory has additional ACL permissions. Choose a private directory: $path"
        fi
    else
        metadata=$(stat -c '%u %a' "$path") || fail "Cannot inspect permissions: $path"
        if [[ $role != parent ]]; then
            # Linux access ACLs share the group mode mask. A default ACL can
            # independently grant access to files created inside the directory.
            acl=$(LC_ALL=C ls -ldn "$path") || fail "Cannot inspect ACL: $path"
            if [[ ${acl%%[[:space:]]*} == *+ ]]; then
                fail "Directory has an extended ACL. Choose a private directory: $path"
            fi
        fi
    fi
    [[ $metadata =~ ^([0-9]+)[[:space:]]([0-7]{1,7})$ ]] || fail "Unknown directory permissions: $path"
    [[ ${BASH_REMATCH[1]} == "$EUID" || ${BASH_REMATCH[1]} == 0 ]] ||
        fail "Directory must be owned by you or root. Choose a private directory: $path"
    mode=$((8#${BASH_REMATCH[2]} & 07777))
    # A trusted sticky parent protects a child owned by the caller or root.
    # The project itself also needs protection against new directory entries.
    if (( mode & 0022 )) && { [[ $role != parent ]] || (( !(mode & 01000) )); }; then
        fail "Directory is writable by group or others. Choose a private directory: $path"
    fi
}

check_new_directory() {
    local status
    (check_directory "$1" "$2") || {
        status=$?
        rmdir -- "$1" || :
        return "$status"
    }
}

check_destination() {
    [[ ! -L $project ]] || fail "Destination is a symbolic link: $project"
    if [[ -e $project ]]; then
        [[ -d $project ]] || fail "Destination is not a directory: $project"
        check_directory "$project" destination
        [[ -r $project && -w $project && -x $project ]] || fail "Cannot read or write destination: $project"
        local entry
        shopt -s nullglob dotglob
        for entry in "$project"/*; do fail "Destination is not empty: $project"; done
    else
        check_directory "${project%/*}" parent
    fi
}

fetch() {
    local url=$1 destination=$2 expected=$3 digest
    case $url in
        http://*) curl -q -fgsS --proto '=http' --proto-redir '=https' --output "$destination" "$url" ;;
        *) curl -q -fgsSL --proto '=https' --proto-redir '=https' --output "$destination" "$url" ;;
    esac
    if command -v sha256sum >/dev/null; then
        digest=$(sha256sum < "$destination")
    else
        digest=$(shasum -a 256 < "$destination")
    fi
    [[ ${digest%% *} == "$expected" ]] || fail "SHA-256 mismatch for $url"
}

compose() { (cd "$project" && docker compose -p "$compose_name" -f compose.yaml -f compose.override.yaml "$@"); }
php_exec() { compose exec -T php "$@"; }

copy_website_project() (
    local source name
    shopt -s dotglob
    # Copy entries individually so the destination and its ownership marker keep
    # their metadata. Only the upstream empty Composer manifest is replaced.
    [[ $(< "$project/composer.json") == '{}' ]] || fail 'Expected the empty Symfony Docker composer.json.'
    for source in "$work/website"/*; do
        name=${source##*/}
        case "$name" in
            LICENSE|NOTICE) continue ;;
            composer.json) ;;
            README.md|.editorconfig|.gitattributes)
                [[ ! -e $project/$name && ! -L $project/$name ]] || continue
                ;;
            *)
                [[ ! -e $project/$name && ! -L $project/$name ]] || fail "Website file conflicts with Symfony Docker: $name"
                ;;
        esac
        cp -R -- "$source" "$project/$name"
    done
    mkdir -p -- "$project/licenses/uxor"
    cp -- "$work/website/LICENSE" "$work/website/NOTICE" "$project/licenses/uxor/"

    printf '%s\n' '' '# Local development state and credentials' 'mate/' '.uxor/' '.agents/' \
        'auth.json' 'config/secrets/*/*.decrypt.private.php' >> "$project/.dockerignore"

    # Build the CSS from source. Apply runtime permissions to the image copies
    # of the app and its config, independently of the host umask and writable var/.
    awk '
        BEGIN {
            builder = "--from=frankenphp_prod_builder"
            caddy = "/etc/frankenphp/Caddyfile"
            ini = "/usr/local/etc/php/app.conf.d"
            copies["COPY " builder " " caddy " " caddy] = 0
            copies["COPY " builder " " ini " " ini] = 0
            copies["COPY --link --exclude=var " builder " /app /app"] = 0
        }
        $0 in copies {
            copies[$0]++
            sub(/^COPY /, "COPY --chown=0:0 --chmod=a=rX ")
        }
        $0 == "\t\tphp bin/console asset-map:compile" {
            print "\t\tphp bin/console tailwind:build --minify"
            matches++
        }
        { print }
        END {
            if (matches != 1) exit 1
            for (line in copies) if (copies[line] != 1) exit 1
        }
    ' "$project/Dockerfile" > "$work/Dockerfile" ||
        fail 'Expected the pinned runtime COPY steps and exactly one asset-map:compile step in the Symfony Docker production build.'
    cat "$work/Dockerfile" > "$project/Dockerfile"
)

restore_ownership() {
    # A rootless or remapped daemon can see different IDs than the host. Read
    # the owner of the host-created marker from inside the project mount.
    local restore='
        if [ -n "$1" ]; then
            [ "$(stat -c "%u:%g" /app)" = "$1" ] || chown "$1" /app
            [ "$(stat -c "%a" /app)" = "$2" ] || chmod "=$2" /app
        fi
        owner=$(stat -c "%u:%g" /app/.fasttrack-installing)
        find /app -xdev -mindepth 1 \( -path /app/.fasttrack-installing -o -path /app/var \) -prune -o -exec chown -h "$owner" {} +
    '
    local args=(-ec "$restore" sh "${original_owner:-}" "${original_mode:-}")
    if [[ ${1:-} != stopped ]] && php_exec sh "${args[@]}" 2>/dev/null; then
        return 0
    fi
    compose run --rm -T --no-deps --entrypoint sh php "${args[@]}"
}

finish() {
    local status=$?
    trap - EXIT INT HUP TERM
    if (( status != 0 )); then
        if [[ -n $signal ]]; then
            printf 'Fast Track interrupted by %s while %s.\n' "$signal" "$operation" >&2
        else
            printf 'Fast Track failed while %s.\n' "$operation" >&2
        fi
    fi
    if (( status != 0 && reserved )); then
        set +e
        if (( started )); then
            compose stop php && restore_ownership stopped
            compose down
        fi
        printf 'Project: %s\nMove aside: mv -- %q %q\n' "$project" "$project" "$project.incomplete.$suffix" >&2
        printf 'Retry: curl -fsSL %q | HTTP_PORT=%s HTTPS_PORT=%s HTTP3_PORT=%s bash -s -- %q' \
            "$distribution_url/install.sh" "$HTTP_PORT" "$HTTPS_PORT" "$HTTP3_PORT" "$project" >&2
        if [[ $template == website ]]; then printf ' --template website' >&2; fi
        printf '\n' >&2
    fi
    rm -rf -- "$work"
    exit "$status"
}

configure_compose() {
    # Keep the upstream Compose files and first-start hook. Scope the project, image
    # and published ports so other local projects can use their own bindings.
    awk -v name="$compose_name" -v http="$HTTP_PORT" -v https="$HTTPS_PORT" -v h3="$HTTP3_PORT" '
        NR == 1 { print; print "name: " name; next }
        /published:/ { print "        host_ip: 127.0.0.1" }
        { gsub(/\$\{HTTP_PORT:-80\}/, http); gsub(/\$\{HTTPS_PORT:-443\}/, https); gsub(/\$\{HTTP3_PORT:-443\}/, h3); print }
    ' "$project/compose.yaml" > "$work/compose.yaml"
    chmod go-w "$work/compose.yaml"
    mv -- "$work/compose.yaml" "$project/compose.yaml"
    awk -v name="$compose_name" -v cpus="${FASTTRACK_CPUS:-}" '
        /image: .*app-php-dev/ { print "    image: " name "-php-dev"; next }
        /^  php:/ { print; if (cpus != "") print "    cpus: " cpus; next }
        /XDEBUG_MODE:/ { print "      XDEBUG_MODE: \"off\""; next }
        { print }
    ' "$project/compose.override.yaml" > "$work/override.yaml"
    chmod go-w "$work/override.yaml"
    mv -- "$work/override.yaml" "$project/compose.override.yaml"
}

handoff() {
    local command
    printf -v command '(cd %q && unset COMPOSE_FILE COMPOSE_PROJECT_NAME COMPOSE_ENV_FILES && docker compose -p %q -f compose.yaml -f compose.override.yaml' "$project" "$compose_name"
    printf 'Project: %s\nURL: %s\n' "$project" "$url"
    if [[ $template == website ]]; then
        printf 'Edit: templates/site/home.html.twig\nTheme toggle: templates/site/layout.html.twig\n'
    else
        printf 'Edit: src/Controller/HelloController.php\n'
        cat <<'CONTROLLER'
The blank app can show Symfony's welcome page or a 404 at / until you add a route.
Create this file to add your first route:
<?php
namespace App\Controller;

use Symfony\Component\HttpFoundation\Response;
use Symfony\Component\Routing\Attribute\Route;

final class HelloController
{
    #[Route('/hello', name: 'app_hello')]
    public function __invoke(): Response
    {
        return new Response('Hello from my project');
    }
}
CONTROLLER
        printf 'Open: %shello\n' "$url"
    fi
    printf 'Stop: %s stop)\nStart: %s start)\n' "$command" "$command"
    printf 'Mate: %s exec php vendor/bin/mate tools:call uxor_catalog --query=kbd --format=json)\n' "$command"
    printf 'Local CA: %s cp php:/data/caddy/pki/authorities/local/root.crt ./root.crt)\n' "$command"
    printf 'Trust that public certificate in your browser if it prompts about local HTTPS.\n'
    printf 'Installer revision: %s\nSymfony Docker revision: %s\nUXor package: 0.3.6\n' "$revision" "$upstream"
}

main() {
    [[ $# == 1 || $# == 3 ]] || usage
    project=$1
    template=blank
    [[ -n $project && $project != -* ]] || usage
    if [[ $# == 3 ]]; then
        [[ $2 == --template ]] || usage
        [[ $3 == website ]] || fail "Unknown template '$3'. Choose website or omit --template."
        template=website
    fi

    while [[ $project == */ && $project != / ]]; do project=${project%/}; done
    case "${project##*/}" in ''|.|..) fail "Expected a project directory name." ;; esac
    local parent temp_parent existing=0
    parent=$(CDPATH='' cd -P -- "$(dirname -- "$project")" && pwd -P) || fail "Cannot reach parent directory of $project"
    project="${parent%/}/${project##*/}"
    if [[ -e $project || -L $project ]]; then existing=1; fi
    check_destination
    temp_parent=$(CDPATH='' cd -P -- "${TMPDIR:-/tmp}" && pwd -P) || fail 'Cannot reach temporary directory.'
    check_directory "$temp_parent" parent
    umask go-w

    HTTP_PORT=${HTTP_PORT:-8080}
    HTTPS_PORT=${HTTPS_PORT:-8443}
    HTTP3_PORT=${HTTP3_PORT:-$HTTPS_PORT}
    local port
    for port in "$HTTP_PORT" "$HTTPS_PORT" "$HTTP3_PORT"; do
        [[ $port =~ ^[1-9][0-9]{0,4}$ ]] && (( port <= 65535 )) || fail "Invalid published port: $port"
    done
    [[ $HTTP_PORT != "$HTTPS_PORT" ]] || fail 'HTTP_PORT and HTTPS_PORT require different TCP ports.'
    if [[ -n ${FASTTRACK_CPUS:-} ]]; then
        [[ $FASTTRACK_CPUS =~ ^[1-9][0-9]*$ ]] || fail 'FASTTRACK_CPUS requires a positive whole number.'
    fi
    [[ $revision =~ ^[a-f0-9]{40}$ ]] || fail 'Use the install.sh built for a release or candidate.'
    docker compose version >/dev/null || fail 'Install Docker with the Compose plugin.'
    docker info --format '{{.ServerVersion}}' >/dev/null || fail 'Start Docker before running Fast Track.'

    work=$(mktemp -d "${temp_parent%/}/uxor-fasttrack.XXXXXXXX")
    check_new_directory "$work" scratch
    suffix=${work##*.}
    reserved=0
    started=0
    operation='downloading the project sources'
    signal=''
    trap finish EXIT
    trap 'signal=INT; exit 130' INT
    trap 'signal=HUP; exit 129' HUP
    trap 'signal=TERM; exit 143' TERM

    fetch "https://codeload.github.com/dunglas/symfony-docker/tar.gz/$upstream" "$work/symfony.tar.gz" "$upstream_sha256"
    if [[ $template == website ]]; then
        fetch "$distribution_url/website.tar.gz" "$work/website.tar.gz" "$website_sha256"
        mkdir "$work/website"
        tar --no-same-permissions -xzf "$work/website.tar.gz" -C "$work/website"
        [[ -s $work/website/composer.json && -s $work/website/composer.lock && -s $work/website/symfony.lock ]] ||
            fail 'The website archive is missing its Composer manifest or lockfiles.'
    fi

    operation='creating the project directory'
    check_destination
    if (( existing )); then
        [[ -d $project ]] || fail "Destination disappeared: $project"
    else
        mkdir -m 'u=rwx,go=,g-s' -- "$project" || fail "Cannot claim new destination: $project"
        check_new_directory "$project" destination
    fi
    mkdir -- "$project/.fasttrack-installing" || fail "Cannot reserve destination: $project"
    reserved=1
    tar --no-same-permissions -xzf "$work/symfony.tar.gz" --strip-components=1 -C "$project"
    if [[ $template == website ]]; then
        operation='preparing the website project'
        copy_website_project
    fi
    compose_name="fasttrack-$(printf '%s' "$suffix" | tr '[:upper:]' '[:lower:]')"
    unset COMPOSE_FILE COMPOSE_PROJECT_NAME COMPOSE_ENV_FILES
    configure_compose
    operation='building the PHP image (docker compose build php)'
    compose build php
    # On first startup the upstream skeleton copy preserves the source directory's
    # metadata onto /app. Save the project's original metadata in the same mapping.
    operation='recording project directory ownership and permissions'
    local attributes
    attributes=$(compose run --rm -T --no-deps --entrypoint stat php -c '%u:%g %a' /app)
    [[ $attributes =~ ^([0-9]+:[0-9]+)[[:space:]]([0-7]{1,4})$ ]] || fail 'Cannot identify project directory metadata.'
    original_owner=${BASH_REMATCH[1]}
    original_mode=${BASH_REMATCH[2]}
    started=1
    if [[ $template == website ]]; then
        operation='creating the private Symfony environment'
        [[ ! -e $project/.env.local && ! -L $project/.env.local ]] || fail 'Website .env.local already exists.'
        # The host owns the private file even if PHP fails. PHP writes directly
        # to the bind mount so the value never passes through Docker logs.
        (umask 077; set -C; : > "$project/.env.local")
        compose run --rm -T --no-deps --entrypoint php php -r '
            $line = "APP_SECRET=".bin2hex(random_bytes(32))."\n";
            exit(file_put_contents("/app/.env.local", $line) === strlen($line) ? 0 : 1);
        '
    fi
    operation='starting the Symfony Docker project (docker compose up)'
    compose up --wait --wait-timeout 600

    if [[ $template == blank ]]; then
        operation='installing the UXor development package'
        php_exec composer config minimum-stability beta
        php_exec composer config prefer-stable true
        php_exec composer config allow-plugins.xormania/uxor true
        php_exec composer config allow-plugins.symfony/ai-mate-composer-plugin true
        php_exec composer config extra.symfony.allow-contrib true
        php_exec composer require --dev --no-interaction 'xormania/uxor:0.3.6'
    fi
    operation='looking up kbd with Mate'
    php_exec vendor/bin/mate tools:call uxor_catalog --query=kbd --format=json

    if [[ $template == website ]]; then
        operation='building the website styles'
        php_exec bash install.sh
    fi

    operation='restoring project file ownership'
    restore_ownership
    operation='restarting the PHP service'
    compose restart php
    compose up --wait --wait-timeout 300
    operation='checking the local HTTPS URL'
    compose cp php:/data/caddy/pki/authorities/local/root.crt "$work/root.crt"
    url="https://localhost:$HTTPS_PORT/"
    local status
    status=$(curl -q -sS --noproxy '*' --cacert "$work/root.crt" --retry 8 --retry-connrefused \
        --max-time 20 --output /dev/null --write-out '%{http_code}' "$url")
    [[ $status == 200 || ( $template == blank && $status == 404 ) ]] || fail "Received HTTP $status from $url"
    operation='finalizing project ownership and removing the installation marker'
    rmdir "$project/.fasttrack-installing"
    handoff
}

main "$@" </dev/null
