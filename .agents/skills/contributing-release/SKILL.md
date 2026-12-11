---
name: contributing-release
description: Use when preparing, drafting, updating, or finalizing a UXor release or an urgent fix release, or when asked what merging a release into main starts.
---

# Prepare and draft a release

Follow [AGENTS.md](../../../AGENTS.md), [CONTRIBUTING.md, *Releases*](../../../CONTRIBUTING.md#releases), and the
authorized task. This skill gives the order; each step's facts are in the sections it links.

## Procedure

1. **Confirm the version (`X.Y.Z`) and timing with the maintainer.** Take both from them and never infer a number from
   the changelog or use a `v` prefix: [CONTRIBUTING.md, *Releases*](../../../CONTRIBUTING.md#releases).
2. **Review what merging into `main` starts and cannot undo:** read the paragraphs on the release and website workflows
   in [*Releases*](../../../CONTRIBUTING.md#releases).
3. **Stage the release pull request as a Draft:**
   - For an ordinary release, open a **Draft** pull request titled `Release X.Y.Z` directly from **`dev` → `main`**
     (no separate `release/X.Y.Z` branch needed). Land release changes, review fixes, cross-browser fixes, and
     security-audit fixes as ordinary pull requests targeting `dev` (`contributing-commit`) **before** cutting the
     release commit.
   - For an urgent hotfix release (when `dev` already carries unrelated later work) or an explicit release freeze,
     create a short-lived `release/X.Y.Z` branch from `origin/main` (or `origin/dev` for a freeze) and open a **Draft**
     pull request titled `Release X.Y.Z` targeting `main`.
4. **Cut the release commit last (`chore(release): X.Y.Z`):**
   - For an ordinary `dev` → `main` release, open a small release-cut pull request into `dev` and wait for a maintainer
     to merge it (for a hotfix `release/X.Y.Z` branch, open the release-cut pull request into `release/X.Y.Z` for a
     maintainer to merge).
   - Review merged work since the previous tag (`git log --first-parent --oneline <prev>..HEAD`) and move entries under
     `## [Unreleased]` to `## [X.Y.Z]` (no date on the heading) in `CHANGELOG.md`, leaving an empty `## [Unreleased]`
     section and updating the compare links at the bottom.
   - Regenerate derived indexes (`python3 -I -B tools/llms_txt.py`) and include their updated outputs in the same commit.
   - If a late user-visible fix PR must land after `chore(release): X.Y.Z`, update `## [X.Y.Z]` in `CHANGELOG.md` (and
     re-check `python3 -I -B tools/llms_txt.py --check`) in that PR so the release notes stay complete.
   - Use the authorized human Git identity; include zero AI/model/provider/harness attribution and zero unallowlisted
     `@` mentions.
5. **Run local pre-flight checks before pushing:**
   - `python3 -I -B tools/ontology.py --check`
   - `python3 -I -B tools/llms_txt.py --check`
   - `python3 -I -B tools/security_policy.py`
   - `python3 -I -B tools/test_inventory.py`
   - `python3 -I -B tools/name_check.py`
   - `node tools/recipe-contracts.mjs`
   - `python3 -I -B tools/check_kit_archive.py`
   - `node --test 'tools/tests/*.test.mjs' 'tests/e2e/*.test.mjs'`
   - `tools/check` (runs the fast static checks, `node --test`, and isolated `python3 -I -B` tool tests)
   - `python3 -I -B tools/check_companions.py --live`
   - `python3 tools/check_github_mentions.py --redact --allow-file .github/mention-allowlist --ai-credits-file .github/ai-credits --commit HEAD`
   - `tools/release-plan.sh --dry-run --expect X.Y.Z` (or `--expect-new` for `dev` → `main`)
6. **Update the Draft pull request description** with:
   - Summary of changes included in `X.Y.Z`,
   - Exact output of `tools/release-plan.sh --dry-run --expect X.Y.Z`,
   - Local verification summary and checks delegated to CI (`CI`, `Release checks` including Chromium/Firefox/WebKit and
     the parallel `Release plan and companions` job on every push/sync to the PR targeting `main`, and `Monthly`
     report-only coverage/screenshots triggered when marked ready for review;
     [docs/TESTING.md, *Release checks*](../../../docs/TESTING.md#release-checks) and
     [*Browsers*](../../../docs/TESTING.md#browsers)).
7. **Keep the PR in Draft** until the maintainer asks to mark it ready for review (which triggers `Monthly`). On
   GitHub, never approve or merge your own change
   ([AGENTS.md, *Verification and safety*](../../../AGENTS.md#verification-and-safety)).
8. **After the maintainer merges**, monitor `Release` (including `sync-dev` fast-forwarding `dev` to `main`, or opening
   a fallback `sync/X.Y.Z` pull request for a maintainer to merge if `dev` diverged) and `Pages`, and verify the
   publication as *Releases* describes.
