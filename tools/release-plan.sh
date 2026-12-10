#!/usr/bin/env bash
#
# What .github/workflows/release.yml tags and publishes for each version of CHANGELOG.md. Version X.Y.Z (its
# `## [X.Y.Z]` heading) is tagged `X.Y.Z` on the first commit of <ref>'s first-parent history that adds the heading:
# on main, the release pull request's merge commit. Its notes are its section of CHANGELOG.md at that commit, so a
# later edit to an old section changes no published notes. An existing tag, lightweight or annotated, must point at
# that commit: a tag that points elsewhere is refused, and so is a version no commit adds. release.yml checks the
# install of an untagged version before it tags it; a tagged one only gets its Release ("Latest" only for the newest).
#
# Usage: tools/release-plan.sh [--dry-run] [--ref <rev>] [--notes-dir <dir>] [--expect <version> | --expect-new] [<version>...]
#   <version>...       the versions to plan; default: every version heading of CHANGELOG.md at <ref>
#   --ref <rev>        the history to read; default: HEAD (release.yml: the commit of main CI passed on)
#   --notes-dir <dir>  write each version's notes to <dir>/<version>.md
#   --dry-run          print, for each version, the tag, the commit, the tag's state, the decision and the notes
#   --expect <version> the release pull request's check of its merge commit (release-checks.yml, release/X.Y.Z): the
#                      first version planned must be <version>, untagged, its heading added by <ref> itself, with notes
#   --expect-new       the release pull request's check of its merge commit (release-checks.yml, dev -> main): the
#                      first version planned must be untagged, its heading added by <ref> itself, with notes
# Prints one line per version, `<version> <commit> untagged|tagged|refused` (unless --dry-run), and exits 1 when a
# version is refused or an --expect check fails, after reporting every version. It never creates, moves or pushes a tag.
# Test: tools/tests/release-plan.sh

set -euo pipefail

dry_run=false ref=HEAD notes_dir='' expect='' expect_new=false
versions=()
while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) dry_run=true ;;
        --ref) ref="$2"; shift ;;
        --notes-dir) notes_dir="$2"; shift ;;
        --expect) expect="$2"; shift ;;
        --expect-new) expect_new=true ;;
        -*)
            echo "usage: $0 [--dry-run] [--ref <rev>] [--notes-dir <dir>] [--expect <version> | --expect-new] [<version>...]" >&2
            exit 2
            ;;
        *) versions+=("$1") ;;
    esac
    shift
done

error() {
    if [ "${GITHUB_ACTIONS:-}" = true ]; then echo "::error::$1" >&2; else echo "error: $1" >&2; fi
}

ref=$(git rev-parse --verify -q "$ref^{commit}") || { error "no commit $ref"; exit 2; }
if [ -n "$expect" ] && $expect_new; then
    error "--expect and --expect-new cannot be combined"
    exit 2
