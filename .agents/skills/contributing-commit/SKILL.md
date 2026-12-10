---
name: contributing-commit
description: Use before the first commit of a UXor change, and before opening, stacking or updating a pull request.
---

# Commit and open a pull request

Follow `AGENTS.md` and the authorized task. This skill gives the order; each step's facts are in the section it links.

## Procedure

1. Check the identity your commits will carry. Use only the one the contributor authorized for this checkout
   ([AGENTS.md, *UXor publication*](../../../AGENTS.md#uxor-publication); "Authorship, attribution, and mentions" in
   [CONTRIBUTING.md, *Commits and pull requests*](../../../CONTRIBUTING.md#commits-and-pull-requests)).
2. Name the branch and choose its base per "Branches" in
   [*Commits and pull requests*](../../../CONTRIBUTING.md#commits-and-pull-requests): branch `type/short-topic` from
   `dev` and target `dev` for ordinary contributions (or target `work/<initiative>` for slices of a long-running
   initiative); never target `main` for ordinary pull requests.
3. Write each commit title and body as "Commit titles" in the same section describes.
4. Before each commit, remove any credit line your client adds by default and check every message and every other
   text bound for GitHub as "Authorship, attribution, and mentions" in
   [CONTRIBUTING.md, *Commits and pull requests*](../../../CONTRIBUTING.md#commits-and-pull-requests) describes.
5. Keep one topic per pull request, and split it into commits: the test before the code when you write it first
   (recommended: [*Test first*](../../../CONTRIBUTING.md#test-first)), generated files with their source
   ([*Repository layout*](../../../CONTRIBUTING.md#repository-layout)), baselines alone
   ([*Screenshots*](../../../CONTRIBUTING.md#screenshots)), and a recipe's README with its code
   ([*Docs*](../../../CONTRIBUTING.md#docs)).
6. Run the checks the change selects (`contributing-run-tests`), including those that read committed files only.
7. Add the changelog entry the change needs: "Changelog" in
   [*Commits and pull requests*](../../../CONTRIBUTING.md#commits-and-pull-requests).
8. Push only if the task gives you that role. Open the pull request as a draft, with the title, template and test
   evidence that "Pull request titles" describes.
9. For a pull request stacked on another, or a commit already reviewed, follow the stacking paragraph of
   [*Commits and pull requests*](../../../CONTRIBUTING.md#commits-and-pull-requests).
10. On GitHub, never approve or merge your own change
    ([AGENTS.md, *Verification and safety*](../../../AGENTS.md#verification-and-safety)).
