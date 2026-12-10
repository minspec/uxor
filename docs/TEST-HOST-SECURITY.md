# Test host security contract

GitHub Pages serves the documentation website and the static recipe previews. The website embeds the recipe examples
marked for preview. In the running Symfony fixture, the preview route can load any catalogued README example and
compile its Twig. The fixture also exposes routes for Live Components and uploads, and uses a known fixture
login. Run it only from a trusted checkout and keep its Compose ports on loopback.

Production mode therefore fails closed. `App\Kernel` refuses to boot in `prod` unless both conditions hold:

- `UXOR_TEST_HOST_ALLOW_PRODUCTION=1` explicitly acknowledges that the dynamic fixture is being deployed;
- `APP_SECRET` is an uncommitted, unique value of at least 32 characters. The committed development and test values
  are refused.

This guard prevents an accidental `APP_ENV=prod` deployment; it is not a production-hardening switch. A deliberate
dynamic deployment must also remove or authenticate the lab and preview routes, replace the fixture user,
review uploads and Live actions for its own authorization rules, restrict outbound traffic, and put the app behind a
maintained TLS reverse proxy. Prefer the static export whenever interaction with a Symfony server is unnecessary.

## Route inventory

Every route whose controller belongs to the test host declares an `uxor_security` option. `RouteSecurityTest` fails when
a new route has no category, when a non-lab route accepts every HTTP method, when a read-only route accepts anything
other than GET, or when a public reference route accepts POST without a named CSRF mechanism.

| Category | Paths | Contract |
|---|---|---|
| `public-read` | `/` | Redirects to the lab index. GET only. |
| `public-reference` | `/forms*`, `/oauth-fixture/*` | Reference forms. POST is handled by a Symfony form or by the firewall, with CSRF enabled; effects stay in the test host session. |
| `trusted-code-preview` | `/preview/{recipe}/{example}` | GET only. Compiles Twig from the checked-out repository; the repository is trusted code, not user content. |
| `development-only` | `/lab/*` | Test scenarios, including uploads, Live actions, Turbo Stream endpoints and the layout fixture (`/lab/layouts/*`), whose sign-in and POST-only sign-out go through the `main` firewall with CSRF enabled. Never a public application surface. |

Framework routes such as `/_components` and `/autocomplete` are owned by their Symfony UX packages. Their access and
authorization follow the application route that renders the component; an application using UXor must enforce its
own object-level authorization in every Live action and autocomplete endpoint.

The installed `oauth` recipe controller (`App\UXor\OAuth\OAuthController`, outside `App\Controller\`) also exposes
`/oauth/{provider}/start` (`GET`), `/oauth/{provider}/check` (`GET`, intercepted by `OAuthAuthenticator`),
`/oauth/{provider}/link` (`POST`), and `/oauth/{provider}/unlink` (`POST`) under the `oauth_fixture` firewall; `link`
and `unlink` require `IS_AUTHENTICATED_FULLY` and distinct named CSRF tokens (`uxor_oauth_link`, `uxor_oauth_unlink`),
as documented in [OAuth reference fixture](#oauth-reference-fixture) below.

## Executable evidence

- `ProductionConfigurationTest` tries the missing opt-in, missing/short/committed secrets, then boots a valid
  production kernel and proves debug, the UX Toolkit bundle and the profiler are off.
- `RouteSecurityTest` reads Symfony's compiled route collection, so inherited route options and actual HTTP methods
  are checked as the router sees them.
- `SecurityHeadersTest` (`test-host/tests/Security/SecurityHeadersTest.php`) requests 38 representative pages across the
  lab, forms, layout fixture, and recipe previews, asserting `X-Content-Type-Options: nosniff`,
  `Referrer-Policy: same-origin`, `Permissions-Policy`, enforced nonce-based CSP directives (with distinct script and
  style nonces), and HTML5-parsed `<script nonce="…">` and `<meta name="csp-nonce">` markup.
- `tests/e2e/csp.spec.ts` requests the running application and checks its production-style browser headers and nonce
  policy.
- `tools/build-static.sh` exports the public previews and checks every saved page and the previews' links and forms.

## OAuth reference fixture

The `/oauth-fixture` consent pages replace remote providers with session-bound, expiring, one-use grants. A dedicated
`oauth_fixture` firewall covers `/oauth` and `/oauth-fixture`; its callback uses the installed kit authenticator. The account
and private-content routes require ROLE_USER, and later requests reload the local fixture user through the user
provider. These protected routes prove authentication.

Consent POSTs use Symfony forms. Core connection and disconnection POSTs require full authentication and their named
CSRF tokens; identity ownership and remaining-sign-in rules are enforced by the example store. The fixture's records
live in the test host session and are not a durable production account store. The public static export includes recipe
presentation examples and explanations, never the protected fixture routes or executable mock callbacks.
