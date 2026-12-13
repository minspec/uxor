#!/usr/bin/env bash
# Run a host-side check with a browser from the suite's pinned Playwright image.
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
case "${1:-}" in
    website)
        suite="$root"
        ;;
    *)
        echo 'Usage: with-playwright-browser.sh website (--pull | command [arguments...])' >&2
        exit 2
        ;;
esac
shift
cache_args=()
if [ -n "${UXOR_CACHE_IMAGE:-}" ]; then
    cache_args=(--cache-image "$UXOR_CACHE_IMAGE")
elif [ -n "${GITHUB_REPOSITORY:-}" ]; then
    cache_args=(--repo "$GITHUB_REPOSITORY")
fi
if [ "${1:-}" = --pull ]; then
    if [ "$#" -ne 1 ]; then
        echo 'Usage: with-playwright-browser.sh website (--pull | command [arguments...])' >&2
        exit 2
    fi
    exec python3 -I -S -B "$root/tools/ci/image_cache.py" pull-playwright --root "$suite" "${cache_args[@]}"
fi
[ "$#" -gt 0 ]
image=$(python3 -I -S -B "$root/tools/ci/image_cache.py" resolve-playwright --root "$suite" "${cache_args[@]}")

port=$(python3 -I -S -B -c 'import json, sys; print(int(json.load(open(sys.argv[1], encoding="utf-8"))["ports"]["playwrightBrowser"]))' "$root/config/project/project.json")
if [ -n "$(ss -Hltn "sport = :$port")" ]; then
    echo "The loopback browser server port $port is already in use." >&2
    exit 1
fi

# The browser shares host loopback with the PHP and Python servers. The server's
# CLI comes from the same npm ci as its test client, without another npm fetch.
container=$(docker run --detach --init --network host --shm-size=256m \
    --cap-drop=ALL --security-opt=no-new-privileges --user pwuser \
    --mount "type=bind,source=$suite/node_modules,target=/opt/browser/node_modules,readonly" \
    "$image" node /opt/browser/node_modules/playwright/cli.js run-server --port "$port" --host 127.0.0.1)
trap '
    if [ "$?" -ne 0 ]; then
        docker logs --tail 50 "$container" >&2 || true
    fi
    docker rm -f "$container" >/dev/null || true
' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

for _ in $(seq 1 60); do
    status=$(curl --max-time 1 -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$port/" || true)
    if [[ "$status" =~ ^[1-5][0-9]{2}$ ]]; then
        echo "Browser server ready: $image"
        PW_BROWSER_WS_ENDPOINT="ws://127.0.0.1:$port/" "$@"
        exit 0
    fi
    [ "$(docker inspect --format '{{.State.Running}}' "$container")" = true ] || break
    sleep 1
done
echo 'The loopback browser server did not become ready.' >&2
exit 1
