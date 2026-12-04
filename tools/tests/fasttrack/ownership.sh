#!/usr/bin/env bash
# Exercise the launcher's ownership operation in an isolated container. The
# checkout is read-only. All three simulated ownerships exist in container tmpfs.
set -euo pipefail
image=${1:?Pass the local Linux PHP image to use}
installer=${2:-"$(dirname "$0")/../../../fasttrack/install.sh"}
docker run --rm -i --network none --user 0:0 --tmpfs /app \
    --mount "type=bind,src=$(realpath "$installer"),dst=/candidate,readonly" \
    --entrypoint bash "$image" -se <<'CONTAINER'
source <(sed '/^main "\$@"/,$d' /candidate)
project=/app
# The mount root, a marker created by the host caller, and a generated file
# deliberately have distinct container-visible ownerships.
mkdir /app/.fasttrack-installing
touch /app/generated
chown 21001:21002 /app
chown 22001:22002 /app/.fasttrack-installing
chown 23001:23002 /app/generated
php_exec() { "$@"; }
restore_ownership
for entry in '/app 21001:21002' '/app/.fasttrack-installing 22001:22002' '/app/generated 22001:22002'; do
    read -r path expected <<< "$entry"
    actual=$(stat -c '%u:%g' "$path")
    if [[ "$actual" != "$expected" ]]; then
        echo "$path has container-visible ownership $actual, expected $expected" >&2
        exit 1
    fi
done
CONTAINER
