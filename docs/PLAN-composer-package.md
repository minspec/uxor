---
status: abandoned
recipes: none
---

# Plan: the Composer package `xormania/uxor`

_Superseded: the monorepo layout recorded in this plan was later split into standalone repositories
(`xormania/uxor` companion and `xormania/symfony-dev`) so this repository ships only the Symfony UX Toolkit kit._

This historical plan records the earlier monorepo package design. [Deferred work](#deferred-and-why) records the
decisions considered at the time.

_2026-10-18. Selected by the owner on 2026-10-16: UXor is one project in one repository; the agent guidance and
development tools kept until now in a companion Composer package (`xormania/uxorscient`) move into this repository,
under `packages/uxor/`; the companion's name is dropped as an active product name. The root `composer.json` (the
package `xormania/uxor`, with its code in `packages/uxor/`), the identity (decision 1) and the one version sequence
(decision 5) are the proposals of the owner's direction document (*Inputs*, below), adopted here. The kit's recipes
still install with `ux:install` as copies the application owns: the package adds agent guidance and development tools,
not a runtime library of components. The original work order used the integration branch `claude/wo-composer-package`.
For new branches, follow [the contribution naming standard](../CONTRIBUTING.md#commits-and-pull-requests)._

_Inputs, on the branch `docs/mono-audit-2026-10-16`: the owner's direction,
`docs/mono/inputs/uxor-single-repository-plan-2026-10-16.md`; the audit and its change register,
`docs/mono/uxor-repository-audit-and-change-inventory-2026-10-16.md`, with its area reports
`docs/mono/03-package-import-and-distribution.md` (import, identity, archive), `docs/mono/05-ci-workflows-and-releases.md`
(CI and releases) and `docs/mono/07-configuration-and-development.md` (roots and development paths). The audit read
UXor at `40d957c` and the companion at `614aa28`._

## Decisions

1. **Identity.** Composer package `xormania/uxor`, PHP namespace `Xormania\UXor\`, executable `vendor/bin/uxor`,
   Mate tool prefix `uxor_`, resource URIs `uxor://`. UXor is the only name in current docs, commands and metadata;
   the former name stays in history and migration notes only. No Composer `replace` or alias for the former name
   unless an actual consumer needs one (audit, `UXOR-AUD-PKG-003`).
2. **Layout.** The root `composer.json` is the public package definition: Packagist reads it at the repository root.
   `packages/uxor/` is its implementation, never a second Composer root:

   | Path | What it is | In the archive |
   |---|---|---|
   | `composer.json` | identity, requirements (PHP 8.4+, Mate and its Symfony extension, Symfony components), autoload of `packages/uxor/src/`, the executable, Mate metadata | yes |
   | `composer.lock` | the package's development dependencies; consumers resolve their own | no |
   | `packages/uxor/bin/uxor`, `config/`, `src/` | the CLI, the service configuration, the PHP | yes |
   | `packages/uxor/INSTRUCTIONS.md`, `OPERATIONS.md`, `README.md`, `skills/{setup,build,verify}` | the guidance an agent reads, and the three Mate skills | yes |
   | `packages/uxor/resources/uxor/` | the bundled references: 74 generated files, 73 of UXor's docs and recipe READMEs and the `index.json` holding each one's SHA-256 and the digest of the inputs; generated from this checkout by `php packages/uxor/tools/generate-reference.php`, never edited by hand | yes |
   | `packages/uxor/resources/workflows/` | the workflow guides the tools serve | yes |
   | `packages/uxor/tests/`, `phpunit.xml.dist` | the package's PHPUnit tests and configuration | no |
   | `packages/uxor/tools/` | `check-package.py` (the archive payload check), `ReferenceGenerator.php` and `generate-reference.php` | no |
   | `packages/uxor/dev/` | the independent consumer (`app/`, its own Composer root and lock file) and the Docker and Serena development environment, with its own browser check | no |

   The demo, the package and the consumer each keep their own Composer root and lock file.
3. **One archive, two installers.** GitHub's archive of the repository is what `ux:install` downloads and what
   Composer installs. `.gitattributes` keeps the package's runtime and agent files in it and leaves out `composer.lock`
   and `packages/uxor/{tests,tools,dev,phpunit.xml.dist}`. Composer users therefore also receive the kit's files: that
   follows from publishing from one repository, and a trimmed package download is out of scope. The toolkit reads
   only `manifest.json` and recipe directories one level down, so `packages/uxor/` is never a recipe.
4. **The lint view.** The toolkit's lint fails every root directory without a `manifest.json`. *Lint kit* lints a copy
   of the exported archive with only `packages/` removed: any other unexpected directory still fails. No placeholder
   `manifest.json` in `packages/`, and no `export-ignore` of the whole package to make the lint pass. The *Fresh
   install* jobs install from the complete archive, `packages/uxor/` included.
5. **One version sequence.** The kit and the package share the tags `X.Y.Z` and one `CHANGELOG.md`. A change to either
   part can make a new version of both. The maintainer chooses the number under the current
   [release policy](../CONTRIBUTING.md#releases); changelog categories do not choose it. Changes to either part,
   including breaking changes and migration steps, remain explicit in the release notes. `composer.json` has no
   `version` field: Composer and Packagist read the tags. Older tags stay as they are: the first version with
   `composer.json` is the first one Composer can install.
6. **CI groups.** The existing coordinator and the one *CI result* check stay. A new *Package* job runs
   `composer validate --strict`, `composer install`, the PHP syntax of `packages/uxor/`, the freshness of the bundled
   references (`php packages/uxor/tools/generate-reference.php --check`, *References* below), `composer test` (PHPUnit with
   `packages/uxor/phpunit.xml.dist`), `python3 packages/uxor/tools/check-package.py` (what the exported archive
   holds) and a smoke run of `php packages/uxor/bin/uxor list` and `catalog`. `tools/ci-changes.sh` selects it:

   | A change to | runs |
   |---|---|
   | `composer.json` | *Package* |
   | `composer.lock` | *Package* |
   | `.gitattributes` | the kit's jobs and *Package* |
   | `packages/uxor/` | *Package*; its markdown also *Contrast* |
   | any other path in `packages/` | the kit's jobs, *Contrast* and *Package* |
   | an input of the bundled references (*References* below) | its own jobs and *Package* |

   A package-only change does not run the browser matrix. Pushes to `main` still run everything; a push to `dev` is classified against `dev`'s last successful run.
7. **Local development.** `composer install` and `composer test` at the repository root, with PHP 8.4 or later. The
   demo keeps its own `composer install` in `demo/`.

## The work order and its jobs

The original job branches used `claude/wo-composer-package--<job>`. Each had its own pull request with its
`CHANGELOG.md` entries and `docs/TEST-INVENTORY.md` rows.

| Job | Delivers |
|---|---|
| `foundation` | The root `composer.json` and `composer.lock`; `packages/uxor/` imported from the companion at `614aa28` and renamed to the UXor identity, with the executable's autoload path fixed for its new depth; the export rules; the *Package* job, the classifier rules and their cases; the lint view; this plan, CONTRIBUTING, AGENTS and the readmes. The bundled references are the ones generated from UXor at `40d957c` |
| `consumer` | `packages/uxor/dev/` imported from the companion at `614aa28` with the UXor identity: the independent Symfony consumer, whose path repository reaches the repository root (`../../../..`), and the Docker and Serena environment, with the repository, package and application roots kept apart (Compose mounts the whole repository and runs in the nested application). `install-uxor.py` installs the workflow's recipes from the commit under test, as a local Toolkit kit. *Package* runs the harness tests and `check-package.py --consumer`: the candidate's archive installed, initialized, discovered twice, updated with the consumer's own content kept, and rendered without development dependencies. The original job deferred the browser journey, its no-dev runtime check, and the Docker, support identity and Serena checks. See the [current checks](../packages/uxor/dev/README.md#checks) |
| `references` | The references regenerated from this checkout: deterministic output, provenance from the hashes of the source files (not from the commit that holds the output, which no commit can name), and a CI check that regenerates into a temporary directory and compares. Delivered as below, *References* |
| release | The original proposal covered both installs at the tagged commit, a token-based registry refresh, verification of the indexed version and commit, and retrying with the same tag. Packagist now indexes the workflow's tag automatically. See [Releases](../CONTRIBUTING.md#releases) for the current checks and retry behavior. |

## References

The companion's generator required a clean source checkout and wrote its commit into the output: inside one
repository, the output would have to name the commit that contains it (audit, `UXOR-AUD-PKG-004`). The references job
replaced it (`packages/uxor/tools/ReferenceGenerator.php`, `generate-reference.php`):

- **Inputs.** The generator reads this repository's working tree, two levels above `packages/uxor/`, never Git: the
  kit's `manifest.json`, `README.md`, `INSTALL.md`, `FOR-AGENTS.md`, `LICENSE`, `NOTICE`, `docs/GUIDE.md`,
  `docs/RECIPES.md`, `docs/PROJECT-AGENTS-SNIPPET.md`, `docs/TESTING.md`, and each recipe's `README.md` and
  `manifest.json`. A doc can be edited, regenerated and committed once; a dirty or untracked file is read as it is.
- **Provenance.** `index.json` (schema 2) records no commit. Its `source` holds the repository, `ref` (the version
  from the latest release heading in `CHANGELOG.md`, unless `--ref` says otherwise), `inputs_sha256` (SHA-256 of `sha256sum`'s
  lines for the sorted input paths: recomputable from the index's own hashes or from a checkout), the kit manifest's
  SHA-256 and the license. A change to a file that is no input changes no byte of the output.
- **Links.** A link to another copied document stays relative and resolves inside the bundle. A relative link to any
  other file of the repository, and a link to this repository on a moving branch, point at `ref`; a link to a fixed
  tag or commit is kept as written. The installed package's commit is Composer's to report, not the files'.
- **Freshness.** `php packages/uxor/tools/generate-reference.php` writes `packages/uxor/resources/uxor/`; `--check`
  regenerates into a temporary directory, compares byte for byte and fails with the changed, missing and unexpected
  files, never repairing them. *Package* runs it, and every input runs *Package* (`tools/ci-changes.sh`).

## Deferred, and why

- **The consumer's browser journey.** Originally deferred, the [customer workflow](../packages/uxor/dev/README.md#the-customer-workflow)
  now runs in the *Package* CI job. It exercises the app in a browser and then checks it without development dependencies.
- **Release verification.** [`xormania/uxor` is registered on Packagist](https://packagist.org/packages/xormania/uxor).
  The proposed automated comparison of the indexed version and source commit remains open.
- **The companion's consumers and retirement.** Moving an installed `xormania/uxorscient` to `xormania/uxor` is a
  documented migration, written once the actual consumers are known: remove the old package first, since both ship
  skills named `setup`, `build` and `verify` and Mate refuses the clash. Archiving the companion repository is a
  separate owner decision.
- **The audit's product and test defects** (`UXOR-AUD-PROD-*`, `UXOR-AUD-TEST-*`) are fixed in their own pull
  requests, outside this work order.

## Side-lined: `feat/upgradeable-components`

That branch explores bundles generated from the Toolkit, contract validators and upgrade and rollback of installed
components. This plan keeps the application-owned recipe model instead, so the branch stays out of this work order;
its useful parts may come back under their own plan and name (audit, `UXOR-AUD-MONO-001`).

## Done when

- `composer validate --strict` passes on the root `composer.json`; every path it declares is in the exported archive,
  and no development or unlisted file is (`check-package.py`, whose list is independent of `.gitattributes`).
- The installed CLI, namespace, Mate tools, resource URIs, instructions and skills use the UXor identity.
- `ux:install` still installs the kit from the complete archive, and the lint still fails an unexpected root directory
  without a `manifest.json`.
- `tools/tests/ci-changes.sh` covers the new rules: a package-only change runs *Package* and not the browser jobs; a
  change to `composer.json` or `.gitattributes` runs both installs.
- The later jobs meet the acceptance of the audit's `W2`, `W3` and `W6` that this plan assigns them (`W4`'s product and
  test defects and `W5`'s merge gates are outside this work order); this plan is marked `shipped` when the release
  job lands.
