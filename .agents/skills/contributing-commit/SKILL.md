---
name: contributing-commit
description: Use before the first commit of a UXor change, and before opening, stacking or updating a pull request.
---

# Commit and open a pull request

Follow `AGENTS.md` and the authorized task. This skill gives the order; each step's facts are in the section it links.

## Procedure

1. Check the identity your commits will carry. Use only the one the contributor authorized for this checkout
   ([AGENTS.md, *UXor publication*](../../../AGENTS.md#uxor-publication); "Authorship and credit" in
   [CONTRIBUTING.md, *Commits and pull requests*](../../../CONTRIBUTING.md#commits-and-pull-requests)).
2. Check whether the commit hook is installed:
   `cmp "$(git rev-parse --git-path hooks)/commit-msg" tools/hooks/commit-msg` succeeds when it is. If it is not,
   the contributor can install it ([*Setup*](../../../CONTRIBUTING.md#setup)); step 5's check covers every
   message meanwhile.
3. Name the branch and choose its base as "Branches" describes in
   [*Commits and pull requests*](../../../CONTRIBUTING.md#commits-and-pull-requests).
4. Write each commit title and body as "Commit titles" in the same section describes.
5. Before each commit, remove any credit line your client adds by default: "Public work attribution". Check every
   message and every other text bound for GitHub as "Account references" describes.
6. Keep one topic per pull request, and split it into commits: the test before the code when you write it first
   (recommended: [*Test first*](../../../CONTRIBUTING.md#test-first)), generated files with their source
   ([*Repository layout*](../../../CONTRIBUTING.md#repository-layout)), baselines alone
   ([*Screenshots*](../../../CONTRIBUTING.md#screenshots)), and a recipe's README with its code
   ([*Docs*](../../../CONTRIBUTING.md#docs)).
7. Run the checks the change selects (`contributing-run-tests`), including those that read committed files only.
8. Add the changelog entry the change needs: "Changelog" in
   [*Commits and pull requests*](../../../CONTRIBUTING.md#commits-and-pull-requests).
9. Push only if the task gives you that role. Open the pull request as a draft, with the title, template and test
   evidence that "Pull request titles" describes.
10. For a pull request stacked on another, or a commit already reviewed, follow the stacking paragraph of
    [*Commits and pull requests*](../../../CONTRIBUTING.md#commits-and-pull-requests).
11. On GitHub, never approve or merge your own change
    ([AGENTS.md, *Verification and safety*](../../../AGENTS.md#verification-and-safety)).
