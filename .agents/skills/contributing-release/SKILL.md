---
name: contributing-release
description: Use when preparing, drafting, updating, or finalizing a UXor release or an urgent fix release, or when asked what merging a release into main starts.
---

# Prepare and draft a release

Follow [AGENTS.md](../../../AGENTS.md), [CONTRIBUTING.md, *Releases*](../../../CONTRIBUTING.md#releases), and the
authorized task. This skill gives the order; each step's facts are in the sections it links.

## Procedure

1. **Confirm the version (`X.Y.Z`) and timing with the maintainer.** Take both from them and never infer a number from
   the changelog or use a `v` prefix ([CONTRIBUTING.md, *Releases*](../../../CONTRIBUTING.md#releases)).
2. **Review what merging into `main` starts and cannot undo:** read the release and website workflow paragraphs in
   [*Releases*](../../../CONTRIBUTING.md#releases).
3. **Stage the release pull request as a Draft:**
   - Ordinary release: open a **Draft** pull request titled `Release X.Y.Z` from **`dev` → `main`**. Land all release
     fixes as ordinary pull requests targeting `dev` (`contributing-commit`) before cutting the release commit.
   - Urgent hotfix (or explicit freeze): branch `release/X.Y.Z` from `origin/main` (or `origin/dev` for a freeze) and
     open a **Draft** pull request titled `Release X.Y.Z` targeting `main`.
4. **Cut the release commit last (`chore(release): X.Y.Z`):**
   - Open a small release-cut pull request into `dev` (or into `release/X.Y.Z` for a hotfix) and wait for a maintainer
     to merge it.
   - Review merged work since the previous tag (`git log --first-parent --oneline <prev>..HEAD`), move entries under
     `## [Unreleased]` to `## [X.Y.Z]` (no date) in `CHANGELOG.md`, keep an empty `## [Unreleased]`, and update the
     bottom compare links.
   - Regenerate derived indexes (`python3 -I -S -B tools/llms_txt.py`) in the same commit. If a late user-visible fix
     lands after `chore(release): X.Y.Z`, update `## [X.Y.Z]` and re-check `python3 -I -S -B tools/llms_txt.py --check`.
   - Use the authorized human Git identity; include zero AI/model/provider/harness attribution and zero unallowlisted
     mentions.
5. **Run local pre-flight checks before pushing:**
   ```bash
   ./tools/check                                                # all 18 fast static checks + isolated Python tool tests
   node --test 'tests/e2e/*.test.mjs'                           # Playwright helper unit tests
   python3 -I -S -B tools/check_companions.py --live            # Packagist + private vulnerability reporting readiness
   python3 -I -S -B tools/check_github_mentions.py --redact --allow-file .github/mention-allowlist --ai-credits-file .github/ai-credits --commit HEAD
   tools/release-plan.sh --dry-run --expect X.Y.Z               # or --expect-new for dev -> main
   ```
6. **Update the Draft pull request description** with:
   - Summary of changes included in `X.Y.Z`,
   - Exact output of `tools/release-plan.sh --dry-run --expect X.Y.Z`,
   - Local verification summary and checks delegated to CI (`CI`, `Release checks` including Chromium/Firefox/WebKit and
     `Release plan and companions` on every push/sync to the PR targeting `main`, plus report-only `Monthly` when marked
     ready for review; [docs/TESTING.md, *Release checks*](../../../docs/TESTING.md#release-checks) and
     [*Browsers*](../../../docs/TESTING.md#browsers)).
7. **Keep the PR in Draft** until the maintainer asks to mark it ready for review (which triggers `Monthly`). On
   GitHub, never approve or merge your own change
   ([AGENTS.md, *Verification and safety*](../../../AGENTS.md#verification-and-safety)).
8. **After the maintainer merges**, monitor `Release` (including `sync-dev` fast-forwarding `dev` to `main`, or opening
   a fallback `sync/X.Y.Z` pull request for a maintainer to merge if `dev` diverged) and `Pages`, and verify publication
   as *Releases* describes.
