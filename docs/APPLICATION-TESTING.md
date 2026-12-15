# Testing an application using UXor

Choose one real page in your Symfony application and the result a user should see. Use the app's existing
checks, or exercise the page in a browser. The same approach works with recipes installed directly through
Symfony UX Toolkit and with the optional [`minspec/uxor-companion`](../INSTALL.md#optional-companion-packages) Composer
companion package. For a complete first run, follow the [Symfony Docker quick start](../INSTALL.md#symfony-docker-quick-start).

## Select the application and contract

Identify the checkout, its native or container PHP invocation and the served URL. Read the selected
[recipe's usage](RECIPES.md) and inspect the application's installed files for customizations. Record the recipe
release or revision from the project's installation history. If that history is unavailable, report the recipe revision
as unknown.

With the optional `minspec/uxor-companion` companion package installed, run these read-only checks from the app's root in its PHP environment.
This example checks an app that uses the modal recipe.

```sh
vendor/bin/uxor inspect --format=json
vendor/bin/uxor doctor --component=modal --format=json
```

Confirm `data.root` in the inspection result. In Symfony Docker, expect the container path (usually `/app`).
Compare `reference.uxor.ref` with the release the application selected. A bundled catalog can lag behind the
installed kit. Check the actual copies in the application before acting on a finding.

Read the doctor's individual `data.findings`. Exit code 2 covers both failures and incomplete checks.
Check `data.counts.fail` first, then `data.unknown_counts` and the suggested actions. Companion 0.2.1
detects either `assets/bootstrap.js` or `assets/stimulus_bootstrap.js`. If both exist, set
`extra.uxor.paths.bootstrap-js` to the file imported in `assets/app.js`. For a custom pipeline, select
`--asset-profile=custom` and check registration there. Verify `runtime_pending` findings on a served page.

## Verify what changed

| Change | Check in the application | Observable result |
|---|---|---|
| A first interactive page | Build styles, open the [Tabs](../tabs/README.md) page, switch panels and repeat after a Turbo visit. | The intended background and padding are visible in computed styles. Each selection updates the panel and `aria-selected`. |
| A dialog's keyboard interaction | Open the [modal](../modal/README.md) from its trigger with the keyboard, close it and open it again. | The intended dialog opens, closing returns focus to the trigger and the next opening still works. |
| An editor that updates a list | Submit invalid input, correct it, save and reload the list. | The app shows its validation error, then the saved value and its intended feedback. The saved value survives reload. |

Exercise theme, viewport, Back/Forward, repeated mounting or empty states where the changed behavior depends on
them. A Frame's new content, a Stream's updated row or a Live Component's rendered state tells you when that
operation has finished. Check for failed requests, browser errors and Content Security Policy violations.
An expected validation response belongs to its invalid-input case.

When verifying `uxor-ephemeral` one-time secrets or `PasswordInput` masking, exercise both Turbo Drive Back/Forward
and a native full-document navigation (for example via a `data-turbo="false"` link) so browser `bfcache` restoration
does not bring back secrets or unmasked passwords. When testing CSRF-bearing POST blocks (such as `DangerZone`,
`UserMenu`, `VerifyEmail`, `ApiTokens`, or `TeamMembers`), account for Symfony's CSRF mode: stateless token IDs need
`csrf_protection_controller.js` to connect before submitting right after a full page load, whereas session-bound token
IDs work on the first click without waiting for JavaScript.

For a first installation or a change to runtime dependencies, verify that a separate installation of the app
with development dependencies omitted can boot and render the selected component. Start from the lock files in
a [clean production copy](../INSTALL.md#verify-a-clean-production-boot). Check that every bundle enabled for
all environments is available there. The [installation guide](../INSTALL.md) covers missing dependencies and the
[usage guide](GUIDE.md) covers Turbo, Live Components and the security contracts.

## Diagnose a failure and report the outcome

Start with the first failing response or UI observation. If markup renders but a control does nothing, check the
installed controller, asset requests and browser console. If the server returned an error, inspect the application's
logs or the Symfony profile for that request. If your project uses the optional
[`minspec/symple`](../INSTALL.md#optional-companion-packages) companion plugin, run
`vendor/bin/symple-browser http://127.0.0.1:8000/` with your page's URL to capture errors, failed requests
and available profiler tokens, then read the capture through `vendor/bin/symple browser-diagnostics` or the
`symple_browser_diagnostics` Mate tool. For split runtimes, run the browser on the host and Mate in the
serving PHP container. Both must see the same `var/symple/browser-diagnostics.json`. Match the response by
method, URL and status, then [read that exact profile](../INSTALL.md#browser-diagnostics) before clearing any
caches. Use your application's Playwright tests to exercise interactions.

Report the route, runtime, steps, expected result and actual result, including any checks you could not run.
Review the application diff after a change. Redact sensitive URLs, profiler records and traces before sharing.
When writing browser tests for interactive recipes, wait for the operation or transition to complete (such as a
Frame reload, Stream update, or Live re-render) rather than sleeping, check Back/Forward restoration after
cache snapshots, and verify keyboard navigation and accessibility in both light and dark themes.
