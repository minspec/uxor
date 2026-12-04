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
template=website url=https://localhost:8443/ compose_name=fasttrack-own
printf 'name: %s\nservices: {}\n' "$compose_name" > "$project/compose.yaml"
printf 'services: {}\n' > "$project/compose.override.yaml"
printf 'COMPOSE_PROJECT_NAME=dotenv-foreign\nCOMPOSE_FILE=/app/foreign.yaml\n' > "$project/.env"
cp "$project/.env" /tmp/foreign.env
cat > /tmp/commands/docker <<'DOCKER'
#!/usr/bin/env bash
set -euo pipefail
[[ $1 == compose ]]
shift
# CLI selectors take precedence over environment and dotenv values. Both
# dotenv sources in this fixture deliberately point to the foreign stack.
name=${COMPOSE_PROJECT_NAME:-dotenv-foreign}
files=()
while [[ $# -gt 0 ]]; do
    case $1 in
        -p|--project-name) name=$2; shift 2 ;;
        -f|--file) files+=("$(realpath -m "$2")"); shift 2 ;;
        *) break ;;
    esac
done
if [[ ${#files[@]} == 0 ]]; then files+=("${COMPOSE_FILE:-/app/foreign.yaml}"); fi
printf '%s\n' "$name" "$*" "${files[@]}" > "$TRACE"
DOCKER
chmod +x /tmp/commands/docker
output=$(handoff)
export PATH="/tmp/commands:$PATH" TRACE=/tmp/command
export COMPOSE_PROJECT_NAME=foreign COMPOSE_FILE=/app/foreign.yaml COMPOSE_ENV_FILES=/tmp/foreign.env
for label in Stop Start Mate 'Local CA'; do
    command=$(sed -n "s/^$label: //p" <<< "$output")
    [[ -n $command ]]
    rm -f "$TRACE"
    (cd / && bash -c "$command")
    mapfile -t recorded < "$TRACE"
    if [[ ${recorded[0]} != "$compose_name" || ${#recorded[@]} != 4 ||
          ${recorded[2]} != "$project/compose.yaml" || ${recorded[3]} != "$project/compose.override.yaml" ]]; then
        printf '%s selected the wrong Compose configuration:\n' "$label" >&2
        cat "$TRACE" >&2
        exit 1
    fi
    case "$label" in
        Stop) [[ ${recorded[1]} == 'stop' ]] ;;
        Start) [[ ${recorded[1]} == 'start' ]] ;;
        Mate) [[ ${recorded[1]} == exec\ * && ${recorded[1]} == *'tools:call uxor_catalog --query=kbd'* ]] ;;
        'Local CA') [[ ${recorded[1]} == 'cp php:/data/caddy/pki/authorities/local/root.crt '* ]] ;;
    esac
done
CONTAINER
