---
name: contributing-recipe-or-route
description: Use when adding, renaming, moving or removing a UXor recipe, a test-host route or another name that tools read.
---

# Add, move or remove a recipe or a route

Follow `AGENTS.md` and the authorized task. This skill gives the order; each step's facts are in the section it links.

## Procedure

1. Starting with the test is recommended (`contributing-test-first`): the behavior the recipe or route must have, or
   what must be gone.
2. To add a recipe, follow [CONTRIBUTING.md, *Adding a recipe*](../../../CONTRIBUTING.md#adding-a-recipe), step by
   step and in its order. Write its files by [*Conventions*](../../../CONTRIBUTING.md#conventions).
3. To add a page or route to the test host, follow the route steps of
   [*Adding a recipe*](../../../CONTRIBUTING.md#adding-a-recipe) and its test-host route list, which names every list
   that must hold the new path.
4. Before renaming, moving or removing anything named, find every reader of the name first. For a CI or test name,
   that is "Names read by tooling" and "A CI lane's name" in
   [*CI and test names*](../../../CONTRIBUTING.md#ci-and-test-names); for a route, the test-host route list. Change
   every reader in the same change.
5. To remove a recipe or a route, undo each step of *Adding a recipe* that applied to it. The test host's copies are not
   removed for you: [*Setup*](../../../CONTRIBUTING.md#setup).
6. A shipped name is a compatibility interface. Give it a changelog entry with its migration:
   [*Conventions*](../../../CONTRIBUTING.md#conventions) and "Changelog" in
   [*Commits and pull requests*](../../../CONTRIBUTING.md#commits-and-pull-requests).
7. Regenerate the indexes (`node tools/llms-txt.mjs`) the change reaches: [*Docs*](../../../CONTRIBUTING.md#docs) and
   [*Repository layout*](../../../CONTRIBUTING.md#repository-layout).
8. Record new screenshots as *Adding a recipe* says, and remove a removed page's baselines in the same change
   ([*Screenshots*](../../../CONTRIBUTING.md#screenshots)).
9. Run the checks the classifier selects for the touched paths — including `node tools/recipe-contracts.mjs` when
   adding or changing recipes or templates, plus the inventory checks (`contributing-run-tests`) — then commit
   (`contributing-commit`).
