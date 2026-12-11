---
name: contributing-test-first
description: Use when writing or changing a test for a UXor change, so the test is seen to fail on the defect before the code that fixes it lands. Recommended, not required.
---

# Write the test first

Follow `AGENTS.md` and the authorized task. Writing the test first is recommended, not required: proving a test fails before the fix and passes after it speeds up review.

## 1. Confirm which Playwright projects run the spec

Before trusting any red or green Playwright result, list what actually runs:

```bash
npx playwright test --list <spec>
```

- Chromium projects (`smoke`, `examples`) run every behavior test, screenshot comparison, and broad axe scan (`a11y.spec.ts`).
- Firefox (`smoke-firefox`, `examples-firefox`) and WebKit (`smoke-webkit`, `examples-webkit`) skip screenshot-tagged tests and `a11y.spec.ts`.
- Release projects (`release`, `release-dark`, `release-harsh`) exist only when `RELEASE_CHECKS=1` is set.

## 2. Place the test at the right layer

Name the guarantee first, check `docs/TEST-INVENTORY.md` for existing coverage, and choose the fastest layer that proves it:

| Guarantee | Where to test | Command |
|---|---|---|
| Static repo tool, classifier, contract, or policy | `tools/tests/test_<tool>.py` | `python3 -I -B -m unittest tools/tests/test_<tool>.py` |
| Playwright E2E helper or harness | `tests/e2e/<helper>.test.mjs` | `node --test tests/e2e/<helper>.test.mjs` |
| PHP logic, Twig rendering, snapshots, Live requests, profiler call counts | `test-host/tests/<Area>/*Test.php` | `(cd test-host && CREATE_SNAPSHOTS=false bin/phpunit --filter <Name>)` |
| Turbo lifecycle, Stimulus behavior, CSP, focus, a11y | `tests/e2e/` or `<recipe>/tests/*.spec.ts` | `npx playwright test <spec> --project=<proj> --workers=2` |
| Static website pages, guides, discovery files | `website/tests/` | `(cd website && vendor/bin/phpunit)` / `website/playwright.config.ts` |

- **Titles**: state expected behavior in the present tense with the condition that changes it (for example, `the deploy stops when a newer release appears or the tag moves`).
- **PHPUnit snapshots**: use `CREATE_SNAPSHOTS=true bin/phpunit` only for intentionally new snapshots and `UPDATE_SNAPSHOTS=true bin/phpunit` for intentional markup diffs; review snapshot diffs like code. CI runs with `CREATE_SNAPSHOTS=false`.

## 3. Prove red before writing the fix

1. Write or update the test on its own before touching production code (commit the test first when practical so commit 1 shows red and commit 2 shows green).
2. Run the targeted test against the unmodified code and save the failure output.
3. Verify the failure is the **guarantee assertion** (expected vs received), not a timeout, syntax error, or missing setup. A test that fails for setup reasons has not yet proven the defect.

## 4. Refactors with no new behavior: use a planted fault

When a refactor gives existing tests nothing new to see, prove the tests still catch regressions with a fault from `tools/planted-faults.json`:

```bash
python3 tools/plant-fault.py --list
python3 tools/plant-fault.py <fault-id> --confirm-only
python3 tools/plant-fault.py <fault-id> --judge --ref HEAD -- <spec> --project=<proj> --workers=1 --retries=0
python3 tools/plant-fault.py <fault-id> --baseline --judge --ref HEAD -- <spec> --project=<proj> --workers=1 --retries=0
```

`plant-fault.py` runs Playwright in a disposable clone (leaving your checkout untouched); for PHPUnit or website refactors, plant the fault in a temporary clone by hand. If keeping a new fault in the catalog, add its entry to `tools/planted-faults.json`, cover it in `tools/tests/test_planted_faults.py`, and document it in `docs/TESTING.md` (*Fault catalog*).

## 5. Implement, regenerate, and verify green

1. Write the fix and re-run the same test to capture the green output.
2. Run `tools/check --changed --run` plus any PHP or Playwright commands `tools/check --changed` prints (`contributing-run-tests`).
3. Regenerate derived files in the same commit as their source (`python3 -I -B tools/llms_txt.py` for catalog/guide/recipe README changes).
4. Commit intentional screenshot baseline updates (`--update-snapshots`) in a commit of their own after visually inspecting every changed PNG.
5. Update `docs/TEST-INVENTORY.md` whenever coverage changes (`python3 -I -B tools/test_inventory.py`), and record both red and green outputs and affected guarantees in the pull request description.

Deep reference: [CONTRIBUTING.md, *Test first*](../../../CONTRIBUTING.md#test-first), [CONTRIBUTING.md, *CI and test names*](../../../CONTRIBUTING.md#ci-and-test-names), [docs/TESTING.md, *Testing patterns*](../../../docs/TESTING.md#testing-patterns), [docs/TESTING.md, *Fault catalog*](../../../docs/TESTING.md#fault-catalog).
