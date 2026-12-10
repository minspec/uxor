#!/usr/bin/env bash
#
# tools/release-plan.sh: each case builds a scratch repository whose main merges release pull requests from dev (a
# release commit adds the `## [X.Y.Z]` heading, main's merge commit brings it), tags it as the case says, and checks
# what release.yml would do: the commit of each version, the state of its tag, the notes, and the refusals.

set -euo pipefail
cd "$(dirname "$0")/../.."
plan="$PWD/tools/release-plan.sh"

failures=0
case=
fail() {
    echo "FAIL: $case: $*"
    failures=$((failures + 1))
}
g() { git -c user.name=t -c user.email=t@t -c tag.gpgSign=false -c commit.gpgSign=false "$@"; }

# CHANGELOG.md edits, as a release pull request makes them
entry() { # an entry under Unreleased
    awk -v e="$1" '{ print } /^## \[Unreleased\]/ { print ""; print "### Added"; print ""; print "- " e }' CHANGELOG.md > c.tmp
    mv c.tmp CHANGELOG.md
}
heading() { # the Unreleased entries become the version's
    awk -v v="$1" '{ print } /^## \[Unreleased\]/ { print ""; print "## [" v "] - 2026-10-06" }' CHANGELOG.md > c.tmp
    mv c.tmp CHANGELOG.md
}

# A fresh scratch repository on main with 0.1.0 and 0.2.0 released (newest first in CHANGELOG.md), no tag. Sets
# $repo, $start (main's first commit), $rel1_dev and $rel2_dev (the release commits on dev) and $rel1 and $rel2
# (main's merge commits: the expected ones).
setup() {
    case="$1"
    repo=$(mktemp -d)
    cd "$repo"
    g init -q -b main
    printf '# Changelog\n\n## [Unreleased]\n' > CHANGELOG.md
    entry first
    g add -A && g commit -qm start
    start=$(git rev-parse HEAD)
    g checkout -qb dev
    heading 0.1.0 && g commit -qam 'chore: release 0.1.0'
    rel1_dev=$(git rev-parse HEAD)
    g checkout -q main && g merge -q --no-ff dev -m 'Merge pull request #1: release 0.1.0'
    rel1=$(git rev-parse HEAD)
    g checkout -q dev && g merge -q main
    entry second && g commit -qam 'feat: second'
    heading 0.2.0 && g commit -qam 'chore: release 0.2.0'
    rel2_dev=$(git rev-parse HEAD)
    g checkout -q main && g merge -q --no-ff dev -m 'Merge pull request #2: release 0.2.0'
    rel2=$(git rev-parse HEAD)
}
teardown() {
    cd "$OLDPWD"
    rm -rf "$repo"
}

# run <expected status> <args...>: the plan's stdout in $out, its stderr in $err
run() {
    local expected="$1" status=0
    shift
    out=$("$plan" "$@" 2> "$repo.err") || status=$?
    err=$(cat "$repo.err") && rm -f "$repo.err"
    [ "$status" = "$expected" ] || fail "exit $status, expected $expected (stdout: $out; stderr: $err)"
}
expect_out() { [ "$out" = "$1" ] || fail "printed '$out', expected '$1'"; }

setup 'no tag yet: each version on the merge commit that adds its heading, not the release commit on dev'
run 0
expect_out "0.2.0 $rel2 untagged
0.1.0 $rel1 untagged"
teardown

setup 'a lightweight tag on the expected commit'
g tag 0.1.0 "$rel1"
run 0
expect_out "0.2.0 $rel2 untagged
0.1.0 $rel1 tagged"
teardown

setup 'the dry run after 0.2.0 merged, 0.1.0 tagged by hand: only the untagged version gets an install check'
g tag -a 0.1.0 "$rel1" -m 'UXor 0.1.0'
run 0 --dry-run
case "$out" in *"decision:       check the install of $rel2, tag it 0.2.0, publish the release"*) ;;
    *) fail "the dry run does not plan 0.2.0's install check: $out" ;; esac
decision=$(printf '%s\n' "$out" | sed -n '/^tag: *0\.1\.0$/,/^decision:/p' | sed -n 's/^decision: *//p')
case "$decision" in
    *'check its install'*|*'check the install'*) fail "0.1.0 is tagged, so it gets no install check: $decision" ;;
    'the tag is right: publish the release'*) ;;
    *) fail "0.1.0's decision: $decision" ;;
esac
teardown

setup 'an annotated tag on the expected commit (peeled)'
g tag -a 0.1.0 "$rel1" -m 'UXor 0.1.0'
run 0 0.1.0
expect_out "0.1.0 $rel1 tagged"
teardown

setup 'an annotated tag on the release commit on dev: refused'
g tag -a 0.1.0 "$rel1_dev" -m 'UXor 0.1.0'
run 1 0.1.0
expect_out "0.1.0 $rel1 refused"
case "$err" in *"0.1.0"*"$rel1_dev"*) ;; *) fail "the refusal does not name the tag's commit: $err" ;; esac
teardown

