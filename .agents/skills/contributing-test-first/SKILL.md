---
name: contributing-test-first
description: Use when writing or changing a test for a UXor change, so the test is seen to fail on the defect before the code that fixes it lands. Recommended, not required.
---

# Write the test first

Follow `AGENTS.md` and the authorized task. Writing the test first is recommended, not required: it helps a pull
request through review ([*Test first*](../../../CONTRIBUTING.md#test-first)). This skill gives the order; each
step's facts are in the section it links.

## Procedure

1. List the Playwright projects that actually run the spec before trusting any red or green: a project can leave
   tagged cases out ([CONTRIBUTING.md, *Checks*](../../../CONTRIBUTING.md#checks), on the projects).
2. Name the guarantee the change gives or protects. Find the pattern whose *Catches* line matches it in
   [docs/TESTING.md](../../../docs/TESTING.md#testing-patterns) and the row that covers it in `docs/TEST-INVENTORY.md`.
3. Write or change the test on its own, before any code, and title it as
   [*CI and test names*](../../../CONTRIBUTING.md#ci-and-test-names) requires. Which commit holds the test and which
   the code: [*Test first*](../../../CONTRIBUTING.md#test-first).
4. Run it against the code as it stands (`contributing-run-tests`) and keep the output. Check that the failure is the
   kind [*Test first*](../../../CONTRIBUTING.md#test-first) describes. A test that cannot fail that way does not yet
   show the defect.
5. When the change gives the test nothing new to see, such as a refactor or a value moved to one home, prove the test
   with a planted fault instead: [*Test first*](../../../CONTRIBUTING.md#test-first) and
   [*Fault catalog*](../../../docs/TESTING.md#fault-catalog).
6. Write the code, then run the same test and the checks the change selects, and keep the green output.
7. Regenerate generated files in the commit whose source changed
   ([*Repository layout*](../../../CONTRIBUTING.md#repository-layout)).
8. A new or changed screenshot baseline is a commit of its own, looked at before it is committed:
   [*Screenshots*](../../../CONTRIBUTING.md#screenshots).
9. To keep a fault in the catalog, follow [*Test first*](../../../CONTRIBUTING.md#test-first).
10. Put each red and its green in the pull request description, with the guarantees and tests it changes:
    [*Commits and pull requests*](../../../CONTRIBUTING.md#commits-and-pull-requests), and `docs/TEST-INVENTORY.md`
    when the coverage map changes.
