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
3. **Create the release branch and Draft pull request:**
   - Branch `release/X.Y.Z` from `origin/dev` (or from `origin/main` for an urgent fix release per
     [*Releases*](../../../CONTRIBUTING.md#releases)).
   - Open a **Draft** pull request titled `Release X.Y.Z` targeting `main`.
   - Land remaining release changes, review fixes, cross-browser fixes, and security-audit fixes as ordinary pull
     requests targeting `release/X.Y.Z` (`contributing-commit`) **before** cutting the release commit.
4. **Make the single release commit last (`chore(release): X.Y.Z`):**
   - Review merged work since the previous tag (`git log --first-parent --oneline <prev>..HEAD`) and move entries under
     `## [Unreleased]` to `## [X.Y.Z]` (no date on the heading) in `CHANGELOG.md`, leaving an empty `## [Unreleased]`
     section and updating the compare links at the bottom.
   - Regenerate derived indexes (`node tools/llms-txt.mjs`) and include their updated outputs in the same commit.
   - If a late user-visible fix PR must land on `release/X.Y.Z` after `chore(release): X.Y.Z`, update `## [X.Y.Z]` in
     `CHANGELOG.md` (and re-check `node tools/llms-txt.mjs --check`) in that PR so the release notes stay complete.
   - Use the authorized human Git identity; include zero AI/model/provider/harness attribution and zero unallowlisted
     `@` mentions.
5. **Run local pre-flight checks before pushing:**
   - `node tools/ontology.mjs --check`
   - `node tools/llms-txt.mjs --check`
   - `node tools/security-policy.mjs`
   - `node tools/test-inventory.mjs`
   - `node tools/name-check.mjs`
   - `node tools/recipe-contracts.mjs`
   - `node tools/check-kit-archive.mjs`
   - `node --test 'tools/tests/*.test.mjs' 'tools/monthly/*.test.mjs'`
   - `node tools/check-companions.mjs --live`
   - `node tools/check-github-mentions.mjs --redact --allow-file .github/mention-allowlist --ai-credits-file .github/ai-credits --commit HEAD`
   - `tools/release-plan.sh --dry-run --expect X.Y.Z`
6. **Update the Draft pull request description** with:
   - Summary of changes included in `X.Y.Z`,
   - Exact output of `tools/release-plan.sh --dry-run --expect X.Y.Z`,
   - Local verification summary and checks delegated to CI (`CI`, `Release checks` including Chromium/Firefox/WebKit on
     every push/sync to the PR targeting `main`, and `Monthly` report-only coverage/screenshots triggered when marked
     ready for review; [docs/TESTING.md, *Release checks*](../../../docs/TESTING.md#release-checks) and
     [*Browsers*](../../../docs/TESTING.md#browsers)),
   - Post-merge reminder: after the maintainer merges to `main` and `Release` + `Pages` finish, open `sync/X.Y.Z`
     (`main` → `dev`).
7. **Keep the PR in Draft** until the maintainer asks to mark it ready for review (which triggers `Monthly`). On
   GitHub, never approve or merge your own change
   ([AGENTS.md, *Verification and safety*](../../../AGENTS.md#verification-and-safety)).
8. **After the maintainer merges**, follow `Release` and `Pages` and verify the publication as *Releases* describes,
   then open the `main` → `dev` sync pull request.