setup 'a lightweight tag on another commit: refused, and every version is still reported'
g tag 0.1.0 "$start"
g tag 0.2.0 "$rel2"
run 1
expect_out "0.2.0 $rel2 tagged
0.1.0 $rel1 refused"
teardown

setup 'a partial re-run: 0.1.0 released, 0.2.0 tagged by the run that failed before publishing'
g tag -a 0.1.0 "$rel1" -m 'UXor 0.1.0'
g tag -a 0.2.0 "$rel2" -m 'UXor 0.2.0'
run 0 0.2.0
expect_out "0.2.0 $rel2 tagged"
teardown

setup 'a later edit to an old section: the notes are the section at the expected commit'
sed 's/^- first$/- first, edited later/' CHANGELOG.md > c.tmp && mv c.tmp CHANGELOG.md
g commit -qam 'docs: edit the 0.1.0 notes'
run 0 --notes-dir "$repo/notes"
expect_out "0.2.0 $rel2 untagged
0.1.0 $rel1 untagged"
grep -qx -- '- first' "$repo/notes/0.1.0.md" || fail "0.1.0's notes miss '- first': $(cat "$repo/notes/0.1.0.md")"
if grep -q 'edited later\|second\|## \[' "$repo/notes/0.1.0.md"; then fail "0.1.0's notes: $(cat "$repo/notes/0.1.0.md")"; fi
grep -qx -- '- second' "$repo/notes/0.2.0.md" || fail "0.2.0's notes miss '- second': $(cat "$repo/notes/0.2.0.md")"
if grep -q 'first' "$repo/notes/0.2.0.md"; then fail "0.2.0's notes hold 0.1.0's: $(cat "$repo/notes/0.2.0.md")"; fi
teardown

setup 'the dry run: every field, the notes at the expected commit, the refusal, and no tag made'
g tag 0.1.0 "$rel1_dev"
sed 's/^- first$/- first, edited later/' CHANGELOG.md > c.tmp && mv c.tmp CHANGELOG.md
g commit -qam 'docs: edit the 0.1.0 notes'
run 1 --dry-run
for want in "tag:            0.1.0" "commit:         $rel1" "tag exists:     yes, lightweight, at $rel1_dev" \
    "decision:       refused" "tag:            0.2.0" "commit:         $rel2" "tag exists:     no" "- first" "- second"; do
    case "$out" in *"$want"*) ;; *) fail "the dry run does not print '$want': $out" ;; esac
done
case "$out" in *'edited later'*) fail "the dry run prints the notes of the checked-out CHANGELOG.md" ;; esac
[ "$(git tag)" = 0.1.0 ] || fail "the dry run changed the tags: $(git tag | paste -sd ' ' -)"
teardown

setup 'another history (--ref): the version is planned on that history'
g checkout -q dev
run 0 --ref main 0.2.0
expect_out "0.2.0 $rel2 untagged"
run 0 0.2.0
expect_out "0.2.0 $rel2_dev untagged"
teardown

# A version's notes end at the next heading. When its section is short and the changelog long, the notes are read
# while git show is still writing the rest of the changelog into the pipe: a reader that stops there leaves git to die
# of a broken pipe (SIGPIPE), and the plan with it (exit 141, under pipefail). The old sections here, about 590 kB, are
# nine times what a pipe holds, so git is always still writing when the section ends.
setup 'a short newest section above long old ones: the plan reads the notes without a broken pipe'
g checkout -q dev && g merge -q main
old='- an old entry, line %d, long enough that the changelog outgrows a pipe\n'
awk -v old="$old" '{ print } /^## \[0\.1\.0\]/ { for (i = 1; i <= 8000; i++) printf old, i }' CHANGELOG.md > c.tmp
mv c.tmp CHANGELOG.md
g commit -qam 'docs: a long history'
entry third && g commit -qam 'feat: third'
heading 0.3.0 && g commit -qam 'chore: release 0.3.0'
g checkout -q main && g merge -q --no-ff dev -m 'Merge pull request #3: release 0.3.0'
rel3=$(git rev-parse HEAD)
size=$(wc -c < CHANGELOG.md)
[ "$size" -gt 500000 ] || fail "the changelog is $size bytes: too short to fill a pipe"
# whole <args...>: like `run 0`, naming a broken pipe for what it is; succeeds only when the plan exits 0, so the
# output is checked only when the plan ran to its end
whole() {
    local status=0
    out=$("$plan" "$@" 2> "$repo.err") || status=$?
    err=$(cat "$repo.err") && rm -f "$repo.err"
    case "$status" in
        0) return 0 ;;
        141) fail "the plan dies of a broken pipe (exit 141) when the version's section ends early ($*)" ;;
        *) fail "exit $status, expected 0 (stdout: $out; stderr: $err)" ;;
    esac
    return 1
}
if whole --dry-run 0.3.0; then
    case "$out" in *"- third"*) ;; *) fail "the dry run does not print 0.3.0's notes: $out" ;; esac
    case "$out" in *'an old entry'*) fail "the dry run prints older sections as 0.3.0's notes" ;; esac
