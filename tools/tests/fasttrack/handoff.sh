#!/usr/bin/env bash
# Evaluate the candidate's printed commands in a network-isolated container
# with a recording docker program and no Docker socket or writable host mounts.
set -euo pipefail
image=${1:?Pass the local Linux PHP image to use}
installer=${2:-"$(dirname "$0")/../../../fasttrack/install.sh"}
docker run --rm -i --network none --tmpfs /app \
    --mount "type=bind,src=$(realpath "$installer"),dst=/candidate,readonly" \
    --entrypoint bash "$image" -se <<'CONTAINER'
source <(sed '/^main "\$@"/,$d' /candidate)
project='/app/new website'
mkdir -p "$project" /tmp/commands
template=website url=https://localhost:8443/
cat > /tmp/commands/docker <<'DOCKER'
#!/bin/sh
set -eu
[ "$1" = compose ]
printf '%s\n' "$PWD" "${COMPOSE_FILE:-}" "${COMPOSE_PROJECT_NAME:-}" "$*" > "$TRACE"
DOCKER
chmod +x /tmp/commands/docker
output=$(handoff)
export PATH="/tmp/commands:$PATH" TRACE=/tmp/command
export COMPOSE_PROJECT_NAME=foreign COMPOSE_FILE=/app/foreign.yaml
for label in Stop Start Mate 'Local CA'; do
    command=$(sed -n "s/^$label: //p" <<< "$output")
    [[ -n $command ]]
    rm -f "$TRACE"
    (cd / && bash -c "$command")
    mapfile -t recorded < "$TRACE"
    if [[ ${recorded[0]} != "$project" || -n ${recorded[1]} || -n ${recorded[2]} ]]; then
        echo "$label selected cwd=${recorded[0]}, COMPOSE_FILE=${recorded[1]}, COMPOSE_PROJECT_NAME=${recorded[2]}" >&2
        exit 1
    fi
    case "$label" in
        Stop) [[ ${recorded[3]} == 'compose stop' ]] ;;
        Start) [[ ${recorded[3]} == 'compose start' ]] ;;
        Mate) [[ ${recorded[3]} == *'exec '* && ${recorded[3]} == *'tools:call uxor_catalog --query=kbd'* ]] ;;
        'Local CA') [[ ${recorded[3]} == *'cp php:/data/caddy/pki/authorities/local/root.crt '* ]] ;;
    esac
done
CONTAINER