fi
if [ -n "$expect" ] && ! [[ $expect =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    error "--expect $expect: a version is X.Y.Z"
    exit 2
fi
# without the file, the plan would be empty and pass: a release pull request must plan its version
if { [ -n "$expect" ] || $expect_new; } && ! git cat-file -e "$ref:CHANGELOG.md" 2> /dev/null; then
    error "${expect:-new release}: there is no CHANGELOG.md at $ref, so no version can be planned"
    exit 1
fi
if [ ${#versions[@]} -eq 0 ]; then
    mapfile -t versions < <(git show "$ref:CHANGELOG.md" | sed -nE 's/^## \[([0-9]+\.[0-9]+\.[0-9]+)\].*/\1/p')
fi
[ -z "$notes_dir" ] || mkdir -p "$notes_dir"

# the version's section of CHANGELOG.md at a commit, without its heading, up to the next heading or the links
notes() {
    # awk reads to the end instead of exiting where the section ends, so git show never writes to a closed pipe
    git show "$2:CHANGELOG.md" \
        | awk -v h="## [$1]" 'done { next } index($0, h) == 1 { on = 1; next }
            on && (/^## \[/ || /^\[[^]]+\]: /) { done = 1; next } on'
}

refused=0
first='' first_commit='' first_state=''
for version in "${versions[@]}"; do
    # sed, not head: the whole list is read, so git log never writes to a closed pipe
    commit=$(git log "$ref" --first-parent --diff-merges=first-parent --no-patch --reverse --format=%H \
        -S"## [$version]" -- CHANGELOG.md | sed -n 1p)

    tag_state='no' tagged=
    if git rev-parse -q --verify "refs/tags/$version" > /dev/null; then
        kind=$(git cat-file -t "refs/tags/$version")
        if [ "$kind" = tag ]; then kind=annotated; else kind=lightweight; fi
        tagged=$(git rev-parse -q --verify "refs/tags/$version^{commit}" || echo 'no commit')
        tag_state="yes, $kind, at $tagged"
    fi

    if [ -z "$commit" ]; then
        state=refused
        decision="refused: no commit of $ref's first-parent history adds the heading of $version"
    elif [ -z "$tagged" ]; then
        state=untagged
        decision="check the install of $commit, tag it $version, publish the release"
    elif [ "$tagged" = "$commit" ]; then
        state=tagged
        decision="the tag is right: publish the release (no install check: only an untagged version gets one)"
    else
        state=refused
        decision="refused: tag $version points at $tagged, not at $commit, the commit that adds its heading"
    fi
    if [ "$state" = refused ]; then
        error "$version: ${decision#refused: }"
        refused=1
    fi
    if [ -z "$first" ]; then
        first=$version first_commit=$commit first_state=$state
    fi

    if $dry_run; then
        echo "tag:            $version"
        if [ -n "$commit" ]; then
            echo "commit:         $commit $(git log -1 --format=%s "$commit")"
        else
            echo "commit:         none"
        fi
        echo "tag exists:     $tag_state"
        echo "decision:       $decision"
        if [ -n "$commit" ]; then
            echo "notes (CHANGELOG.md at ${commit:0:12}):"
            notes "$version" "$commit" | sed 's/^/    /'
        fi
        echo
    else
        echo "$version ${commit:-none} $state"
    fi
    if [ -n "$notes_dir" ] && [ -n "$commit" ]; then
        notes "$version" "$commit" > "$notes_dir/$version.md"
    fi
done

# --expect / --expect-new: the release pull request's merge commit releases its version, first, untagged and with notes
if [ -n "$expect" ] || $expect_new; then
    if [ -n "$expect" ] && [ "$first" != "$expect" ]; then
        error "expected $expect, but the first version CHANGELOG.md at ${ref:0:12} plans is ${first:-none}"
        refused=1
    elif $expect_new && [ -z "$first" ]; then
        error "expected a new release heading, but CHANGELOG.md at ${ref:0:12} plans none (add ## [X.Y.Z] when ready to cut the release)"
        refused=1
    elif [ "$first_state" = tagged ]; then
        if $expect_new; then
            error "expected a new untagged release heading, but $first is already tagged (add ## [X.Y.Z] when ready to cut the release)"
        else
            error "$expect is already tagged: a release pull request plans a version not yet released"
        fi
        refused=1
    elif [ "$first_state" != untagged ]; then
        error "${expect:-$first} is refused (see above): a release pull request plans an untagged version"
        refused=1
    elif [ "$first_commit" != "$ref" ]; then
        error "${expect:-$first}'s heading is added by ${first_commit:0:12}, not by the --ref commit ${ref:0:12}"
        refused=1
    else
        # read into a variable, not tested by a pipe that could stop early
        section=$(notes "$first" "$first_commit")
        if ! [[ $section =~ [^[:space:]] ]]; then
            error "$first has no notes: its section of CHANGELOG.md at ${first_commit:0:12} is empty"
            refused=1
        fi
    fi
fi
exit "$refused"