fi
if whole --notes-dir "$repo/notes" 0.3.0; then
    expect_out "0.3.0 $rel3 untagged"
    grep -qx -- '- third' "$repo/notes/0.3.0.md" || fail "0.3.0's notes miss '- third'"
    if grep -q 'an old entry\|## \[' "$repo/notes/0.3.0.md"; then fail "0.3.0's notes hold older sections"; fi
fi
if whole --dry-run; then
    case "$out" in *"tag:            0.1.0"*) ;; *) fail "the dry run of every version stops before 0.1.0" ;; esac
fi
teardown

# --expect X.Y.Z, as the release pull request runs the plan on its own merge commit: the release is its number, and the
# plan must name it first, untagged, at the --ref commit, with notes. Anything else is refused (exit 1, not usage's 2),
# with a message that names what the plan found.
# names <what> <text…>: the refusal's message holds each text
names() {
    local what="$1" text
    shift
    for text in "$@"; do
        case "$err" in *"$text"*) ;; *) fail "the refusal does not name $what ('$text'): $err" ;; esac
    done
}

setup 'expect: the version is planned first, untagged, at the --ref commit, with notes'
run 0 --ref "$rel2" --expect 0.2.0
expect_out "0.2.0 $rel2 untagged
0.1.0 $rel1 untagged"
teardown

setup 'expect: another number than the plan names first is refused'
run 1 --ref "$rel2" --expect 0.3.0
names 'the expected and the planned version' 0.3.0 0.2.0
teardown

setup 'expect: a version whose notes are empty is refused'
g checkout -q dev && g merge -q main
heading 0.3.0 && g commit -qam 'chore: release 0.3.0 with no entries'
g checkout -q main && g merge -q --no-ff dev -m 'Merge pull request #3: release 0.3.0'
run 1 --ref "$(git rev-parse HEAD)" --expect 0.3.0
names 'the version and its empty notes' 0.3.0 notes
teardown

setup 'expect: a version already tagged is refused'
g tag -a 0.2.0 "$rel2" -m 'UXor 0.2.0'
run 1 --ref "$rel2" --expect 0.2.0
names 'the version and its tag' 0.2.0 tagged
teardown

setup 'expect: a --ref later than the commit that adds the heading is refused'
g commit -q --allow-empty -m 'chore: a commit after the release'
run 1 --ref "$(git rev-parse HEAD)" --expect 0.2.0
names 'the version and the commit that adds its heading' 0.2.0 "${rel2:0:7}"
teardown

setup 'expect: no CHANGELOG.md at the --ref is refused, not planned as nothing'
g rm -q CHANGELOG.md && g commit -qm 'chore: no changelog'
run 1 --ref "$(git rev-parse HEAD)" --expect 0.2.0
names 'the missing file' CHANGELOG.md
teardown

setup 'expect-new: accepts a new untagged release heading added by --ref with notes'
run 0 --ref "$rel2" --expect-new
expect_out "0.2.0 $rel2 untagged
0.1.0 $rel1 untagged"
teardown

setup 'expect-new: refuses a --ref whose newest heading is already tagged'
g tag -a 0.2.0 "$rel2" -m 'UXor 0.2.0'
run 1 --ref "$rel2" --expect-new
names 'the tagged version and release cut hint' 0.2.0 tagged '## [X.Y.Z]'
teardown

setup 'expect-new: refuses a --ref later than the commit that added the newest heading'
g commit -q --allow-empty -m 'feat: unreleased dev change'
run 1 --ref "$(git rev-parse HEAD)" --expect-new
names 'the version and commit that added its heading' 0.2.0 "${rel2:0:7}"
teardown

setup 'expect-new: refuses a new heading whose notes are empty'
g checkout -q dev && g merge -q main
heading 0.3.0 && g commit -qam 'chore: release 0.3.0 with no entries'
g checkout -q main && g merge -q --no-ff dev -m 'Merge pull request #3: release 0.3.0'
run 1 --ref "$(git rev-parse HEAD)" --expect-new
names 'the version and its empty notes' 0.3.0 notes
teardown

setup 'expect-new: refuses missing CHANGELOG.md'
g rm -q CHANGELOG.md && g commit -qm 'chore: no changelog'
run 1 --ref "$(git rev-parse HEAD)" --expect-new
names 'the missing file' CHANGELOG.md
teardown

setup 'expect-new: cannot be combined with --expect'
run 2 --ref "$rel2" --expect 0.2.0 --expect-new
names 'the conflicting options' '--expect' '--expect-new'
teardown

if [ "$failures" -gt 0 ]; then
    exit 1
fi
echo 'release-plan: every case plans the expected tags, commits and notes'
