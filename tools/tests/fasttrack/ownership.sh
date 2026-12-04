#!/usr/bin/env bash
# Exercise the launcher's ownership operation in an isolated container. The
# checkout is read-only. All three simulated ownerships exist in container tmpfs.
set -euo pipefail
image=${1:?Pass the local Linux PHP image to use}
installer=${2:-"$(dirname "$0")/../../../fasttrack/install.sh"}
for outcome in success interrupted; do
    docker run --rm -i --network none --user 0:0 --tmpfs /app --env "OUTCOME=$outcome" \
    --mount "type=bind,src=$(realpath "$installer"),dst=/candidate,readonly" \
    --entrypoint bash "$image" -se <<'CONTAINER'
source <(sed '/^main "\$@"/,$d' /candidate)
# The actual launcher runs in the normal order. Replace the external archive
# and engine with a tiny upstream whose first boot mutates bind-root metadata.
revision=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
mkdir /tmp/upstream
printf 'services:\n  php: {}\n' >/tmp/upstream/compose.yaml
cp /tmp/upstream/compose.yaml /tmp/upstream/compose.override.yaml
fetch() { tar -czf "$2" -C /tmp upstream; }
curl() { printf 200; }
# The launcher sees a private caller-owned host directory. The simulated
# container sees the mapped IDs and mount-root mode under /app.
host_project=$(mktemp -d /tmp/fasttrack-host.XXXXXXXX)
chown 21001:21002 /app
chmod 0770 /app
mkdir() {
    command mkdir "$@"
    if [[ ${!#} == "$host_project/.fasttrack-installing" ]]; then
        command mkdir /app/.fasttrack-installing
        chown 22001:22002 /app/.fasttrack-installing
    fi
}
rmdir() {
    if [[ ${!#} == "$host_project/.fasttrack-installing" ]]; then
        stat -c '%u:%g' /app/.fasttrack-installing >/tmp/marker-owner
        command rmdir /app/.fasttrack-installing
    fi
    command rmdir "$@"
}
docker() {
    if [[ $1 == info ]]; then return; fi
    [[ $1 == compose ]] || { echo "Unexpected docker operation: $*" >&2; return 1; }
    shift
    while [[ $1 == -f || $1 == -p || $1 == --project-directory || $1 == --env-file ]]; do shift 2; done
    case $1 in
        version|build|restart|cp) return 0 ;;
        stop|down)
            if [[ -f /tmp/pending-copy ]]; then
                # The detached entrypoint completes its last metadata write
                # before Compose returns from stopping it.
                chown 0:0 /app
                chmod 0755 /app
                mv /tmp/pending-copy /tmp/stopped
            fi ;;
        up)
            if [[ ! -f /app/generated ]]; then
                chown 0:0 /app
                chmod 0755 /app
                touch /app/generated
                chown 23001:23002 /app/generated
                if [[ $OUTCOME == interrupted ]]; then
                    touch /tmp/pending-copy
                    return 143
                fi
            fi ;;
        exec|run)
            if [[ $1 == exec && -f /tmp/stopped ]]; then return 1; fi
            local entrypoint=
            while [[ $1 != php ]]; do
                if [[ $1 == --entrypoint ]]; then entrypoint=$2; shift; fi
                shift
            done
            shift
            case ${1:-} in composer|vendor/bin/mate) return 0 ;; esac
            if [[ -n $entrypoint ]]; then "$entrypoint" "$@"; else "$@"; fi ;;
        *) echo "Unexpected compose operation: $*" >&2; return 1 ;;
    esac
}
set +e
(set -e; main "$host_project" >/dev/null)
status=$?
set -e
if [[ $OUTCOME == interrupted ]]; then
    [[ $status == 143 && -f /tmp/stopped ]] || { echo 'Interrupted startup did not stop its writer' >&2; exit 1; }
    stat -c '%u:%g' /app/.fasttrack-installing >/tmp/marker-owner
else
    [[ $status == 0 ]] || exit "$status"
fi
for entry in '/app 21001:21002:770' '/app/generated 22001:22002:644'; do
    read -r path expected <<< "$entry"
    actual=$(stat -c '%u:%g:%a' "$path")
    if [[ "$actual" != "$expected" ]]; then
        echo "After $OUTCOME, $path has container-visible metadata $actual, expected $expected" >&2
        exit 1
    fi
done
[[ $(cat /tmp/marker-owner) == 22001:22002 ]]
CONTAINER
done
