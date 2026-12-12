# Optional UXor guidance for applications

This is a short starting point for a Symfony application using UXor recipes. Adapt it only when adding persistent
UXor guidance is part of the application's setup, and merge it with existing project-owned instructions.
The application's workflow and permissions remain authoritative for work in that application.

If the optional `minspec/uxor-companion` Composer companion already supplies UXor Mate skills and references, use its
integration rather than duplicating this block. Component details belong in the recipe READMEs; use
[FOR-AGENTS.md](../FOR-AGENTS.md) and [application testing](APPLICATION-TESTING.md) as reference guides.

````markdown
## UI: UXor

This application uses UXor recipes from https://github.com/minspec/uxor.
Installed recipe revision: unknown (replace with a tag or full commit SHA only when the application's records establish it).
The companion package's version does not prove the origin of copied or customized recipe files.

- The application owns its copied templates, PHP classes, controllers and styles. Preserve local adaptations;
  review and reconcile the diff when reinstalling a recipe. Follow this application's workflow and permissions.
- Use the application's chosen tagged release for recipe installs. An explicitly requested unreleased test uses a
  full commit SHA; record that revision and the test results. Keep an unknown existing recipe revision explicit.
- Start with blocks first via UXor's `docs/RECIPES.md` (and its screen-to-block map) before hand-assembling primitives.
  Read the relevant recipe README and UXor's guide at the chosen revision when the task needs them.
  Prefer the installed components and their documented extension points before adding a parallel implementation.
- Keep UXor interactive behavior in its `uxor-*` Stimulus controllers.
  Preserve Turbo and Live Component lifecycle behavior, use `data-controller="uxor-ephemeral"` instead of
  `data-turbo-temporary` for one-time elements, and pass explicit stable ids/idPrefixes in re-rendered markup.
- Use UXor's semantic color roles, including on-fill text roles, from `assets/styles/uxor.css`, and place project
  brand or motion token overrides (such as `--uxor-brand` and `--uxor-motion-*`) in a separate stylesheet imported
  after `uxor.css`. Check light and dark themes when changing presentation.
- Preserve the recipes' accessibility, URL, escaping and rich-text sanitization contracts. Pass relative same-origin
  routes (`path(...)`) to CSRF-bearing POST blocks, use a POST form to `path('app_logout')` instead of `logout_path()`
  or `logout_url()`, and keep secrets out of `CopyButton`'s `value` prop (use `target="#..."` inside `uxor-ephemeral`
  on a `no-cache`/`no-store` response). Validate input and enforce authorization on the server; browser controls are
  not a security boundary.
- Avoid inline scripts, styles and event handlers so the components work with the application's CSP.
  Read each component's form, Turbo and Live Component requirements before integrating it.
- Verify the changed application behavior with its own tests and relevant browser checks. UXor's
  docs/APPLICATION-TESTING.md supplies integration examples; select checks for the components actually used.
````
