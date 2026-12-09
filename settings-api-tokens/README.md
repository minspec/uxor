# Settings API Tokens

An API token management settings card with token generation, a one-time secret reveal box with `CopyButton`, active token table, and `ConfirmDialog` CSRF revocation.

```twig {"preview":true}
<div class="w-full max-w-3xl">
    <twig:ApiTokens
        createdToken="ux_live_example_9f8a7b6c5d4e3f2a1b0c"
        createAction="#"
        createToken="preview-only"
        :tokens="[
            {name: 'CI deploy runner', prefix: 'ux_live_4k9m…', scopes: ['deploy', 'read'], lastUsed: '14 minutes ago', expiresAt: 'Jun 12, 2026', revokeAction: '#', revokeToken: 'preview-only'},
            {name: 'Local staging sync', prefix: 'ux_live_8p2q…', scopes: ['read'], lastUsed: '3 days ago', expiresAt: 'Never', revokeAction: '#', revokeToken: 'preview-only'}
        ]"
    />
</div>
```

## Installation

::: installation

[Find this recipe in the latest published catalog](https://xormania.github.io/uxor/?recipe=settings-api-tokens#recipes). To install `settings-api-tokens` from this revision, follow the [kit installation guide](../INSTALL.md#choosing-a-revision). <!-- recipe-source-note -->

## Usage

Drops into `layouts/settings.html.twig`. Store only a secure hash and short display prefix of each token in your database. Immediately after generating a token, place the plaintext secret in a dedicated single-use session attribute (not Symfony's generic flash bag), pop it in the controller before rendering, and pass it as a dedicated `createdToken` variable. `layouts/base.html.twig` renders its `toasts` block before `body` and drains `app.flashes`, so putting a token into generic flashes would display it in a toast and leave `createdToken` empty; for the same reason, pass `feedback` as a controller variable rather than reading `app.flashes`.

`ApiTokens` wires `data-controller="uxor-ephemeral"` (from the `turbo` recipe) onto the one-time reveal box as a labelled non-live region (`role="region"`), placing `role="status"` only on the generic `createdTokenTitle` heading so assistive technology never automatically announces the plaintext secret, and points `CopyButton` at the `<code>` element via `:target` so the secret is never duplicated into a data attribute. On normal Turbo Drive visits, `uxor-ephemeral` removes the box before caching; on promoted Turbo Frame visits (`data-turbo-action="advance"`), it leaves the live box on screen while removing it when Back restores the cached snapshot; and on native full-document navigations, it removes the box on `pagehide` and persisted `pageshow` so browsers that bfcache `Cache-Control: no-store` responses cannot restore the token on Back. When rendering a newly created token, also send HTTP `Cache-Control: no-store` and `<meta name="turbo-cache-control" content="no-cache">` in the page `<head>`.

The create form submits `name` and (when `expirations` is non-empty) `expires_in`, and both create and revoke POST forms send their CSRF token in the `tokenName` hidden field (default `'_token'`). `createAction` and `tokens[].revokeAction` accept relative same-origin paths only (such as `path(...)`); rejecting or omitting an action or token omits both the form and its hidden CSRF token (rendering a disabled Revoke button for that row). Setting `:readOnly="true"` omits the create form, displays `readOnlyReason`, and links disabled Revoke buttons to it via `aria-describedby`.

```php
// src/Controller/ApiTokensController.php
#[Route('/settings/api-tokens', name: 'app_api_tokens', methods: ['GET'])]
public function index(Request $request): Response
{
    $createdToken = $request->hasSession() ? $request->getSession()->remove('api_token_created') : null;

    $response = $this->render('settings/api_tokens.html.twig', [
        'createdToken' => is_string($createdToken) ? $createdToken : null,
        'tokens' => $this->tokenRepository->listForUser($this->getUser()),
    ]);

    if (is_string($createdToken)) {
        $response->headers->set('Cache-Control', 'no-store');
    }

    return $response;
}
```

```twig
{# templates/settings/api_tokens.html.twig #}
{% extends 'layouts/settings.html.twig' %}

{% block head %}
    {{ parent() }}
    {% if createdToken %}
        <meta name="turbo-cache-control" content="no-cache">
    {% endif %}
{% endblock %}
{% block title %}API tokens{% endblock %}
{% block page_title %}Settings{% endblock %}
{% block settings_content %}
    <twig:ApiTokens
        :createdToken="createdToken"
        :createAction="path('app_api_tokens_create')"
        :createToken="csrf_token('api-tokens-create')"
        :tokens="tokens"
    />
{% endblock %}
```

## Examples

### Empty token list

When `tokens` is empty, `ApiTokens` displays `EmptyState` below the create form.

```twig {"preview":true}
<div class="w-full max-w-2xl">
    <twig:ApiTokens
        idPrefix="api-tokens-empty"
        createAction="#"
        createToken="preview-only"
        :tokens="[]"
    />
</div>
```

## API Reference

::: api-reference
