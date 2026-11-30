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
5. To remove a recipe or a route, undo each step of *Adding a recipe* that applied to it. The demo's copies are not
   removed for you: [*Setup*](../../../CONTRIBUTING.md#setup).
6. A shipped name is a compatibility interface. Give it a changelog entry with its migration:
   [*Conventions*](../../../CONTRIBUTING.md#conventions) and "Changelog" in
   [*Commits and pull requests*](../../../CONTRIBUTING.md#commits-and-pull-requests).
7. Write each value once and read it from its home everywhere else
   ([AGENTS.md, *Start here*](../../../AGENTS.md#start-here)).
8. Regenerate the indexes and the bundled references the change reaches: [*Docs*](../../../CONTRIBUTING.md#docs) and
   [*Repository layout*](../../../CONTRIBUTING.md#repository-layout).
9. Record new screenshots as *Adding a recipe* says, and remove a removed page's baselines in the same change
   ([*Screenshots*](../../../CONTRIBUTING.md#screenshots)).
10. Run the checks the classifier selects for the touched paths, the inventory checks among them
    (`contributing-run-tests`), then commit (`contributing-commit`).
