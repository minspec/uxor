#!/usr/bin/env bash
# Run once from the website project root after Composer installs its dependencies.
set -eu

php bin/console tailwind:build --no-interaction || {
    status=$?
    printf 'Fast Track website setup failed at tailwind:build (exit %d).\n' "$status" >&2
    exit "$status"
}
