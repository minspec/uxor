---
name: contributing-test-first
description: Use when writing or changing a test for a UXor change, so the test is seen to fail on the defect before the code that fixes it lands. Recommended, not required.
---

# Write the test first

Follow `AGENTS.md` and the authorized task. Writing the test first is recommended, not required: proving a test fails on the defect and passes after the fix speeds up review.

## 1. Port-vs-adapter and prove-red checkpoint

- Never parse or scrape HTML, YAML, Twig, JS/TS, PHP, or JSON with ad-hoc regexes in tests or tools — use `DOMParser` / Playwright locators for HTML, `tools/lib/workflow_yaml.py`, `tools/lib/js_ast.py`, `TwigAstContractAnalyzer.php`, `tools/lib/php-sinks.php`, and strict `json.loads`. Keep structured repo data in canonical JSON under `config/` (never hand-parsed Markdown tables), separate reusable **ports** from thin **adapters**, and avoid stacking extra meta-guardrails. When an existing check gets in the way of clean work, call it out and propose simplifying it.
- Prove-red pattern: **baseline green** -> **defect fails with the expected guarantee diagnostic** (expected vs received, not a timeout, syntax, or setup error) -> **safe control still passes**.

## 2. Place the test at the right layer

Name the guarantee first, check `docs/TEST-INVENTORY.md` for existing coverage, and pick the fastest layer that proves it:

| Guarantee | Where to test | Command |
|---|---|---|
| Static repo tool, classifier, contract, or policy | `tools/tests/test_<tool>.py` | `python3 -B -m unittest tools/tests/test_<tool>.py` |
| Playwright E2E helper or harness | `tests/e2e/<helper>.test.mjs` | `node --test tests/e2e/<helper>.test.mjs` |
| PHP logic, Twig rendering, snapshots, Live requests, profiler counts | `test-host/tests/<Area>/*Test.php` | `(cd test-host && CREATE_SNAPSHOTS=false bin/phpunit --filter <Name>)` |
| Turbo lifecycle, Stimulus behavior, CSP, focus, a11y | `tests/e2e/` or `<recipe>/tests/*.spec.ts` | `npx playwright test <spec> --project=<proj> --workers=2` |
| Static website pages, guides, discovery files | `website/tests/` | `(cd website && vendor/bin/phpunit)` / `website/playwright.config.ts` |

- Run `./tools/check` for isolated `-I -S -B` execution across all tracked Python tool tests (use `python3 -B -m unittest` directly, since `-I` omits the working directory from `sys.path`).
- For Playwright specs, confirm which projects run first with `npx playwright test --list <spec>` (`smoke`/`examples` run everything; Firefox/WebKit skip screenshot-tagged tests and `a11y.spec.ts`; release projects require `RELEASE_CHECKS=1`).
- Use present-tense titles naming the condition; review PHPUnit snapshot diffs (`CREATE_SNAPSHOTS=true` / `UPDATE_SNAPSHOTS=true`) like code.

## 3. Prove red, or plant a fault for refactors

1. Write or update the test before touching production code (commit the failing test first when practical), run it against unmodified code, and confirm the failure is the guarantee assertion.
2. For behavior-preserving refactors where existing tests see nothing new, verify regression detection with a catalog fault (`config/tests/planted-faults.json`):
   ```bash
   python3 -I -S -B tools/plant-fault.py --list
   python3 -I -S -B tools/plant-fault.py <fault-id> --confirm-only
   python3 -I -S -B tools/plant-fault.py <fault-id> --judge --ref HEAD -- <spec> --project=<proj> --workers=1 --retries=0
   python3 -I -S -B tools/plant-fault.py <fault-id> --baseline --judge --ref HEAD -- <spec> --project=<proj> --workers=1 --retries=0
   ```
   For PHPUnit or website refactors, plant the fault in a disposable clone by hand.

## 4. Implement, regenerate, and verify green

1. Implement the fix and re-run the targeted test to confirm green (plus safe control cases).
2. Run `./tools/check --changed --run` plus any selected lane commands (`contributing-run-tests`), then re-run `./tools/check` after committing.
3. Regenerate derived files in the same commit (`python3 -I -S -B tools/llms_txt.py` for catalog/guide/README changes), keep intentional screenshot baseline updates in their own commit, and update `config/tests/inventory.json` + regenerate `docs/TEST-INVENTORY.md` when coverage changes (`python3 -I -S -B tools/test_inventory.py --write`).
4. Record both red and green outputs and affected guarantees in the pull request description.

Deep reference: [CONTRIBUTING.md, *Test first*](../../../CONTRIBUTING.md#test-first), [CONTRIBUTING.md, *CI and test names*](../../../CONTRIBUTING.md#ci-and-test-names), [docs/TESTING.md, *Testing patterns*](../../../docs/TESTING.md#testing-patterns), [docs/TESTING.md, *Fault catalog*](../../../docs/TESTING.md#fault-catalog).
