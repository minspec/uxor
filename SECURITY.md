# Security policy

## Supported versions

| Version | Supported |
|---|---|
| 0.4.x | yes |
| 0.3.x | yes |
| < 0.3.0 | no |

## Reporting a vulnerability

Report it privately through GitHub: **Security** › **Report a vulnerability**
(<https://github.com/xormania/uxor/security/advisories/new>). Do not open a public issue.

Name the affected recipe, the UXor version, the relevant input and the observed browser
or server behavior. Include a minimal reproduction when possible; omit credentials and private application data.

Symfony UX Toolkit copies the files listed in each selected recipe's manifest into the application.
The kit archive also contains `kit.css` and `kit.js` for previews. The test host in `test-host/`,
repository tests and maintainer tooling are development infrastructure and are not shipped in the kit archive.
Report repository or release-workflow vulnerabilities through the same private channel.

The *Security* section of [`docs/GUIDE.md`](docs/GUIDE.md#security) describes the components' checks and application
responsibilities.

## Companion packages

The optional Composer companion packages live in independent repositories with their own releases and private
vulnerability reporting channels:

<!-- companions:start: written by tools/llms_txt.py from tools/companions.json; edit that file, then run it -->
- **`xormania/uxor`** ([`xormania/uxor-companion`](https://github.com/xormania/uxor-companion), [Packagist](https://packagist.org/packages/xormania/uxor)) — Composer `library` all-in-one dev starter providing offline kit references, wiring checks, Mate tools & skills, and pulling in `symfony/ux-toolkit`, `symfony/http-client`, and `xormania/php-xor`. Report vulnerabilities privately at <https://github.com/xormania/uxor-companion/security/advisories/new>.
- **`xormania/php-xor`** ([`xormania/php-xor`](https://github.com/xormania/php-xor), [Packagist](https://packagist.org/packages/xormania/php-xor)) — Composer `composer-plugin` providing optional Mago/Serena static analysis and headless browser diagnostics. Report vulnerabilities privately at <https://github.com/xormania/php-xor/security/advisories/new>.
<!-- companions:end -->

See [`INSTALL.md`](INSTALL.md#optional-companion-packages) for tested compatibility and trust boundaries.
