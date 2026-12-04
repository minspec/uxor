#!/usr/bin/env bash
# Fast Track source revision: @FASTTRACK_COMMIT@
set -euo pipefail

usage() {
    echo 'Usage: bash -s -- PROJECT [--template website]' >&2
    exit 2
}

fail() {
    printf 'Fast Track: %s\n' "$*" >&2
    exit 1
}

main() {
    [[ $# == 1 || $# == 3 ]] || usage
    local project=$1
    [[ -n $project && $project != -* ]] || usage
    if [[ $# == 3 ]]; then
        [[ $2 == --template ]] || usage
        [[ $3 == website ]] || fail "Unknown template '$3'. Choose website or omit --template."
    fi

    while [[ $project == */ && $project != / ]]; do project=${project%/}; done
    case "${project##*/}" in ''|.|..) fail "Expected a project directory name." ;; esac
    [[ ! -L $project ]] || fail "Destination is a symbolic link: $project"
    if [[ -e $project ]]; then
        [[ -d $project ]] || fail "Destination is not a directory: $project"
        [[ -r $project && -x $project ]] || fail "Cannot inspect destination: $project"
        shopt -s nullglob dotglob
        local entries=("$project"/*)
        [[ ${#entries[@]} == 0 ]] || fail "Destination is not empty: $project"
    fi

    fail "Application setup is not yet available."
}

main "$@"
