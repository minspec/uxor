---
name: contributing-release
description: Use when preparing a UXor release or an urgent fix release, or when asked what merging a release into main starts.
---

# Prepare a release

Follow `AGENTS.md` and the authorized task. This skill gives the order; each step's facts are in the section it links.

## Procedure

1. The maintainer chooses the version and the moment. Take both from them and never infer a number from the
   changelog: [CONTRIBUTING.md, *Releases*](../../../CONTRIBUTING.md#releases).
2. Before any step, read what merging the release pull request starts and what cannot be undone afterwards: the
   paragraphs on the release and gallery workflows in [*Releases*](../../../CONTRIBUTING.md#releases).
3. Create the release branch and its draft pull request as *Releases* describes. For an urgent fix, use the path
   *Releases* gives for that.
4. Bring in what the release needs, each part as an ordinary change (`contributing-commit`).
5. Make the release commit last, at the point *Releases* gives for it: the changelog section, the compare links and
   the generator that *Releases* names (`node tools/llms-txt.mjs`), in one commit.
6. Wait for the checks the release pull request must pass, the release checks and the other engines among them:
   *Releases*; [docs/TESTING.md, *Release checks*](../../../docs/TESTING.md#release-checks), and
   [*Browsers*](../../../docs/TESTING.md#browsers).
7. Show the maintainer the tag plan dry run that *Releases* describes before they merge.
8. On GitHub, never approve or merge your own change
   ([AGENTS.md, *Verification and safety*](../../../AGENTS.md#verification-and-safety)). After the maintainer merges,
   follow the workflows and check the publication as *Releases* describes. If a step fails, use the re-run and
   recovery paths described there.
9. Merge `main` back into `dev` in a pull request of its own, as *Releases* describes.
