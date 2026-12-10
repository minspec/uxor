---
name: contributing-run-tests
description: Use before running any UXor suite or check locally, to choose the checks a change needs and run them on a machine other sessions may share.
---

# Run the checks a change needs

Follow `AGENTS.md` and the authorized task. This skill gives the order; each step's facts are in the section it links.

## Procedure

1. On a shared machine, choose free ports and stop only the servers you started
   ([CONTRIBUTING.md, *Checks*](../../../CONTRIBUTING.md#checks)).
2. Prepare the checkout for the runtime you have, Docker or native PHP, then the Node tooling:
   [CONTRIBUTING.md, *Setup*](../../../CONTRIBUTING.md#setup). Keep worktrees free of untracked dependency symlinks
   or build artifacts.
3. Choose the checks from what the change touches. [*Checks*](../../../CONTRIBUTING.md#checks) lists each check with
   what it proves (including `node tools/recipe-contracts.mjs` for recipe manifests, templates, and README Twig
   fences), and the classifier described there shows which CI jobs a path selects. Run at least those.
4. Before a browser or PHP run, bring the test host's recipes and styles up to date and make sure the test host serves current
   assets, not an earlier compile: [*Checks*](../../../CONTRIBUTING.md#checks), the paragraph on
   `tools/prepare-tests.mjs`.
5. Give every server you start a free port, using the port variables [*Checks*](../../../CONTRIBUTING.md#checks)
   lists. Stop only the servers and containers you started.
6. Run the browser projects against the test host you are serving as
   [docs/TESTING.md, *Browsers*](../../../docs/TESTING.md#browsers) describes, with the worker count of
   [*Worker budget*](../../../docs/TESTING.md#worker-budget).
7. Run the website's tests as the opening of [docs/TESTING.md](../../../docs/TESTING.md#testing-patterns) describes.
8. Run the PHP tests as [*PHP tests (PHPUnit)*](../../../docs/TESTING.md#php-tests-phpunit) describes.
9. Checks that read the committed tree (`tools/tests/verification-docs.test.mjs`, `git archive HEAD` entry-page link
   checks) need a commit first; re-run `node --test 'tools/tests/*.test.mjs' 'tools/monthly/*.test.mjs'`
   after committing any new file or README/INSTALL link change.
10. Read a failure with [*Every test*](../../../docs/TESTING.md#every-test-fail-on-what-the-user-would-not-see) and
    [*Browser request profiles*](../../../docs/TESTING.md#browser-request-profiles). A test that passes only on its
    retry is a failure to fix ([*Reading CI results*](../../../docs/TESTING.md#reading-ci-results)).
11. Never update a screenshot baseline to make a run pass ([*Screenshots*](../../../CONTRIBUTING.md#screenshots)).
12. Report each check as passed, failed or not run, with the reason for each one not run
    ([*Commits and pull requests*](../../../CONTRIBUTING.md#commits-and-pull-requests)).
