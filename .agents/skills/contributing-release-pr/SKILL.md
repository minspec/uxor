---
name: contributing-release-pr
description: Use when drafting, updating, or finalizing a release/X.Y.Z pull request into main for UXor.
---

# Draft a release pull request

Follow [AGENTS.md](../../../AGENTS.md), [CONTRIBUTING.md, *Releases*](../../../CONTRIBUTING.md#releases), and
[`contributing-release`](../contributing-release/SKILL.md).

## Procedure

1. **Confirm the target version (`X.Y.Z`) and timing with the maintainer.** Never invent a version number or tag
   format (bare `X.Y.Z`, no `v` prefix).
2. **Create or update the release branch and Draft PR:**
   - Branch `release/X.Y.Z` from `origin/dev` (or from `origin/main` for an urgent fix release per
     [*Releases*](../../../CONTRIBUTING.md#releases)).
   - Open a **Draft** pull request titled `Release X.Y.Z` targeting `main`.
   - Land any remaining release work as ordinary pull requests targeting `release/X.Y.Z` (`contributing-commit`).
3. **Make the single release commit last (`chore(release): X.Y.Z`):**
   - Review merged work since the previous tag (`git log --first-parent --oneline <prev>..HEAD` and merged PRs) and
     move the entries under `## [Unreleased]` to `## [X.Y.Z]` (no date on the heading) in `CHANGELOG.md`, leaving an
     empty `## [Unreleased]` section and updating the compare links at the bottom.
   - Regenerate derived documentation in the same commit: run `node tools/llms-txt.mjs` and, when present on the
     branch, `php packages/uxor/tools/generate-reference.php`, committing all updated outputs together.
   - Use the authorized human Git identity; include zero AI/model/provider/harness attribution and zero unallowlisted
     `@` mentions.
4. **Run local pre-flight checks before pushing:**
   - `node tools/llms-txt.mjs --check`
   - `php packages/uxor/tools/generate-reference.php --check` (when present)
   - `node tools/security-policy.mjs`
   - `node tools/name-check.mjs`
   - `node tools/check-github-mentions.mjs --allow-file .github/mention-allowlist --ai-credits-file .github/ai-credits --commit HEAD`
   - `tools/release-plan.sh --dry-run --expect X.Y.Z`
   - `node tools/check-kit-archive.mjs` and `node tools/check-companions.mjs --live` (when present)
5. **Update the Draft PR description** with:
   - Summary of changes included in `X.Y.Z`,
   - Exact output of `tools/release-plan.sh --dry-run --expect X.Y.Z`,
   - Local verification summary and checks delegated to CI (`CI`, `Release checks`, `Monthly` cross-browser engines),
   - Post-merge reminder: after the maintainer merges to `main` and `Release` + `Pages` finish, open `sync/X.Y.Z`
     (`main` -> `dev`).
6. **Keep the PR in Draft** until the maintainer asks to mark it ready for review (which triggers cross-browser
   engine verification in `Release checks` / `Monthly`). Never approve or merge your own PR.
