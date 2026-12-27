# Changelog

All notable changes to UXor. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versions use [Semantic Versioning](https://semver.org/)'s `X.Y.Z` format as git tags, without a `v`.
UXor is in `0.x` development: its public interfaces are not yet stable, and changes may be incompatible.
The maintainer chooses each release number and may skip numbers; the entries describe changes and migration needs.
A new version's heading is its number alone, without the date older headings carry; on a release branch, it can
describe a version being prepared. [GitHub Releases](https://github.com/minspec/uxor/releases) lists published
versions and when each was published. See the [release policy](CONTRIBUTING.md#releases) for how UXor publishes a tag.

## [Unreleased]

### Added

- Contributors can [generate a versioned context snapshot](CONTRIBUTING.md#generating-kit-context)
  from a UXor release tag for offline recipe lookup, install planning and diagnostics in Companion.

## [0.4.2]

### Added

- The Symfony Docker quick start in `INSTALL.md` walks through installing Theme and Tabs, checking a
  Turbo visit in the browser and booting a clean production copy without development dependencies.
- The `login` and `signup` guides show how to use a username as the account identifier and add
  an optional password reveal button with the form theme.

### Changed

- UXor now requires Symfony `^8.2` and Symfony UX `^3.9`. Every recipe includes
  `symfony/framework-bundle:^8.2` in its install command. Install `symfony/ux-toolkit` as a development
  dependency and the packages a recipe needs at runtime as regular dependencies.
- When updating `oauth`, `data-table`, `data-table-live`, `editor` or `markdown-editor`, compare the
  entire recipe with your application. Bring along the new PHP helpers and traits when merging local changes.
- Custom OAuth providers should replace the sixth `RemoteIdentity` constructor argument with
  `$identity = $identity->withAvatarUrl($url)`. The method returns a copy. Code that constructs
  `OAuthAttempt` now passes the provider, an `OAuthChallenge`, an `OAuthIntent` and the expiry time.
  If you wire services manually, remove the authorization checker and URL generator arguments from
  `OAuthAuthenticator` and `OAuthController`. The controller now receives the CSRF token manager in
  `link()` and `unlink()` instead of its constructor.
- The optional development setup uses UXor Companion 0.2.1 and Symple 0.2.1. Symple now configures the
  project and initializes Mate by default. To opt out, run `composer config --json extra.symple.auto-setup false`
  before installing or upgrading. The Docker walkthrough uses manual setup to supply the host path.
- Contributors can compare PHPStan and Mago results and inspect test coverage changes on demand.
  Follow-up feature pushes can reuse verified checks. Releases still run the full suite from scratch.

### Fixed

- Static previews now disable Live components with either style of attribute quotes and preserve
  example text, inline scripts and links to other sites.
- OAuth keeps numeric state keys intact when it evicts an older sign-in attempt from the session.
- The shared `attributes` recipe now passes default Mago 1.61.0 formatting, lint and analysis in consuming
  applications. The Twig filters keep their names and arguments. For an existing installation, compare
  `src/UXor/Attributes/SafeAttributesExtension.php` with the recipe and merge any local changes.
- The PHP types for `DataTableView` and `uxor_safe_attributes` now account for integer array keys.
  Hidden field values remain strings. The attribute filter accepts integer keys in exclusion lists
  and preserves the keys of retained entries.
- Data table searches now preserve other query parameters when PHP uses a custom output separator.

## [0.4.1]

### Added

- Contributor workflow CLI and environment tooling: `./tools/doctor`, `./tools/dev`,
  `python3 -I -S -B tools/scaffold-recipe.py <recipe>`, `./tools/check --changed --json`, local
  `.git/hooks/commit-msg` installation via `./tools/dev hooks install`, `.devcontainer/`, and cross-harness Mago,
  Serena, and Symfony AI Mate setup via `./tools/setup-agent` (`#455`, `#456`, `#457`).
- Consolidated repository configuration under `config/` (`config/index.json`, `config/project/{project,companions,ontology}.json`,
  `config/ci/{browser-scope,shard-timings}.json`, `config/tests/inventory.json`, and `config/tools/phpstan.neon`), with
  `docs/TEST-INVENTORY.md` generated and checked directly from `config/tests/inventory.json` (`#461`, `#464`).
- Structured-parser guidance and automated checks: contributor rules (`AGENTS.md`, `CONTRIBUTING.md`, skills) forbid
  regex scraping of structured formats (HTML, YAML, Twig, JS/TS, PHP, JSON), and `tools/tests/test_structured_parsers.py`
  enforces an AST-backed shrinking ratchet over selected HTML, Twig-tag, and YAML regex patterns plus HTML/YAML parser
  perturbation tests (`#467`, `#468`).

### Changed

- Migrated the kit repository, GitHub Pages site, ontology, and companion references to the `minspec` organization
  (`https://github.com/minspec/uxor`, `https://minspec.github.io/uxor/`, `minspec/uxor-companion`, and
  `minspec/symple`) (`#459`, `#460`).
- Streamlined the local `test-host/` development harness: retired the `prod-image` lane, loaded kit recipes directly
  without `sync-test-host`, updated Playwright to `1.66.0`, and aligned contributor onboarding docs and `CODEOWNERS`
  (`#453`, `#454`, `#455`, `#458`, `#462`).
- Optimized CI and Playwright E2E throughput: skipped unneeded Chromium runs on docs/metadata/Python-only changes,
  parallelized isolated Python tool tests (`tools/ci/run_python_tests.py`), reused warm per-worker Turbo pages and
  single-inject axe runs in E2E suites, and moved preview layout styling into `test-host/assets/styles/xor.css`
  (`#463`, `#466`).
- Hardened CI and release security policy: isolated GHCR registry login after `Build cache` bake builds, added Compose
  build-policy checks in `tools/security_policy.py`, and reinforced immutable commit SHA guards in `release.yml`
  (`#465`).

### Fixed

- Replaced remaining HTML and YAML regex extraction across `tests/e2e/lab.layouts.spec.ts`,
  `settings-api-tokens/tests/settings-api-tokens.spec.ts`, `tools/plant-fault.py`, and eight workflow test suites with
  `DOMParser`, Python `HTMLParser`, and `tools/lib/workflow_yaml.py` AST helpers (`#468`).
- Resolved contributor CLI, preview harness, and onboarding documentation drift discovered during fresh-contributor
  evaluation (`#462`).

## [0.4.0]

### Added

- Two-lane Quick Start across `README.md`, `INSTALL.md`, `FOR-AGENTS.md`, and `website/`: Option 1 leads with the
  all-in-one `require-dev` starter (`xormania/uxor`, pulling in `symfony/ux-toolkit`, `symfony/http-client`, and
  `xormania/php-xor` with `auto-setup: false` by default) and Option 2 documents zero-companion `ux:install` setup.
- Standalone contributor check runner (`./tools/check` with `--fast`, `--changed`, `--run`, `--committed`, `--base`),
  public-surface README pairing check (`tools/readme_pairing.py`), and shared cross-harness contributor guides
  (`AGENTS.md`, `CLAUDE.md`, `.agents/skills/contributing-*`, and `.claude/skills` symlinks).
- Canonical CI reference ([`docs/CI.md`](docs/CI.md)) and synced GitHub Pages publishing for contributor guides
  (`CONTRIBUTING.md`, `docs/CI.md`, `docs/TESTING.md`, `docs/AGENT-ASSURANCE.md`) with `audience: "contributor"`
  metadata, `TechArticle` + `BreadcrumbList` JSON-LD, and live Pages URL checks.
- Targeted browser test selection (`tools/ci/select_browser_tests.py`) with 1–3 targeted Chromium shards and
  `fresh-install` closure skipping on eligible feature branches, plus content-addressed `frankenphp_dev` image
  caching (`tools/ci/image_cache.py`), digest-verified GHCR Playwright mirroring with read-only `node_modules`
  bind-mounts, consolidated *Lint kit* and *Kit PHP and Runtime export* jobs, gated *Complete release suite*
  (`record=true`), and selective ARM64 (`ubuntu-24.04-arm`) runner support.
- Shared AST/lexer ports and reusable verification harness: pure-stdlib YAML 1.2 AST (`tools/lib/workflow_yaml.py`),
  shared ES2022 JS lexer/AST (`tools/lib/js_ast.py`), real `twig/twig` AST contract analysis
  (`TwigAstContractAnalyzer.php`), `PhpToken`-based PHP sink/surface scanners, reusable negative-witness harness
  (`tools/tests/witnesses.py`), repo-wide `python3 -I -S -B` isolation, and CodeQL Python scanning.
- Streamlined release and post-release flow (`dev` -> `main` release PRs, automated `sync-dev` fast-forward or
  `sync/X.Y.Z` PR via `uxor-release-sync` App, and decoupled live companion checks via `tools/companions.json`).

### Changed

- Completed Node.js / `.mjs` purge across repository tooling and CI: every repository script, checker, and test now
  runs on isolated Python 3 stdlib or PHP, confining Node.js and `.mjs` strictly to Playwright E2E tests (`tests/e2e/`).
- Preserved Tailwind CSS copyright attribution for `tools/contrast/tailwind-palette.json` in `NOTICE`.
- Refreshed `tests/shard-timings.json` (`3,917` tests timed with full Firefox and WebKit coverage), doubled
  cross-browser Firefox and WebKit shards (`3` -> `6`) across `ci.yml`, `release-checks.yml`, and `monthly.yml`,
  doubled Monthly Chromium V8 JS-coverage shards (`3` -> `6`), and raised `release-harsh` to 3 workers.
- Removed the non-plugin `allow-plugins.carthage-software/mago` entry from Quick Start documentation, the website,
  and `tools/companions.json`.
- Updated locked Composer, PHPStan (`2.4.0` / `phpstan-phpunit` `2.1.10`), website, and `test-host/importmap.php`
  dependencies (including `guzzlehttp/guzzle` `7.18.0` clearing `PKSA-3vmw-783p-b41f` and `PKSA-qbjw-g7cw-56zd`,
  `symfony/*` `8.2.1`, and `phpunit/phpunit` `13.5.2`).

### Fixed

- `dashboard-home`: added missing `turbo` dependency to `dashboard-home/manifest.json` so `ux:install
  dashboard-home` brings in `uxor-change-cue` and Turbo helpers automatically.
- Hardened Monthly CI reliability (`monthly.yml`): fail on non-visual screenshot errors, strict shard checks, UTF-16
  code-unit mapping for V8 JS coverage, early baseline fetch, and local `frankenphp_dev` builds on release PRs
  targeting `main`.
- Kept targeted browser scoping and `fresh-install` closure skipping intact when recipe PRs also edit non-browser
  companion files (`CHANGELOG.md`, `docs/*`, `llms.txt`, `website/*`, `test-host/tests/*`), and moved
  `tools/tests/ci-changes.sh` off the unconditional full-CI trigger.
- Wrapped unversioned GitHub Pages `llms.txt` / `recipes.json` links in `README.md`, `INSTALL.md`, and `FOR-AGENTS.md`
  with `<!-- bundle:omit:start -->` markers so `xormania/uxor-companion` offline reference generation stays cleanly
  version-pinned.
- Replaced `_NODE_SHEBANG_RE` in `tools/security_policy.py` with linear-time token parsing (fixing CodeQL `py/redos`)
  and cleared CodeQL Python taint false positives in `tools/recipe_contracts.py` and `tools/security_policy.py`.
- Kept `ci.yml`'s `result` job active with step-level skips on same-repository and metadata-only `pull_request` runs
  so GitHub evaluates `CI result (push runs separately)` and `CI result (metadata edit only)` instead of displaying
  the raw expression string.
- Preserved historical pinned GitHub blob links (such as `blob/0.3.7/packages/uxor/README.md` in `CHANGELOG.md`) when
  rendering GitHub Pages guides, portable Markdown, and `llms-full.txt`, rather than rewriting them to the current
  release ref.

## [0.3.9]

### Added

- Four Tier 3 SaaS, onboarding, and billing block recipes: `pricing-table` (`<twig:PricingTable>`), `faq-section`
  (`<twig:FaqSection>`), `onboarding-checklist` (`<twig:OnboardingChecklist>`), and `billing-overview`
  (`<twig:BillingOverview>`), plus a screen-to-block composition map in `docs/RECIPES.md` and `FOR-AGENTS.md`.
- Enriched `recipes.json` catalog metadata exported by `website/`: each recipe now exposes parsed `twigComponents`
  (directly callable components with accurate prop requiredness, `defaultGenerated` flags for expression defaults, and
  blocks), `appTemplates` (app-bound Live Component base templates such as `DataTableLive.html.twig`), copied `files`,
  Stimulus `controllers`, `capabilities`, `transitiveDependencies`, and `usedInBlocks`.
- Six Tier 2 authentication and account settings block recipes: `reset-password` (`<twig:ResetPasswordForm>`),
  `verify-email` (`<twig:VerifyEmail>`), `settings-password` (`<twig:SettingsPassword>`), `settings-notifications`
  (`<twig:SettingsNotifications>`), `team-members` (`<twig:TeamMembers>`), and `settings-api-tokens`
  (`<twig:ApiTokens>`).
- Six Tier 1 CRUD and application shell block recipes: `resource-index` (`<twig:ResourceIndex>`), `resource-detail`
  (`<twig:ResourceDetail>`), `form-page` (`<twig:FormPage>`), `danger-zone` (`<twig:DangerZone>`), `user-menu`
  (`<twig:UserMenu>`), and `notification-center` (`<twig:NotificationCenter>`).
- Seven new interactive primitive component recipes: `accordion` (`<twig:Accordion>`), `command-palette`
  (`<twig:CommandPalette>` with `Cmd+K`/`Ctrl+K` shortcut and live client filtering), `confirm-dialog`
  (`<twig:ConfirmDialog>` with optional `Turbo.config.forms.confirm` bridge), `copy-button` (`<twig:CopyButton>`),
  `password-input` (`<twig:PasswordInput>` with show/hide toggle, live strength meter, and `turbo:before-cache`
  re-masking), `segmented-control` (`<twig:SegmentedControl>`), and `stepper` (`<twig:Stepper>`).
- `dialog`: new shared code recipe (`dialog/assets/lib/uxor-dialog.js`) exporting `DialogController` and Web Animations
  API `<dialog>` entrance/exit helpers shared by `modal`, `drawer`, `command-palette`, and `confirm-dialog`.
- `turbo`: added `uxor-ephemeral` (`uxor_ephemeral_controller.js`) for promoted-frame- and bfcache-safe one-time
  elements, `uxor-change-cue` (`uxor_change_cue_controller.js`) for opt-in single-record revision emphasis, and
  `uxor-pending.js` for scoped delayed pending status cues and polite live-region announcements; tightened
  `isPermanent()` to require a non-empty `id` (`[id][data-turbo-permanent]`).
- `theme`: added `--uxor-motion-duration-subtle` (`60ms`), `--uxor-loading-delay` (`200ms`), `--uxor-change-cue-hold`
  (`400ms`), and `.uxor-pending-status` rules in `theme/assets/styles/uxor.css`.

### Changed

- Interactive recipes and transitions: added smooth, reduced-motion-safe enter/exit transitions to `modal` (panel +
  backdrop across all engines), `drawer`/`mobile-nav` (slide-out close), `dropdown`, `popover`/`date-picker`, `tooltip`
  (plus scroll-follow), `toast` (enter + Escape dismiss), `nav-menu`, and `side-nav`; added shared `.uxor-transition-*`
  helpers in `theme/assets/styles/uxor.css` for compact interactive micro-interactions across `button`, `toggle`, form
  controls, `calendar`, `dropzone`, `progress`, `data-table`, `data-table-live`, `editor`, `markdown-editor` (plus
  `Mod+B`/`Mod+I`/`Mod+K` shortcuts), `autocomplete`, and navigation chrome.

### Fixed

- `editor`: stopped `.ProseMirror-gapcursor::after` blink animation under `prefers-reduced-motion: reduce`.
- `modal` (via shared `DialogController` / `openDialogWithTransition`): closed demoted `<dialog>` elements synchronously
  before reopening them in modal mode so Live morph demotions recover cleanly.
- `DangerZone`: aliased `confirmLabel` before entering `<twig:ConfirmDialog>` so `ConfirmDialog`'s own `confirmLabel`
  prop does not shadow the outer label inside its `confirm` block.
- `Accordion` (`Accordion:Item`): encoded item values injectively into trigger and panel IDs so distinct values
  differing only in punctuation or spaces (for example `shipping cost` and `shipping-cost`) no longer collide, and
  skipped already-collapsed triggers during single-mode toggle to avoid quadratic panel scans.
- `dialog` (`DialogController`): rebound backdrop-dismissal, `cancel`, and `close` listeners when a `<dialog>` target
  is replaced inside a still-connected wrapper (e.g. via Turbo Streams).
- `CommandPalette`: called `stopImmediatePropagation()` when blocking pointer clicks on `aria-disabled="true"` items so
  composed application Stimulus actions do not fire.
- `SegmentedControl`: cleared `#value`, the hidden `<input>`, and `aria-checked` when the last enabled choice becomes
  disabled.
- `CopyButton`: skipped `#fallbackCopy()` if an earlier async clipboard write rejects after a newer copy has started or
  the element disconnected.
- `ResourceIndex`: deferred `content` block evaluation to the non-empty branch so `empty=true` neither renders unused
  markup nor fails under strict Twig expressions referencing collection items.
- Manifest dependencies: added missing `twig/extra-bundle` to `accordion`, `segmented-control`, and `confirm-dialog`
  (for `html_cva()`), aligned 15 new icon-using manifests to `symfony/ux-icons` (compatible with Symfony UX 3.x), and
  enforced both checks plus enclosing POST `<form>` action guards in `tools/recipe-contracts.mjs`.

### Security

- `attributes`: added `'same_origin'` mode to `|uxor_safe_url` (allowing relative same-origin paths only and rejecting
  schemes, scheme-relative `//…` references, and backslash paths) and enforced `|uxor_safe_url('same_origin', null)`
  across all CSRF-bearing POST block recipes, omitting both `<form>` and hidden CSRF token when the action is absent or
  rejected.
- Added native browser bfcache (`pagehide` and persisted `pageshow`) and `isCachedCopy()` / full-Drive
  `turbo:before-cache` cleanup in `uxor-ephemeral` and `password-input` (`uxor-password-input`) so one-time secrets and
  revealed passwords do not return on Turbo or full-document Back/Forward navigation.
- Enforced the `CopyButton` non-secret `value` rule (secrets and capability URLs such as invite, reset, and signed
  download links must use `target="#..."` inside a non-live `uxor-ephemeral` container rather than a literal `value`
  retained in DOM/Turbo snapshots), restricted `CopyButton` `target` lookups to exact-single-match
  `querySelectorAll()` (failing closed on ambiguous selectors to prevent DOM-clobbering clipboard poisoning), moved the
  `ApiTokens` one-time secret reveal into a labelled non-live `role="region"` with `role="status"` limited to the
  generic heading so assistive technology never automatically announces the plaintext credential, and added
  `tools/recipe-contracts.mjs` to statically verify manifest dependencies, component prop/CVA enums, same-origin POST
  actions, `logout_path()` / `logout_url()` avoidance, `uxor-ephemeral` usage, live-region secret isolation, unique
  selector lookups, `app.flashes` under `layouts/*`, and outer-prop shadowing.

## [0.3.8]

### Added

- `attributes`: shared Twig extension (`App\UXor\Attributes\SafeAttributesExtension`) providing `|uxor_safe_attributes`
  (for `ComponentAttributes` and plain attribute arrays) and `|uxor_safe_url` filters, installed automatically by
  all Twig component recipes and `form-theme` instead of repeating inline sanitization expressions in every template.
- Project ontology (`tools/ontology.json`, `tools/ontology.mjs`, generated `docs/ONTOLOGY.md`): single
  CODEOWNERS-protected source of canonical terms, standing boundaries, relationships, and retired-term checks wired
  into CI, `llms.txt`, and `recipes.json`.
- Generated `## API Reference` (`::: api-reference`) sections across all 57 component and block recipe READMEs.

### Changed

- Ported every recipe icon, template, example, and test-host icon from the legacy icon set to UX Icons' `lucide` set
  (`lucide:*`, 63 locked SVGs under `test-host/assets/icons/lucide/`) and updated `tools/icon-lint.mjs` to enforce `lucide:`
  icon names written in full. Migration: replace any copied `flowbite:*` icon names with `lucide:*` equivalents and
  re-run `php bin/console ux:icons:lock`.
- Standardized all UXor runtime identifiers under the `uxor` namespace (breaking):
  - All 27 Stimulus controllers now ship as `assets/controllers/uxor_<name>_controller.js` (`data-controller="uxor-<name>"`),
    including `uxor_modal_controller.js` (`uxor-modal`), with corresponding `data-uxor-<name>-*` targets, values,
    params, and actions, and standardized controller events (`uxor-calendar:select`, `uxor-calendar:month-change`,
    `uxor-chart:themed`, `uxor-popover:focus`, `uxor-popover:open`, `uxor-sidebar:toggle`).
  - Renamed the Symfony form theme, form widget templates, block prefixes, Twig filters/tests, and editor animation
    keyframe to `uxor`: `form/uxor_layout.html.twig` (`uxor_row`, `uxor_control`),
    `form/uxor_date_picker_widget.html.twig` (`block_prefix: 'uxor_date_picker'`),
    `form/uxor_dropzone_widget.html.twig`, `form/uxor_editor_widget.html.twig` (`uxor_editor`,
    `|uxor_editor_html`, `is uxor_editor_readable`, `uxor-editor-cursor-blink`), and
    `form/uxor_markdown_widget.html.twig` (`uxor_markdown`, `|uxor_markdown_html`).
  - Migration: reinstall updated recipes (or rename your local controllers, `twig.form_themes`, `block_prefix`,
    Twig filter/test calls, and Stimulus attributes/event listeners to their `uxor` names) and remove the old
    unprefixed controller and form-template files.
- Eliminated duplicated stylesheets, inline template sanitizers, filesystem walkers, and hand-maintained companion
  metadata: root `kit.css` now imports `theme/assets/styles/uxor.css` directly; shared Markdown and kit discovery
  helpers live in `tools/lib/markdown.mjs` and `tools/lib/kit.mjs`; and `tools/companions.json` is the single source of
  truth driving `tools/check-companions.mjs`, the companion sections of `INSTALL.md`, `SECURITY.md`, and `llms.txt`,
  and the published website's homepage companion cards, `llms.txt`, and `recipes.json`.
- Removed remaining Flowbite placeholder URLs, documentation references, lint rules, and internal development plan
  documents (`docs/PLAN-*.md`, `docs/ROADMAP.md`), while preserving legal attribution in `NOTICE`.
- Split the Composer companion package (`xormania/uxor`) and generic Symfony developer tooling (`xormania/php-xor`)
  out of this repository into standalone repositories so `xormania/uxor` ships only the Symfony UX Toolkit kit,
  linting natively on `git archive HEAD` with zero Composer or provider coupling.
- Updated `README.md`, `website/assets/og-image.jpg`, contributor skills, and repository testing documentation to
  remove stale pre-split package and consumer-harness context.
- Upgraded the static documentation website (`website/`) and GitHub Pages verification to match the four-URL entry
  contract (`/`, `/install/`, `/docs/`, `/changelog/`, plus `/llms.txt` and `/recipes.json`),
  serve `site.<hash>.js` as a compact single-line ES module with non-empty image `alt` text, and add zero-CLS
  responsive mobile navigation, cross-document CSS View Transitions, hover/focus link prefetching, live recipe search,
  copy buttons, TOC scroll-spy, heading permalinks, reading progress bar, and back-to-top navigation while keeping
  static HTML and AEO exports clean for crawlers and coding agents.
- Raised the minimum supported `symfony/ux-toolkit` version to `^3.8`, aligned `Dropdown` placement attributes to
  `data-placement` (matching `Popover` and `Tooltip`), pruned 17 unused CSS tokens from `theme/assets/styles/uxor.css`,
  reused `--uxor-select-chevron` in `autocomplete` and `--uxor-motion-*` tokens across `alert`, `modal`, `sidebar`,
  and `toast`, standardized all 65 recipe `manifest.json` files to the UX Toolkit recipe schema, and added Tailwind CSS
  Forms attribution to `NOTICE`.
- Removed the advisory Jev diagnosis, CI metrics, and artifact-marker lane-reuse CI subsystems (`jev.yml`,
  `ci-metrics.mjs`, `lane-evidence.mjs`, `release-runtime.mjs`) and enforced unconditionally fresh full-suite
  verification on release branches (`release/*`), `main`, and release pull requests (`release-checks.yml` now runs
  Chromium release lanes, production image, and Firefox/WebKit cross-browser verification fresh directly on every PR
  into `main`), guarded in `tools/security-policy.mjs` and `AGENTS.md`.
- Renamed the internal Symfony Toolkit test host from `demo/` to `test-host/` (with `tools/sync-test-host`,
  `tools/test-host-php`, `tools/test-host-router.php`, `docs/TEST-HOST-SECURITY.md`, `TEST_HOST_URL` /
  `TEST_HOST_PORT`, `App\DataTable`, and internal form/OAuth fixture classes and routes), retired legacy
  `"gallery"` and removed-subsystem wording across the website and contributor docs, removed unlinked pre-split
  notes in `docs/experiments/`, and narrowed `tools/ci-changes.sh` so repository metadata, documentation, and
  offline tool edits skip the browser shards.

### Fixed

- Added missing `button`, `input`, and `form-theme` recipe dependencies to `date-picker/manifest.json` and `attributes`
  to `form-theme/manifest.json`, and included `attributes/src` in `mago.toml`.
- Removed Flowbite `aria-hidden="true"` and `tabindex="-1"` attributes from native `<dialog>` in `Modal:Content`,
  forwarded `|uxor_safe_attributes` on `Modal:Content` and `Drawer:Content`, preserved caller `class` on
  `Pagination:Link`, merged `data-controller` inside `attributes.defaults()` on `Alert` and `Tabs`, routed `labelAttr`
  and `helpAttr` through `|uxor_safe_attributes` (and forwarded non-class `help_attr` on standalone `form_help`),
  removed duplicate close labels on `Alert` and undocumented `triggerType="none"` on `Dropdown`, dropped redundant
  `turbo:before-cache` cleanup on `MobileNav`, and added `aria-hidden="true"` to five decorative icons.

### Security

- Pin shipped `README.md` and `INSTALL.md` operational and security documentation links to immutable release refs (and
  in-archive relative targets for trusted-input guidance), enforce a fail-closed kit release archive allowlist in CI
  (`tools/check-kit-archive.mjs`), and document canonical source, Packagist registry, private security disclosure, and
  reference provenance for the independent `xormania/uxor` and `xormania/php-xor` companion packages.

## [0.3.7]

### Added

- Published GitHub Pages site (`website/`) now generates automated SEO, Answer Engine Optimization (AEO),
  and performance outputs: Schema.org JSON-LD (`WebSite`, `SoftwareSourceCode`, `TechArticle`, `BreadcrumbList`),
  full Open Graph and Twitter large-image social cards (`og-image.jpg`), `robots.txt`, deterministic `<lastmod>`
  dates in `sitemap.xml`, `llms-full.txt` (complete single-fetch Markdown corpus), and `recipes.json` (structured
  catalog), alongside a single minified content-hashed stylesheet, deferred JavaScript with inline theme init,
  and a preloaded WebP hero image.

### Changed

- Simplified and opened `assets/styles/uxor.css` (`kit.css`) for non-destructive project overrides:
  - Derived all light and dark brand roles from a single `--uxor-brand` seed via `color-mix(in oklch, ...)` so apps can
    re-theme in one line from their own stylesheet (such as `assets/styles/theme.css` imported after `uxor.css`) while
    keeping `uxor.css` unmodified for upgrades.
  - Moved base form-control styles into `@layer base` with element-level specificity (`input:where(...)`, matching Tailwind Preflight), removed `!important` from checked/indeterminate
    checkbox and radio rules (moving default checked/indeterminate utilities onto `Checkbox` and `DataTableLive`), exposed
    `--uxor-select-chevron`, `--uxor-checkbox-check` and `--uxor-checkbox-indeterminate`, and rendered checkbox marks as
    CSS masks colored by `--color-fg-on-brand`.
  - Chained duplicate light-mode surface and border aliases to their base roles and removed identical re-declarations from
    `.dark` so on-fill and status overrides inherit cleanly across both themes.

### Removed

- Removed the `flowbite/dist/flowbite.min.css` stylesheet dependency from the kit manifest, `INSTALL.md`,
  `theme/README.md`, demo and consumer fixtures. Base form-control styles now live
  in UXor's own `theme` stylesheet (`assets/styles/uxor.css`) using UXor's semantic tokens, eliminating
  Flowbite's Tailwind CSS utility overrides (`max-w-2xl`, responsive variants, and `dark:` media-query clashes)
  and allowing removal of the `!` cascade workarounds across recipes. Also removed 14 unused legacy Flowbite
  palette aliases (`fg-yellow`, `fg-purple`, `fg-cyan`, `fg-indigo`, `fg-pink`, `fg-lime`, `purple`, `sky`,
  `teal`, `pink`, `cyan`, `fuchsia`, `indigo`, `orange`) from `uxor.css`. When updating an existing app, update
  `assets/styles/uxor.css`, remove `@import '../vendor/flowbite/dist/flowbite.min.css';` from
  `assets/styles/app.css`, and remove `flowbite/dist/flowbite.min.css` from `importmap.php`.

## [0.3.6]

### Changed

- To update an application, run `composer update xormania/uxor -w`. The package pins its tools exactly, such as
  Mago, and `composer update xormania/uxor` without `-w` moves nothing: it leaves the application on 0.3.5, the
  package and its tools, without an error. An application that requires `carthage-software/mago` itself names it
  too, `composer update xormania/uxor carthage-software/mago -w`, and its own Mago constraint must admit 1.61.0.
  `-W` works there too, but it also updates those of the application's own requirements that UXor depends on, such
  as its Symfony components, within the application's constraints.
- The Composer development package requires `carthage-software/mago` 1.61.0 exactly (it required 1.60.2). A
  `mago.toml` that says `version = "1.60.2"` makes Mago warn that it is pinned to another version; set
  `version = "1.61.0"` to clear it. A newly generated `mago.toml` says 1.61.0. An application that reads Mago's JSON
  output itself now gets lines numbered from 1, where 1.60.2 counted from 0, and a column for each position: Mago
  1.61.0's own change.
- The Mago provider images are now `uxor-mago-cli:1.61.0-php8.6.0` and `uxor-mago-serena:1.61.0-46f5dca-7`; each is
  built again on its first use; `uxor-mago pull` builds both. They run the analyzer workers and Serena's
  preparation checks on PHP 8.6.0 (it was 8.4.28): an application whose dependencies do not allow PHP 8.6 may need a
  compatible custom provider, which `UXOR_MAGO_IMAGE` selects. The update changes the application's dependency
  metadata, so an earlier Symfony preparation reports stale until `uxor prepare` runs again in the application's PHP
  environment. Serena moves to upstream `46f5dca7`: its instructions point the agent at `serena_repl`, and it asks
  for its manual only when the manual is not already in the conversation.

### Removed

- The example app has left UXor, and `https://xormania.github.io/uxor/demo/` is no longer published. The demo app
  is now its own application with its own site, `https://xormania.github.io/uxor-demo-app/`; the kit's site links to
  it. The kit's page layouts and blocks keep their tests, on a layout fixture in the test host.
- The Composer development package no longer bundles UXor's contributor testing reference: the resource
  `uxor://reference/docs/TESTING.md` is gone. It describes UXor's own test host and checks, which an application
  does not have. The bundled application testing guide links the four patterns it used to the reference on GitHub.

### Fixed

- The Composer development package's README gives update commands that update the tools UXor pins:
  `composer update xormania/uxor -w`, and with `carthage-software/mago` named for an application that requires it.
  The command it gave left them at their locked versions.
- The OAuth recipe's README says that its mock sign-in at `/oauth-demo/login` and its example identity store are in
  UXor's own repository, in its test host, not in the recipe.

## [0.3.5] - 2026-11-24

### Added

- The Composer development package can detach its recorded Mago, MCP and browser integrations before removal.
  Run `vendor/bin/uxor detach` to review the plan and `detach --apply` to apply it.

- The demo revenue assistant opens the existing weekly, yearly or all-time dashboard chart and its data table.
- `theme` provides shared motion durations and easing. Layouts can opt into a subtle entrance for main content on
  first load and forward Turbo visits. Back fades in at the restored scroll position. Drawers and tabs animate
  on interaction and respect reduced motion.
- The Composer dev package ships `uxor-mago` for optional PHP format checks, lint, static analysis and a read-only
  Serena session using the Mago language server. Setup and preparation accept Composer paths such as `./vendor`
  and `./src`. The provider prepares on first use. The application and Serena both withhold fresh wiring while
  preparation is in progress.
- UXor contributors can use the same PHP checks and language server in the kit checkout with
  `tools/mago` and the project configurations for Claude Code and Codex.
- The Composer development package provides a Playwright fixture and CLI and Mate readers that link browser
  failures to their Symfony request profiles. The fixture collects on diagnostic runs and respects the
  application's profiler settings.

- The documentation website groups guides by product and recipes by task. The Composer setup, agent onboarding,
  advanced operations, configuration and application testing guides are available as HTML and Markdown.
  Installed agent tools can read the same guides. Package settings generate the configuration reference.

- The Composer development package ships `uxor-browser` for headless checks of any served page. Agents can
  read page errors, HTTP errors and network failures for the page and its resources, and available Symfony
  profile tokens using the installed CLI or Mate. A failed third-party request identifies its origin.

- Installing the Composer development package supplies the Toolkit installer, Mate with its Symfony and Monolog extensions,
  Maker, Mago and the full Symfony debug pack. Composer initializes Mate and discovers the UXor tools. When an application moves Composer dependencies to another directory inside the project, UXor
  can create and track the compatibility link that Mate needs. The installed `uxor mate` command discovers
  extensions in that layout. Installation preserves an occupied path and reports any conflict.
  `uxor setup` previews changes to application configuration and Serena client bindings.
  `uxor setup --apply` writes missing configuration and preserves existing settings.

### Changed

- Agent guidance separates UXor contributor work, the demo and independent package-consumer fixtures, and
  applications using the kit. The Composer helper supplies application-scoped skills and testing guidance;
  the optional project snippet is shorter and preserves the application's own instructions.
- The demo loads Symfony Autocomplete and Tom Select when an autocomplete field appears and includes Live
  Component’s loading indicators in its main stylesheet.
- `chart` uses the theme’s normal motion duration for its default Chart.js animation. Explicit chart options take precedence.
  Charts share one 1×1 canvas to resolve theme colors on load and when switching themes.
- The Composer development package moves from Symfony AI Mate 0.14 to the 1.x line, starting at `1.0.0-BETA1`.
  While the required Mate packages are in beta, the application allows beta dependencies and prefers stable versions.
  Allow the UXor and Mate Composer plugins, then require `xormania/uxor` for development. See the [installation instructions](https://github.com/xormania/uxor/blob/0.3.7/packages/uxor/README.md#install-in-a-symfony-application).
- The Composer package names its Mate skills `mate-uxor-setup`, `mate-uxor-build` and `mate-uxor-verify` so
  application skills can use the original generic names. See the [migration steps](https://github.com/xormania/uxor/blob/0.3.7/packages/uxor/README.md#upgrade-from-the-old-skill-names)
  for custom overrides and disable settings.
- Kit installation uses the documented Symfony AssetMapper and TailwindBundle setup without requiring Node.js.
  The installer drops the Flowbite npm suggestion, and the demo's Manual tab now shows the AssetMapper command
  for recipes with importmap dependencies.

- The documentation website builds from release sources independently of the demo. GitHub Pages publishes its guides
  and recipe catalog alongside static recipe previews and a visual copy of the example application at `/demo/`.
  Running the Docker application locally opens the demo.

- `dropzone` requires `symfony/ux-dropzone` ^3.8 (it allowed ^3.7). An app on 3.7 runs
  `composer require symfony/ux-dropzone:^3.8` before installing or updating the recipe. UX Dropzone 3.8 previews
  images from `blob:` object URLs (SVG still from `data:`): a Content Security Policy's `img-src` needs `blob:` and
  `data:` (the README's *Content Security Policy*). The demo and the consumer fixture allow both.

- Recipe READMEs link to the published catalog and the installation guide for their checkout. Composed examples
  identify additional recipes or icon dependencies, and the navigation and editor previews include working local links.

### Fixed

- `dropdown` keeps a hover menu closed after a second tap or an explicit dismissal.
- `pagination` wraps its links when the container is too narrow for one row.
- `data-table` cancels a pending page link as Back or Forward starts, so Turbo can restore the previous rows
  without an uncaught browser error.

- The Docker-backed Mago and Serena launcher requires `--trust-project-code` before mounting the application
  or executing its preparation worker, Composer autoloader or configured extensions. Mutating the checkout also
  requires `--write`. Persisting execution permission in a new Serena binding requires `--save-project-trust`.
  Checked-in contributor bindings carry no saved execution permission.

- Serena verifies Symfony preparation using provider-owned code without loading application PHP. It checks the
  manifest, compiled reference and tracked input hashes before and after graph queries, rejects fabricated worker
  freshness output, and refreshes its language server when verified content changes even if a preparation ID is reused.

- The Docker-backed Serena provider includes Python wheels for Linux arm64 and amd64. The macOS host launcher
  can use the system `shasum` and selects the same state volume as `sha256sum`.
- The package, documentation website, demo and consumer fixture use patched Twig dependencies. The demo and
  consumer fixture also use patched Symfony UX Icons and Live Component releases.

## [0.3.2] - 2026-11-16

### Added

- `dropzone`: a `maxFiles` prop caps a zone for several files in the browser, files over it left out with
  `dropzone:reject`; through the form theme, `DropzoneType`'s `max_files` option sets it (UX Dropzone's type adds the
  server's `Count`).
- `dropzone`: a `preview_item` block gives the markup of each picked file (UX Dropzone's preview template, with its
  `image`, `filename` and `remove` slots); through the form theme, a `dropzone_preview_item` block in your own theme
  does the same (`form-theme`). UX Dropzone's own `dropzone_preview_item_template` block is not read.
- `dropzone`: a `DropzoneType` with `'placeholder' => false` shows no main line; a field that sets no placeholder keeps
  the default phrase, with custom `attr` or without. The recipe now copies a PHP class, `DropzonePlaceholderExtension`,
  into `src/UXor/Dropzone/`: an app updating the recipe gets it registered by Symfony's default `services.yaml`
  (`autoconfigure`), with nothing to do; an app that registers its services otherwise tags it `form.type_extension`.

### Changed

- `dropzone` requires `symfony/ux-dropzone` ^3.7, 3.7 and later 3.x releases (it allowed ^3.5): UX Dropzone 3.7
  shows and hides the zone's parts with the `hidden` attribute, which the recipe's markup now relies on. An app on 3.5
  or 3.6 runs `composer require symfony/ux-dropzone:^3.7` before installing or updating the recipe; read UX Dropzone's
  upgrade notes for 3.7 (dropped files checked against `accept`, the `placeholder` option replacing
  `attr.placeholder`, `dropzone:clear` no longer dispatched on connect; the kit still dispatches it when it empties a
  zone restored outside a POST form, see the README). If you changed your copy of
  `templates/components/Dropzone.html.twig`, replace the `hidden` class on the preview
  (`data-symfony--ux-dropzone--dropzone-target="preview"`) with the `hidden` attribute, remove the `hidden` class from
  the preview image, and add no `display` class to the parts UX Dropzone hides: otherwise the picked file stays hidden.

### Fixed

- `autocomplete`: a choice made, or the field left, right after a keystroke no longer opens the list again and takes the
  focus back: the recipe's `autocomplete-sync` cancels the list refresh Tom Select had scheduled for that keystroke.
- `dropzone` with UX Dropzone 3.7: a picked file's name, image and Remove button show (they stayed hidden), a pick
  after a file drag left the empty zone shows its preview (it stayed hidden), and a zone for one file outside a POST
  form starts empty after Back and Forward (Chromium and Firefox brought the file back).
- The demo's production image builds and serves the gallery: it holds the kit beside the demo, as on disk, and the
  demo needs UX Toolkit's library at run time. CI and the release checks build it and run it when its inputs change.
- Dependency audits now cover all five npm and Composer lockfiles independently. Weekly Dependabot updates also
  cover the consumer harness's PHP and browser dependencies. Remaining source comments and a breadcrumb test sample now
  describe UXor without promising Flowbite parity.
- The package and consumer harness lockfiles use patched Symfony dependencies after the expanded audits exposed
  advisories in their previous versions. The updates stay within the existing release series and constraints.
- Repository and consumer guidance now state that the official Symfony UX `flowbite-4` kit is a reference only.
  UXor owns its design, interfaces, behavior and tests; Toolkit installation support, Flowbite CSS and icons are
  current integrations that can evolve with UXor's requirements.
- The gallery, kit description and icon identify UXor, and recipe documentation no longer claims that Flowbite
  JavaScript is required or that reference-kit markup and behavior must be preserved. Legacy recipe schema paths,
  reference-project version metadata and test identifiers are corrected.
- The kit is linted with two Symfony UX Toolkit versions: the one the demo locks, read from its lock file on each run,
  and 3.5.1, the minimum supported version, which the fresh installs also use. CI no longer claims that 3.5.1 is the
  demo's version.

## [0.3.1] - 2026-11-05

### Added

- Each recipe's documentation as portable Markdown, for a consumer or their agent:
  `https://xormania.github.io/uxor/r/<recipe>.md`, linked from its gallery page. It has the README's prose, the
  examples as code, the install step at the release the gallery shows and the API tables; its links to other recipes
  point to their Markdown beside it.
- The gallery publishes the getting-started guide (`INSTALL.md`) and the guide (`docs/GUIDE.md`) as pages, `/install`
  and `/guide`, linked from every page's footer, and as Markdown (`/install.md`, `/guide.md`). On the gallery of a
  release, their install commands name it; their links reach the recipe pages, each other, or the file on GitHub at
  the release.
- The gallery tells search engines and agents what it holds: each public page (the index, the guides, every recipe
  page) names its canonical URL on `https://xormania.github.io/uxor/` and has its own description and sharing
  metadata; the standalone previews are `noindex`, their recipe page being the one to find; `sitemap.xml` lists the
  public pages; and `llms.txt` is published on the site, its links to the recipes and guides pointing at the site's
  Markdown.

### Changed

- The gallery's recipe pages show the recipe's whole README, rendered by the UX Toolkit: its usage notes, its examples
  (each preview in both themes, with its code), its install steps (the command at the release the page shows, and the
  manual steps) and its API tables, generated from the components' declared props and blocks. They linked to the
  README before.

### Fixed

- `editor`: the H2 and H3 toolbar buttons are named "H2, heading 2" and "H3, heading 3", so their names hold the text
  they show (WCAG 2.5.3, Label in Name) and a speech-input user can say it.
- `side-nav`: a branch has no `aria-label` any more: its name is its row, the label it shows. axe-core 4.14 read that
  label as differing from the branch's text, which holds its children's; browsers leave the children's group out of
  the name, so it stays the label.
- `side-nav`: assistive technology's click on a branch (a TalkBack double-tap, a speech command) opens or closes it; it
  landed on the branch rather than its row, and did nothing.
- `calendar`: the server writes a day's number as the browser does, so Korean shows "19일" (as the day's name has it,
  which axe-core 4.14 requires) and Czech, Danish, Norwegian and others "19.", before the controller connects as after.
- The gallery (<https://xormania.github.io/uxor/>) shows only the latest published release, built from the commit its
  tag points at, never a branch or the later commit a release's CI passed on; its footer's README and changelog links
  name that release instead of `main`.
- The install instructions (README, `INSTALL.md`, the guide, `FOR-AGENTS.md`, the project agents snippet, the recipe
  list) always name a release, `--kit=https://github.com/xormania/uxor:<version>`: they said that without a version
  `ux:install` takes the last release, but the default branch can hold unreleased work. `llms.txt` describes the latest
  release, never `dev`, and the Composer package's bundled references link that release instead of `main`.
  Installing from a branch is now in `CONTRIBUTING.md`, for contributors.

## [0.3.0] - 2026-10-18

### Added

- `oauth`: installed Symfony authentication with Google, Facebook and GitHub, single-use provider-bound attempts, PKCE and Google ID-token validation, safe return paths and explicit account connections.

- `oauth-provider-button`: provider sign-in links with full browser navigation, no Turbo prefetch and Google's official light and dark button artwork served locally.
- `social-login`: login and registration cards with provider choices, safe authentication feedback and an optional password-form slot.
- `connected-accounts`: account connection settings with distinct CSRF-protected POST forms, provider subjects for disconnection, preserved settings return paths and explained unavailable actions.
- The Composer package `xormania/uxor`, from this repository (`composer.json`, `packages/uxor/`): agent guidance and
  development tools for projects using the kit, as a development dependency. It brings three Mate skills (`setup`,
  `build`, `verify`), seven Mate tools (`uxor_*`), the `vendor/bin/uxor` command line and UXor's docs as bundled
  references (`uxor://` resources). Recipes still install with `ux:install`. The references are generated from this
  repository's docs, recipe READMEs and manifests, and CI checks they are up to date; their index identifies them by
  the digest of the files they copy, not by a commit.

## [0.2.0] - 2026-10-11

### Added

- `data-table`: a server-driven table (search, filters, sortable columns, page size, pages) in a Turbo Frame, with
  the PHP classes a table extends (`AbstractDataTable`) copied into `src/UXor/DataTable/`. A table counts its
  rows (`countRows()`), then loads one page once (`loadRows()`); no page starts past `maxRows()` rows (10,000), so a
  request never makes the database skip more. `Filter::choice()` takes `array<int|string, string>` choices. Back and
  Forward walk every state, and the `data-table` controller makes the form show the URL's state in every field; Back
  pressed while a change is still loading cancels the change, so the URL and the table never disagree. Its checks of
  Turbo's cached copies are the `turbo` recipe's module, which it installs with it.
- `data-table-live`: `data-table` as a Live Component (`AbstractLiveDataTable`), with row selection for bulk actions;
  its state is in the URL. The selection holds at most `maxSelection()` ids (1,000) of at most 128 characters,
  enforced on what the browser sends before anything uses it; leaving the page drops it, and Back and Forward do not
  bring it back. Its checks of Turbo's cached copies are the `turbo` recipe's module, which it installs with it.
- `autocomplete`: searchable selects with Symfony UX Autocomplete (Tom Select), styled with the theme, through the
  form theme (`'autocomplete' => true`) or the `Autocomplete` component. Its `autocomplete-sync` controller keeps Tom
  Select showing the `<select>`'s value after a Live re-render, a form reset and Back, and the hidden `<select>` keeps
  its label's name (`aria-labelledby`).
- `popover`: free content anchored to a button, in a non-modal dialog; it closes on Escape, a click outside or when
  the focus leaves it, and before Turbo caches the page. Beside a frame visit promoted to history (a data table's
  pages) it stays open, and Back shows it closed. Its checks of Turbo's cached copies are the `turbo` recipe's module,
  which it installs with it.
- `calendar`: pick a date, several dates or a range, with hidden inputs for forms (dispatching `input` and `change`)
  and a `model` prop for Live Components; invalid dates are ignored, and a range never spans a disabled day. It
  follows a reset of its form, unless a listener cancels the reset.
- `date-picker`: a `Calendar` in a `Popover`, opened from a button or a field where the date can be typed; a
  `DateType` with `'block_prefix' => 'flowbite_date_picker'` renders as one through the form theme.
- `dropzone`: file uploads with Symfony UX Dropzone, styled with the theme: drag and drop or browse, a preview of
  the picked image, several files that add up across picks; focus follows a pick or a removal, and a file dropped
  outside the input is refused. In a POST form, the file picked shows again after Back and Forward. Its checks of
  Turbo's cached copies are the `turbo` recipe's module, which it installs with it.
- `chart`: charts drawn with Symfony UX Chart.js in the theme's colors, light and dark, each with its data as a table;
  from arrays or a `ChartBuilderInterface` chart, updated in place by Live Components.
- `editor`: a rich text editor (Tiptap) storing restricted HTML, with a keyboard-friendly toolbar, a link dialog and
  a counter; `EditorType` sanitizes every submit with symfony/html-sanitizer and refuses too long input (a 422 with the
  field's error, never a cut value), and the `flowbite_editor_html` filter prints stored HTML. White space is stored as
  the editor shows it, and the server counts characters as the counter does. Back, also from a frame visit promoted to
  history, builds the editor again with its content.
- `markdown-editor`: a Markdown field, a native textarea with a toolbar writing Markdown and a Preview tab rendered on
  the server by a Live Component; `MarkdownType` refuses too long input, and the `flowbite_markdown_html` filter prints
  stored Markdown the same way (CommonMark without raw HTML or images, then sanitized). Back keeps what was typed.
- `side-nav`: a multi-level navigation tree (WAI-ARIA tree view): links in branches that open and close at any depth,
  arrow keys, Home, End and type-ahead, the branch of the current page open, and the open branches kept across Turbo
  visits, Back and Forward in `sessionStorage` (two trees sharing a `storageKey` agree). Its current-link marking is
  the `navigation` recipe's module, which it installs with it.
- `mobile-nav`: the app's navigation on small screens, in a modal `Drawer` opened by a menu button in the `Navbar`
  (`menu` block); the focus goes to the current page, and the drawer closes on a link, Escape, the backdrop, before
  Turbo caches the page and when the screen grows to the sidebar's width. Its link-follow check and its closing when
  the screen grows are the `navigation` recipe's module, which it installs with it.
- `nav-menu`: the navbar's menu, a disclosure navigation: links and buttons opening submenus of links, nested at any
  depth; opening one closes the others, Escape closes the innermost and focuses its button, a click outside, the
  focus leaving and Turbo caching the page close them all; the current page and its submenus are marked, a submenu
  near the edge opens towards the other side, and the same menu opens in place in a `MobileNav`. Its current-link
  marking and its link-follow check are the `navigation` recipe's module, which it installs with it.
- `section-nav`: vertical tabs that navigate between the pages of one area (settings): links with
  `aria-current="page"` marked by the server or from the URL, a column on large screens and a strip that scrolls
  sideways, with the current section in view, on small ones. Its current-link marking is the `navigation` recipe's
  module, which it installs with it.
- `floating`: the positioning that `dropdown`, `popover` (so `date-picker`) and `tooltip` share, one JavaScript
  module (`assets/lib/uxor-floating.js`) that those recipes install with them: placement, flip, shift into
  the viewport, following the trigger on scroll and resize.
- `turbo`: what the recipes ask about Turbo's copies of a page, one JavaScript module
  (`assets/lib/uxor-turbo.js`) that the recipes using it install with them: whether a `turbo:before-cache`
  comes from a frame visit promoted to history, whether an element is `data-turbo-permanent`, and whether a controller
  connects in a cached copy.
- `navigation`: what the navigation recipes share, one JavaScript module (`assets/lib/uxor-navigation.js`):
  marking the current page's link, giving the rendered `aria-current` back, whether a click on a link navigates this
  tab, closing a navigation opened over the page when the screen grows.
- `theme`: chart series roles `chart-1` to `chart-6` and `chart-other`, checked for contrast in both themes.
- A gallery of every recipe and every example of its README, light and dark, with its code and install command, on
  GitHub Pages (<https://xormania.github.io/uxor/>), published with each release.
- `FOR-AGENTS.md`, a page for the coding agent given the repository's URL (setup, which recipe for what, the rules,
  every recipe), and `llms.txt`, every page with one line, linking the files of this release. Both are written from
  `README.md`'s recipe tables and checked in CI.
- `SECURITY.md`: how to report a vulnerability privately.

### Changed

- **Breaking:** the kit is now UXor, at <https://github.com/xormania/uxor> (gallery:
  <https://xormania.github.io/uxor/>). `ux:install … --kit=` commands that name the old repository
  (`xormania/flowbite-xor`) stop working: the toolkit expects GitHub's archive to hold a folder named
  `<repository>-<version>`, and after the rename GitHub names it `uxor-<version>`. Reinstall with
  `--kit=https://github.com/xormania/uxor` (or `…/uxor:<version>`). The kit's own names change with it:
  - `theme`: `assets/styles/flowbite-xor.css` is now `assets/styles/uxor.css`. In `assets/styles/app.css`, replace
    `@import './flowbite-xor.css';` with `@import './uxor.css';`, then delete the old file (it is yours, so carry
    any change you made to it over first).
  - `autocomplete`, `dropzone`, `editor`: `assets/styles/flowbite-xor-autocomplete.css`, `flowbite-xor-dropzone.css`
    and `flowbite-xor-editor.css` are now `uxor-autocomplete.css`, `uxor-dropzone.css` and `uxor-editor.css`: change
    their `@import` in `app.css` the same way. The spinner's keyframes `flowbite-xor-autocomplete-spin` are now
    `uxor-autocomplete-spin`.
  - `floating`, `turbo`, `navigation`: `assets/lib/flowbite-xor-floating.js`, `flowbite-xor-turbo.js` and
    `flowbite-xor-navigation.js` are now `uxor-floating.js`, `uxor-turbo.js` and `uxor-navigation.js`; the recipes'
    controllers import the new names. A controller of your own that imports `../lib/flowbite-xor-<name>.js` imports
    `../lib/uxor-<name>.js`.
  - PHP: the namespace `App\FlowbiteXor\…` is now `App\UXor\…`, copied into `src/UXor/` instead of
    `src/FlowbiteXor/` (`data-table`, `data-table-live`, `editor`, `markdown-editor`). Replace every
    `use App\FlowbiteXor\` with `use App\UXor\` (tables extending `AbstractDataTable` or `AbstractLiveDataTable`,
    forms using `EditorType` or `MarkdownType`), then delete `src/FlowbiteXor/`.

  0.1.0 shipped only the theme's stylesheet under its old name; the other files above were renamed before their
  first release and matter only to a project that installed them from `dev`. After reinstalling, delete the old
  files, which `ux:install` does not remove.
- Installing without a version (`--kit=https://github.com/xormania/uxor`) installs `main`, which now holds
  the last release only; `--kit=https://github.com/xormania/uxor:dev` installs the work merged since.
- `theme`: on-fill roles in `uxor.css`, the color of text on a solid fill (`fg-on-brand`, `fg-on-success`,
  `fg-on-danger`, `fg-on-warning`, `fg-on-dark`) and of the toggle's knob (`knob`). All are white, so nothing looks
  different, and a project with a light brand color can set `fg-on-brand` to a dark one. `button`, `indicator`,
  `calendar`, `tabs` (pill), `tooltip`, `avatar` (group count) and `toggle` use them instead of `text-white` and
  `bg-white`. **Upgrading:** reinstall `theme` with those recipes, or those components lose their white text.
- Motion: transitions name the properties they animate and stop under `prefers-reduced-motion`. `tabs` triggers fade
  their colors only (was `transition-all`), the `toggle` knob animates `translate` and its border color (was
  `transition-all`), and the `modal` backdrop's transition names its color (was every property); these, the `sidebar`
  width and chevron, the `nav-menu` and `side-nav` chevrons, `table` row hovers and the `toast` fade change at once
  under reduced motion. There, a dismissed `alert` hides and a closed `toast` leaves the page at once, without
  waiting for the fade, and the `spinner` and the `skeleton` pulse run three times slower.
- `dropdown` and `tooltip` place their content with the `floating` recipe's module instead of a copy each, and depend
  on that recipe (`ux:install` adds `assets/lib/uxor-floating.js`). Where they place it does not change.
- `dropdown`, `modal`, `drawer`, `toast` and `layouts` (`form-reset`) use the `turbo` recipe's module instead of a
  copy of its checks each, and `sidebar` the `navigation` recipe's; each depends on that recipe (`ux:install` adds the
  module). What they do does not change.
- `tabs`: the keyboard of the WAI-ARIA tabs pattern: the selected tab is the list's one Tab stop, the arrow keys of
  the list's orientation (Up and Down in a vertical list, which now has `aria-orientation`) select the previous and
  next tab, Home and End the first and last, skipping disabled tabs; Tab moves on to the panel, a Tab stop of its own,
  and a selected tab disabled in place (a Live re-render) hands the selection on. An `idPrefix` prop keeps two `Tabs`
  of a page from sharing ids.
- `layouts`: Back and Forward show a GET form with the values of the URL, and a POST form as the user left it; the
  `form-reset` controller on `<body>` resets each GET form of a restored page, and autocomplete fields, calendars and
  date pickers follow it. With a layout of your own, add `data-controller="form-reset"` to its `<body>`. The
  `data-table` search form keeps its own reset, so a table works without `layouts`.
- `layouts`: on small screens, the app layout's menu button opens the `sidebar` block's navigation in a `MobileNav`
  (a modal drawer) instead of the `Sidebar` over the page.
- `layouts`: a `navbar_nav` block, the navbar's menu (`NavMenu:Link`s and `NavMenu:Submenu`s), shown in the navbar
  from `md` and in the mobile nav's drawer below.
- `layouts`: the `settings` layout renders its navigation with `section-nav`; fill `settings_nav` with
  `SectionNav:Item`s (plain `<li><a>` items still render, without the controller's marking).
- `layouts` now depends on `section-nav`, `mobile-nav` and `nav-menu`, which `ux:install layouts` installs with it.
- `navbar`: a `menu` block, at the start of the bar, for a `MobileNav`, and a `nav` block after the brand, for a
  `NavMenu`, in a `<nav>` named by `navLabel` and shown from `md` up.
- `form-theme`: an `EditorType` renders as the `editor` recipe's `Editor`, a `MarkdownType` as the `markdown-editor`
  recipe's `MarkdownEditor`, and a `DropzoneType` as the `dropzone` recipe's `Dropzone`, never as UX Dropzone's own
  theme (a field whose valid files a 422 sent back says they were not kept); a single-text `DateType` opted in with
  `'block_prefix' => 'flowbite_date_picker'` renders as the `date-picker` recipe's picker.
- `dropdown`, `modal`, `drawer`: the README examples size their wrapper with `min-h-*` classes instead of a `style`
  attribute, which a Content Security Policy blocks.
- The docs no longer track the official `flowbite-4` kit, an initial reference only: `UPSTREAM.md` is removed, and
  its notes on toolkit and platform behavior moved to `docs/NOTES.md`. `NOTICE` keeps the credit.
- `README.md` is a short introduction: what the kit is, how to install it, its requirements. The recipe list moved
  to `docs/RECIPES.md`, and the updating, Turbo and Live Components, security and versioning sections to
  `docs/GUIDE.md`.

### Fixed

- `modal`: the backdrop fades, in as the dialog opens and out before it closes (150 ms); its transition classes never
  ran before, so it appeared and went at once. The dialog stays open and modal while the backdrop fades out, then
  closes and gives the focus back. Under `prefers-reduced-motion` it does not fade and the dialog closes at once, as
  before; before Turbo caches the page it closes at once too. Chromium runs both fades, Safari the fade in only,
  Firefox neither.
- `dropdown`, `modal`, `drawer`: one left open when the page was left (a link inside it, Back, Forward) came back
  after Back open but not working (a dialog no longer modal, the page behind it usable), its trigger still
  `aria-expanded="true"`; it now closes and its trigger collapses before Turbo caches the page, and it opens again as
  before. A frame visit promoted to history (a data table's pages) keeps the page on screen: the menu or dialog stays
  open, and the copy Back shows is closed. A drawer reopened after a move in the DOM (a `data-turbo-permanent`
  element) no longer shows its trigger collapsed.
- `dropdown`: one open inside a `data-turbo-permanent` element closed when a visit moved it into the next page; it now
  stays open, as the user left it, like the modal and the drawer.
- `dropdown`: ArrowRight on a submenu's item opened the submenu but left the focus on the item, and closed a submenu
  already open (by a click); it now opens the submenu, or keeps it open, and focuses its first item.
- `modal`, `drawer`: a Live re-render that replaced the container of the component (a wrapper whose id changes)
  logged "Missing target element" errors. The old controller now disconnects without them; the new one works as
  before (an open modal stays open, its new trigger expanded; a drawer starts as its `open` value says).
- `modal`: in WebKit, an open modal whose container a Live re-render replaced closed (without `moveBefore`, the morph
  moves the `<dialog>` out of the top layer); it now shows that same dialog as a modal again.
- `tooltip`: a tooltip shown when its link visited another page (or when a frame visit was promoted to history) came
  back shown after Back or Forward, its trigger no longer hovered; it now comes back hidden. A tooltip in a
  `data-turbo-permanent` element stays shown through a visit while its trigger keeps the focus.
- `toast`: a toast outside the permanent `ToastRegion` came back on Back, for another full timeout; Back and Forward
  no longer show it again, and a frame visit promoted to history leaves it on screen. Toasts in the region still stay
  across visits until they time out or are closed.
- `sidebar`: with `localStorage` blocked, a Turbo visit expanded a collapsed sidebar; the collapse now lasts until the
  next page load. Forward to a page left with the sidebar open over it showed the menu button expanded on a closed
  sidebar, and the sidebar stayed open over the page when the screen grew to a desktop, so shrinking it again showed
  it open and the menu button took two clicks; the menu button now follows the sidebar on reconnect, and the sidebar
  closes where it sits beside the page.
- `theme-toggle`: with the system in dark mode and the light theme chosen, the button showed no icon
  (`flowbite.min.css` gates its own `dark:hidden` on `prefers-color-scheme`); it now shows the moon. A switch no
  longer fades table rows into the new theme: the color transitions it starts are finished at once.
- `button`: the keyboard focus was a 4px ring right against the fill, in a tint of it (`brand-medium` on `brand`:
  1.8:1, 1.4:1 in the dark theme; the outline variants' gray ring 1.1:1 on the page), so hard to see. Every variant
  now shows a 2px `brand-medium` outline 2px apart from the button, on `:focus-visible` only (no ring after a click),
  at 3:1 or more against the page in both themes (WCAG 1.4.11).
- `input`: the "With Button" example shows the `flowbite` set's search icon (`flowbite:search-outline`), not
  `tabler:search`.
- `theme`: native controls follow the theme on screen, not the system's: `uxor.css` sets `color-scheme: light` on the
  page and `color-scheme: dark` under `.dark`. With the system dark and the light theme chosen, the calendar's month
  and year menus showed dark text on a dark menu (and light text on a light one the other way round); select menus,
  date fields and scrollbars now match the theme. `calendar`: its month and year selects give their options the
  menu's colors (`bg-neutral-primary-medium`, `text-heading`), so Flowbite's white select background no longer sits
  under white option text in the dark theme.
- `input`: an `Input` with no `type` (a text field all the same) had no inline padding, its text against the left
  border, as in the `form-field` example's username: Flowbite's base rule pads only typed fields. It is now padded
  like `type="text"`.
- `select`: a long option ran under the chevron: the Select's `px-3` replaced the room Flowbite's base rule leaves for
  it. The Select now pads its inline end (`pe-10`), so right to left keeps the room on the chevron's side; the same
  in `data-table-live`'s filter and page size selects. A multiple Select (a list box) no longer shows the chevron
  (Flowbite's rule removing it loses to its own `select:not([size])`), and the "Multiple" example drops its
  "Choose a country" option, which pushed a fifth row half into the bottom of the box. In the dark theme its
  selected row is dark (the `theme` fix above), not light gray.

- `pagination`: in the dark theme the current page's number read at 2.7:1 (`text-fg-brand` on
  `bg-neutral-tertiary-medium`); the current page now takes `text-fg-brand-strong` on `bg-brand-softer`, as the kit's
  other current items, at 4.5:1 or more in both themes. axe passed it, as it passes all one-character text: the
  accessibility scan now also measures every text of every README example in both themes. The data tables' pagers
  show the same fix.
- `stat-card`, `dashboard-home`: at tablet widths, beside the sidebar, the values spilled out of their cards
  ("$3,141,592" in 182px of text in a 94px card). The dashboard's cards now take three columns once the block is 42rem
  wide (a container query), each value a step smaller (`text-2xl`) in a narrow column, and a value still too long
  wraps inside its card. The stat card example lays its grid out the same way.
- `navbar`: at 320px the search was crushed to a sliver over the brand and the actions pushed out of the bar, the page
  scrolling sideways. On a phone the search now takes a row of its own under the brand and the actions, a long brand
  wraps, and the menu button keeps its size.
- `data-table`, `data-table-live`: in a flex or grid parent (the gallery's preview, a grid cell) the table's minimum
  width set the component's, so the toolbar and the pager ran off a phone's screen; the component now shrinks to its
  parent and the table scrolls in its own frame.
- `badge`, `table`: README examples that overflowed a phone's width: the badge rows wrap, and the table without border
  sits in a horizontally scrolling wrapper like the other table examples.
- `floating` (so `dropdown`, `popover`, `date-picker` and `tooltip`): an element placed `left` or `right` with room
  on neither side, as on a phone, stayed on its side past the viewport's edge and pushed the page sideways (the
  "Placements" popover at 390 pixels); it now opens below its trigger, or above it, and when no side has room it is
  kept inside the viewport's width. Where it fits, it lands where it did. `floating` exports `origin()`, the
  containing block's start in viewport coordinates.
- `tooltip`: in a wrapper with a border (the dashboard's "+9k" avatar), the tooltip was placed from the border's
  outer edge, 2 pixels off, and at the right edge of a phone pushed the page sideways; it is now placed inside the
  border, 8 pixels from its trigger and within the viewport.

### Security

- `button`, `badge`, `dropdown`, `pagination` and `avatar`: link and image URLs are guarded props, so an unsafe
  scheme cannot be introduced through their `href` or `src` attributes. **Upgrading:** an `href` on `Button`,
  `Badge`, `Dropdown:Item` or `Pagination:Link` with a scheme other than `http(s)`, `mailto` or `tel` (or a relative
  URL) now renders `#`; an `Avatar:Image` `src` other than relative or `http(s)` (`data:`, `blob:`) renders no `src`,
  so the fallback shows; an `href` on a `Button`, `Badge` or `Dropdown:Item` that is not `as="a"` is no longer
  rendered; and `Pagination:Link`'s `href` defaults to `#`.
- Every component, and `form-field`'s `labelAttr` and `helpAttr`, leaves out an attribute whose name starts with
  `on` (in any case, after leading spaces): an inline event handler given to a component renders nothing. Behavior
  goes through `data-action` and a Stimulus controller. **Upgrading:** an `onclick` or other handler passed to a
  component no longer renders; move it to a controller.
- Every component reads the URL attributes given to it as a browser reads their names, in any case (`HREF`,
  `FormAction`, `Src`): `href` and `formaction` keep a relative, `http(s)`, `mailto` or `tel` URL, any other
  rendering `#`, and `src` a relative or `http(s)` URL, any other rendering no `src`. **Upgrading:** a `srcset` or
  `ping` attribute given to a component no longer renders.

## [0.1.0] - 2026-10-06

### Added

- `theme`: Flowbite's color roles for light and dark, with contrast fixes.
- `theme-toggle`: a button switching between light and dark; the choice is remembered per browser.
- 22 components from the official `flowbite-4` kit (`alert`, `avatar`, `badge`, `button`, `button-group`, `card`,
  `checkbox`, `dropdown`, `indicator`, `input`, `kbd`, `label`, `modal`, `pagination`, `radio`, `select`,
  `skeleton`, `spinner`, `table`, `tabs`, `textarea`, `toggle`), with Stimulus controllers instead of Flowbite's
  JavaScript.
- Components the official kit lacks: `breadcrumb`, `drawer`, `empty-state`, `navbar`, `page-header`, `progress`,
  `sidebar`, `stat-card`, `toast`, `tooltip`.
- `form-theme`, a Symfony form theme rendering through the kit's components, and `form-field`, the labelled control
  with help text and errors it renders each row with.
- `layouts`: base, app (sidebar, navbar, page header, toasts), auth, settings, error and blank.
- Blocks: `dashboard-home`, `login`, `signup`, `forgot-password`, `settings-profile`, `not-found`.

[Unreleased]: https://github.com/minspec/uxor/compare/0.4.2...HEAD
[0.4.2]: https://github.com/minspec/uxor/compare/0.4.1...0.4.2
[0.4.1]: https://github.com/minspec/uxor/compare/0.4.0...0.4.1
[0.4.0]: https://github.com/minspec/uxor/compare/0.3.9...0.4.0
[0.3.9]: https://github.com/minspec/uxor/compare/0.3.8...0.3.9
[0.3.8]: https://github.com/minspec/uxor/compare/0.3.7...0.3.8
[0.3.7]: https://github.com/minspec/uxor/compare/0.3.6...0.3.7
[0.3.6]: https://github.com/minspec/uxor/compare/0.3.5...0.3.6
[0.3.5]: https://github.com/minspec/uxor/compare/0.3.2...0.3.5
[0.3.2]: https://github.com/minspec/uxor/compare/0.3.1...0.3.2
[0.3.1]: https://github.com/minspec/uxor/compare/0.3.0...0.3.1
[0.3.0]: https://github.com/minspec/uxor/compare/0.2.0...0.3.0
[0.2.0]: https://github.com/minspec/uxor/compare/0.1.0...0.2.0
[0.1.0]: https://github.com/minspec/uxor/releases/tag/0.1.0
